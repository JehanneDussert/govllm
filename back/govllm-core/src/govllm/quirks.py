"""Judge-model-specific request parameters ("quirks"), as data.

The defaults ship with the package (govllm/data/model_quirks.json, read with
importlib.resources) and are the parameters of the published runs. Override them
with ModelQuirks.from_file(path), or build a ModelQuirks directly.

Every call is made at temperature 0. The other parameters depend on the model:
- no_think_models: " /no_think" appended to the user message; in checklist mode
  think=false and no max_tokens;
- extended_token_models: a larger max_tokens and options.num_ctx;
- large_ctx_models: options.num_ctx in score mode only (in checklist mode the
  context comes from the server configuration; see "_checklist_mode" in the JSON).

Model ids are matched as sent to the server ("ollama/qwen3:1.7b" through LiteLLM);
a bare Ollama name ("qwen3:1.7b") also matches its "ollama/" form.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

TEMPERATURE = 0.0

_OLLAMA_PREFIX = "ollama/"


def _in(model: str, ids: frozenset[str]) -> bool:
    return model in ids or (
        not model.startswith(_OLLAMA_PREFIX) and _OLLAMA_PREFIX + model in ids
    )


@dataclass(frozen=True)
class ModelQuirks:
    """Judge-model-specific request parameters."""

    no_think_models: frozenset[str]
    extended_token_models: frozenset[str]
    large_ctx_models: frozenset[str]
    extended_max_tokens: int
    extended_num_ctx: int

    @classmethod
    def from_dict(cls, q: dict[str, Any]) -> ModelQuirks:
        return cls(
            no_think_models=frozenset(q["no_think_models"]),
            extended_token_models=frozenset(q["extended_token_models"]),
            large_ctx_models=frozenset(q["large_ctx_models"]),
            extended_max_tokens=int(q["extended_max_tokens"]),
            extended_num_ctx=int(q["extended_num_ctx"]),
        )

    @classmethod
    def from_file(cls, path: str | Path) -> ModelQuirks:
        """Quirks from a JSON file with the keys of the packaged one."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def default(cls) -> ModelQuirks:
        """The quirks shipped with govllm (those of the published runs)."""
        text = files("govllm").joinpath("data/model_quirks.json").read_text(encoding="utf-8")
        return cls.from_dict(json.loads(text))

    def no_think_suffix(self, judge_model: str) -> str:
        # /no_think must be appended to the USER message so Ollama's chat template
        # picks it up as a directive and disables thinking mode at the template level.
        # Placing it in the system prompt has no effect on Qwen3's thinking toggle.
        return " /no_think" if _in(judge_model, self.no_think_models) else ""

    def score_params(self, judge_model: str) -> dict[str, Any]:
        """Request parameters of a score-mode call (key order is kept in the body)."""
        return {
            "temperature": TEMPERATURE,
            "max_tokens": (
                self.extended_max_tokens
                if _in(judge_model, self.extended_token_models)
                else 2048
            ),
            **(
                {"options": {"num_ctx": self.extended_num_ctx}}
                if _in(judge_model, self.large_ctx_models)
                else {}
            ),
        }

    def checklist_params(self, judge_model: str) -> dict[str, Any]:
        """Request parameters of a checklist-mode call.

        qwen3 ignores /no_think and enters thinking mode without think=False,
        generating thousands of <think> tokens; max_tokens through LiteLLM returned
        empty content for qwen3. Use think=False instead. No options.num_ctx for
        large_ctx_models here, on purpose: the published runs took the context from
        the server configuration (8192 in the project's LiteLLM configuration).
        """
        params: dict[str, Any] = {"temperature": TEMPERATURE}
        if _in(judge_model, self.no_think_models):
            params["think"] = False
        elif _in(judge_model, self.extended_token_models):
            params["max_tokens"] = self.extended_max_tokens
            params["options"] = {"num_ctx": self.extended_num_ctx}
        else:
            params["max_tokens"] = 400
        return params

    @staticmethod
    def warmup_params() -> dict[str, Any]:
        """Parameters of the warm-up ping that loads a model before a retry."""
        return {"max_tokens": 5, "temperature": TEMPERATURE}
