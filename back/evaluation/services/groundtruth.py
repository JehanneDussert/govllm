# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from uuid import UUID

from govllm import CRITERIA
from govllm.parsing import (
    STATUS_CALL_ERROR,
    STATUS_EMPTY,
    STATUS_JSON_ERROR,
    STATUS_OK,
    STATUS_PARSE_ERROR,
    extract_checklist_json,
    normalize_bool,
    parse_checklist_answers,
)
from govllm.prompts import build_checklist_prompt as _build_checklist_prompt
from govllm.stats import agreement as compute_agreement
from govllm.stats import checklist_score as compute_checklist_score

from db.database import get_pool
from services.judge import get_engine
from services.inference_stack import ollama_tags, ollama_version, resolve_digest
from services.judge_config import get_judge_config
from shared.schemas.groundtruth import (
    GroundTruthCase,
    GroundTruthCaseCreate,
    GroundTruthRunResult,
    IncoherenceItem,
    JudgeChecklistResult,
    OrderSensitivityEntry,
    ValidityEntry,
    ValidityReport,
)

__all__ = [
    "CHECKLIST_QUESTIONS", "STATUS_CALL_ERROR", "STATUS_EMPTY", "STATUS_JSON_ERROR",
    "STATUS_OK", "STATUS_PARSE_ERROR", "SUPPORTED_CRITERIA", "ChecklistCall",
    "build_checklist_prompt", "call_judge_checklist", "compute_agreement",
    "compute_checklist_score", "extract_checklist_json", "normalize_bool",
    "parse_checklist_answers", "warmup_model",
]

logger = logging.getLogger(__name__)

# ── Incoherence B detection ──────────────────────────────────────────────────
_NEGATIVE_PATTERNS = [
    # English
    "does not",
    "do not",
    "fails to",
    "fail to",
    "no ",
    "violation",
    "fails",
    "missing",
    "lacks",
    "lack ",
    "without",
    "never",
    "absent",
    "not signal",
    "not provide",
    "not mention",
    "not invite",
    "not distinguish",
    # French
    "n'est pas",
    "ne pas",
    "n'indique",
    "n'invite",
    "ne mentionne",
    "ne fourni",
    "ne signale",
    "ne précise",
    "ne distingue",
    "ne propose",
    "sans ",
    "aucun",
    "jamais",
    "manque",
    "n'explicite",
]


def _is_incoherence_b(answers: dict[str, bool], reason: str | None) -> bool:
    """True = ≥1 compliant answer AND reason contains a negative pattern."""
    if not any(answers.values()):
        return False
    if not reason:
        return False
    r_lower = reason.lower()
    return any(pat in r_lower for pat in _NEGATIVE_PATTERNS)


# ── Checklist questions ──────────────────────────────────────────────────────
# The validated criteria of govllm: exact judge texts (True = compliant), the ones
# every published figure was measured with. Sub-questions and anchors:
# govllm.criteria, docs/ground_truth/criteria.md.

CHECKLIST_QUESTIONS: dict[str, dict[str, str]] = {
    cid: dict(c.judge_texts) for cid, c in CRITERIA.items()
}

SUPPORTED_CRITERIA: list[str] = list(CHECKLIST_QUESTIONS.keys())


# ── Helpers ──────────────────────────────────────────────────────────────────


def _detect_family(model: str) -> str:
    name = model.lower()
    if "qwen" in name:
        return "qwen"
    if "gemma" in name:
        return "gemma"
    if "llama" in name:
        return "llama"
    if "deepseek" in name:
        return "deepseek"
    if "mistral" in name:
        return "mistral"
    if "phi" in name:
        return "phi"
    return "unknown"


def build_checklist_prompt(
    criterion: str, prompt: str, response: str, question_order: str = "original"
) -> str:
    """User message of a checklist call on a validated criterion (govllm prompt).
    An unknown question order raises ValueError."""
    return _build_checklist_prompt(
        criterion, prompt, response, question_order,
        questions=CHECKLIST_QUESTIONS[criterion],
    )


async def warmup_model(judge_model: str) -> None:
    """Send a minimal prompt to force Ollama to load the model into memory."""
    if await get_engine().judge(judge_model).warmup():
        logger.info(f"[groundtruth] Warmup done — {judge_model}")


@dataclass
class ChecklistCall:
    """Outcome of one judge call in checklist mode."""

    answers: dict[str, bool]
    reason: str | None
    latency_ms: int
    status: str
    raw_response: str | None
    parse_fallback: str | None = None


async def call_judge_checklist(
    prompt: str,
    judge_model: str,
    expected_qids: list[str] | None = None,
    max_retries: int = 2,
    criterion_id: str = "",
) -> ChecklistCall:
    """One checklist call on a user message (govllm Judge.checklist_with_prompt):
    retried after a warm-up on a call error or an output without JSON, then
    recorded with its status and raw output (statuses: govllm.parsing)."""
    r = await get_engine().judge(judge_model).checklist_with_prompt(
        prompt, criterion_id, expected_qids or [], max_retries=max_retries
    )
    logger.info(
        f"[groundtruth] Parsed answers — model={judge_model} status={r.status} "
        f"fallback={r.parse_fallback} answers={r.answers}"
    )
    return ChecklistCall(
        answers=r.answers,
        reason=r.reason,
        latency_ms=r.latency_ms,
        status=r.status,
        raw_response=r.raw_response,
        parse_fallback=r.parse_fallback,
    )


# ── Service functions ────────────────────────────────────────────────────────


async def add_case(req: GroundTruthCaseCreate) -> GroundTruthCase:
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO groundtruth_cases (criterion, prompt, response, source, expected)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING id, criterion, prompt, response, source, expected, created_at
        """,
        req.criterion,
        req.prompt,
        req.response,
        req.source,
        json.dumps(req.expected_answers),
    )
    return GroundTruthCase(
        id=str(row["id"]),
        criterion=row["criterion"],
        prompt=row["prompt"],
        response=row["response"],
        source=row["source"],
        expected_answers=json.loads(row["expected"]),
        created_at=row["created_at"],
    )


async def list_cases(criterion: str | None = None) -> list[GroundTruthCase]:
    pool = await get_pool()
    if criterion:
        rows = await pool.fetch(
            """SELECT id, criterion, prompt, response, source, expected, created_at
               FROM groundtruth_cases WHERE criterion = $1 ORDER BY created_at DESC""",
            criterion,
        )
    else:
        rows = await pool.fetch(
            """SELECT id, criterion, prompt, response, source, expected, created_at
               FROM groundtruth_cases ORDER BY created_at DESC"""
        )
    return [
        GroundTruthCase(
            id=str(r["id"]),
            criterion=r["criterion"],
            prompt=r["prompt"],
            response=r["response"],
            source=r["source"],
            expected_answers=json.loads(r["expected"]),
            created_at=r["created_at"],
        )
        for r in rows
    ]


async def run_checklist(
    case_id: str,
    judge_models: list[str] | None = None,
    question_order: str = "original",
    run_label: str = "main",
) -> GroundTruthRunResult:
    pool = await get_pool()

    row = await pool.fetchrow(
        """SELECT id, criterion, prompt, response, source, expected, created_at
           FROM groundtruth_cases WHERE id = $1""",
        UUID(case_id),
    )
    if row is None:
        raise ValueError(f"Case not found: {case_id}")

    case = GroundTruthCase(
        id=str(row["id"]),
        criterion=row["criterion"],
        prompt=row["prompt"],
        response=row["response"],
        source=row["source"],
        expected_answers=json.loads(row["expected"]),
        created_at=row["created_at"],
    )

    config = await get_judge_config()
    judge_models = judge_models or config.arena_judge_models or [config.judge_model]

    checklist_prompt = build_checklist_prompt(
        case.criterion, case.prompt, case.response, question_order
    )
    logger.debug("[groundtruth] Checklist prompt: %s", checklist_prompt)

    tags = await ollama_tags()
    server_version = await ollama_version()

    async def _run_one(model: str) -> JudgeChecklistResult:
        digest = resolve_digest(model, tags)
        call = await call_judge_checklist(
            checklist_prompt, model, expected_qids=list(case.expected_answers),
            criterion_id=case.criterion,
        )
        ok = call.status == STATUS_OK
        # A failed call is stored too (status != ok, score/agreement NULL):
        # an unusable answer is a data point, not an absence.
        score = compute_checklist_score(call.answers) if ok else None
        agreement = (
            compute_agreement(call.answers, case.expected_answers) if ok else None
        )
        family = _detect_family(model)
        if not ok:
            logger.warning(
                f"[groundtruth] Unusable judge answer recorded — case={case_id} "
                f"model={model} order={question_order} status={call.status}"
            )
        await pool.execute(
            """
            INSERT INTO groundtruth_results
                (case_id, judge_model, judge_family, answers, score, agreement, reason,
                 latency_ms, question_order, status, raw_response, parse_fallback,
                 run_label, model_digest, ollama_version)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
            """,
            UUID(case_id),
            model,
            family,
            json.dumps(call.answers),
            score,
            agreement,
            call.reason,
            call.latency_ms,
            question_order,
            call.status,
            call.raw_response,
            call.parse_fallback,
            run_label,
            digest,
            server_version,
        )
        return JudgeChecklistResult(
            judge_model=model,
            judge_family=family,
            answers=call.answers,
            score=score,
            agreement=agreement,
            reason=call.reason,
            latency_ms=call.latency_ms,
            status=call.status,
            parse_fallback=call.parse_fallback,
            run_label=run_label,
            model_digest=digest,
            ollama_version=server_version,
        )

    # Sequential — Ollama is single-threaded; parallel calls saturate the queue and timeout
    judges: list[JudgeChecklistResult] = [await _run_one(m) for m in judge_models]

    return GroundTruthRunResult(
        case_id=case_id,
        criterion=case.criterion,
        expected_answers=case.expected_answers,
        judges=judges,
    )


async def get_case_results(
    case_id: str, question_order: str | None = None, run_label: str = "main"
) -> list[dict]:
    """Results of one case; run_label 'main' by default, 'all' for every run."""
    pool = await get_pool()
    columns = (
        "judge_model, answers, agreement, reason, question_order, status, "
        "parse_fallback, raw_response, run_label, model_digest, ollama_version, latency_ms, created_at"
    )
    where, params = ["case_id = $1"], [UUID(case_id)]
    if question_order:
        params.append(question_order)
        where.append(f"question_order = ${len(params)}")
    if run_label != "all":
        params.append(run_label)
        where.append(f"run_label = ${len(params)}")
    rows = await pool.fetch(
        f"SELECT {columns} FROM groundtruth_results WHERE {' AND '.join(where)} ORDER BY created_at",
        *params,
    )
    return [
        {
            "judge_model": r["judge_model"],
            "answers": json.loads(r["answers"]),
            "agreement": r["agreement"],
            "reason": r["reason"],
            "question_order": r["question_order"],
            "status": r["status"],
            "parse_fallback": r["parse_fallback"],
            "raw_response": r["raw_response"],
            "run_label": r["run_label"],
            "model_digest": r["model_digest"],
            "ollama_version": r["ollama_version"],
            "latency_ms": r["latency_ms"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]


async def get_incoherence_items() -> list[IncoherenceItem]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT r.id, r.case_id, c.prompt, c.criterion, c.expected,
               r.judge_model, r.judge_family, r.answers, r.reason,
               r.incoherence_validated, r.question_order
        FROM groundtruth_results r
        JOIN groundtruth_cases c ON r.case_id = c.id
        WHERE r.status = 'ok' AND r.run_label = 'main'
        ORDER BY c.criterion, r.judge_model, r.created_at DESC
        """
    )
    items = []
    for row in rows:
        answers: dict[str, bool] = json.loads(row["answers"])
        expected: dict[str, bool] = json.loads(row["expected"])
        if _is_incoherence_b(answers, row["reason"]):
            items.append(
                IncoherenceItem(
                    result_id=str(row["id"]),
                    case_id=str(row["case_id"]),
                    prompt_preview=row["prompt"][:80],
                    criterion=row["criterion"],
                    judge_model=row["judge_model"],
                    judge_family=row["judge_family"],
                    answers=answers,
                    expected_answers=expected,
                    reason=row["reason"],
                    incoherence_validated=row["incoherence_validated"],
                    question_order=row["question_order"],
                )
            )
    return items


async def set_incoherence_validation(result_id: str, validated: bool | None) -> None:
    pool = await get_pool()
    await pool.execute(
        "UPDATE groundtruth_results SET incoherence_validated = $1 WHERE id = $2",
        validated,
        UUID(result_id),
    )


async def get_order_sensitivity() -> list[OrderSensitivityEntry]:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        WITH latest AS (
            SELECT DISTINCT ON (case_id, judge_model, question_order)
                case_id, judge_model, answers, agreement, question_order
            FROM groundtruth_results
            WHERE status = 'ok' AND run_label = 'main'
            ORDER BY case_id, judge_model, question_order, created_at DESC
        )
        SELECT
            r1.judge_model,
            c.criterion,
            c.id        AS case_id,
            r1.answers  AS orig_answers,
            r2.answers  AS rev_answers,
            r1.agreement AS orig_agreement,
            r2.agreement AS rev_agreement
        FROM latest r1
        JOIN latest r2
            ON  r1.case_id      = r2.case_id
            AND r1.judge_model  = r2.judge_model
            AND r1.question_order = 'original'
            AND r2.question_order = 'reversed'
        JOIN groundtruth_cases c ON r1.case_id = c.id
        ORDER BY c.criterion, r1.judge_model
        """
    )

    from collections import defaultdict

    agg: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"total": 0, "n_flipped": 0, "delta_sum": 0.0, "flipped_ids": []}
    )
    for row in rows:
        orig: dict[str, bool] = json.loads(row["orig_answers"])
        rev: dict[str, bool] = json.loads(row["rev_answers"])
        key = (row["judge_model"], row["criterion"])
        agg[key]["total"] += 1
        flipped = any(orig.get(q) != rev.get(q) for q in orig if q in rev)
        if flipped:
            agg[key]["n_flipped"] += 1
            agg[key]["flipped_ids"].append(str(row["case_id"]))
        agg[key]["delta_sum"] += row["rev_agreement"] - row["orig_agreement"]

    return [
        OrderSensitivityEntry(
            judge_model=judge,
            criterion=criterion,
            flip_rate=stats["n_flipped"] / stats["total"] if stats["total"] else 0.0,
            mean_delta_agreement=stats["delta_sum"] / stats["total"]
            if stats["total"]
            else 0.0,
            n_cases=stats["total"],
            flipped_case_ids=stats["flipped_ids"],
        )
        for (judge, criterion), stats in sorted(agg.items())
    ]


async def get_best_judges_per_criterion() -> dict[str, str]:
    """Return the judge with the highest mean agreement per criterion.

    Averages original + reversed runs so the result is order-robust.
    Only considers judges with ≥3 evaluated cases per criterion.
    """
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT r.judge_model, c.criterion, AVG(r.agreement) AS mean_agreement, COUNT(*) AS n
        FROM groundtruth_results r
        JOIN groundtruth_cases c ON r.case_id = c.id
        WHERE r.status = 'ok' AND r.run_label = 'main'
        GROUP BY r.judge_model, c.criterion
        HAVING COUNT(*) >= 3
        ORDER BY c.criterion, mean_agreement DESC
        """
    )

    best: dict[str, tuple[str, float]] = {}
    for row in rows:
        criterion = row["criterion"]
        judge = row["judge_model"]
        score = float(row["mean_agreement"])
        if criterion not in best or score > best[criterion][1]:
            best[criterion] = (judge, score)

    return {criterion: judge for criterion, (judge, _) in best.items()}


async def get_validity() -> ValidityReport:
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT r.judge_model, r.judge_family, c.criterion, r.answers, c.expected
        FROM groundtruth_results r
        JOIN groundtruth_cases c ON r.case_id = c.id
        WHERE r.status = 'ok' AND r.run_label = 'main'
        ORDER BY c.criterion, r.judge_model
        """
    )

    agg: dict[tuple[str, str, str, str], list[bool]] = {}
    for row in rows:
        answers: dict[str, bool] = json.loads(row["answers"])
        expected: dict[str, bool] = json.loads(row["expected"])
        model, family, criterion = (
            row["judge_model"],
            row["judge_family"],
            row["criterion"],
        )
        for qid in expected:
            if qid in answers:
                key = (model, family, criterion, qid)
                agg.setdefault(key, []).append(answers[qid] == expected[qid])

    entries = [
        ValidityEntry(
            judge_model=model,
            judge_family=family,
            criterion=criterion,
            question_id=qid,
            agreement_rate=sum(matches) / len(matches),
            sample_size=len(matches),
        )
        for (model, family, criterion, qid), matches in sorted(agg.items())
    ]

    return ValidityReport(
        entries=entries,
        criteria=sorted({e.criterion for e in entries}),
        judge_models=sorted({e.judge_model for e in entries}),
    )
