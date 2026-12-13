"""services/judge.py::call_judge, the single function that sends a request to a judge.

No network: the engine's injected client runs on an httpx.MockTransport
(tests/golden/capture.py). The golden payload tests check the bodies of the three
entry points to the byte; these tests check the contract of call_judge itself, and
that the engine reads no settings at import time.
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from golden.capture import API_KEY, BASE_URL, mock_litellm
from services import judge

MODEL = "ollama/ministral-3:8b"
MESSAGES = [{"role": "user", "content": "hello"}]


def _call(params, timeout=5):
    return asyncio.run(judge.call_judge(MODEL, MESSAGES, params, timeout))


def test_body_order_and_content():
    with mock_litellm(lambda b: "ok") as cap:
        call = _call({"temperature": 0.0, "max_tokens": 7, "options": {"num_ctx": 1}})
    assert call.content == "ok" and call.error is None and call.latency_ms >= 0
    sent = cap
    assert len(sent) == 1
    assert sent[0]["url"] == f"{BASE_URL}/chat/completions"
    assert sent[0]["authorization"] == f"Bearer {API_KEY}"
    assert sent[0]["timeout"] == 5
    body = json.loads(sent[0]["content"])
    # model, messages, stream first, then params in the order given
    assert list(body) == ["model", "messages", "stream", "temperature", "max_tokens", "options"]
    assert body["stream"] is False and body["messages"] == MESSAGES


def _engine_on(handler):
    return judge.JudgeEngine(
        base_url=BASE_URL, api_key=API_KEY,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def _call_with(engine, params):
    return asyncio.run(engine.call(MODEL, MESSAGES, params, 5))


def test_http_error_is_returned_not_raised():
    call = _call_with(_engine_on(lambda r: httpx.Response(500, text="boom")), {"temperature": 0.0})
    assert call.content is None
    assert call.error and "500" in call.error


def test_unexpected_response_shape_is_an_error():
    call = _call_with(_engine_on(lambda r: httpx.Response(200, json={"no": "choices"})), {})
    assert call.content is None and call.error


def test_null_content_is_not_an_error():
    with mock_litellm(lambda b: None) as _:
        call = _call({})
    assert call.content is None and call.error is None


def test_request_params_per_mode():
    lfm = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"
    q = judge.ModelQuirks.from_file()
    assert q.score_params(MODEL) == {"temperature": 0.0, "max_tokens": 2048}
    assert q.checklist_params(MODEL) == {"temperature": 0.0, "max_tokens": 400}
    assert q.checklist_params("ollama/qwen3:1.7b") == {"temperature": 0.0, "think": False}
    assert q.checklist_params(lfm) == {
        "temperature": 0.0, "max_tokens": 6144, "options": {"num_ctx": 8192}
    }
    assert q.no_think_suffix("ollama/qwen3:1.7b") == " /no_think"
    assert q.no_think_suffix(MODEL) == ""


def test_module_functions_use_the_installed_engine():
    with mock_litellm(lambda b: "ok"):
        assert judge.get_engine().base_url == BASE_URL
        assert judge.score_request_params(MODEL) == {"temperature": 0.0, "max_tokens": 2048}


def test_no_engine_configured_is_an_explicit_error():
    previous = judge.configure_engine(None)
    try:
        with pytest.raises(RuntimeError, match="configure_engine"):
            judge.get_engine()
    finally:
        judge.configure_engine(previous)


def test_engine_modules_import_without_settings():
    """services.judge reads no setting at import: it imports with none of the 10
    EvaluationSettings variables set (conftest placeholders removed)."""
    env = {k: v for k, v in os.environ.items() if k not in {
        "LITELLM_BASE_URL", "LITELLM_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
        "LANGFUSE_HOST", "REDIS_URL", "ARENA_DB_URL", "BENCHMARK_MODELS",
        "EVAL_INTERVAL_SECONDS", "ALLOWED_ORIGINS"}}
    root = Path(__file__).resolve().parents[1]
    code = (
        "import shared.config as c\n"
        "def boom(*a, **k): raise AssertionError('settings read at import')\n"
        "c.get_evaluation_settings = boom\n"
        "import services.judge\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=root, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
