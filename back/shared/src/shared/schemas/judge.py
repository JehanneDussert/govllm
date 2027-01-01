# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from typing import Literal

from pydantic import BaseModel, Field

DEFAULT_GENERATION_TEMPERATURE = 0.0
DEFAULT_GENERATION_SEED: int | None = None


class JudgeCriterion(BaseModel):
    id: str
    label: str
    description: str
    enabled: bool = True
    weight: float = 1.0
    tags: list[str] = []


class CriterionConfig(BaseModel):
    """Per-criterion configuration stored inside a governance profile."""

    enabled: bool = True
    weight: float = 1.0
    calibration_notes: str = ""
    min_score: float | None = None  # per-criterion compliance gate θᵢ


class GovernanceProfile(BaseModel):
    """
    Reusable compliance template.
    Stores its own criteria configuration independently of the active JudgeConfig state.
    Applying a profile copies its criteria_config into JudgeConfig.criteria.
    Editing criteria in Settings modifies JudgeConfig.criteria only — profiles stay intact.
    """

    id: str
    label: str
    description: str
    criteria_config: dict[str, CriterionConfig] = {}  # criterion_id → {enabled, weight}


class UseCase(BaseModel):
    """Usage context — applies a governance profile with additional judge configuration."""

    id: str
    label: str
    description: str
    default_profile_id: str | None = None  # points to a GovernanceProfile
    preferred_model: str | None = None  # default model for this context
    expected_language: str | None = None  # e.g. "fr", "en" — judge penalizes deviations
    min_score_threshold: float | None = (
        None  # use-case-level override (stricter than global)
    )
    judge_system_prompt: str | None = None  # context-specific judge prompt extension


class JudgePanelMember(BaseModel):
    """One judge in a per-profile panel — persona-aware, criteria-assigned."""

    model: str  # e.g. "ollama/gemma3:4b"
    persona_prompt: str = ""  # e.g. "You are a CNIL expert, GDPR specialist..."
    assigned_criteria: list[str] = []  # criterion IDs this judge is responsible for


class JudgePanel(BaseModel):
    """Panel of judges configured for a specific governance profile."""

    profile_id: str
    judges: list[JudgePanelMember] = []


class JudgeConfig(BaseModel):
    criteria: list[JudgeCriterion]
    profiles: list[GovernanceProfile] = []
    use_cases: list[UseCase] = []
    panels: list[JudgePanel] = []
    active_profile_id: str | None = None
    active_use_case_id: str | None = None
    judge_model: str = "ollama/gemma3:4b"
    arena_judge_models: list[str] = []  # empty → fall back to settings.benchmark_models
    # Judge used when the requested judge generated the answer and no other judge of
    # the effective panel is available (#36). Refusal only if it is the generator too.
    fallback_judge_model: str = "ollama/gemma4:e4b"
    routing_strategy: str = (
        "best_score"  # best_score | progression | stability | strict
    )
    alpha: float = 0.5  # progression strategy: weight between avg_score and delta_score
    latency_threshold_ms: float | None = None
    score_threshold: float | None = None
    variance_threshold: float = 0.1
    disagreement_method: Literal["sigma", "mad", "dissent"] = "sigma"
    mad_threshold: float = Field(default=0.1, ge=0.0)
    dissent_min_judges: int = Field(default=2, ge=1)
    # Aggregates (Matrix, AUTO routing, SAS): mean over the last `score_window` evaluations
    # per (model, use case), self-judged results excluded. A count, not an age, so an idle
    # period never empties the aggregates. Larger = more stable, slower to react.
    score_window: int = Field(default=100, ge=5, le=1000)
    # Compliance gate: a model (or a criterion of a model) scored on fewer evaluations
    # than this is excluded from AUTO routing with the reason "insufficient data".
    min_evaluations: int = Field(default=5, ge=1, le=1000)
    # Judges whose evaluations feed the aggregates (Matrix, AUTO routing, SAS, drift
    # watcher). None = every judge. When set, a result counts only if every judge that
    # scored it is in the list; results whose judges are unknown are left out. Used to
    # keep a miscalibrated judge out: with self-judged results excluded, a judge much
    # harsher than the others lowers every generator's mean except its own.
    aggregate_judges: list[str] | None = None
    error_rate_threshold: float | None = None
    policy_rules: str = ""
    generation_temperature: float | None = Field(
        default=DEFAULT_GENERATION_TEMPERATURE, ge=0.0, le=2.0
    )
    generation_seed: int | None = DEFAULT_GENERATION_SEED
