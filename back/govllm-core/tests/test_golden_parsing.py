"""Golden: the library parses judge outputs as the published runs stored them.

- raw_checklist_outputs.json: real outputs stored in groundtruth_results, with the
  answers / status / parse_fallback / reason stored at run time;
- constructed_outputs.json: constructed shapes (positional list, flattened score
  JSON, invalid flags...), frozen behaviour of the application.
The application's Arena path truncates the score reason to 200 characters when it
stores it; no constructed reason is that long, so the comparison is direct.
"""

import json

import pytest
from repo_paths import FIXTURES, needs_repo

from govllm.parsing import parse_checklist_output, parse_score_output

pytestmark = needs_repo


def _load(name):
    p = FIXTURES / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


RAW = (_load("raw_checklist_outputs.json") or {"outputs": []})["outputs"]
CONSTRUCTED = _load("constructed_outputs.json") or {"checklist": [], "score": []}


def _now(raw, qids):
    p = parse_checklist_output(raw, qids)
    return {"answers": p.answers, "status": p.status,
            "parse_fallback": p.parse_fallback, "reason": p.reason}


def test_sample_covers_every_status():
    assert {o["stored"]["status"] for o in RAW} == {"ok", "parse_error", "json_error"}


@pytest.mark.parametrize("out", RAW, ids=[o["id"] for o in RAW])
def test_stored_checklist_output(out):
    assert _now(out["raw_response"], out["expected_qids"]) == out["stored"]


@pytest.mark.parametrize("out", CONSTRUCTED["checklist"], ids=[o["id"] for o in CONSTRUCTED["checklist"]])
def test_constructed_checklist_output(out):
    assert _now(out["raw_response"], out["expected_qids"]) == out["expected"]


@pytest.mark.parametrize("out", CONSTRUCTED["score"], ids=[o["id"] for o in CONSTRUCTED["score"]])
def test_constructed_score_output(out):
    p = parse_score_output(out["raw_response"], out["criteria"])
    assert {"scores": [s.model_dump() for s in p.scores],
            "excluded": [e.model_dump() for e in p.excluded]} == out["expected"]
