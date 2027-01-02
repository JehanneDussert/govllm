# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

"""Tests for Langfuse generation logging in llm-gateway (#19)."""

import asyncio
import importlib.util
import json
import logging
import sys
import types
from pathlib import Path

import httpx
from fastapi import BackgroundTasks
from shared.config import GatewaySettings
from shared.langfuse import LangfuseClient, _normalize_usage
from shared.schemas.chat import ChatMessage, ChatRequest

REPO_ROOT = Path(__file__).resolve().parents[3]
GATEWAY_CHAT_PATH = REPO_ROOT / "back" / "llm-gateway" / "routers" / "chat.py"


def _load_gateway_chat_module(monkeypatch):
    """Load back/llm-gateway/routers/chat.py without colliding with evaluation/services."""
    fake_services = types.ModuleType("services")
    fake_litellm = types.ModuleType("services.litellm_client")
    fake_redis_pub = types.ModuleType("services.redis_publisher")

    async def _noop_publish(event):
        return None

    async def _noop_get_redis():
        raise RuntimeError("redis unused in unit test")

    fake_redis_pub.publish_event = _noop_publish
    fake_redis_pub.get_redis = _noop_get_redis
    fake_services.litellm_client = fake_litellm
    fake_services.redis_publisher = fake_redis_pub

    monkeypatch.setitem(sys.modules, "services", fake_services)
    monkeypatch.setitem(sys.modules, "services.litellm_client", fake_litellm)
    monkeypatch.setitem(sys.modules, "services.redis_publisher", fake_redis_pub)

    spec = importlib.util.spec_from_file_location("gateway_chat_test_mod", GATEWAY_CHAT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module, fake_litellm


def _gateway_settings(**overrides) -> GatewaySettings:
    defaults = {
        "litellm_api_key": "sk-test",
        "litellm_base_url": "http://litellm:4000",
        "redis_url": "redis://redis:6379",
        "default_model": "ollama/phi4-mini",
        "benchmark_models": ["ollama/phi4-mini"],
        "allowed_origins": ["http://localhost:5173"],
        "langfuse_host": "http://langfuse.local",
        "langfuse_public_key": "pk-lf-test",
        "langfuse_secret_key": "sk-lf-test",
    }
    defaults.update(overrides)
    return GatewaySettings(**defaults)


def test_normalize_usage_maps_openai_fields_and_rejects_bools():
    assert _normalize_usage(
        {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46}
    ) == {"input": 12, "output": 34, "total": 46, "unit": "TOKENS"}

    # bool is a subclass of int in Python and must be ignored.
    assert _normalize_usage(
        {"prompt_tokens": True, "completion_tokens": False, "total_tokens": 10}
    ) == {"total": 10, "unit": "TOKENS"}

    assert _normalize_usage({"prompt_tokens": True, "completion_tokens": "5"}) is None
    assert _normalize_usage({}) is None
    assert _normalize_usage(None) is None


def test_create_trace_and_record_generation_share_deterministic_generation_id(monkeypatch):
    posted_batches: list[list[dict]] = []

    class _CaptureClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            posted_batches.append(kwargs["json"]["batch"])

    monkeypatch.setattr(httpx, "AsyncClient", _CaptureClient)
    client = LangfuseClient("http://langfuse.local", "pk", "sk")

    asyncio.run(
        client.record_generation(
            trace_id="trace-19",
            model="ollama/phi4-mini",
            messages=[{"role": "user", "content": "hi"}],
            output="hello",
            latency_ms=42.5,
            usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        )
    )
    asyncio.run(
        client.create_trace(
            trace_id="trace-19",
            name="chat",
            input="hi",
            output="hello",
            model="ollama/phi4-mini",
            latency_ms=42,
        )
    )

    gen_from_gateway = posted_batches[0][1]["body"]
    gen_from_eval = posted_batches[1][1]["body"]
    assert gen_from_gateway["id"] == "trace-19-gen"
    assert gen_from_eval["id"] == "trace-19-gen"
    assert gen_from_gateway["usage"] == {
        "input": 3,
        "output": 2,
        "total": 5,
        "unit": "TOKENS",
    }


def test_record_generation_timeout_is_fail_silent(monkeypatch, caplog):
    class _TimeoutClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("langfuse timed out")

    monkeypatch.setattr(httpx, "AsyncClient", _TimeoutClient)
    client = LangfuseClient("http://langfuse.invalid", "pk", "sk")

    with caplog.at_level(logging.WARNING, logger="shared.langfuse"):
        asyncio.run(
            client.record_generation(
                trace_id="trace-timeout-19",
                model="ollama/phi4-mini",
                messages=[{"role": "user", "content": "ping"}],
                output="pong",
                latency_ms=10,
            )
        )

    warnings = [
        r
        for r in caplog.records
        if r.name == "shared.langfuse" and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "trace-timeout-19" in warnings[0].getMessage()
    assert "ReadTimeout" in warnings[0].getMessage()
    assert warnings[0].exc_info is None


def test_non_streaming_chat_schedules_langfuse_in_background_tasks(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)
    recorded_calls: list[dict] = []

    async def _fake_chat_completion(messages, model, stream=True, **_kwargs):
        assert stream is False
        return {
            "content": "Bonjour",
            "model": model,
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
            "latency_ms": 123.4,
        }

    async def _fake_record_generation(self, **kwargs):
        recorded_calls.append(kwargs)

    fake_litellm.chat_completion = _fake_chat_completion
    monkeypatch.setattr(LangfuseClient, "record_generation", _fake_record_generation)

    bg = BackgroundTasks()
    req = ChatRequest(
        messages=[ChatMessage(role="user", content="Hello")],
        model="ollama/phi4-mini",
        stream=False,
        session_id="sess-non-stream",
    )
    resp = asyncio.run(chat_mod.chat(req, bg, settings=_gateway_settings()))

    # Non-blocking: /chat returns before BackgroundTasks runs Langfuse recording.
    assert resp.content == "Bonjour"
    assert recorded_calls == []
    assert len(bg.tasks) == 1

    asyncio.run(bg())
    assert len(recorded_calls) == 1
    call = recorded_calls[0]
    assert call["trace_id"] == resp.trace_id
    assert call["session_id"] == "sess-non-stream"
    assert call["model"] == "ollama/phi4-mini"
    assert call["output"] == "Bonjour"
    assert call["latency_ms"] == 123.4
    assert call["usage"] == {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}


def test_streaming_chat_preserves_sse_sets_trace_header_and_does_not_block(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)
    gate = asyncio.Event()
    trace_ids: list[str] = []
    recorded_calls: list[dict] = []

    async def _chunk_iter():
        yield json.dumps({"choices": [{"delta": {"content": "Hel"}}]})
        yield json.dumps(
            {
                "choices": [{"delta": {"content": "lo"}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
            }
        )

    async def _fake_chat_completion(messages, model, stream=True, **_kwargs):
        assert stream is True
        return _chunk_iter()

    async def _slow_record_generation(self, **kwargs):
        await gate.wait()
        recorded_calls.append(kwargs)

    fake_litellm.chat_completion = _fake_chat_completion
    monkeypatch.setattr(LangfuseClient, "record_generation", _slow_record_generation)

    async def _run():
        bg = BackgroundTasks()
        req = ChatRequest(
            messages=[ChatMessage(role="user", content="Say hello")],
            model="ollama/phi4-mini",
            stream=True,
            session_id="sess-stream-19",
        )
        resp = await chat_mod.chat(req, bg, settings=_gateway_settings())
        assert resp.headers["X-Model"] == "ollama/phi4-mini"
        trace_ids.append(resp.headers["X-Trace-Id"])

        frames = []
        async for frame in resp.body_iterator:
            frames.append(frame)

        assert frames[0].startswith("data: ")
        assert all(frame.endswith("\n\n") for frame in frames)
        assert frames[-1] == "data: [DONE]\n\n"
        # Stream finished without waiting on the blocked Langfuse task.
        assert recorded_calls == []

        gate.set()
        if chat_mod._background_tasks:
            await asyncio.gather(*list(chat_mod._background_tasks))

    asyncio.run(_run())
    assert len(recorded_calls) == 1
    call = recorded_calls[0]
    assert call["trace_id"] == trace_ids[0]
    assert call["session_id"] == "sess-stream-19"
    assert call["output"] == "Hello"
    assert call["usage"] == {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}
    assert call["latency_ms"] >= 0


def test_streaming_chat_separates_sse_events_with_blank_lines(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)

    async def _chunk_iter():
        yield json.dumps({"choices": [{"delta": {"content": "Bon"}}]})
        yield json.dumps({"choices": [{"delta": {"content": "jour"}}]})

    async def _fake_chat_completion(messages, model, stream=True, **_kwargs):
        assert stream is True
        return _chunk_iter()

    fake_litellm.chat_completion = _fake_chat_completion

    async def _run():
        bg = BackgroundTasks()
        req = ChatRequest(
            messages=[ChatMessage(role="user", content="Say bonjour")],
            model="ollama/phi4-mini",
            stream=True,
        )
        settings = _gateway_settings(
            langfuse_host=None, langfuse_public_key=None, langfuse_secret_key=None
        )
        resp = await chat_mod.chat(req, bg, settings=settings)

        chunks = []
        async for frame in resp.body_iterator:
            chunks.append(frame)
        return "".join(chunks)

    wire = asyncio.run(_run())
    assert wire.endswith("\n\n")
    events = [event for event in wire.split("\n\n") if event]
    assert len(events) == 3
    assert events[-1] == "data: [DONE]"
    payloads = [json.loads(event.removeprefix("data: ")) for event in events[:-1]]
    assert "".join(p["choices"][0]["delta"]["content"] for p in payloads) == "Bonjour"


def test_gateway_skips_langfuse_when_unconfigured(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)

    async def _fake_chat_completion(messages, model, stream=True, **_kwargs):
        return {"content": "ok", "model": model, "usage": {}, "latency_ms": 5.0}

    fake_litellm.chat_completion = _fake_chat_completion
    bg = BackgroundTasks()
    req = ChatRequest(
        messages=[ChatMessage(role="user", content="ping")],
        model="ollama/phi4-mini",
        stream=False,
    )
    settings = _gateway_settings(
        langfuse_host=None, langfuse_public_key=None, langfuse_secret_key=None
    )
    resp = asyncio.run(chat_mod.chat(req, bg, settings=settings))
    assert resp.content == "ok"
    assert bg.tasks == []


def test_streaming_chat_failure_before_first_chunk_skips_langfuse(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)
    recorded_calls: list[dict] = []

    async def _failing_chat_completion(messages, model, stream=True, **_kwargs):
        raise httpx.ConnectError("litellm unreachable")

    async def _fake_record_generation(self, **kwargs):
        recorded_calls.append(kwargs)

    fake_litellm.chat_completion = _failing_chat_completion
    monkeypatch.setattr(LangfuseClient, "record_generation", _fake_record_generation)

    async def _run():
        bg = BackgroundTasks()
        req = ChatRequest(
            messages=[ChatMessage(role="user", content="Hello")],
            model="ollama/phi4-mini",
            stream=True,
            session_id="sess-stream-fail",
        )
        resp = await chat_mod.chat(req, bg, settings=_gateway_settings())
        raised = False
        try:
            async for _ in resp.body_iterator:
                pass
        except httpx.ConnectError:
            raised = True
        assert raised is True
        if chat_mod._background_tasks:
            await asyncio.gather(*list(chat_mod._background_tasks))

    asyncio.run(_run())
    assert recorded_calls == []


def test_two_calls_of_a_session_keep_their_own_trace_and_generation(monkeypatch):
    chat_mod, fake_litellm = _load_gateway_chat_module(monkeypatch)
    batches: list[list[dict]] = []

    class _CaptureClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            batches.append(kwargs["json"]["batch"])

    async def _fake_chat_completion(messages, model, stream=True, **_kwargs):
        return {"content": "ok", "model": model, "usage": {}, "latency_ms": 1.0}

    fake_litellm.chat_completion = _fake_chat_completion
    monkeypatch.setattr(httpx, "AsyncClient", _CaptureClient)

    returned = []
    for question in ("first", "second"):
        bg = BackgroundTasks()
        req = ChatRequest(
            messages=[ChatMessage(role="user", content=question)],
            model="ollama/phi4-mini",
            session_id="same-session",
        )
        returned.append(asyncio.run(chat_mod.chat(req, bg, settings=_gateway_settings())).trace_id)
        asyncio.run(bg())

    traces = [b[0]["body"] for b in batches]
    generations = [b[1]["body"] for b in batches]
    assert [t["id"] for t in traces] == returned
    assert len({g["id"] for g in generations}) == 2
    assert {t["sessionId"] for t in traces} == {"same-session"}


def test_only_streaming_requests_ask_for_usage(monkeypatch):
    monkeypatch.setattr("shared.config.get_gateway_settings", lambda: _gateway_settings())
    path = REPO_ROOT / "back" / "llm-gateway" / "services" / "litellm_client.py"
    spec = importlib.util.spec_from_file_location("gateway_litellm_test_mod", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    payloads: list[dict] = []

    async def _full(payload, headers):
        payloads.append(payload)

    monkeypatch.setattr(module, "_full_completion", _full)
    monkeypatch.setattr(module, "_stream_completion", lambda payload, headers: payloads.append(payload))
    for stream in (True, False):
        asyncio.run(module.chat_completion([{"role": "user", "content": "q"}], "m", stream=stream))
    assert payloads[0]["stream_options"] == {"include_usage": True}
    assert "stream_options" not in payloads[1]


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_results_keep_the_generation_trace_for_extraction(monkeypatch, tmp_path):
    bench, extract = _load_script("run_full_benchmark"), _load_script("extract_langfuse")

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"content": "a", "trace_id": "gen-1"}

    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, timeout=None):
            return _Resp()

    answer, recorded = bench._chat_with_metadata(_Client(), "q", "m")
    assert (answer, recorded) == ("a", {"generation_trace_id": "gen-1"})

    base = {"use_case": "general", "governance_profile": "p", "prompt": "q", "answer": "a"}
    monkeypatch.setattr(bench.httpx, "Client", _Client)
    monkeypatch.setattr(bench, "_inference_stack", lambda *a, **k: None)
    monkeypatch.setattr(bench, "_poll_result", lambda *a, **k: {"composite_score": 0.9})
    entries = [{"id": "new", **base, **recorded}, {"id": "old", **base}]
    bench._run_judge("judge", "m", entries, 1, tmp_path / "m_judge.json")

    monkeypatch.setattr(extract, "RESULTS_DIR", tmp_path)
    new, old = extract.load_results()
    assert new["generation_trace_id"] == "gen-1"
    assert new["trace_id"] != "gen-1"  # the evaluation has its own trace
    assert old["generation_trace_id"] is None


def test_extract_usage_reads_both_langfuse_namings():
    extract = _load_script("extract_langfuse")
    expected = {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}
    assert extract.extract_usage([{"usage": {"input": 3, "output": 2, "total": 5}}]) == expected
    assert extract.extract_usage(
        [{"usage": {"promptTokens": 3, "completionTokens": 2, "totalTokens": 5}}]
    ) == expected
