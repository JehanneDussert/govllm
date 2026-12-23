"""The corpus files hold no UTF-8 text decoded as Windows-1252 ("Ã©" for "é").

docs/ground_truth/corpus.json was committed damaged on 2026-05-19 and repaired in December
2026 (docs/ground_truth/corpus_encoding_2026-12.md). The detector itself is tested in
test_groundtruth_seed.py.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from mojibake import damaged_fields  # noqa: E402

from golden import capture

GROUND_TRUTH = capture.REPO / "docs" / "ground_truth"
FILES = sorted(GROUND_TRUTH.rglob("*.json")) + sorted(capture.FIXTURES.glob("*.json"))

pytestmark = pytest.mark.skipif(not capture.CORPUS.exists(), reason="needs the repository checkout")


def test_the_two_repaired_files_are_checked():
    assert {capture.CORPUS, capture.FIXTURES / "payloads.json"} <= set(FILES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_damaged_text(path):
    damaged = damaged_fields(json.loads(path.read_text(encoding="utf-8")))
    assert not damaged, f"{len(damaged)} field(s), e.g. {list(damaged.items())[:3]}"
