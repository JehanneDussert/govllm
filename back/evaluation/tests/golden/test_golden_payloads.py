"""Golden: prompts and LiteLLM request bodies are identical to the byte.

Fixture: fixtures/payloads.json (make_fixtures.py payloads). A difference here means
the judges are no longer asked the same thing: a behaviour change, not a refactoring.
"""

import json

import pytest

from golden import capture

FIXTURE = capture.FIXTURES / "payloads.json"

pytestmark = pytest.mark.skipif(
    not capture.CORPUS.exists(),
    reason="needs docs/ground_truth/corpus.json (repository checkout, not the container)",
)


@pytest.fixture(scope="module")
def frozen():
    return {p["id"]: p for p in json.loads(FIXTURE.read_text(encoding="utf-8"))["payloads"]}


@pytest.fixture(scope="module")
def current():
    return {p["id"]: p for p in capture.capture_payloads()}


def test_same_sample(frozen, current):
    assert list(current) == list(frozen)


def test_sample_covers_paths_criteria_orders(frozen):
    paths = {p["path"] for p in frozen.values()}
    assert paths == {"checklist", "score", "warmup"}
    checklist = [p for p in frozen.values() if p["path"] == "checklist"]
    assert {p["inputs"]["criterion"] for p in checklist} == set(capture.GT_CRITERIA)
    assert {p["inputs"]["question_order"] for p in checklist} == set(capture.ORDERS)
    score_crits = {c for p in frozen.values() if p["path"] == "score" for c in p["inputs"]["criteria"]}
    assert score_crits == set(capture.GT_CRITERIA)
    assert {p["judge_model"] for p in frozen.values()} == set(capture.SAMPLE_JUDGES)


@pytest.mark.parametrize("entry_id", [p["id"] for p in json.loads(FIXTURE.read_text(encoding="utf-8"))["payloads"]])
def test_payload_identical(entry_id, frozen, current):
    f, c = frozen[entry_id], current[entry_id]
    assert c["prompt"] == f["prompt"], "prompt changed"
    assert c["request"]["body"].encode("utf-8") == f["request"]["body"].encode("utf-8"), "request body changed"
    assert c["request"] == f["request"]
    assert c["stack"] == f["stack"]
