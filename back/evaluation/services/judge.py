# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2


"""
Judge calls of the evaluation service, on top of the govllm library.

The prompts, the parsing, the model quirks, the client and the checklist retry loop
are govllm's (back/govllm-core): this module keeps the service's entry points
(call_judge, call_judge_score, call_judge_for_criteria, parse_scores) and converts
the library's results to the service's schemas (shared.schemas.evaluation).

The engine reads no settings at import time. A JudgeEngine receives its HTTP
client, the LiteLLM URL and key, and the model quirks when it is built; the service
builds one at startup (main.py lifespan) and installs it with configure_engine().
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path

import httpx
from pydantic import BaseModel
from govllm import Judge, ModelQuirks, OpenAICompatible
from govllm import parsing as _parsing
from govllm.client import ChatResponse
from govllm.judge import CHECKLIST_TIMEOUT_S, SCORE_TIMEOUT_S, WARMUP_TIMEOUT_S
from govllm.parsing import (
    FALLBACK_FLAG_ABSENT,
    FALLBACK_FLAG_INVALID,
    REASON_CALL_FAILED,
    REASON_MISSING,
    REASON_NO_JSON,
    extract_json,
    parse_flag,
)
from govllm.prompts import build_judge_prompt, build_system_prompt

from shared.schemas.evaluation import CriterionScore, ExcludedCriterion
from shared.schemas.judge import JudgeCriterion
from db.models import ArenaCriterionScore

__all__ = [
    "CHECKLIST_TIMEOUT_S", "FALLBACK_FLAG_ABSENT", "FALLBACK_FLAG_INVALID", "QUIRKS_PATH",
    "REASON_CALL_FAILED", "REASON_MISSING", "REASON_NO_JSON", "SCORE_TIMEOUT_S",
    "WARMUP_TIMEOUT_S", "JudgeCall", "JudgeEngine", "ModelQuirks", "ScoresParse",
    "build_judge_prompt", "call_judge", "call_judge_for_criteria", "call_judge_score",
    "checklist_request_params", "configure_engine", "excluded_all", "extract_json",
    "get_engine", "no_think_suffix", "parse_flag", "parse_scores", "score_request_params",
]

logger = logging.getLogger(__name__)

# Model quirks: the file shipped with govllm (govllm/data/model_quirks.json)
QUIRKS_PATH = Path(str(files("govllm").joinpath("data/model_quirks.json")))

# One request to a judge: content, error (None when the call succeeded), latency_ms
JudgeCall = ChatResponse


class JudgeEngine:
    """Sends judge requests through LiteLLM with an injected HTTP client.

    base_url / api_key: LiteLLM endpoint and key. client: an httpx.AsyncClient owned
    by the caller (closed by the caller). quirks: model quirks, govllm's by default.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        client: httpx.AsyncClient,
        quirks: ModelQuirks | None = None,
    ) -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.client = client
        self.quirks = quirks or ModelQuirks.default()
        self.chat_client = OpenAICompatible(base_url, api_key, http_client=client)

    def judge(self, judge_model: str) -> Judge:
        """A govllm Judge for `judge_model` on this engine's client and quirks."""
        return Judge(judge_model, self.chat_client, quirks=self.quirks)

    async def call(
        self, judge_model: str, messages: list[dict], params: dict, timeout: float
    ) -> JudgeCall:
        """Send one non-streaming chat completion; never raises."""
        return await self.chat_client.chat(judge_model, messages, params, timeout)


_engine: JudgeEngine | None = None


def configure_engine(engine: JudgeEngine | None) -> JudgeEngine | None:
    """Install the engine used by the module-level functions; returns the previous one."""
    global _engine
    previous, _engine = _engine, engine
    return previous


def get_engine() -> JudgeEngine:
    if _engine is None:
        raise RuntimeError(
            "No judge engine configured: call services.judge.configure_engine() "
            "at startup (the evaluation service does it in main.py lifespan)."
        )
    return _engine


def no_think_suffix(judge_model: str) -> str:
    return get_engine().quirks.no_think_suffix(judge_model)


def score_request_params(judge_model: str) -> dict:
    """Request parameters of a score-mode call (govllm model quirks)."""
    return get_engine().quirks.score_params(judge_model)


def checklist_request_params(judge_model: str) -> dict:
    """Request parameters of a checklist-mode call (govllm model quirks)."""
    return get_engine().quirks.checklist_params(judge_model)


async def call_judge(
    judge_model: str, messages: list[dict], params: dict, timeout: float
) -> JudgeCall:
    """Send one judge request with the installed engine."""
    return await get_engine().call(judge_model, messages, params, timeout)


async def call_judge_score(
    prompt: str,
    judge_model: str,
    context_system_prompt: str | None = None,
) -> str | None:
    """Score-mode call: returns the raw judge output, or None if the call failed."""
    call = await call_judge(
        judge_model,
        [
            {"role": "system", "content": build_system_prompt(context_system_prompt)},
            {"role": "user", "content": prompt + no_think_suffix(judge_model)},
        ],
        score_request_params(judge_model),
        SCORE_TIMEOUT_S,
    )
    if call.error is not None:
        logger.error(f"[judge] Call failed — model={judge_model} error={call.error}")
        return None
    return call.content


# ── Score-mode parsing (govllm.parsing, converted to the service's schemas) ──


class ScoresParse:
    """Result of parse_scores: usable scores, and the criteria excluded with why."""

    def __init__(self, scores: list[CriterionScore], excluded: list[ExcludedCriterion]):
        self.scores = scores
        self.excluded = excluded


def _scores(items: Sequence[BaseModel]) -> list[CriterionScore]:
    return [CriterionScore.model_validate(s.model_dump()) for s in items]


def _excluded(items: Sequence[BaseModel]) -> list[ExcludedCriterion]:
    return [ExcludedCriterion.model_validate(e.model_dump()) for e in items]


def excluded_all(criteria_ids: list[str], reason: str) -> list[ExcludedCriterion]:
    return _excluded(_parsing.excluded_all(criteria_ids, reason))


def parse_scores(parsed: dict, criteria_ids: list[str]) -> ScoresParse:
    """govllm.parsing.parse_scores: one rule for every caller (Arena, production
    runner, LMSYS SAS). A criterion with no usable score is excluded with a reason,
    never scored 0.0 (#58); the flag is read strictly (#59)."""
    p = _parsing.parse_scores(parsed, criteria_ids)
    return ScoresParse(scores=_scores(p.scores), excluded=_excluded(p.excluded))


async def call_judge_for_criteria(
    prompt: str,
    answer: str,
    criteria: list[JudgeCriterion],
    judge_model: str,
    context_system_prompt: str | None = None,
    use_case_label: str | None = None,
    policy_rules: str = "",
) -> tuple[list[ArenaCriterionScore], list[ExcludedCriterion], int]:
    """Arena entry point: one score-mode call (govllm Judge.score).

    Returns (scores, excluded_criteria, latency_ms).
    """
    t0 = time.monotonic()
    result = await get_engine().judge(judge_model).score(
        prompt,
        answer,
        criteria,
        use_case_label=use_case_label,
        policy_rules=policy_rules,
        context_system_prompt=context_system_prompt,
    )
    latency_ms = int((time.monotonic() - t0) * 1000)
    logger.debug("[arena] RAW %s: %s", judge_model, result.raw_response)
    fallbacks = [(s.criterion_id, s.parse_fallback) for s in result.scores if s.parse_fallback]
    if fallbacks:
        logger.warning(f"[arena] flag not usable — model={judge_model} {fallbacks}")
    scores = [
        ArenaCriterionScore(
            criterion_id=s.criterion_id,
            score=s.score,
            flag=s.flag,
            reason=s.reason[:200],
            parse_fallback=s.parse_fallback,
        )
        for s in result.scores
    ]
    return scores, _excluded(result.excluded), latency_ms
