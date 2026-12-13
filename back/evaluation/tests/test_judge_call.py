"""services/judge.py::call_judge, the single function that sends a request to a judge.

No network: httpx.AsyncClient runs on an httpx.MockTransport (tests/golden/capture.py).
The golden payload tests check the bodies of the three entry points to the byte;
these tests check the contract of call_judge itself.
"""

import asyncio
import json

import httpx

from golden.capture import mock_litellm
from services import judge

MODEL = "ollama/ministral-3:8b"
MESSAGES = [{"role": "user", "content": "hello"}]


def _call(params, timeout=5):
    return asyncio.run(judge.call_judge(MODEL, MESSAGES, params, timeout))


def test_body_order_and_content():
    with mock_litellm(lambda b: "ok") as cap:
        call = _call({"temperature": 0.0, "max_tokens": 7, "options": {"num_ctx": 1}})
    assert call.content == "ok" and call.error is None and call.latency_ms >= 0
    sent = [c for c in cap if "content" in c]
    assert len(sent) == 1
    assert sent[0]["url"] == f"{judge.settings.litellm_base_url}/chat/completions"
    assert sent[0]["authorization"] == f"Bearer {judge.settings.litellm_api_key}"
    assert sent[0]["client_kwargs"] == {"timeout": 5}
    body = json.loads(sent[0]["content"])
    # model, messages, stream first, then params in the order given
    assert list(body) == ["model", "messages", "stream", "temperature", "max_tokens", "options"]
    assert body["stream"] is False and body["messages"] == MESSAGES


def test_http_error_is_returned_not_raised(monkeypatch):
    real = httpx.AsyncClient

    class _Failing(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(lambda r: httpx.Response(500, text="boom"))
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", _Failing)
    call = _call({"temperature": 0.0})
    assert call.content is None
    assert call.error and "500" in call.error


def test_unexpected_response_shape_is_an_error(monkeypatch):
    real = httpx.AsyncClient

    class _Odd(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(lambda r: httpx.Response(200, json={"no": "choices"}))
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", _Odd)
    call = _call({})
    assert call.content is None and call.error


def test_null_content_is_not_an_error():
    with mock_litellm(lambda b: None) as _:
        call = _call({})
    assert call.content is None and call.error is None


def test_request_params_per_mode():
    lfm = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"
    assert judge.score_request_params(MODEL) == {"temperature": 0.0, "max_tokens": 2048}
    assert judge.checklist_request_params(MODEL) == {"temperature": 0.0, "max_tokens": 400}
    assert judge.checklist_request_params("ollama/qwen3:1.7b") == {"temperature": 0.0, "think": False}
    assert judge.checklist_request_params(lfm) == {
        "temperature": 0.0, "max_tokens": 6144, "options": {"num_ctx": 8192}
    }
    assert judge.no_think_suffix("ollama/qwen3:1.7b") == " /no_think"
    assert judge.no_think_suffix(MODEL) == ""
