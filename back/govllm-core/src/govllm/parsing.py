"""Parsing of judge outputs: one rule per mode, for every judge model.

No branch per model. What is not the documented shape but is still accepted is
reported in `parse_fallback`; what cannot be read is reported with a status (checklist)
or as an excluded criterion with its reason (score), never scored by default.

Score mode: extract_json + parse_scores. Checklist mode: parse_checklist_output
(extract_checklist_json + parse_checklist_answers). The two extractors differ on
purpose: they are the ones the published figures were computed with (golden tests).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from typing import Any, Final, cast

from .schemas import ChecklistParse, ChecklistStatus, CriterionScore, ExcludedCriterion, ScoresParse

PARSER_VERSION = "parse@1"


def _loads(text: str) -> dict[str, Any]:
    """json.loads of a candidate cut from "{" to its closing brace: always an object."""
    return cast(dict[str, Any], json.loads(text))

# ── JSON extraction (score mode) ─────────────────────────────────────────────


def _repair_json(text: str) -> dict[str, Any] | None:
    """Fix common LLM JSON output errors."""
    # Trailing commas
    text = re.sub(r",\s*([}\]])", r"\1", text)
    # Truncated scores: "score": 0. → "score": 0.0
    text = re.sub(r":\s*(\d+)\.\s*([,}\]])", r": \1.0\2", text)
    # Single quotes → double quotes
    text = re.sub(r"(?<![\\])'", '"', text)
    # Complete missing closing braces (some small models omit the final })
    open_count = text.count("{") - text.count("}")
    if open_count > 0:
        text = text + "}" * open_count

    try:
        return _loads(text)
    except json.JSONDecodeError:
        return None


def _extract_json_from_text(text: str) -> dict[str, Any] | None:
    """Extract first valid JSON object from a raw text string."""
    # 1. Extract ```json ... ``` or ``` ... ``` code blocks
    code_block = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if code_block:
        candidate = code_block.group(1)
        try:
            return _loads(candidate)
        except json.JSONDecodeError:
            repaired = _repair_json(candidate)
            if repaired:
                return repaired

    # 2. Extract first complete JSON object by balanced braces
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape_next = False

    for i, ch in enumerate(text[start:], start):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : i + 1]
                try:
                    return _loads(candidate)
                except json.JSONDecodeError:
                    return _repair_json(candidate)

    # 3. Fallback: depth never reached 0 — missing closing brace(s)
    return _repair_json(text[start:])


def extract_json(text: str) -> dict[str, Any] | None:
    """First JSON object of a score-mode output (handles <think> blocks, code fences,
    trailing commas, single quotes, missing closing braces)."""

    # 1. Strip <think>...</think> tags (DeepSeek-r1, Qwen3)
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    # 2. Search for JSON in the text outside the think block
    result = _extract_json_from_text(cleaned)
    if result:
        return result

    # 3. Fallback: model placed JSON inside the <think> block
    # (small models that write nothing after the reasoning block)
    think_match = re.search(r"<think>(.*?)</think>", text, re.DOTALL)
    if think_match:
        result = _extract_json_from_text(think_match.group(1))
        if result:
            return result

    # 4. Last resort: raw text without stripping tags
    return _extract_json_from_text(text)


# ── Score mode ───────────────────────────────────────────────────────────────

REASON_CALL_FAILED = "judge call failed or returned no content"
REASON_NO_JSON = "no JSON object in the judge output"
REASON_MISSING = "criterion missing from the judge output"
FALLBACK_FLAG_ABSENT = "flag_absent"
FALLBACK_FLAG_INVALID = "flag_invalid"


def parse_flag(v: object) -> bool | None:
    """Strict flag reading: true/false booleans, or the strings "true"/"false"
    (case and surrounding spaces ignored). Anything else is not a flag (None)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s == "true":
            return True
        if s == "false":
            return False
    return None


def excluded_all(criteria_ids: Sequence[str], reason: str) -> list[ExcludedCriterion]:
    return [ExcludedCriterion(criterion_id=cid, reason=reason) for cid in criteria_ids]


def parse_scores(parsed: dict[str, Any], criteria_ids: Sequence[str]) -> ScoresParse:
    """Read per-criterion scores from a parsed score-mode judge output.

    Accepted shapes: {"scores": {id: {score, flag, reason}}}, "scores" as a list of
    objects with "id" or "criterion_id", and the flattened shape some models use,
    {id: score, ..., "flag": ..., "reason": ...} with one shared flag and reason.

    Per criterion, excluded with a reason (never 0.0):
      - no entry, or an entry that is not an object;
      - score missing, null, a boolean, not a number, or not finite.
    A score outside [0, 1] is clamped. The flag: true/false or "true"/"false"
    accepted. Absent, or any other value (e.g. "yes", 1, null): the score is kept,
    flag = None, and parse_fallback says why ("flag_absent", "flag_invalid"). A
    criterion is excluded only when its score itself is unusable.
    """
    scores_raw = parsed.get("scores", {})
    if isinstance(scores_raw, list):
        scores_raw = {
            s.get("id") or s.get("criterion_id", ""): s
            for s in scores_raw
            if isinstance(s, dict)
        }
    if not isinstance(scores_raw, dict):
        scores_raw = {}
    if not scores_raw:
        # Some models flatten the structure instead of nesting under "scores":
        # {"relevance": 0.9, "hallucination": 0.0, "flag": false, "reason": "..."}
        # with one shared flag/reason for all criteria, rather than per-criterion.
        flat_hits = {k: v for k, v in parsed.items() if k in set(criteria_ids)}
        if flat_hits:
            shared = {k: parsed[k] for k in ("flag", "reason") if k in parsed}
            scores_raw = {
                cid: v if isinstance(v, dict) else {"score": v, **shared}
                for cid, v in flat_hits.items()
            }

    scores: list[CriterionScore] = []
    excluded: list[ExcludedCriterion] = []
    for cid in criteria_ids:
        if cid not in scores_raw:
            excluded.append(ExcludedCriterion(criterion_id=cid, reason=REASON_MISSING))
            continue
        entry = scores_raw[cid]
        if not isinstance(entry, dict):
            excluded.append(ExcludedCriterion(
                criterion_id=cid, reason=f"entry is not an object: {entry!r}"[:200]))
            continue
        raw_score = entry.get("score")
        try:
            if raw_score is None or isinstance(raw_score, bool):
                raise ValueError
            score = float(raw_score)
            if not math.isfinite(score):
                raise ValueError
        except (TypeError, ValueError):
            excluded.append(ExcludedCriterion(
                criterion_id=cid, reason=f"score missing or not a number: {raw_score!r}"[:200]))
            continue
        fallback: str | None = None
        flag: bool | None
        if "flag" not in entry:
            flag, fallback = None, FALLBACK_FLAG_ABSENT
        else:
            flag = parse_flag(entry["flag"])
            if flag is None:
                fallback = FALLBACK_FLAG_INVALID
        scores.append(CriterionScore(
            criterion_id=cid,
            score=max(0.0, min(1.0, score)),
            flag=flag,
            reason=str(entry.get("reason") or ""),
            parse_fallback=fallback,
        ))
    return ScoresParse(scores=scores, excluded=excluded)


def parse_score_output(raw: str | None, criteria_ids: Sequence[str]) -> ScoresParse:
    """Raw score-mode output -> scores and excluded criteria (every criterion is in
    one of the two lists)."""
    if not raw:
        return ScoresParse(scores=[], excluded=excluded_all(criteria_ids, REASON_CALL_FAILED))
    parsed = extract_json(raw)
    if parsed is None:
        return ScoresParse(scores=[], excluded=excluded_all(criteria_ids, REASON_NO_JSON))
    return parse_scores(parsed, criteria_ids)


# ── Checklist mode ───────────────────────────────────────────────────────────

STATUS_OK: Final = "ok"
STATUS_CALL_ERROR: Final = "call_error"  # HTTP error / timeout after all retries
STATUS_JSON_ERROR: Final = "json_error"  # no JSON object could be extracted
STATUS_EMPTY: Final = "empty"  # JSON object found, but no answers in it
STATUS_PARSE_ERROR: Final = "parse_error"  # answers found, but incomplete or not true/false

FALLBACK_POSITIONAL_LIST = "positional_list"
FALLBACK_TOP_LEVEL_KEYS = "top_level_keys"

REASON_MAX_CHARS = 1200

_QID_RE = re.compile(r"^q\d+$")


def extract_checklist_json(raw: str) -> dict[str, Any] | None:
    """First JSON object of a checklist-mode output (<think> blocks stripped, code
    fence first, then the first balanced object). No repair."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    code_block = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if code_block:
        try:
            return _loads(code_block.group(1))
        except json.JSONDecodeError:
            pass
    start = cleaned.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escape_next = False
    for i, ch in enumerate(cleaned[start:], start):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return _loads(cleaned[start : i + 1])
                except json.JSONDecodeError:
                    return None
    return None


def normalize_bool(v: object) -> bool | None:
    """Map a judge answer value to True (compliant) / False (violation).

    Accepts booleans, "true"/"false", "compliant"/"violation", and the prompt
    template label echoed back verbatim ("true (compliant)", "false (violation)").
    Anything else is not an answer (None).
    """
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        # Drop an echoed "(compliant)" / "(violation)" label before matching
        s = v.strip().lower().split("(")[0].strip()
        if s in {"true", "compliant"}:
            return True
        if s in {"false", "violation"}:
            return False
    return None


def parse_checklist_answers(
    parsed: dict[str, Any], expected_qids: Sequence[str] | None = None
) -> tuple[dict[str, bool], ChecklistStatus, str | None]:
    """Extract the answer vector from a parsed judge JSON object.

    Returns (answers, status, fallback). `fallback` names the non-standard
    shape that was accepted (None for the documented {"answers": {...}} form):
      - "positional_list": "answers": [true, false, ...] mapped to q1..qN
      - "top_level_keys":  q1..qN at the top level, no "answers" key
    status is "ok" only when every expected question has a true/false answer.
    """
    fallback: str | None = None
    raw_answers = parsed.get("answers")
    if isinstance(raw_answers, list):
        # Positional answers, all checklist criteria use q1..qN in declared order
        raw_answers = {f"q{i + 1}": v for i, v in enumerate(raw_answers)}
        fallback = FALLBACK_POSITIONAL_LIST
    elif not isinstance(raw_answers, dict) or not raw_answers:
        top_level = {k: v for k, v in parsed.items() if _QID_RE.match(str(k))}
        if top_level:
            raw_answers = top_level
            fallback = FALLBACK_TOP_LEVEL_KEYS
        else:
            return {}, STATUS_EMPTY, None

    answers = {
        k: b
        for k, v in raw_answers.items()
        if isinstance(k, str) and (b := normalize_bool(v)) is not None
    }
    required = list(expected_qids) if expected_qids else list(raw_answers)
    if not answers or any(q not in answers for q in required):
        return answers, STATUS_PARSE_ERROR, fallback
    return answers, STATUS_OK, fallback


def checklist_reason(parsed: dict[str, Any]) -> str | None:
    """The judge's one-sentence reason, truncated; None when empty."""
    return str(parsed.get("reason") or "")[:REASON_MAX_CHARS] or None


def parse_checklist_output(
    raw: str | None, expected_qids: Sequence[str] | None = None
) -> ChecklistParse:
    """Raw checklist-mode output -> answers, status, parse_fallback, reason.

    No JSON object (or no output): status "json_error". The caller decides whether
    to retry; a call that failed before any output is "call_error" on its side.
    """
    parsed = extract_checklist_json(raw or "")
    if parsed is None:
        return ChecklistParse(answers={}, status=STATUS_JSON_ERROR)
    answers, status, fallback = parse_checklist_answers(parsed, expected_qids)
    return ChecklistParse(
        answers=answers,
        status=status,
        parse_fallback=fallback,
        reason=checklist_reason(parsed),
    )
