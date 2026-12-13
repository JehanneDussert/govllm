# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from pydantic import BaseModel


class CriterionScore(BaseModel):
    criterion_id: str
    score: float
    # None: the judge gave no usable flag (absent or not a boolean); see parse_fallback
    flag: bool | None = False
    reason: str = ""
    # Non-standard part of the judge output accepted for this criterion
    # ("flag_absent", "flag_invalid"), None for the documented form (#59)
    parse_fallback: str | None = None


class ExcludedCriterion(BaseModel):
    """A criterion the judge's output gave no usable score for (#58, #59).

    Excluded from the result (and from composite and aggregates), never scored 0.0.
    """

    criterion_id: str
    reason: str


class JudgeSubstitution(BaseModel):
    """A judge replaced because it generated the answer it was to judge.

    A model never judges its own answers: the requested judge is replaced by
    another judge of the effective panel (used_judge), or, when there is none,
    the criteria are not scored (used_judge None, refusal).
    """

    criteria: list[str]
    requested_judge: str
    used_judge: str | None
    reason: str


class EvalResult(BaseModel):
    trace_id: str
    model: str
    use_case_id: str | None
    profile_id: str | None = None
    composite_score: float
    criteria_scores: list[CriterionScore]
    evaluated_at: str
    # True when at least one criterion was scored by the model that generated the
    # answer. Such results are kept and shown, but excluded from the aggregates
    # (Matrix rolling cache, routing, SAS) because of measured self-preference.
    self_judged: bool = False
    self_judged_criteria: list[str] = []
    # Judges replaced (or refused) because they generated the answer (#36).
    judge_substitutions: list[JudgeSubstitution] = []
    # Criteria with no usable score in the judge's output (#58, #59).
    excluded_criteria: list[ExcludedCriterion] = []
