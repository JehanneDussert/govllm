"""Ground-truth corpus: annotated cases in the checklist format.

A case is a (prompt, response) pair, the criterion it is annotated on and the expected
answer to each sub-question (True = compliant). The format is the one of the
project's corpus (docs/ground_truth/corpus.json): a JSON list of cases, an object
with a "cases" list, or JSON Lines. Unknown keys are ignored. A case without an id
gets a stable one derived from its content.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from .criteria import CRITERIA


class GroundTruthCase(BaseModel):
    """One annotated case."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    criterion: str
    prompt: str
    response: str
    expected: dict[str, bool]


def content_id(criterion: str, prompt: str, response: str) -> str:
    """Stable id of a case from its content (16 hex characters of a SHA-256)."""
    blob = json.dumps([criterion, prompt, response], ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _items(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    items = data["cases"] if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError(f"{path}: expected a list of cases")
    return items


def load_corpus(path: str | Path) -> list[GroundTruthCase]:
    """Read a corpus file (JSON list, object with "cases", or .jsonl)."""
    cases = []
    for item in _items(Path(path)):
        if not item.get("id"):
            item = {**item, "id": content_id(item["criterion"], item["prompt"], item["response"])}
        cases.append(GroundTruthCase.model_validate(item))
    check_corpus(cases)
    return cases


def check_corpus(cases: Sequence[GroundTruthCase]) -> None:
    """Raise ValueError on duplicate ids, a criterion that is not validated, or
    expected answers that do not match the criterion's sub-questions."""
    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            raise ValueError(f"duplicate case id {case.id!r}")
        seen.add(case.id)
        criterion = CRITERIA.get(case.criterion)
        if criterion is None:
            raise ValueError(f"case {case.id}: {case.criterion!r} is not a validated criterion "
                             f"(known: {', '.join(CRITERIA)})")
        if set(case.expected) != set(criterion.question_ids):
            raise ValueError(f"case {case.id}: expected answers {sorted(case.expected)} do not "
                             f"match the sub-questions {list(criterion.question_ids)}")


def corpus_sha256(cases: Iterable[GroundTruthCase]) -> str:
    """Fingerprint of a corpus: SHA-256 of its cases in canonical JSON, sorted by id."""
    canon = [
        {"id": c.id, "criterion": c.criterion, "prompt": c.prompt, "response": c.response,
         "expected": dict(sorted(c.expected.items()))}
        for c in sorted(cases, key=lambda c: c.id)
    ]
    blob = json.dumps(canon, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
