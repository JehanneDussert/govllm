"""Result types shared by the parsing, the judge and validate.

Pure Pydantic models, no I/O. Field names of CriterionScore and ExcludedCriterion are
those the govllm application stores, so its results convert without renaming.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

# Outcome of one checklist-mode judge output. Only "ok" carries a complete answer
# vector; the other statuses are recorded failures, never dropped rows.
ChecklistStatus = Literal["ok", "call_error", "json_error", "empty", "parse_error"]


class CriterionScore(BaseModel):
    """Score-mode result for one criterion."""

    criterion_id: str
    score: float
    # None: the judge gave no usable flag (absent, or not true/false); see parse_fallback
    flag: bool | None = None
    reason: str = ""
    # Non-standard part of the judge output that was accepted for this criterion
    # ("flag_absent", "flag_invalid"); None for the documented form.
    parse_fallback: str | None = None


class ExcludedCriterion(BaseModel):
    """A criterion the judge output gave no usable score for.

    Excluded from the result and from every aggregate, never scored 0.0.
    """

    criterion_id: str
    reason: str


class ScoresParse(BaseModel):
    """Parsed score-mode output: usable scores, and the criteria excluded with why."""

    scores: list[CriterionScore]
    excluded: list[ExcludedCriterion]


class ChecklistParse(BaseModel):
    """Parsed checklist-mode output.

    answers: sub-question id -> True (compliant) / False (violation), only the values
    that could be read. status "ok" only when every expected sub-question is answered.
    parse_fallback names the non-standard shape that was accepted ("positional_list",
    "top_level_keys"), None for the documented {"answers": {...}} form.
    """

    answers: dict[str, bool]
    status: ChecklistStatus
    parse_fallback: str | None = None
    reason: str | None = None


class StackFingerprint(BaseModel):
    """What produced a judge result, as far as it is known.

    Every field is optional (None when unknown): the fields exist from 0.1.0 so that
    filling more of them later does not change the result schema. Two results are
    comparable only if their fingerprints match on the known fields.
    """

    # protected_namespaces=(): fields named model_* (pydantic < 2.10 warns otherwise)
    model_config = ConfigDict(frozen=True, protected_namespaces=())

    model: str | None = None
    inference_server: str | None = None  # e.g. "ollama"
    inference_server_version: str | None = None  # e.g. "0.32.15"
    model_digest: str | None = None
    temperature: float | None = None
    num_ctx: int | None = None
    prompt_version: str | None = None  # e.g. "checklist@1"
    prompt_sha256: str | None = None  # hash of the exact messages sent
    parser_version: str | None = None  # e.g. "parse@1"
    govllm_version: str | None = None


class ScoreResult(BaseModel):
    """One score-mode judge call: every requested criterion is either scored or
    excluded with its reason."""

    judge_model: str
    scores: list[CriterionScore]
    excluded: list[ExcludedCriterion]
    raw_response: str | None = None
    error: str | None = None  # why the call failed, if it did
    latency_ms: int
    fingerprint: StackFingerprint


class ChecklistResult(BaseModel):
    """One checklist-mode judge call (after retries) on one criterion.

    status "ok" only with a complete true/false answer vector; otherwise the call is
    a recorded failure with its raw output (or the call error).
    """

    judge_model: str
    criterion_id: str
    question_order: str
    answers: dict[str, bool]
    status: ChecklistStatus
    parse_fallback: str | None = None
    reason: str | None = None
    raw_response: str | None = None
    latency_ms: int
    attempts: int
    fingerprint: StackFingerprint
