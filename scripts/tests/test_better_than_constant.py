# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Rule of test_retest.py for "better than the constant judge": Holm decides, Bonferroni
only flags a borderline decision."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_retest import decide  # noqa: E402


@pytest.mark.parametrize("estimate, p_holm, low, better, borderline", [
    (0.30, 0.001, 0.15, True, False),   # both corrections agree
    (0.17, 0.039, -0.007, True, True),  # they disagree: Holm decides, flagged
    (0.17, 0.049, 0.0, True, True),     # the interval only touches 0
    (0.10, 0.05, -0.02, False, False),  # not below alpha: not better, so not borderline
    (-0.30, 0.001, -0.45, False, False),  # significantly worse is not better
    (0.0, 1.0, 0.0, False, False),
])
def test_holm_decides_and_bonferroni_flags(estimate, p_holm, low, better, borderline):
    comparison = {"estimate": estimate, "p_holm": p_holm, "ci_bonferroni": [low, 0.5]}
    decide({"judge": comparison})
    assert (comparison["better_than_constant"], comparison["borderline"]) == (better, borderline)
