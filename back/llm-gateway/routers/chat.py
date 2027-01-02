# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

import asyncio
import json
import logging
import math
import time
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import StreamingResponse
from services import litellm_client
from services.redis_publisher import get_redis, publish_event
from shared.config import GatewaySettings, get_gateway_settings
from shared.langfuse import LangfuseClient
from shared.schemas.chat import ChatRequest, ChatResponse
from shared.schemas.events import LLMEvent
from shared.schemas.judge import (
    DEFAULT_GENERATION_SEED,
    DEFAULT_GENERATION_TEMPERATURE,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])
_background_tasks: set[asyncio.Task] = set()

JUDGE_CONFIG_KEY = "config:judge"


async def _load_judge_config() -> dict | None:
    """Read governance config from Redis. Returns None silently on any error."""
    try:
        r = await get_redis()
        raw = await r.get(JUDGE_CONFIG_KEY)
        return json.loads(raw) if raw else None
    except Exception as e:
        logger.warning(f"Could not read governance config: {e}")
        return None


def _generation_sampling(cfg: dict | None) -> tuple[float | None, int | None]:
    if not cfg:
        return DEFAULT_GENERATION_TEMPERATURE, DEFAULT_GENERATION_SEED
    if "generation_temperature" not in cfg:
        temperature: float | None = DEFAULT_GENERATION_TEMPERATURE
    else:
        raw_temp = cfg["generation_temperature"]
        if raw_temp is None:
            temperature = None
        elif (
            isinstance(raw_temp, (int, float))
            and not isinstance(raw_temp, bool)
            and math.isfinite(raw_temp)
            and 0.0 <= float(raw_temp) <= 2.0
        ):
            temperature = float(raw_temp)
        else:
            temperature = DEFAULT_GENERATION_TEMPERATURE
    if "generation_seed" not in cfg:
        seed: int | None = DEFAULT_GENERATION_SEED
    else:
        raw_seed = cfg["generation_seed"]
        if raw_seed is None:
            seed = None
        elif isinstance(raw_seed, int) and not isinstance(raw_seed, bool):
            seed = int(raw_seed)
        else:
            seed = DEFAULT_GENERATION_SEED
    return temperature, seed


async def _governance_system_prompt(cfg: dict | None = None) -> str | None:
    """Read active profile + use case from Redis and return a system prompt string.
    Returns None silently on any error — never blocks the chat path."""
    try:
        if cfg is None:
            cfg = await _load_judge_config()
        if not cfg:
            return None
        active_profile_id = cfg.get("active_profile_id")
        active_use_case_id = cfg.get("active_use_case_id")
        profile_label = next(
            (
                p["label"]
                for p in cfg.get("profiles", [])
                if p["id"] == active_profile_id
            ),
            active_profile_id,
        )
        uc_label = next(
            (
                u["label"]
                for u in cfg.get("use_cases", [])
                if u["id"] == active_use_case_id
            ),
            active_use_case_id,
        )
        if not profile_label and not uc_label:
            return None
        return (
            f"You are an AI assistant. "
            f"Task type: {uc_label}. "
            f"Governance framework: {profile_label}. "
            f"Respond clearly and accurately."
        )
    except Exception as e:
        logger.warning(f"Could not build governance system prompt: {e}")
        return None


def _get_langfuse_client(settings: GatewaySettings) -> LangfuseClient | None:
    if not (
        settings.langfuse_host
        and settings.langfuse_public_key
        and settings.langfuse_secret_key
    ):
        return None
    return LangfuseClient(
        host=settings.langfuse_host,
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        connect_timeout=settings.langfuse_connect_timeout,
        read_timeout=settings.langfuse_read_timeout,
    )


def _schedule_langfuse_task(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)

    def _on_done(done_task: asyncio.Task) -> None:
        _background_tasks.discard(done_task)
        if done_task.cancelled():
            return
        exc = done_task.exception()
        if exc is not None:
            logger.warning(
                f"Background Langfuse recording failed: {type(exc).__name__}: {exc}"
            )

    task.add_done_callback(_on_done)
    return task


@router.post("", response_model=None)
async def chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    settings: GatewaySettings = Depends(get_gateway_settings),
):
    model = request.model or settings.default_model
    messages = [m.model_dump() for m in request.messages]
    # One trace per call: a session groups several calls (Langfuse sessionId)
    trace_id = str(uuid.uuid4())
    lf_client = _get_langfuse_client(settings)

    cfg = await _load_judge_config()
    temperature, seed = _generation_sampling(cfg)

    # Prepend governance system prompt unless the caller already sent one
    if not any(m["role"] == "system" for m in messages):
        system_prompt = await _governance_system_prompt(cfg)
        if system_prompt:
            messages = [{"role": "system", "content": system_prompt}] + messages

    if request.stream:

        async def event_generator():
            started_at = datetime.now(UTC).isoformat()
            start = time.monotonic()
            content_parts: list[str] = []
            usage: dict | None = None
            received_chunk = False
            completed = False
            try:
                async for chunk in await litellm_client.chat_completion(
                    messages=messages,
                    model=model,
                    stream=True,
                    temperature=temperature,
                    seed=seed,
                ):
                    received_chunk = True
                    try:
                        parsed = json.loads(chunk)
                        if isinstance(parsed, dict):
                            choices = parsed.get("choices") or []
                            if choices and isinstance(choices[0], dict):
                                delta = choices[0].get("delta") or {}
                                piece = delta.get("content")
                                if isinstance(piece, str):
                                    content_parts.append(piece)
                            if isinstance(parsed.get("usage"), dict):
                                usage = parsed["usage"]
                    except json.JSONDecodeError:
                        pass
                    yield f"data: {chunk}\n\n"
                completed = True
                yield "data: [DONE]\n\n"
            finally:
                if lf_client is not None and (completed or received_chunk):
                    latency_ms = round((time.monotonic() - start) * 1000, 2)
                    _schedule_langfuse_task(
                        lf_client.record_generation(
                            trace_id=trace_id,
                            session_id=request.session_id,
                            model=model,
                            messages=messages,
                            output="".join(content_parts),
                            started_at=started_at,
                            latency_ms=latency_ms,
                            usage=usage,
                            name="chat",
                        )
                    )

        headers = {
            "X-Model": model,
            "X-Trace-Id": trace_id,
            "X-Generation-Temperature": (
                "default" if temperature is None else str(temperature)
            ),
            "X-Generation-Seed": "default" if seed is None else str(seed),
        }
        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers=headers,
        )

    started_at = datetime.now(UTC).isoformat()
    result = await litellm_client.chat_completion(
        messages=messages, model=model, stream=False, temperature=temperature, seed=seed
    )

    if lf_client is not None:
        background_tasks.add_task(
            lf_client.record_generation,
            trace_id=trace_id,
            session_id=request.session_id,
            model=result.get("model", model),
            messages=messages,
            output=result["content"],
            started_at=started_at,
            latency_ms=result["latency_ms"],
            usage=result.get("usage"),
            name="chat",
        )

    # (async) Publish event to evaluation (fire-and-forget)
    event = LLMEvent(
        trace_id=trace_id,
        model=model,
        input=messages[-1].get("content", ""),
        output=result["content"],
        latency_ms=result["latency_ms"],
        usage=result.get("usage", {}),
        timestamp=datetime.now(UTC).isoformat(),
        generation_temperature=result.get("generation_temperature"),
        generation_seed=result.get("generation_seed"),
    )
    await publish_event(event)

    return ChatResponse(**result, trace_id=trace_id)
