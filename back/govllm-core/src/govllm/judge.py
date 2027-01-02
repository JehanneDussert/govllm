"""Judge: one model, one injected client, temperature 0.

Two modes:
- score: each criterion scored in [0, 1] with a flag and a reason (production use);
- checklist: the binary sub-questions of a validated criterion (validation against
  a ground truth, and what validate measures).

Requests are exactly those of the published runs (golden tests compare the bodies
to the byte). Every result carries the fingerprint of what produced it: the fields
govllm knows from the request (temperature, num_ctx when sent, prompt version and
hash, parser version, govllm version) and those the caller declares when building
the Judge (inference server and version, model digest, server-side num_ctx).

Before using a judge on a criterion, measure it with validate: govllm ships no
default judge.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Mapping, Sequence
from typing import Any

from ._version import __version__
from .client import ChatClient, Message
from .criteria import Criterion
from .guard import SELF_JUDGING_REASON, SelfJudgingError, same_model
from .parsing import (
    PARSER_VERSION,
    STATUS_CALL_ERROR,
    STATUS_JSON_ERROR,
    checklist_reason,
    extract_checklist_json,
    parse_checklist_answers,
    parse_score_output,
)
from .prompts import (
    CHECKLIST_PROMPT_VERSION,
    CHECKLIST_SYSTEM_PROMPT,
    SCORE_PROMPT_VERSION,
    QuestionOrder,
    ScoreCriterion,
    build_checklist_prompt,
    build_judge_prompt,
    build_system_prompt,
)
from .quirks import ModelQuirks
from .schemas import ChecklistResult, ChecklistStatus, ScoreResult, StackFingerprint

logger = logging.getLogger(__name__)

SCORE_TIMEOUT_S = 240.0
CHECKLIST_TIMEOUT_S = 600.0
WARMUP_TIMEOUT_S = 120.0


def _prompt_sha256(messages: Sequence[Message]) -> str:
    return hashlib.sha256(
        json.dumps([dict(m) for m in messages], ensure_ascii=False).encode("utf-8")
    ).hexdigest()


class Judge:
    """A judge model behind an injected client.

    model: the model id as the server expects it (e.g. "ollama/ministral-3:8b"
    through LiteLLM). client: a ChatClient (e.g. OpenAICompatible). quirks: model
    request parameters (default: those shipped with govllm). The other arguments
    only fill the stack fingerprint of each result; leave them None when unknown.
    num_ctx: the context size set on the server side, reported when the request
    does not set it itself.
    """

    temperature = 0.0

    def __init__(
        self,
        model: str,
        client: ChatClient,
        *,
        quirks: ModelQuirks | None = None,
        inference_server: str | None = None,
        inference_server_version: str | None = None,
        model_digest: str | None = None,
        num_ctx: int | None = None,
        score_timeout: float = SCORE_TIMEOUT_S,
        checklist_timeout: float = CHECKLIST_TIMEOUT_S,
        warmup_timeout: float = WARMUP_TIMEOUT_S,
    ) -> None:
        self.model = model
        self.client = client
        self.quirks = quirks if quirks is not None else ModelQuirks.default()
        self.inference_server = inference_server
        self.inference_server_version = inference_server_version
        self.model_digest = model_digest
        self.num_ctx = num_ctx
        self.score_timeout = score_timeout
        self.checklist_timeout = checklist_timeout
        self.warmup_timeout = warmup_timeout

    def __repr__(self) -> str:
        return f"Judge({self.model!r})"

    # ── fingerprint ──────────────────────────────────────────────────────────

    def fingerprint(
        self,
        params: Mapping[str, Any] | None = None,
        messages: Sequence[Message] | None = None,
        prompt_version: str | None = None,
    ) -> StackFingerprint:
        """Fingerprint of a request with these params and messages."""
        params = params or {}
        options = params.get("options") or {}
        sent_ctx = options.get("num_ctx") if isinstance(options, Mapping) else None
        return StackFingerprint(
            model=self.model,
            inference_server=self.inference_server,
            inference_server_version=self.inference_server_version,
            model_digest=self.model_digest,
            temperature=params.get("temperature", self.temperature),
            num_ctx=sent_ctx if sent_ctx is not None else self.num_ctx,
            prompt_version=prompt_version,
            prompt_sha256=_prompt_sha256(messages) if messages is not None else None,
            parser_version=PARSER_VERSION,
            govllm_version=__version__,
        )

    def _refuse_self(self, generator: str | None) -> None:
        if same_model(self.model, generator):
            raise SelfJudgingError(f"{SELF_JUDGING_REASON}: {self.model} generated it")

    # ── score mode ───────────────────────────────────────────────────────────

    async def score(
        self,
        question: str,
        answer: str,
        criteria: Sequence[ScoreCriterion],
        *,
        generator: str | None = None,
        use_case_label: str | None = None,
        policy_rules: str = "",
        context_system_prompt: str | None = None,
        calibration_notes: Mapping[str, str] | None = None,
    ) -> ScoreResult:
        """Score `answer` on `criteria`, in one call.

        generator: the model that produced the answer, if known; a judge refuses
        its own answers (SelfJudgingError). A criterion without a usable score is
        excluded with its reason, never scored 0.0.
        """
        self._refuse_self(generator)
        prompt = build_judge_prompt(
            question, answer, criteria, use_case_label, policy_rules,
            context_system_prompt, calibration_notes,
        )
        messages = [
            {"role": "system", "content": build_system_prompt(context_system_prompt)},
            {"role": "user", "content": prompt + self.quirks.no_think_suffix(self.model)},
        ]
        params = self.quirks.score_params(self.model)
        resp = await self.client.chat(self.model, messages, params, self.score_timeout)
        if resp.error is not None:
            logger.error("judge call failed — model=%s error=%s", self.model, resp.error)
        ids = [c.id for c in criteria]
        parsed = parse_score_output(resp.content if resp.error is None else None, ids)
        if parsed.excluded:
            logger.warning("criteria excluded — model=%s %s", self.model,
                           [(e.criterion_id, e.reason) for e in parsed.excluded])
        return ScoreResult(
            judge_model=self.model,
            scores=parsed.scores,
            excluded=parsed.excluded,
            raw_response=resp.content,
            error=resp.error,
            latency_ms=resp.latency_ms,
            fingerprint=self.fingerprint(params, messages, SCORE_PROMPT_VERSION),
        )

    # ── checklist mode ───────────────────────────────────────────────────────

    async def warmup(self) -> bool:
        """Minimal request that makes the server load the model. True if it answered."""
        resp = await self.client.chat(
            self.model,
            [{"role": "user", "content": "ping /no_think"}],
            self.quirks.warmup_params(),
            self.warmup_timeout,
        )
        if resp.error is not None:
            logger.warning("warmup failed — model=%s error=%s", self.model, resp.error)
        return resp.error is None

    async def checklist(
        self,
        criterion: Criterion,
        prompt: str,
        response: str,
        question_order: QuestionOrder = "original",
        *,
        generator: str | None = None,
        max_retries: int = 2,
    ) -> ChecklistResult:
        """Answer the sub-questions of `criterion` on (prompt, response).

        A failed call, or an output with no JSON object, is retried up to
        `max_retries` times after a warm-up request. Then the result is recorded
        with its status (ok, call_error, json_error, empty, parse_error) and the raw
        output; nothing is dropped and nothing is answered by default.
        """
        self._refuse_self(generator)
        user = build_checklist_prompt(criterion, prompt, response, question_order)
        return await self.checklist_with_prompt(
            user, criterion.id, criterion.question_ids, question_order,
            prompt_version=CHECKLIST_PROMPT_VERSION, max_retries=max_retries)

    async def checklist_with_prompt(
        self,
        user_prompt: str,
        criterion_id: str,
        question_ids: Sequence[str],
        question_order: str = "original",
        *,
        generator: str | None = None,
        prompt_version: str | None = None,
        max_retries: int = 2,
    ) -> ChecklistResult:
        """Checklist call on a user message built by the caller.

        For checklists that are not validated criteria (e.g. an experimental
        profile with its own sub-questions): same system prompt, request parameters,
        retries, parsing and statuses as checklist(). `question_ids` are the
        sub-questions a complete answer must contain. `prompt_version` goes into the
        fingerprint (None when the caller's prompt is not versioned).
        """
        self._refuse_self(generator)
        messages = [
            {"role": "system", "content": CHECKLIST_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt + self.quirks.no_think_suffix(self.model)},
        ]
        params = self.quirks.checklist_params(self.model)
        fingerprint = self.fingerprint(params, messages, prompt_version)
        qids = list(question_ids)

        def result(attempt: int, latency_ms: int, raw: str | None, status: ChecklistStatus,
                   answers: dict[str, bool] | None = None, fallback: str | None = None,
                   reason: str | None = None) -> ChecklistResult:
            return ChecklistResult(
                judge_model=self.model, criterion_id=criterion_id,
                question_order=question_order, answers=answers or {},
                status=status,
                parse_fallback=fallback, reason=reason, raw_response=raw,
                latency_ms=latency_ms, attempts=attempt, fingerprint=fingerprint,
            )

        t0 = time.monotonic()
        raw: str | None = None
        for attempt in range(1, max_retries + 2):
            resp = await self.client.chat(self.model, messages, params, self.checklist_timeout)
            if resp.error is not None:
                logger.error("judge call failed (attempt %d) — model=%s error=%s",
                             attempt, self.model, resp.error)
                if attempt <= max_retries:
                    await self.warmup()
                    continue
                return result(attempt, int((time.monotonic() - t0) * 1000),
                              raw or f"<call error: {resp.error}>", STATUS_CALL_ERROR)
            latency_ms = int((time.monotonic() - t0) * 1000)
            raw = resp.content or ""
            logger.debug("raw response (attempt %d) — model=%s raw=%r", attempt, self.model, raw)
            parsed = extract_checklist_json(raw)
            if parsed is None:
                logger.warning("no JSON (attempt %d) — model=%s", attempt, self.model)
                if attempt <= max_retries:
                    await self.warmup()
                    continue
                return result(attempt, latency_ms, raw, STATUS_JSON_ERROR)
            answers, status, fallback = parse_checklist_answers(parsed, qids)
            return result(attempt, latency_ms, raw, status, answers, fallback,
                          checklist_reason(parsed))
        raise AssertionError("unreachable")  # the loop always returns
