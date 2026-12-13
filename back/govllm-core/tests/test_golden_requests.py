"""Golden: a Judge sends the requests of the published runs, to the byte.

Reference: back/evaluation/tests/golden/fixtures/payloads.json (PR #56). A Judge on
an OpenAICompatible client whose httpx client runs on a MockTransport (no network)
sends each sampled request; URL path, method, per-request timeout, authorization and
body bytes are compared, and the result fingerprint with the request-derived stack
fields of the fixture. Runner-style score requests need use-case inputs held by the
application: covered by the application's golden tests once it uses the library.
"""

import asyncio
import json

import httpx
import pytest
from repo_paths import CORPUS, FIXTURES, needs_repo

from govllm import CRITERIA, Judge, OpenAICompatible

pytestmark = needs_repo

BASE_URL = "http://litellm.invalid"  # as in the fixtures (tests/golden/capture.py)
API_KEY = "unit-test-key"
CHECKLIST_REPLY = json.dumps(
    {"answers": {"q1": True, "q2": True, "q3": True, "q4": True}, "reason": "stub"})


def _payloads():
    p = FIXTURES / "payloads.json"
    return json.loads(p.read_text(encoding="utf-8"))["payloads"] if p.exists() else []


ENTRIES = [p for p in _payloads() if p["path"] in ("checklist", "warmup")
           or p["id"].startswith("score_arena/")]


def _cases():
    return {c.get("id"): c for c in json.loads(CORPUS.read_text(encoding="utf-8"))["cases"]}


def _send(judge_model, reply, call):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            judge = Judge(judge_model, OpenAICompatible(BASE_URL, API_KEY, http_client=http))
            return await call(judge)

    result = asyncio.run(run())
    assert len(captured) == 1
    return captured[0], result


def test_sample_size():
    assert len(ENTRIES) == 60 + 20 + 4


@pytest.mark.parametrize("entry", ENTRIES, ids=[p["id"] for p in ENTRIES])
def test_request_identical(entry):
    model, inputs = entry["judge_model"], entry["inputs"]
    if entry["path"] == "checklist":
        case = _cases()[inputs["case_id"]]
        req, res = _send(model, CHECKLIST_REPLY, lambda j: j.checklist(
            CRITERIA[inputs["criterion"]], case["prompt"], case["response"],
            inputs["question_order"]))
        assert res.status == "ok"
    elif entry["path"] == "score":
        case = _cases()[inputs["case_id"]]
        cid = inputs["criteria"][0]
        reply = json.dumps({"scores": {cid: {"score": 0.5, "flag": False, "reason": "stub"}}})
        req, res = _send(model, reply, lambda j: j.score(
            case["prompt"], case["response"], [CRITERIA[cid]]))
        assert [s.criterion_id for s in res.scores] == [cid]
    else:
        req, res = _send(model, "pong", lambda j: j.warmup())
        assert res is True

    want = entry["request"]
    assert req.method == want["method"]
    assert req.url.path == want["url_path"]
    assert req.extensions["timeout"]["read"] == want["timeout"]
    assert req.headers["authorization"] == f"Bearer {API_KEY}"
    assert req.headers["content-type"] == "application/json"
    assert req.content == want["body"].encode("utf-8")

    if entry["path"] != "warmup":
        fp, stack = res.fingerprint, entry["stack"]
        assert (fp.model, fp.temperature, fp.num_ctx, fp.prompt_sha256) == (
            stack["model"], stack["temperature"], stack["num_ctx"], stack["prompt_sha256"])
