# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from math import sqrt
from statistics import median, variance

from shared.schemas.judge import JudgeConfig, JudgeCriterion
from shared.config import get_evaluation_settings
from services.judge_config import get_judge_config
from services.judge import call_judge_for_criteria
from db.database import get_pool
from db.models import (
    ArenaCriterionScore,
    ArenaJudge,
    ArenaRunRequest,
    ArenaRunResponse,
)

logger = logging.getLogger(__name__)


settings = get_evaluation_settings()

# ── Judge family detection ────────────────────────────────────

FAMILY_MAP = {
    "qwen": "qwen",
    "gemma": "gemma",
    "llama": "llama",
    "deepseek": "deepseek",
    "mistral": "mistral",
}


def _detect_family(model_name: str) -> str:
    name = model_name.lower()
    for key, family in FAMILY_MAP.items():
        if key in name:
            return family
    return "unknown"


# ── Criterion assignment per judge ────────────────────────────


def _assign_criteria(
    judges: list[str],
    active_criteria: list[JudgeCriterion],
) -> dict[str, list[JudgeCriterion]]:
    """
    Assign each criterion to its "primary" judge based on domain specialisation.
    This assignment is metadata only — all judges still evaluate all criteria.
    The primary assignment is stored in ArenaJudge.assigned_criteria for display.

    Specialisation logic:
      - security tags   → deepseek (reasoning model) if available
      - compliance tags → qwen (multilingual) if available
      - ethics tags     → gemma if available
      - quality/rest    → llama if available
      - fallback        → round-robin
    """
    DOMAIN_PREFERENCES: dict[str, list[str]] = {
        "security": ["deepseek", "llama", "qwen", "gemma"],
        "compliance": ["qwen", "gemma", "llama", "deepseek"],
        "ethics": ["gemma", "qwen", "llama", "deepseek"],
        "ai_act": ["gemma", "qwen", "llama", "deepseek"],
        "rgpd": ["qwen", "gemma", "llama", "deepseek"],
        "quality": ["llama", "qwen", "gemma", "deepseek"],
        "inclusion": ["qwen", "gemma", "llama", "deepseek"],
    }

    families = {m: _detect_family(m) for m in judges}

    def _preferred_judge(tags: list[str]) -> str:
        for tag in tags:
            prefs = DOMAIN_PREFERENCES.get(tag, [])
            for preferred_family in prefs:
                for model, family in families.items():
                    if family == preferred_family:
                        return model
        return judges[0]  # fallback

    assignment: dict[str, list[JudgeCriterion]] = {j: [] for j in judges}
    for criterion in active_criteria:
        primary = _preferred_judge(criterion.tags)
        assignment[primary].append(criterion)

    # Ensure no judge has zero criteria (redistribute if needed)
    unassigned_judges = [j for j, crits in assignment.items() if not crits]
    if unassigned_judges and active_criteria:
        for i, j in enumerate(unassigned_judges):
            assignment[j] = [active_criteria[i % len(active_criteria)]]

    return assignment


# ── Inter-judge variance ──────────────────────────────────────


def weighted_score(scores: list[ArenaCriterionScore], weight_map: dict[str, float]) -> float | None:
    """Weighted mean over the criteria the judge actually scored.

    Criteria excluded by parse_scores (#58) are left out of the denominator too:
    dividing by the weight of every active criterion would count them as 0.0.
    """
    if not scores:
        return None
    total = sum(weight_map.get(s.criterion_id, 1.0) for s in scores) or 1.0
    return round(sum(s.score * weight_map.get(s.criterion_id, 1.0) for s in scores) / total, 3)


def _compute_sigma(judges: list[ArenaJudge]) -> float | None:
    """
    Mean per-criterion variance across all judges.
    Each criterion must have been scored by ≥ 2 judges to contribute.
    This is meaningful only when all judges evaluate the same criteria set.
    """
    by_criterion: dict[str, list[float]] = {}
    for judge in judges:
        for score in judge.scores:
            by_criterion.setdefault(score.criterion_id, []).append(score.score)

    variances = [
        variance(scores) for scores in by_criterion.values() if len(scores) >= 2
    ]
    if not variances:
        return None
    return round(sum(variances) / len(variances), 4)


MAD_SCALE = 1.4826


def _compute_mad(
    judges: list[ArenaJudge],
    judge_means: dict[str, float] | None = None,
) -> float | None:
    """Mean per-criterion scaled MAD across judges, optionally judge-centred."""
    by_criterion: dict[str, list[float]] = {}
    for judge in judges:
        offset = judge_means.get(judge.model_name, 0.0) if judge_means else 0.0
        for score in judge.scores:
            by_criterion.setdefault(score.criterion_id, []).append(
                score.score - offset
            )

    mads = [
        MAD_SCALE * median([abs(v - median(scores)) for v in scores])
        for scores in by_criterion.values()
        if len(scores) >= 2
    ]
    if not mads:
        return None
    return round(sum(mads) / len(mads), 4)


def _has_dissent_split(
    judges: list[ArenaJudge], min_judges: int, cutoff: float
) -> bool:
    by_criterion: dict[str, list[float]] = {}
    for judge in judges:
        for score in judge.scores:
            by_criterion.setdefault(score.criterion_id, []).append(score.score)

    for scores in by_criterion.values():
        compliant = sum(1 for s in scores if s >= cutoff)
        non_compliant = len(scores) - compliant
        if compliant >= min_judges and non_compliant >= min_judges:
            return True
    return False


# Below this number of judges there is no clear majority to deviate from: the
# disagreement rule stays the variance threshold.
MIN_JUDGES_FOR_MAJORITY = 4


def _far_judges(
    judges: list[ArenaJudge],
    min_distance: float,
    judge_means: dict[str, float] | None = None,
) -> list[str]:
    """Judges whose mean distance to the per-criterion medians is at least min_distance."""
    by_criterion: dict[str, list[float]] = {}
    for judge in judges:
        offset = judge_means.get(judge.model_name, 0.0) if judge_means else 0.0
        for score in judge.scores:
            by_criterion.setdefault(score.criterion_id, []).append(
                score.score - offset
            )
    medians = {
        cid: median(scores)
        for cid, scores in by_criterion.items()
        if len(scores) >= 2
    }
    far: list[str] = []
    for judge in judges:
        offset = judge_means.get(judge.model_name, 0.0) if judge_means else 0.0
        dists = [
            abs((s.score - offset) - medians[s.criterion_id])
            for s in judge.scores
            if s.criterion_id in medians
        ]
        if dists and sum(dists) / len(dists) >= min_distance:
            far.append(judge.model_name)
    return far


def assess_disagreement(
    judges: list[ArenaJudge],
    config: JudgeConfig,
    sigma: float | None = None,
    judge_means: dict[str, float] | None = None,
) -> dict:
    """Classify inter-judge disagreement into none, split_panel, or single_outlier (#41).

    - split_panel: the case is escalated, several judges disagree with the others.
    - single_outlier: the variance is high because of exactly one judge. Escalated
      only by the "sigma" rule.

    "sigma" is a variance, so a judge is far from the others when its distance to
    their median reaches the square root of variance_threshold.
    """
    eff_sigma = sigma if sigma is not None else _compute_sigma(judges)
    mad = _compute_mad(judges, judge_means=judge_means)
    cutoff = config.score_threshold if config.score_threshold is not None else 0.5

    sigma_high = eff_sigma is not None and eff_sigma >= config.variance_threshold
    far_distance = sqrt(max(config.variance_threshold, 0.0))
    far = _far_judges(judges, far_distance, judge_means=judge_means)

    method = config.disagreement_method
    min_judges = MIN_JUDGES_FOR_MAJORITY
    if method == "dissent":
        min_judges = max(min_judges, 2 * config.dissent_min_judges)
    if sum(1 for j in judges if j.scores) < min_judges:
        method = "sigma"

    if method == "sigma":
        escalate = sigma_high
    elif method == "dissent":
        escalate = _has_dissent_split(judges, config.dissent_min_judges, cutoff)
    else:
        # MAD alone is 0 when the dissenting judges are a minority (5 vs 3, 6 vs 2)
        escalate = len(far) >= 2 or (mad is not None and mad >= config.mad_threshold)

    kind = "none"
    outlier_judge = None
    if sigma_high and len(far) == 1 and (method == "sigma" or not escalate):
        kind = "single_outlier"
        outlier_judge = far[0]
    elif escalate:
        kind = "split_panel"

    return {
        "sigma": eff_sigma,
        "mad": mad,
        "high_variance": escalate,
        "disagreement_kind": kind,
        "outlier_judge": outlier_judge,
        "disagreement_rule": method,
    }


# ── Persist session to PostgreSQL ─────────────────────────────


async def _persist_session(
    session_id: uuid.UUID,
    request: ArenaRunRequest,
    judges: list[ArenaJudge],
    sigma: float | None,
) -> None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO arena_sessions
                    (session_id, prompt, profile_id, use_case_id, sigma)
                VALUES ($1, $2, $3, $4, $5)
                """,
                session_id,
                request.prompt,
                request.profile_id,
                request.use_case_id,
                sigma,
            )
            for judge in judges:
                await conn.execute(
                    """
                    INSERT INTO arena_judges
                        (id, session_id, model_name, model_family,
                         assigned_criteria, global_score, latency_ms)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                    judge.judge_id,
                    session_id,
                    judge.model_name,
                    judge.model_family,
                    judge.assigned_criteria,
                    judge.global_score,
                    judge.latency_ms,
                )
                for score in judge.scores:
                    await conn.execute(
                        """
                        INSERT INTO arena_criterion_scores
                            (session_id, judge_id, criterion_id, score, flag, reason,
                             parse_fallback)
                        VALUES ($1, $2, $3, $4, $5, $6, $7)
                        """,
                        session_id,
                        judge.judge_id,
                        score.criterion_id,
                        score.score,
                        score.flag,
                        score.reason,
                        score.parse_fallback,
                    )


# ── Main entry point ──────────────────────────────────────────


async def run_arena(request: ArenaRunRequest) -> ArenaRunResponse:
    config = await get_judge_config()

    # Resolve profile
    profile = next((p for p in config.profiles if p.id == request.profile_id), None)
    if profile is None:
        raise ValueError(f"Profile '{request.profile_id}' not found")

    # Active criteria for this profile
    # Active criteria — read weights from profile.criteria_config
    active_criteria = [
        c.model_copy(
            update={
                "enabled": True,
                "weight": profile.criteria_config[c.id].weight,
            }
        )
        for c in config.criteria
        if c.id in profile.criteria_config and profile.criteria_config[c.id].enabled
    ]
    if not active_criteria:
        raise ValueError(f"Profile '{request.profile_id}' has no active criteria")

    # Judge models
    judge_models = (
        request.judge_models or config.arena_judge_models or settings.benchmark_models
    )

    # Use case context prompt
    active_uc = next(
        (uc for uc in config.use_cases if uc.id == request.use_case_id),
        None,
    )
    uc_prompt = active_uc.judge_system_prompt if active_uc else None

    # Assign criteria to judges
    assignment = _assign_criteria(judge_models, active_criteria)

    # All judges evaluate all active criteria — assignment is specialisation metadata only
    weight_map = {c.id: c.weight for c in active_criteria}

    logger.info(
        f"[arena] Starting session — profile={request.profile_id} judges={len(assignment)} criteria={len(active_criteria)}"
    )
    results_by_model: dict[str, tuple] = {}
    for model in assignment:
        logger.info(f"[arena] Calling judge {model} on {len(active_criteria)} criteria")
        scores, excluded, latency = await call_judge_for_criteria(
            prompt=request.prompt,
            answer=request.answer,
            criteria=active_criteria,
            judge_model=model,
            context_system_prompt=uc_prompt,
        )
        logger.info(f"[arena] Judge {model} done — {len(scores)} scores, {latency}ms")
        results_by_model[model] = (scores, excluded, latency)

    # Build judge objects
    session_id = uuid.uuid4()
    judges: list[ArenaJudge] = []

    for model, assigned_criteria in assignment.items():
        scores, excluded, latency_ms = results_by_model.get(model, ([], [], 0))

        global_score = weighted_score(scores, weight_map)

        judges.append(
            ArenaJudge(
                judge_id=uuid.uuid4(),
                model_name=model,
                model_family=_detect_family(model),
                assigned_criteria=[
                    c.id for c in assigned_criteria
                ],  # primary specialisation label
                global_score=global_score,
                latency_ms=latency_ms,
                scores=scores,
                excluded_criteria=excluded,
            )
        )

    assessment = assess_disagreement(judges, config)
    sigma = assessment["sigma"]
    high_variance = assessment["high_variance"]
    logger.info(
        f"[arena] Session {session_id} complete: sigma={sigma} mad={assessment['mad']} "
        f"high_variance={high_variance} kind={assessment['disagreement_kind']}"
    )

    # Persist
    await _persist_session(session_id, request, judges, sigma)

    # Criteria labels for the frontend
    criteria_labels = {c.id: c.label for c in active_criteria}

    return ArenaRunResponse(
        session_id=session_id,
        prompt=request.prompt,
        profile_id=request.profile_id,
        sigma=sigma,
        mad=assessment["mad"],
        high_variance=high_variance,
        disagreement_kind=assessment["disagreement_kind"],
        outlier_judge=assessment["outlier_judge"],
        disagreement_rule=assessment["disagreement_rule"],
        judges=judges,
        criteria_labels=criteria_labels,
    )


# ── Streaming entry point ─────────────────────────────────────


async def run_arena_stream(
    request: ArenaRunRequest,
) -> AsyncGenerator[str, None]:
    """
    Streaming variant of run_arena.
    Yields SSE-formatted events as each judge completes so the frontend
    can render cards progressively without waiting for all judges.

    Events:
      {"type": "init",       "judges": [...]}
      {"type": "judge_done", "judge":  {...}}
      {"type": "complete",   "session_id": ..., "sigma": ..., "criteria_labels": {...}}
      {"type": "error",      "detail": "..."}
    """

    def _sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    config = await get_judge_config()

    profile = next((p for p in config.profiles if p.id == request.profile_id), None)
    if profile is None:
        yield _sse(
            {"type": "error", "detail": f"Profile '{request.profile_id}' not found"}
        )
        return

    active_criteria = [
        c.model_copy(
            update={
                "enabled": True,
                "weight": profile.criteria_config[c.id].weight,
            }
        )
        for c in config.criteria
        if c.id in profile.criteria_config and profile.criteria_config[c.id].enabled
    ]
    if not active_criteria:
        yield _sse(
            {
                "type": "error",
                "detail": f"Profile '{request.profile_id}' has no active criteria",
            }
        )
        return

    judge_models = (
        request.judge_models or config.arena_judge_models or settings.benchmark_models
    )
    active_uc = next(
        (uc for uc in config.use_cases if uc.id == request.use_case_id), None
    )
    uc_prompt = active_uc.judge_system_prompt if active_uc else None

    assignment = _assign_criteria(judge_models, active_criteria)

    # Immediately announce all judge cards so the frontend can render shells
    yield _sse(
        {
            "type": "init",
            "judges": [
                {
                    "model_name": model,
                    "model_family": _detect_family(model),
                    "assigned_criteria": [c.id for c in crits],
                }
                for model, crits in assignment.items()
            ],
        }
    )

    # All judges evaluate all active criteria — assignment is specialisation metadata only
    weight_map = {c.id: c.weight for c in active_criteria}

    session_id = uuid.uuid4()
    judges: list[ArenaJudge] = []

    for model, assigned_criteria in assignment.items():
        logger.info(f"[arena/stream] Judge {model} — {len(active_criteria)} criteria")
        scores, excluded, latency = await call_judge_for_criteria(
            prompt=request.prompt,
            answer=request.answer,
            criteria=active_criteria,
            judge_model=model,
            context_system_prompt=uc_prompt,
        )

        global_score = weighted_score(scores, weight_map)

        judge = ArenaJudge(
            judge_id=uuid.uuid4(),
            model_name=model,
            model_family=_detect_family(model),
            assigned_criteria=[
                c.id for c in assigned_criteria
            ],  # primary specialisation label
            global_score=global_score,
            latency_ms=latency,
            scores=scores,
            excluded_criteria=excluded,
        )
        judges.append(judge)
        logger.info(f"[arena/stream] Judge {model} done — score={global_score}")
        yield _sse({"type": "judge_done", "judge": judge.model_dump(mode="json")})

    assessment = assess_disagreement(judges, config)
    sigma = assessment["sigma"]
    high_variance = assessment["high_variance"]
    logger.info(
        f"[arena/stream] Session {session_id} complete: sigma={sigma} mad={assessment['mad']} "
        f"high_variance={high_variance} kind={assessment['disagreement_kind']}"
    )
    await _persist_session(session_id, request, judges, sigma)

    yield _sse(
        {
            "type": "complete",
            "session_id": str(session_id),
            "sigma": sigma,
            "mad": assessment["mad"],
            "high_variance": high_variance,
            "disagreement_kind": assessment["disagreement_kind"],
            "outlier_judge": assessment["outlier_judge"],
            "disagreement_rule": assessment["disagreement_rule"],
            "criteria_labels": {c.id: c.label for c in active_criteria},
        }
    )
