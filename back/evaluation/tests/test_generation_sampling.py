# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

"""Generation temperature and seed in gateway, traces, and benchmark references (#38)."""

import asyncio
import importlib.util
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
from jobs import eval_runner
from shared.schemas.chat import ChatRequest, ChatResponse
from shared.schemas.events import LLMEvent
from shared.schemas.judge import (
    DEFAULT_GENERATION_SEED,
    DEFAULT_GENERATION_TEMPERATURE,
    JudgeConfig,
    JudgeCriterion,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
GATEWAY_ROOT = REPO_ROOT / "back" / "llm-gateway"


@contextmanager
def _gateway_modules():
    env_defaults = {
        "LITELLM_API_KEY": "unit-test-key",
        "LITELLM_BASE_URL": "http://litellm.invalid",
        "REDIS_URL": "redis://redis.invalid:6379/0",
        "DEFAULT_MODEL": "ollama/gemma3:4b",
        "BENCHMARK_MODELS": "[]",
        "ALLOWED_ORIGINS": "[]",
    }
    for key, value in env_defaults.items():
        os.environ.setdefault(key, value)

    saved_path = list(sys.path)
    saved_modules = {
        name: sys.modules.get(name)
        for name in (
            "services",
            "services.litellm_client",
            "services.redis_publisher",
            "routers",
            "routers.chat",
        )
    }
    try:
        sys.path.insert(0, str(GATEWAY_ROOT))
        for name in saved_modules:
            sys.modules.pop(name, None)

        import routers.chat as chat_router
        from services import litellm_client

        yield litellm_client, chat_router
    finally:
        sys.path[:] = saved_path
        for name, mod in saved_modules.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod


def test_judge_config_has_versioned_generation_defaults():
    cfg = JudgeConfig(criteria=[])
    assert cfg.generation_temperature == DEFAULT_GENERATION_TEMPERATURE
    assert cfg.generation_temperature == 0.0
    assert cfg.generation_seed == DEFAULT_GENERATION_SEED
    assert cfg.generation_seed is None

    custom = JudgeConfig(criteria=[], generation_temperature=0.3, generation_seed=42)
    assert custom.generation_temperature == 0.3
    assert custom.generation_seed == 42

    with pytest.raises(ValueError):
        JudgeConfig(criteria=[], generation_temperature=-0.1)
    with pytest.raises(ValueError):
        JudgeConfig(criteria=[], generation_temperature=2.5)


def test_litellm_client_passes_temperature_and_optional_seed(monkeypatch):
    with _gateway_modules() as (litellm_client, _):
        captured: list[dict] = []

        class _FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "choices": [{"message": {"content": "hello"}}],
                    "model": "ollama/gemma3:4b",
                    "usage": {"total_tokens": 5},
                }

        class _FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, url, json=None, headers=None):
                captured.append(json)
                return _FakeResponse()

        monkeypatch.setattr(litellm_client.httpx, "AsyncClient", _FakeAsyncClient)

        res_default = asyncio.run(
            litellm_client.chat_completion(
                messages=[{"role": "user", "content": "hi"}],
                model="ollama/gemma3:4b",
                stream=False,
            )
        )
        assert captured[-1]["temperature"] == DEFAULT_GENERATION_TEMPERATURE
        assert "seed" not in captured[-1]
        assert res_default["generation_temperature"] == DEFAULT_GENERATION_TEMPERATURE
        assert res_default["generation_seed"] is None

        res_seeded = asyncio.run(
            litellm_client.chat_completion(
                messages=[{"role": "user", "content": "hi"}],
                model="ollama/gemma3:4b",
                stream=False,
                temperature=0.4,
                seed=42,
            )
        )
        assert captured[-1]["temperature"] == 0.4
        assert captured[-1]["seed"] == 42
        assert res_seeded["generation_temperature"] == 0.4
        assert res_seeded["generation_seed"] == 42

        res_omitted = asyncio.run(
            litellm_client.chat_completion(
                messages=[{"role": "user", "content": "hi"}],
                model="ollama/gemma3:4b",
                stream=False,
                temperature=None,
                seed=None,
            )
        )
        assert "temperature" not in captured[-1]
        assert "seed" not in captured[-1]
        assert res_omitted["generation_temperature"] is None
        assert res_omitted["generation_seed"] is None


def test_gateway_chat_uses_governance_config_sampling(monkeypatch):
    with _gateway_modules() as (litellm_client, chat_router):
        calls: list[dict] = []
        published: list[LLMEvent] = []

        class _FakeRedis:
            async def get(self, key):
                return json.dumps(
                    {
                        "active_profile_id": "ai_act",
                        "active_use_case_id": "general",
                        "profiles": [{"id": "ai_act", "label": "AI Act"}],
                        "use_cases": [{"id": "general", "label": "General"}],
                        "generation_temperature": 0.25,
                        "generation_seed": 7,
                    }
                )

        async def _fake_get_redis():
            return _FakeRedis()

        async def _fake_completion(messages, model, stream=True, temperature=0.0, seed=None):
            calls.append(
                {"model": model, "stream": stream, "temperature": temperature, "seed": seed}
            )
            return {
                "content": "answer",
                "model": model,
                "usage": {},
                "latency_ms": 12.5,
                "generation_temperature": temperature,
                "generation_seed": seed,
            }

        async def _fake_publish(event: LLMEvent):
            published.append(event)

        monkeypatch.setattr(chat_router, "get_redis", _fake_get_redis)
        monkeypatch.setattr(litellm_client, "chat_completion", _fake_completion)
        monkeypatch.setattr(chat_router, "publish_event", _fake_publish)

        req = ChatRequest(
            messages=[{"role": "user", "content": "hello"}],
            model="ollama/gemma3:4b",
            stream=False,
        )
        resp = asyncio.run(chat_router.chat(req, settings=litellm_client.settings))
        assert isinstance(resp, ChatResponse)
        assert calls[-1]["temperature"] == 0.25
        assert calls[-1]["seed"] == 7
        assert resp.generation_temperature == 0.25
        assert resp.generation_seed == 7
        assert published[-1].generation_temperature == 0.25
        assert published[-1].generation_seed == 7


def test_evaluate_trace_records_sampling_in_langfuse_metadata(monkeypatch):
    recorded_metadata: list[dict] = []

    cfg = JudgeConfig(
        judge_model="ollama/ministral-3:8b",
        criteria=[
            JudgeCriterion(id="transparency", label="Transparency", description="Be clear")
        ],
        generation_temperature=0.15,
        generation_seed=99,
    )

    class _FakeRedis:
        async def delete(self, key):
            pass

        async def setex(self, key, ttl, value):
            pass

        async def aclose(self):
            pass

    class _FakeConn:
        async def execute(self, sql, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class _FakePool:
        def acquire(self):
            return _FakeConn()

    async def _fake_get_config():
        return cfg

    async def _fake_call_judge(prompt, judge_model, extra_system):
        return json.dumps({"transparency": {"score": 1.0, "flag": False, "reason": "ok"}})

    async def _fake_from_url(*args, **kwargs):
        return _FakeRedis()

    async def _fake_get_pool():
        return _FakePool()

    async def _fake_create_trace(**kwargs):
        recorded_metadata.append(kwargs["metadata"])

    async def _fake_push_score(*args, **kwargs):
        pass

    monkeypatch.setattr(eval_runner, "get_judge_config", _fake_get_config)
    monkeypatch.setattr(eval_runner, "call_judge_score", _fake_call_judge)
    monkeypatch.setattr(eval_runner.aioredis, "from_url", _fake_from_url)
    monkeypatch.setattr(eval_runner, "get_pool", _fake_get_pool)
    monkeypatch.setattr(eval_runner, "create_trace", _fake_create_trace)
    monkeypatch.setattr(eval_runner, "push_score", _fake_push_score)

    asyncio.run(
        eval_runner.evaluate_trace(
            trace_id="trace-38",
            model="ollama/gemma3:4b",
            question="hello",
            answer="world",
        )
    )
    assert recorded_metadata[-1]["generation_temperature"] == 0.15
    assert recorded_metadata[-1]["generation_seed"] == 99


def test_benchmark_chat_extracts_sampling_metadata():
    spec = importlib.util.spec_from_file_location(
        "run_full_benchmark", REPO_ROOT / "scripts" / "run_full_benchmark.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    class _FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "content": "fixed answer",
                "model": "ollama/gemma3:4b",
                "latency_ms": 10.0,
                "generation_temperature": 0.0,
                "generation_seed": 42,
            }

    class _FakeClient:
        def post(self, url, json=None, timeout=None):
            return _FakeResp()

    answer, sampling = mod._chat_with_metadata(_FakeClient(), "prompt", "ollama/gemma3:4b")
    assert answer == "fixed answer"
    assert sampling == {"generation_temperature": 0.0, "generation_seed": 42}
