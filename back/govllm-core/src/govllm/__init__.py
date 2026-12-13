"""govllm: certify the judges, not compliance.

Measures, criterion by criterion, whether a local LLM judge does better than a
constant judge against human ground truth. Every criterion is an indicator, not
proof of compliance.

Contents: the validated criteria and derived views, prompts, parsing, statistics,
result schemas, the Judge with its injected OpenAI-compatible client, validate and
the judge's identity card, and the aggregation barrier. Call validate before using a
judge on a criterion: govllm ships no default judge and no default panel.
"""

import logging

from ._version import __version__
from .barrier import Aggregate, CriterionOutcome, aggregate, choose_replacement, usable_judges
from .card import CardEntry, JudgeCard
from .client import ChatClient, ChatResponse, OpenAICompatible
from .corpus import GroundTruthCase, load_corpus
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
from .guard import SelfJudgingError, same_model, substitute_judge
from .judge import Judge
from .quirks import ModelQuirks
from .schemas import (
    ChecklistParse,
    ChecklistResult,
    CriterionScore,
    ExcludedCriterion,
    ScoreResult,
    ScoresParse,
    StackFingerprint,
)
from .validation import build_card, validate

# A library does not configure logging: records go nowhere unless the caller
# configures a handler.
logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
    "CRITERIA",
    "DERIVED_VIEWS",
    "INDICATOR_NOTICE",
    "Aggregate",
    "Anchor",
    "CardEntry",
    "ChatClient",
    "ChatResponse",
    "ChecklistParse",
    "ChecklistResult",
    "Criterion",
    "CriterionOutcome",
    "CriterionScore",
    "DerivedView",
    "ExcludedCriterion",
    "GroundTruthCase",
    "Judge",
    "JudgeCard",
    "ModelQuirks",
    "OpenAICompatible",
    "ScoreResult",
    "ScoresParse",
    "SelfJudgingError",
    "StackFingerprint",
    "SubQuestion",
    "__version__",
    "aggregate",
    "build_card",
    "choose_replacement",
    "get_criterion",
    "load_corpus",
    "same_model",
    "substitute_judge",
    "usable_judges",
    "validate",
]
