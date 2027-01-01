# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

import json
import logging
import math
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from shared.schemas.chat import ChatRequest, ChatResponse
from shared.schemas.events import LLMEvent
from shared.schemas.judge import (
    DEFAULT_GENERATION_SEED,
    DEFAULT_GENERATION_TEMPERATURE,
)
from shared.config import get_gateway_settings, GatewaySettings
from services import litellm_client
from services.redis_publisher import publish_event, get_redis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])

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


@router.post("", response_model=None)
async def chat(
    request: ChatRequest,
    settings: GatewaySettings = Depends(get_gateway_settings),
):
    model = request.model or settings.default_model
    messages = [m.model_dump() for m in request.messages]

    cfg = await _load_judge_config()
    temperature, seed = _generation_sampling(cfg)

    # Prepend governance system prompt unless the caller already sent one
    if not any(m["role"] == "system" for m in messages):
        system_prompt = await _governance_system_prompt(cfg)
        if system_prompt:
            messages = [{"role": "system", "content": system_prompt}] + messages

    if request.stream:

        async def event_generator():
            chunks = []
            async for chunk in await litellm_client.chat_completion(
                messages=messages, model=model, stream=True, temperature=temperature, seed=seed
            ):
                chunks.append(chunk)
                yield f"data: {chunk}"
            yield "data: [DONE]"

        headers = {
            "X-Model": model,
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

    result = await litellm_client.chat_completion(
        messages=messages, model=model, stream=False, temperature=temperature, seed=seed
    )

    # (async) Publish event to evaluation (fire-and-forget)
    event = LLMEvent(
        trace_id=request.session_id or str(uuid.uuid4()),
        model=model,
        input=messages[-1].get("content", ""),
        output=result["content"],
        latency_ms=result["latency_ms"],
        usage=result.get("usage", {}),
        timestamp=datetime.now(timezone.utc).isoformat(),
        generation_temperature=result.get("generation_temperature"),
        generation_seed=result.get("generation_seed"),
    )
    await publish_event(event)

    return ChatResponse(**result)
