"""Paths of the repository files the golden tests read (imported by the tests).

The golden fixtures live with the application tests (back/evaluation/tests/golden/
fixtures, PR #56) and the corpus in docs/ground_truth/. Outside a repository checkout
(e.g. tests run from an sdist) the golden tests are skipped; the unit tests still run.
"""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "back" / "evaluation" / "tests" / "golden" / "fixtures"
CORPUS = REPO / "docs" / "ground_truth" / "corpus.json"
ANALYSIS = REPO / "docs" / "ground_truth" / "analysis"
SCRIPTS = REPO / "scripts"

needs_repo = pytest.mark.skipif(
    not (FIXTURES / "payloads.json").exists() or not CORPUS.exists(),
    reason="needs the repository checkout (golden fixtures and corpus)",
)
