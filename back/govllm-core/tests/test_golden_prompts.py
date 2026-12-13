"""Golden: the library builds the prompts of the published runs, to the byte.

Reference: back/evaluation/tests/golden/fixtures/payloads.json (request bodies sent
by the application, PR #56). Checklist prompts are rebuilt from the corpus case,
the criterion and the question order; Arena-style score prompts from the case and
the criterion's score description. The runner-style score prompt needs use-case
inputs that live in the application; it is covered by the application's golden
tests once the application uses the library.
"""

import json

import pytest
from repo_paths import CORPUS, FIXTURES, needs_repo

from govllm import CRITERIA, prompts

pytestmark = needs_repo


def _payloads():
    if not (FIXTURES / "payloads.json").exists():
        return []
    return json.loads((FIXTURES / "payloads.json").read_text(encoding="utf-8"))["payloads"]


def _cases():
    return {c.get("id"): c for c in json.loads(CORPUS.read_text(encoding="utf-8"))["cases"]}


def _messages(entry):
    return json.loads(entry["request"]["body"])["messages"]


CHECKLIST = [p for p in _payloads() if p["path"] == "checklist"]
SCORE_ARENA = [p for p in _payloads() if p["id"].startswith("score_arena/")]


def test_sample_is_not_empty():
    assert len(CHECKLIST) == 60 and len(SCORE_ARENA) == 20


@pytest.mark.parametrize("entry", CHECKLIST, ids=[p["id"] for p in CHECKLIST])
def test_checklist_prompt_identical(entry):
    case = _cases()[entry["inputs"]["case_id"]]
    built = prompts.build_checklist_prompt(
        CRITERIA[entry["inputs"]["criterion"]], case["prompt"], case["response"],
        entry["inputs"]["question_order"],
    )
    assert built.encode("utf-8") == entry["prompt"].encode("utf-8")
    system, user = _messages(entry)
    assert system == {"role": "system", "content": prompts.CHECKLIST_SYSTEM_PROMPT}
    # the user message is the prompt, plus the model's /no_think suffix if it has one
    assert user["content"] in (built, built + " /no_think")


@pytest.mark.parametrize("entry", SCORE_ARENA, ids=[p["id"] for p in SCORE_ARENA])
def test_score_prompt_identical(entry):
    case = _cases()[entry["inputs"]["case_id"]]
    crits = [CRITERIA[c] for c in entry["inputs"]["criteria"]]
    built = prompts.build_judge_prompt(case["prompt"], case["response"], crits, None, "")
    assert built.encode("utf-8") == entry["prompt"].encode("utf-8")
    system, user = _messages(entry)
    assert system == {"role": "system", "content": prompts.build_system_prompt()}
    assert user["content"] in (built, built + " /no_think")


def test_checklist_prompt_by_id_needs_questions():
    with pytest.raises(ValueError):
        prompts.build_checklist_prompt("transparency", "p", "r")
    c = CRITERIA["transparency"]
    assert prompts.build_checklist_prompt(
        c.id, "p", "r", "permuted", questions=c.judge_texts
    ) == prompts.build_checklist_prompt(c, "p", "r", "permuted")


def test_unknown_order_rejected():
    with pytest.raises(ValueError):
        prompts.ordered_questions({"q1": "a"}, "shuffled")  # type: ignore[arg-type]
