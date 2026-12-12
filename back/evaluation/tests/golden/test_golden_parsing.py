"""Golden: parsing of judge outputs is unchanged.

- fixtures/raw_checklist_outputs.json: real outputs stored in groundtruth_results, with
  the answers / status / parse_fallback / reason stored at run time. The current
  checklist path must return exactly what was stored.
- fixtures/constructed_outputs.json: constructed shapes with no stored raw output
  (score mode, positional list). Frozen current behaviour.
"""

import json

import pytest

from golden import capture

RAW = json.loads((capture.FIXTURES / "raw_checklist_outputs.json").read_text(encoding="utf-8"))["outputs"]
CONSTRUCTED = json.loads((capture.FIXTURES / "constructed_outputs.json").read_text(encoding="utf-8"))
LFM = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"


def test_raw_sample_covers_lfm_deviant_formats():
    lfm_tags = {t for o in RAW if o["judge_model"] == LFM for t in o["why"]}
    # observed in the database: unclosed <think> (json_error), closed <think> before
    # the JSON, q1..qN at the top level
    assert {"think_unclosed", "think_closed", "fallback_top_level_keys"} <= lfm_tags
    # not observed in the database: positional list -> constructed fixture
    assert any(o["id"] == "positional_list" for o in CONSTRUCTED["checklist"])
    # lfm2.5 flattened JSON in production (score mode): no raw output is stored
    assert any(o["id"] == "lfm_flattened_production" for o in CONSTRUCTED["score"])


@pytest.mark.parametrize("out", RAW, ids=[o["id"] for o in RAW])
def test_stored_checklist_output_parses_as_stored(out):
    call = capture.replay_checklist(out["raw_response"], out["judge_model"], out["expected_qids"])
    now = {"answers": call.answers, "status": call.status,
           "parse_fallback": call.parse_fallback, "reason": call.reason}
    assert now == out["stored"]
    assert call.raw_response == out["raw_response"]


@pytest.mark.parametrize("out", CONSTRUCTED["checklist"], ids=[o["id"] for o in CONSTRUCTED["checklist"]])
def test_constructed_checklist_output(out):
    call = capture.replay_checklist(out["raw_response"], CONSTRUCTED["judge_model"], out["expected_qids"])
    now = {"answers": call.answers, "status": call.status,
           "parse_fallback": call.parse_fallback, "reason": call.reason}
    assert now == out["expected"]


@pytest.mark.parametrize("out", CONSTRUCTED["score"], ids=[o["id"] for o in CONSTRUCTED["score"]])
def test_constructed_score_output(out):
    assert capture.replay_score(out["raw_response"], CONSTRUCTED["judge_model"], out["criteria"]) == out["expected"]
