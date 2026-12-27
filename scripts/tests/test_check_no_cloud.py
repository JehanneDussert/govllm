# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Decision rule of scripts/isolated_stack/check_no_cloud.py (no Docker, no model)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated_stack"))
import check_no_cloud as c  # noqa: E402

OTHER, VARIABLE = "ollama/granite4", c.VARIABLE_JUDGE


def answers(raw="same", violations=(), status="ok"):
    """Ten cases; `violations`: the ones whose q1 verdict is changed."""
    return {str(i): (status, raw, {"q1": i not in violations, "q2": True}) for i in range(10)}


A = answers()


@pytest.mark.parametrize("before, no_cloud, after, expected", [
    (A, A, A, "identical"),
    (A, answers(raw="other"), A, "different"),
    (A, A, answers(raw="other"), "different"),  # not repeatable after all: refused too
    (*[answers(status="call_error")] * 3, "failed call"),  # a repeated failure proves nothing
    (A, {"1": A["1"]}, A, "incomplete"),
    ({}, {}, {}, "incomplete"),
])
def test_repeatable_judges_must_give_identical_raw_answers(before, no_cloud, after, expected):
    assert c.outcome(OTHER, before, no_cloud, after, limit=2) == expected


@pytest.mark.parametrize("no_cloud, after, expected", [
    (answers(raw="other"), answers(raw="third"), "within usual variation"),  # text not compared
    (answers(violations=(0, 1)), A, "within usual variation"),
    (answers(violations=(0, 1, 2)), A, "beyond usual variation"),
    # compared with both passes without the variable: 1 case from before, 3 from after
    (answers(violations=(0,)), answers(violations=(1, 2)), "beyond usual variation"),
    (answers(status="empty"), A, "failed call"),
])
def test_ministral_is_compared_on_verdicts_with_a_fixed_limit(no_cloud, after, expected):
    assert c.outcome(VARIABLE, A, no_cloud, after, limit=2) == expected


def decide(judges=None, **no_cloud):
    judges = judges or c.default_judges()
    results = {f"{p}|{j}": A for p in c.PASSES for j in judges}
    results |= {f"no_cloud|{j}": v for j, v in no_cloud.items()}
    return c.report(results, judges, "0.32.15", 2)


def test_decision():
    assert "**Decision:** adopt" in decide()
    assert "**Decision:** adopt" in decide(**{VARIABLE: answers(violations=(0, 1))})
    assert "**Decision:** do not adopt" in decide(**{VARIABLE: answers(violations=(0, 1, 2))})
    assert "**Decision:** do not adopt" in decide(**{OTHER: answers(raw="other")})
    assert "**Decision:** do not adopt" in decide(judges=[OTHER])  # the 7 others were not run
    assert "coarse check" in decide()


def test_the_judges_and_the_variable_one_match_the_test_retest():
    analysis = json.loads((c.ROOT / "docs/ground_truth/analysis/test_retest.json").read_text(encoding="utf-8"))
    per_judge = analysis["protocol"]["per_judge"]
    assert len(c.default_judges()) == len(per_judge) == 8
    assert [j for j, v in per_judge.items() if not v["five_runs_identical"]] == [VARIABLE.removeprefix("ollama/")]
