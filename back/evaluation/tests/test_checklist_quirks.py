"""Checklist-mode request parameters: a documented choice, frozen (#57).

Checklist mode applies only no_think_models and extended_token_models
(ModelQuirks.checklist_params):
- no_think_models (qwen3): think=false and no max_tokens (max_tokens through LiteLLM
  returned empty content for qwen3, 73426bf);
- large_ctx_models: no options.num_ctx in the request; the context comes from
  num_ctx: 8192 in infra/litellm_config.yaml, which LiteLLM forwards to Ollama
  (isolated stack, 2026-12-13: context_length 8192 for qwen3:1.7b and phi4-mini
  checklist calls, 4096 for a direct Ollama call without num_ctx).
The test-retest figures rest on these payloads (golden: fixtures/payloads.json).
If this test fails, the choice changed: see "_checklist_mode" in model_quirks.json.
"""

import json
import re
from pathlib import Path

from services.judge import QUIRKS_PATH, ModelQuirks

REPO = Path(__file__).resolve().parents[3]
LITELLM_CONFIG = REPO / "infra" / "litellm_config.yaml"
Q = ModelQuirks.from_file()


def _litellm_num_ctx() -> dict[str, int | None]:
    """model_name -> num_ctx of its litellm_params (None if absent). Line-based: the
    file is a flat model_list, no YAML library needed."""
    out: dict[str, int | None] = {}
    current = None
    for line in LITELLM_CONFIG.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"\s*-\s*model_name:\s*(\S+)", line):
            current = m.group(1)
            out[current] = None
        elif current and (m := re.match(r"\s+num_ctx:\s*(\d+)", line)):
            out[current] = int(m.group(1))
    return out


def test_no_think_models_send_think_false_and_no_max_tokens():
    for m in Q.no_think_models:
        assert Q.checklist_params(m) == {"temperature": 0.0, "think": False}, m


def test_large_ctx_models_send_no_num_ctx_in_checklist_mode():
    for m in Q.large_ctx_models - Q.extended_token_models:
        assert "options" not in Q.checklist_params(m), m


def test_extended_token_models_keep_their_num_ctx():
    for m in Q.extended_token_models:
        assert Q.checklist_params(m)["options"] == {"num_ctx": Q.extended_num_ctx}, m


def test_litellm_sets_the_context_checklist_mode_relies_on():
    """The choice holds only while LiteLLM gives every such judge num_ctx 8192."""
    ctx = _litellm_num_ctx()
    registered = [m for m in sorted(Q.large_ctx_models | Q.no_think_models) if m in ctx]
    assert "ollama/qwen3:1.7b" in registered and "ollama/phi4-mini" in registered
    for m in registered:
        assert ctx[m] == 8192, (m, ctx[m])


def test_choice_documented_in_model_quirks():
    note = json.loads(QUIRKS_PATH.read_text(encoding="utf-8"))["_checklist_mode"]
    assert "#57" in note and "litellm_config.yaml" in note and "test-retest" in note
