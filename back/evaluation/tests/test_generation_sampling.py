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
from fastapi import BackgroundTasks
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
            "main",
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
        resp = asyncio.run(chat_router.chat(req, BackgroundTasks(), settings=litellm_client.settings))
        assert isinstance(resp, ChatResponse)
        assert calls[-1]["temperature"] == 0.25
        assert calls[-1]["seed"] == 7
        assert resp.generation_temperature == 0.25
        assert resp.generation_seed == 7
        assert published[-1].generation_temperature == 0.25
        assert published[-1].generation_seed == 7


def test_gateway_streaming_headers_and_cors_expose_sampling(monkeypatch):
    with _gateway_modules() as (litellm_client, chat_router):
        import main as gateway_main

        cors = next(
            m for m in gateway_main.app.user_middleware if m.cls.__name__ == "CORSMiddleware"
        )
        exposed = set(cors.kwargs.get("expose_headers") or [])
        assert "X-Generation-Temperature" in exposed
        assert "X-Generation-Seed" in exposed

        async def _fake_stream(messages, model, stream=True, temperature=0.0, seed=None):
            async def _gen():
                yield json.dumps({"choices": [{"delta": {"content": "ok"}}]})

            return _gen()

        monkeypatch.setattr(litellm_client, "chat_completion", _fake_stream)

        async def _redis_with_values():
            class _R:
                async def get(self, key):
                    return json.dumps({"generation_temperature": 0.2, "generation_seed": 11})

            return _R()

        monkeypatch.setattr(chat_router, "get_redis", _redis_with_values)
        req = ChatRequest(
            messages=[{"role": "user", "content": "hi"}],
            model="ollama/gemma3:4b",
            stream=True,
        )
        resp = asyncio.run(chat_router.chat(req, BackgroundTasks(), settings=litellm_client.settings))
        assert resp.headers["X-Generation-Temperature"] == "0.2"
        assert resp.headers["X-Generation-Seed"] == "11"

        async def _redis_with_nulls():
            class _R:
                async def get(self, key):
                    return json.dumps({"generation_temperature": None, "generation_seed": None})

            return _R()

        monkeypatch.setattr(chat_router, "get_redis", _redis_with_nulls)
        resp_default = asyncio.run(chat_router.chat(req, BackgroundTasks(), settings=litellm_client.settings))
        assert resp_default.headers["X-Generation-Temperature"] == "default"
        assert resp_default.headers["X-Generation-Seed"] == "default"


def test_evaluate_trace_records_only_caller_supplied_sampling(monkeypatch):
    from routers import eval as eval_router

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

    # 1. Missing/unknown: keys omitted completely (no fallback to current config 0.15 / 99).
    bg_missing = BackgroundTasks()
    req_missing = eval_router.EvalRequest.model_validate(
        {
            "trace_id": "trace-missing",
            "model": "ollama/gemma3:4b",
            "question": "hello",
            "answer": "world",
        }
    )
    asyncio.run(eval_router.trigger_eval(req_missing, bg_missing))
    asyncio.run(bg_missing())
    assert "generation_temperature" not in recorded_metadata[-1]
    assert "generation_seed" not in recorded_metadata[-1]

    # 2. Explicit null (model default): keys present with None.
    bg_null = BackgroundTasks()
    req_null = eval_router.EvalRequest.model_validate(
        {
            "trace_id": "trace-null",
            "model": "ollama/gemma3:4b",
            "question": "hello",
            "answer": "world",
            "generation_temperature": None,
            "generation_seed": None,
        }
    )
    asyncio.run(eval_router.trigger_eval(req_null, bg_null))
    asyncio.run(bg_null())
    assert "generation_temperature" in recorded_metadata[-1]
    assert recorded_metadata[-1]["generation_temperature"] is None
    assert "generation_seed" in recorded_metadata[-1]
    assert recorded_metadata[-1]["generation_seed"] is None

    # 3. Explicit values: keys present with exact caller values.
    bg_val = BackgroundTasks()
    req_val = eval_router.EvalRequest.model_validate(
        {
            "trace_id": "trace-val",
            "model": "ollama/gemma3:4b",
            "question": "hello",
            "answer": "world",
            "generation_temperature": 0.0,
            "generation_seed": 42,
        }
    )
    asyncio.run(eval_router.trigger_eval(req_val, bg_val))
    asyncio.run(bg_val())
    assert recorded_metadata[-1]["generation_temperature"] == 0.0
    assert recorded_metadata[-1]["generation_seed"] == 42


def test_benchmark_reference_entries_and_run_judge_preserve_three_states(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location(
        "run_full_benchmark", REPO_ROOT / "scripts" / "run_full_benchmark.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    # _chat_with_metadata preserves value, explicit null, and absent keys.
    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, payload):
            self._payload = payload

        def post(self, url, json=None, timeout=None):
            return _FakeResp(self._payload)

    ans, samp = mod._chat_with_metadata(
        _FakeClient({"content": "a", "generation_temperature": 0.0, "generation_seed": None}),
        "p",
        "ollama/gemma3:4b",
    )
    assert ans == "a"
    assert samp == {"generation_temperature": 0.0, "generation_seed": None}

    _, samp_missing = mod._chat_with_metadata(_FakeClient({"content": "b"}), "p", "ollama/gemma3:4b")
    assert samp_missing == {}

    # generate_references stores sampling on each entry only, never at top level.
    monkeypatch.setattr(mod, "REF_DIR", tmp_path)
    monkeypatch.setattr(mod, "_switch_use_case", lambda *a, **k: None)
    monkeypatch.setattr(mod, "_switch_profile", lambda *a, **k: None)
    monkeypatch.setattr(
        mod,
        "_chat_with_metadata",
        lambda *a, **k: ("new ans", {"generation_temperature": 0.0, "generation_seed": None}),
    )
    existing_ref = tmp_path / f"{mod._slug('ollama/gemma3:4b')}.json"
    existing_ref.write_text(
        json.dumps(
            {
                "model": "ollama/gemma3:4b",
                "n": 1,
                "entries": [
                    {
                        "id": "p1",
                        "use_case": "general",
                        "governance_profile": "ai_act",
                        "prompt": "old",
                        "answer": "old ans",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    prompts = [
        {"id": "p1", "use_case": "general", "governance_profile": "ai_act", "prompt": "old"},
        {"id": "p2", "use_case": "general", "governance_profile": "ai_act", "prompt": "new"},
    ]
    mod.generate_references(["ollama/gemma3:4b"], prompts, timeout=10)
    saved = json.loads(existing_ref.read_text(encoding="utf-8"))
    assert "generation_temperature" not in saved
    assert "generation_seed" not in saved
    assert "generation_temperature" not in saved["entries"][0]
    assert "generation_seed" not in saved["entries"][0]
    assert saved["entries"][1]["generation_temperature"] == 0.0
    assert "generation_seed" in saved["entries"][1]
    assert saved["entries"][1]["generation_seed"] is None

    # _run_judge forwards each entry's own sampling (value, explicit null, or omitted).
    eval_payloads: list[dict] = []

    class _FakeEvalClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            if url.endswith("/eval/score"):
                eval_payloads.append(json)
            return _FakeResp({})

    monkeypatch.setattr(mod.httpx, "Client", _FakeEvalClient)
    monkeypatch.setattr(mod, "_inference_stack", lambda *a, **k: None)
    monkeypatch.setattr(mod, "_poll_result", lambda *a, **k: {"composite_score": 0.9})

    entries = [
        {
            "id": "e_val",
            "use_case": "general",
            "governance_profile": "ai_act",
            "prompt": "q1",
            "answer": "a1",
            "generation_temperature": 0.0,
            "generation_seed": 42,
        },
        {
            "id": "e_null",
            "use_case": "general",
            "governance_profile": "ai_act",
            "prompt": "q2",
            "answer": "a2",
            "generation_temperature": None,
            "generation_seed": None,
        },
        {
            "id": "e_missing",
            "use_case": "general",
            "governance_profile": "ai_act",
            "prompt": "q3",
            "answer": "a3",
        },
    ]
    mod._run_judge(
        "ollama/ministral-3:8b",
        "ollama/gemma3:4b",
        entries,
        timeout=10,
        out_path=tmp_path / "out.json",
    )
    assert len(eval_payloads) == 3
    assert eval_payloads[0]["generation_temperature"] == 0.0
    assert eval_payloads[0]["generation_seed"] == 42
    assert "generation_temperature" in eval_payloads[1]
    assert eval_payloads[1]["generation_temperature"] is None
    assert "generation_seed" in eval_payloads[1]
    assert eval_payloads[1]["generation_seed"] is None
    assert "generation_temperature" not in eval_payloads[2]
    assert "generation_seed" not in eval_payloads[2]


def test_generation_sampling_rejects_bool_non_finite_and_out_of_range(monkeypatch):
    with _gateway_modules() as (_, chat_router):
        for bad_temp in (True, False, float("nan"), float("inf"), float("-inf"), -0.1, 2.1, "0.5"):
            temp, _ = chat_router._generation_sampling({"generation_temperature": bad_temp})
            assert temp == DEFAULT_GENERATION_TEMPERATURE

        assert chat_router._generation_sampling({"generation_temperature": None}) == (
            None,
            DEFAULT_GENERATION_SEED,
        )
        assert chat_router._generation_sampling({"generation_temperature": 0.0, "generation_seed": 7}) == (
            0.0,
            7,
        )
        assert chat_router._generation_sampling({"generation_seed": True}) == (
            DEFAULT_GENERATION_TEMPERATURE,
            DEFAULT_GENERATION_SEED,
        )

        # Explicit None must stay None even if DEFAULT_GENERATION_SEED is non-None.
        monkeypatch.setattr(chat_router, "DEFAULT_GENERATION_SEED", 123)
        assert chat_router._generation_sampling({"generation_temperature": 0.2}) == (0.2, 123)
        assert chat_router._generation_sampling(
            {"generation_temperature": 0.2, "generation_seed": None}
        ) == (0.2, None)
        assert chat_router._generation_sampling(
            {"generation_temperature": 0.2, "generation_seed": False}
        ) == (0.2, 123)
