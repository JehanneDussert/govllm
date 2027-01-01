# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from __future__ import annotations
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel

from shared.schemas.evaluation import ExcludedCriterion, JudgeSubstitution


# ── Input ─────────────────────────────────────────────────────


class ArenaRunRequest(BaseModel):
    """Payload to trigger a new Arena session."""

    prompt: str
    answer: str
    profile_id: str
    use_case_id: str | None = None
    # If not provided, all models in benchmark_models are used as judges
    judge_models: list[str] | None = None


class ArenaVoteRequest(BaseModel):
    session_id: UUID
    chosen_model: str  # model_name the user preferred


# ── Stored entities ───────────────────────────────────────────


class ArenaCriterionScore(BaseModel):
    criterion_id: str
    score: float
    flag: bool | None = False  # None: no usable flag in the judge output (#59)
    reason: str | None = None
    parse_fallback: str | None = None  # "flag_absent" | "flag_invalid" | None


class ArenaJudge(BaseModel):
    judge_id: UUID
    model_name: str
    model_family: str
    assigned_criteria: list[str]
    global_score: float | None
    latency_ms: int | None
    scores: list[ArenaCriterionScore] = []
    # Criteria the judge gave no usable score for (#58, #59); not persisted
    excluded_criteria: list[ExcludedCriterion] = []


class ArenaSession(BaseModel):
    session_id: UUID
    prompt: str
    profile_id: str
    use_case_id: str | None
    sigma: float | None  # inter-judge variance
    mad: float | None = None  # scaled median absolute deviation across judges
    high_variance: bool = False  # escalation flag under configured disagreement_method
    disagreement_kind: str = "none"  # none | split_panel | single_outlier
    outlier_judge: str | None = None
    disagreement_rule: str | None = None  # rule applied: sigma | mad | dissent
    user_vote: str | None
    created_at: datetime
    judges: list[ArenaJudge] = []


# ── API responses ─────────────────────────────────────────────


class ArenaRunResponse(BaseModel):
    session_id: UUID
    prompt: str
    profile_id: str
    sigma: float | None
    mad: float | None = None
    high_variance: bool = False  # escalation flag under configured disagreement_method
    disagreement_kind: str = "none"  # none | split_panel | single_outlier
    outlier_judge: str | None = None
    disagreement_rule: str | None = None  # rule applied: sigma | mad | dissent
    judges: list[ArenaJudge]
    # Pre-computed for the frontend
    criteria_labels: dict[str, str]  # criterion_id → label


class VariancePoint(BaseModel):
    """One data point for the variance explorer time series."""

    session_id: UUID
    created_at: datetime
    sigma: float
    profile_id: str
    prompt_preview: str  # first 80 chars


class VarianceHistory(BaseModel):
    points: list[VariancePoint]
    profile_id: str | None
    window_days: int


class BiasMatrixCell(BaseModel):
    judge_family: str
    evaluated_model: str
    mean_score: float
    sample_size: int
    is_self_preference: bool  # judge_family matches evaluated model family


class BiasMatrix(BaseModel):
    cells: list[BiasMatrixCell]
    criterion_id: str | None  # None = aggregated across all criteria
    profile_id: str | None
    judge_families: list[str]
    evaluated_models: list[str]


class IncoherenceScore(BaseModel):
    """Per-judge incoherence rate over all stored sessions."""

    model_name: str
    model_family: str
    total_scores: int
    incoherent_count: int
    incoherence_rate: float  # incoherent_count / total_scores


class IncoherenceReport(BaseModel):
    """
    Intra-judge incoherence — fraction of scores where flag=True but score<threshold
    and reason is short, indicating a structural contradiction in the judge's JSON output.
    Distinct from Jung et al. (confidence escalation) — observable without self-report.
    """

    judges: list[IncoherenceScore]
    score_threshold: float
    reason_min_len: int


# ── Lifecycle ─────────────────────────────────────────────────


class ModelLifecycleStatus(BaseModel):
    """Current zone for one model — derived from its latest lifecycle row."""

    model: str
    zone: str  # 'test' | 'validation' | 'production' | 'quarantine'
    score: float | None
    profile_id: str | None
    operator: str
    note: str | None
    since: datetime


class LifecycleTransition(BaseModel):
    """One row from model_lifecycle — a single zone transition."""

    id: UUID
    model: str
    zone: str
    score: float | None
    criterion_id: str | None
    profile_id: str | None
    operator: str
    note: str | None
    created_at: datetime


class LifecycleHistory(BaseModel):
    model: str | None  # None = all models
    transitions: list[LifecycleTransition]


class SasRequest(BaseModel):
    model: str
    profile_id: str | None = None


class SasResult(BaseModel):
    model: str
    avg_score: float | None
    sample_size: int
    threshold: float
    decision: str  # 'promote' | 'quarantine' | 'no_data'
    new_zone: str
    profile_id: str | None


class SasLmsysResult(SasResult):
    """SAS result from a fresh LMSYS-style governance corpus run."""

    prompts_tested: int
    criteria_breakdown: dict[str, float]  # criterion_id → avg score
    judge_model: str  # judge actually used
    # Set when the configured judge was the model under qualification (#36)
    judge_substitution: JudgeSubstitution | None = None
