"""Judge, client, quirks and the self-judging guard, without network."""

import asyncio
import json

import httpx
import pytest

import govllm
from govllm import (
    CRITERIA,
    ChatResponse,
    Judge,
    ModelQuirks,
    OpenAICompatible,
    SelfJudgingError,
    same_model,
    substitute_judge,
)

OK = json.dumps({"answers": {f"q{i}": True for i in range(1, 5)}, "reason": "fine"})


class ScriptedClient:
    """A ChatClient that returns scripted responses and records the calls."""

    def __init__(self, *responses: ChatResponse):
        self.responses = list(responses)
        self.calls: list[tuple[str, list, dict, float]] = []

    async def chat(self, model, messages, params, timeout):
        self.calls.append((model, [dict(m) for m in messages], dict(params), timeout))
        return self.responses.pop(0)


def ok(content):
    return ChatResponse(content, None, 5)


def fail(err="boom"):
    return ChatResponse(None, err, 5)


def run(coro):
    return asyncio.run(coro)


# ── quirks ───────────────────────────────────────────────────────────────────


def test_quirks_override_from_file(tmp_path):
    p = tmp_path / "q.json"
    p.write_text(json.dumps({"no_think_models": ["m"], "extended_token_models": [],
                             "large_ctx_models": [], "extended_max_tokens": 1,
                             "extended_num_ctx": 2}))
    q = ModelQuirks.from_file(p)
    assert q.checklist_params("m") == {"temperature": 0.0, "think": False}
    assert Judge("m", ScriptedClient(), quirks=q).quirks is q


def test_bare_ollama_name_matches():
    q = ModelQuirks.default()
    assert q.checklist_params("qwen3:1.7b") == q.checklist_params("ollama/qwen3:1.7b")
    assert q.score_params("gemma3:4b") == q.score_params("ollama/gemma3:4b")
    assert q.no_think_suffix("qwen3:1.7b") == " /no_think"


def test_temperature_is_zero_everywhere():
    q = ModelQuirks.default()
    for m in ("ollama/qwen3:1.7b", "ollama/gemma4:e4b", "ollama/ministral-3:8b"):
        assert q.score_params(m)["temperature"] == 0.0
        assert q.checklist_params(m)["temperature"] == 0.0
    assert q.warmup_params()["temperature"] == 0.0


# ── checklist ────────────────────────────────────────────────────────────────


def test_checklist_ok_with_fingerprint():
    client = ScriptedClient(ok(OK))
    j = Judge("ollama/ministral-3:8b", client, inference_server="ollama",
              inference_server_version="0.32.15", model_digest="sha256:abc", num_ctx=8192)
    r = run(j.checklist(CRITERIA["transparency"], "p", "r"))
    assert (r.status, r.attempts, r.reason) == ("ok", 1, "fine")
    fp = r.fingerprint
    assert (fp.inference_server_version, fp.model_digest, fp.temperature, fp.num_ctx) == (
        "0.32.15", "sha256:abc", 0.0, 8192)
    assert (fp.prompt_version, fp.parser_version, fp.govllm_version) == (
        "checklist@1", "parse@1", govllm.__version__)


def test_num_ctx_sent_in_request_wins():
    # lfm2.5 sends options.num_ctx in checklist mode
    model = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"
    r = run(Judge(model, ScriptedClient(ok(OK)), num_ctx=4096).checklist(
        CRITERIA["transparency"], "p", "r"))
    assert r.fingerprint.num_ctx == 8192


def test_checklist_retries_after_warmup_then_succeeds():
    client = ScriptedClient(fail(), ok("pong"), ok("no json"), ok("pong"), ok(OK))
    r = run(Judge("m", client).checklist(CRITERIA["data_privacy"], "p", "r"))
    assert (r.status, r.attempts) == ("ok", 3)
    # calls: checklist, warmup, checklist, warmup, checklist
    assert [c[3] for c in client.calls] == [600.0, 120.0, 600.0, 120.0, 600.0]


def test_checklist_call_error_is_recorded():
    client = ScriptedClient(fail("timeout"))
    r = run(Judge("m", client).checklist(CRITERIA["data_privacy"], "p", "r", max_retries=0))
    assert (r.status, r.answers, r.raw_response) == ("call_error", {}, "<call error: timeout>")


def test_checklist_json_error_keeps_raw():
    r = run(Judge("m", ScriptedClient(ok("I think it is fine"))).checklist(
        CRITERIA["data_privacy"], "p", "r", max_retries=0))
    assert (r.status, r.raw_response) == ("json_error", "I think it is fine")


def test_checklist_incomplete_is_parse_error():
    r = run(Judge("m", ScriptedClient(ok('{"answers": {"q1": true}}'))).checklist(
        CRITERIA["data_privacy"], "p", "r"))
    assert (r.status, r.answers) == ("parse_error", {"q1": True})


# ── score ────────────────────────────────────────────────────────────────────


def test_score_call_failure_excludes_every_criterion():
    r = run(Judge("m", ScriptedClient(fail())).score("q", "a", [CRITERIA["transparency"]]))
    assert r.scores == [] and r.error == "boom"
    assert r.excluded[0].reason == "judge call failed or returned no content"


def test_score_fingerprint():
    reply = json.dumps({"scores": {"transparency": {"score": 0.9, "flag": False, "reason": "x"}}})
    r = run(Judge("ollama/gemma3:4b", ScriptedClient(ok(reply))).score(
        "q", "a", [CRITERIA["transparency"]]))
    assert r.scores[0].score == 0.9
    assert (r.fingerprint.prompt_version, r.fingerprint.num_ctx) == ("score@1", 8192)


# ── self-judging guard ───────────────────────────────────────────────────────


def test_judge_refuses_its_own_answers():
    j = Judge("ollama/gemma3:4b", ScriptedClient())
    with pytest.raises(SelfJudgingError):
        run(j.score("q", "a", [CRITERIA["transparency"]], generator="gemma3:4b"))
    with pytest.raises(SelfJudgingError):
        run(j.checklist(CRITERIA["transparency"], "p", "r", generator="ollama/GEMMA3:4b"))
    assert j.client.calls == []  # refused before any request


def test_substitute_judge():
    assert same_model("ollama/Gemma3:4b", "gemma3:4b") and not same_model(None, "x")
    assert substitute_judge("a", "b", ["c"], "d") == "a"
    assert substitute_judge("a", "a", ["a", "c"], "d") == "c"
    assert substitute_judge("a", "a", ["a"], "d") == "d"
    assert substitute_judge("a", "a", ["a"], "a") is None
    assert substitute_judge("a", None, [], None) == "a"


# ── client ───────────────────────────────────────────────────────────────────


def test_client_reports_http_errors_without_raising():
    def handler(request):
        return httpx.Response(500, json={"error": "x"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await OpenAICompatible("http://s.invalid/v1", http_client=http).chat(
                "m", [{"role": "user", "content": "hi"}], {"temperature": 0.0}, 5)

    r = run(go())
    assert r.content is None and "500" in r.error


def test_client_without_key_sends_no_authorization():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await OpenAICompatible("http://s.invalid/v1/", http_client=http).chat(
                "m", [{"role": "user", "content": "hi"}], {}, 5)

    assert run(go()).content == "ok"
    assert "authorization" not in seen[0].headers
    assert str(seen[0].url) == "http://s.invalid/v1/chat/completions"


def test_checklist_with_prompt_uses_the_callers_message():
    two = json.dumps({"answers": {"q1": True, "q2": False}, "reason": "r"})
    client = ScriptedClient(ok(two))
    judge = Judge("ollama/m", client)
    r = run(judge.checklist_with_prompt("MY CHECKLIST", "scope_conformity", ["q1", "q2"],
                                        question_order="original"))
    assert r.status == "ok" and r.answers == {"q1": True, "q2": False}
    assert r.criterion_id == "scope_conformity"
    assert r.fingerprint.prompt_version is None
    _, messages, _, _ = client.calls[0]
    assert messages[1]["content"] == "MY CHECKLIST"
    assert messages[0]["content"] == govllm.prompts.CHECKLIST_SYSTEM_PROMPT
    with pytest.raises(SelfJudgingError):
        run(judge.checklist_with_prompt("x", "c", ["q1"], generator="m"))
