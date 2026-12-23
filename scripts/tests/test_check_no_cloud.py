# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Decision rule of scripts/isolated_stack/check_no_cloud.py (no Docker, no model)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated_stack"))
import check_no_cloud as c  # noqa: E402

A = {"1": ("ok", "x"), "2": ("ok", "y")}
B = {"1": ("ok", "x"), "2": ("ok", "z")}
FAILED = {"1": ("ok", "x"), "2": ("call_error", None)}


@pytest.mark.parametrize("before, no_cloud, after, expected", [
    (A, A, A, "identical"),
    (A, B, A, "changed"),
    (A, A, B, "inconclusive"),  # the judge varies without the variable
    (A, B, B, "inconclusive"),
    (FAILED, FAILED, FAILED, "inconclusive"),  # a failure repeated three times proves nothing
    (A, {"1": ("ok", "x")}, A, "inconclusive"),  # a case is missing
    ({}, {}, {}, "inconclusive"),
])
def test_verdict(before, no_cloud, after, expected):
    assert c.verdict(before, no_cloud, after) == expected


@pytest.mark.parametrize("second, adopted", [(A, True), (B, False)])
def test_one_judge_that_changes_is_enough_to_refuse(second, adopted):
    results = {f"{p}|{j}": A for p in c.PASSES for j in ("j1", "j2")} | {"no_cloud|j2": second}
    text = c.report(results, ["j1", "j2"], {"ollama_version": "0.32.15"})
    assert ("Decision:** adopt" in text) is adopted


def test_the_eight_judges_by_default():
    assert len(c.default_judges()) == 8
