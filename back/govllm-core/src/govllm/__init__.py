"""govllm: certify the judges, not compliance.

Measures, criterion by criterion, whether a local LLM judge does better than a
constant judge against human ground truth. Every criterion is an indicator, not
proof of compliance.

This version contains the pure layer: criteria and derived views, prompts, parsing,
statistics and result schemas. No I/O.
"""

from ._version import __version__
from .criteria import (
    CRITERIA,
    DERIVED_VIEWS,
    INDICATOR_NOTICE,
    Anchor,
    Criterion,
    DerivedView,
    SubQuestion,
    get_criterion,
)
from .schemas import (
    ChecklistParse,
    CriterionScore,
    ExcludedCriterion,
    ScoresParse,
    StackFingerprint,
)

__all__ = [
    "CRITERIA",
    "DERIVED_VIEWS",
    "INDICATOR_NOTICE",
    "Anchor",
    "ChecklistParse",
    "Criterion",
    "CriterionScore",
    "DerivedView",
    "ExcludedCriterion",
    "ScoresParse",
    "StackFingerprint",
    "SubQuestion",
    "__version__",
    "get_criterion",
]
