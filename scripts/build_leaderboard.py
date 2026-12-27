# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Write space/data/leaderboard.json, the only source of the figures of the leaderboard page.

Read from the repository, nothing typed by hand:
- first eight judges: docs/ground_truth/analysis/test_retest.json;
- judges tested later: the answers and identity cards of
  docs/ground_truth/candidates_2026-12/;
- "better than always compliant": one Holm family over every judge of the page (rule adopted
  on 26 December 2026, docs/ground_truth/README.md). test_retest.json keeps its family of 8,
  so a judge can be borderline here and not there;
- verdicts per criterion: identity cards rebuilt by the govllm library from the stored
  test-retest answers (database export back/evaluation/tests/golden/fixtures/gt_all.csv.gz);
- corpus: docs/ground_truth/corpus.json and corpus_meta.json;
- judges' names and release dates: docs/benchmark/models.json.

All the judges are in one list, sorted by agreement. It is not a ranking: no rank is written.
scripts/plot_leaderboard.py draws the image of the README from the same file.

To add a judge: add it to models.json (with "released" and "released_source"),
refresh the export and test_retest.json with its runs, then run this script again. A judge that
was not tuned on the cases like the first eight goes to "tested_later" instead. The script stops if the
sources do not hold the same judges, or if a release date is missing.

Run from the repository root (one to two minutes):
    uv run --no-project --with ./back/govllm-core python scripts/build_leaderboard.py
"""

import csv
import gzip
import io
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import model_registry as registry  # noqa: E402
import test_retest  # noqa: E402

from govllm import (  # noqa: E402
    ChecklistResult,
    GroundTruthCase,
    JudgeCard,
    StackFingerprint,
    build_card,
)

GROUND_TRUTH = ROOT / "docs" / "ground_truth"
TEST_RETEST = GROUND_TRUTH / "analysis" / "test_retest.json"
CORPUS = GROUND_TRUTH / "corpus.json"
CORPUS_META = GROUND_TRUTH / "corpus_meta.json"
ANSWERS = ROOT / "back" / "evaluation" / "tests" / "golden" / "fixtures" / "gt_all.csv.gz"
LATER = GROUND_TRUTH / "candidates_2026-12"
LATER_ANSWERS = LATER / "candidates_answers.csv.gz"
LATER_PAGE = "https://github.com/JehanneDussert/govllm/blob/main/docs/ground_truth/candidates_2026-12.md"
OUT = ROOT / "space" / "data" / "leaderboard.json"
CI_LEVEL = 95  # level of the "ci95" fields of test_retest.json
BOOTSTRAP = 10000  # as in test_retest.json
RUN_PREFIX = "retest-"  # the repeated runs; the other runs of the export are not used


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(path: Path) -> list[dict]:
    text = gzip.decompress(path.read_bytes()).decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def identity_cards(annotators: int) -> dict:
    """One identity card per judge label, from the repeated runs of the export."""
    cases: dict[str, GroundTruthCase] = {}
    results: dict[str, dict[str, list[ChecklistResult]]] = {}
    for r in _rows(ANSWERS):
        cases[r["case_id"]] = GroundTruthCase(
            id=r["case_id"], criterion=r["criterion"], prompt="", response="",
            expected=json.loads(r["expected"]))
        if not r["run_label"].startswith(RUN_PREFIX):
            continue
        ok = r["status"] == "ok"
        results.setdefault(r["judge_model"], {}).setdefault(r["case_id"], []).append(
            ChecklistResult(
                judge_model=r["judge_model"], criterion_id=r["criterion"],
                question_order=r["question_order"],
                answers=json.loads(r["answers"]) if ok else {}, status=r["status"],
                latency_ms=0, attempts=1,
                fingerprint=StackFingerprint(model=r["judge_model"],
                                             model_digest=r["model_digest"] or None)))
    return {registry.label(registry.slug_of(judge)):
            build_card(judge, list(cases.values()), res, annotators=annotators)
            for judge, res in results.items()}


def verdict(entry) -> str:
    """usable, borderline (usable, at the edge of significance) or not_usable."""
    if entry.verdict == "usable" and any(r.code == "borderline" for r in entry.reserves):
        return "borderline"
    return entry.verdict


def release(name: str, published: date) -> dict:
    models = [*registry.MODELS.values(), *registry.TESTED_LATER.values()]
    model = next(m for m in models if m["label"] == name)
    if not model.get("released"):
        raise SystemExit(f"{name}: add 'released' and 'released_source' to models.json")
    return {"released": model["released"],
            "released_after_corpus": date.fromisoformat(model["released"]) >= published}


def answer_counts(rows: list[dict]) -> dict[str, dict]:
    """Answers and unusable answers of each judge, over the repeated runs."""
    counts: dict[str, dict] = {}
    for r in rows:
        if r["run_label"].startswith(RUN_PREFIX):
            c = counts.setdefault(registry.label(registry.slug_of(r["judge_model"])),
                                  {"answers": 0, "unusable_answers": 0})
            c["answers"] += 1
            c["unusable_answers"] += r["status"] != "ok"
    return counts


def by_criterion(card) -> dict:
    return {e.source_criterion: {"verdict": verdict(e), "agreement": e.agreement.estimate}
            for e in card.entries.values() if e.kind == "criterion"}


def versus_all_judges(later_data: dict) -> dict:
    """Comparison with the constant judge, corrected over every judge of the page."""
    data = {**test_retest.load(ANSWERS), **later_data}
    return test_retest.versus_constant(data, sorted({j for j, _ in data}), BOOTSTRAP)


def tested_later(data: dict, versus: dict, published: date) -> dict:
    """Month of the later run, its page, and its judges."""
    rows = _rows(LATER_ANSWERS)
    months = {r["created_at"][:7] for r in rows}
    if len(months) != 1:
        raise SystemExit(f"{LATER_ANSWERS.name}: runs over several months {sorted(months)}")
    slugs = sorted({j for j, _ in data})
    if set(slugs) != set(registry.TESTED_LATER):
        raise SystemExit("models.json (tested_later) and candidates_answers.csv.gz do not hold "
                         f"the same judges: {sorted(set(slugs) ^ set(registry.TESTED_LATER))}")
    validity = test_retest.validity(data, slugs, BOOTSTRAP)
    counts = answer_counts(rows)
    judges = []
    for slug in slugs:
        name = registry.label(slug)
        card = JudgeCard.from_json((LATER / f"{slug}.json").read_text(encoding="utf-8"))
        judges.append({
            "name": name,
            "tested_later": True,
            "agreement": validity[name]["pooled"]["estimate"],
            "ci95": validity[name]["pooled"]["ci95"],
            "better_than_baseline": versus[name]["better_than_constant"],
            "borderline": versus[name]["borderline"],
            **release(name, published),
            **counts[name],
            "criteria": by_criterion(card),
        })
    return {"month": months.pop(), "page": LATER_PAGE, "judges": judges}


def build() -> dict:
    data, corpus, meta = _json(TEST_RETEST), _json(CORPUS)["cases"], _json(CORPUS_META)
    published = date.fromisoformat(meta["published"])
    cards = identity_cards(meta["annotators"])
    if set(cards) != set(data["validity"]):
        raise SystemExit("test_retest.json and gt_all.csv.gz do not hold the same judges: "
                         f"{sorted(set(cards) ^ set(data['validity']))}")

    later_data = test_retest.load(LATER_ANSWERS)
    versus = versus_all_judges(later_data)
    counts = answer_counts(_rows(ANSWERS))
    first = next(iter(cards.values()))
    criteria = [e for e in first.entries.values() if e.kind == "criterion"]
    judges = [{
        "name": name,
        "tested_later": False,
        "agreement": v["pooled"]["estimate"],
        "ci95": v["pooled"]["ci95"],
        "better_than_baseline": versus[name]["better_than_constant"],
        "borderline": versus[name]["borderline"],
        **release(name, published),
        **counts[name],
        "criteria": by_criterion(cards[name]),
    } for name, v in data["validity"].items()]
    later = tested_later(later_data, versus, published)
    judges = sorted(judges + later["judges"], key=lambda j: -j["agreement"])
    month = date.fromisoformat(later["month"] + "-01").strftime("%B %Y")
    return {
        "_comment": "Generated by scripts/build_leaderboard.py. Do not edit.",
        "corpus": {
            "version": meta["version"], "published": meta["published"],
            "annotators": meta["annotators"], "cases": len(corpus),
            "languages": dict(Counter(c["language"] for c in corpus).most_common()),
        },
        "rules": {"ci_level": CI_LEVEL, "alpha": first.settings.alpha,
                  "judges_compared": len(versus),
                  "agreement_floor": first.settings.agreement_floor},
        "baseline": {"agreement": data["chance_corrected"]["constant_compliant_validity"]},
        "criteria": [{"id": e.source_criterion, "cases": e.n_cases,
                      "best_constant": e.vs_constant.constant_agreement} for e in criteria],
        "judges": judges,
        "tested_later": {"month": later["month"], "page": later["page"]},
        # One note for the page and for the image of the README
        "notes": {
            "order": "Sorted by agreement, not a ranking: small gaps mean little.",
            "tested_later": f"¹ Tested in {month}, without the earlier tuning on these cases.",
            "released_after_corpus": "² Released after the cases were public: the score may be too high.",
        },
    }


def dumps(board: dict) -> str:
    return json.dumps(board, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    board = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(dumps(board), encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT)}: {len(board['judges'])} judges")
