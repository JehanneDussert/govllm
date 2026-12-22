# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

"""Langfuse is best-effort for the evaluation runner (#75).

A slow or unreachable Langfuse must not raise out of evaluate_trace, must not
skip the remaining score uploads, and must log one warning line with the trace
id and the exception type instead of a traceback.
"""

import asyncio
import json
import logging
from typing import ClassVar

import httpx
from jobs import eval_runner
from shared.langfuse import LangfuseClient
from shared.schemas.judge import JudgeConfig, JudgeCriterion, UseCase

TRACE_ID = "trace-75"


class _TimeoutClient:
    """httpx.AsyncClient whose post always times out (Langfuse is slow)."""

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        raise httpx.ReadTimeout("ingestion timed out")


class _RecordingClient:
    """httpx.AsyncClient that records the timeout it was built with."""

    timeouts: ClassVar[list] = []

    def __init__(self, *args, timeout=None, **kwargs):
        type(self).timeouts.append(timeout)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        return None


class _FakeRedis:
    def __init__(self):
        self.store = {}

    async def delete(self, key):
        self.store.pop(key, None)

    async def get(self, key):
        return self.store.get(key)

    async def setex(self, key, ttl, value):
        self.store[key] = value

    async def aclose(self):
        pass


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, sql, *args):
        self._rows.append(args)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakePool:
    def __init__(self, rows):
        self._rows = rows

    def acquire(self):
        return _FakeConn(self._rows)


def _langfuse_warnings(caplog):
    return [
        r
        for r in caplog.records
        if r.name == "shared.langfuse" and r.levelno == logging.WARNING
    ]


def test_create_trace_timeout_logs_warning_and_does_not_raise(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "AsyncClient", _TimeoutClient)
    client = LangfuseClient("http://langfuse.invalid", "pk", "sk")
    with caplog.at_level(logging.WARNING, logger="shared.langfuse"):
        asyncio.run(client.create_trace(TRACE_ID, "chat", "q", "a", "model"))
    warnings = _langfuse_warnings(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert TRACE_ID in message
    assert "ReadTimeout" in message
    assert warnings[0].exc_info is None


def test_push_score_timeout_logs_warning_and_does_not_raise(monkeypatch, caplog):
    monkeypatch.setattr(httpx, "AsyncClient", _TimeoutClient)
    client = LangfuseClient("http://langfuse.invalid", "pk", "sk")
    with caplog.at_level(logging.WARNING, logger="shared.langfuse"):
        asyncio.run(client.push_score(TRACE_ID, 0.5, name="composite"))
    warnings = _langfuse_warnings(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert TRACE_ID in message
    assert "ReadTimeout" in message
    assert warnings[0].exc_info is None


def test_write_calls_use_configured_connect_and_read_timeouts(monkeypatch):
    _RecordingClient.timeouts = []
    monkeypatch.setattr(httpx, "AsyncClient", _RecordingClient)
    client = LangfuseClient(
        "http://langfuse.invalid",
        "pk",
        "sk",
        connect_timeout=2.5,
        read_timeout=7.0,
    )
    asyncio.run(client.create_trace(TRACE_ID, "chat", "q", "a", "model"))
    asyncio.run(client.push_score(TRACE_ID, 0.5, name="composite"))
    assert len(_RecordingClient.timeouts) == 2
    for timeout in _RecordingClient.timeouts:
        assert isinstance(timeout, httpx.Timeout)
        assert timeout.connect == 2.5
        assert timeout.read == 7.0


def test_evaluate_trace_completes_when_langfuse_times_out(monkeypatch, caplog):
    stored_rows: list = []
    redis = _FakeRedis()
    config = JudgeConfig(
        criteria=[
            JudgeCriterion(
                id="relevance",
                label="Relevance",
                description="Does the answer address the question?",
                enabled=True,
                weight=1.0,
            )
        ],
        use_cases=[UseCase(id="uc", label="Use case", description="Use case")],
        active_use_case_id="uc",
        active_profile_id=None,
        judge_model="ollama/judge",
        fallback_judge_model="ollama/judge2",
    )

    async def fake_get_judge_config():
        return config

    async def fake_from_url(*args, **kwargs):
        return redis

    async def fake_get_pool():
        return _FakePool(stored_rows)

    async def fake_call_judge_score(prompt, judge_model, context_system_prompt=None):
        return json.dumps(
            {"scores": {"relevance": {"score": 0.8, "flag": True, "reason": "ok"}}}
        )

    async def fake_append_to_cache(*args, **kwargs):
        pass

    monkeypatch.setattr(eval_runner, "get_judge_config", fake_get_judge_config)
    monkeypatch.setattr(eval_runner.aioredis, "from_url", fake_from_url)
    monkeypatch.setattr(eval_runner, "get_pool", fake_get_pool)
    monkeypatch.setattr(eval_runner, "call_judge_score", fake_call_judge_score)
    monkeypatch.setattr(eval_runner, "append_to_cache", fake_append_to_cache)
    monkeypatch.setattr(httpx, "AsyncClient", _TimeoutClient)

    with caplog.at_level(logging.WARNING, logger="shared.langfuse"):
        result = asyncio.run(
            eval_runner.evaluate_trace(
                TRACE_ID, "ollama/generator", "question", "answer"
            )
        )

    assert result is not None
    assert result.trace_id == TRACE_ID
    assert result.composite_score == 0.8
    assert len(stored_rows) == 1
    assert f"eval:result:{TRACE_ID}" in redis.store
    warnings = _langfuse_warnings(caplog)
    assert len(warnings) == 3  # one create_trace + composite + flagged criterion
    for warning in warnings:
        assert TRACE_ID in warning.getMessage()
        assert "ReadTimeout" in warning.getMessage()
        assert warning.exc_info is None
