"""Golden: the cards of the three candidate judges, rebuilt from their published answers.

Input: docs/ground_truth/candidates_2026-12/candidates_answers.csv.gz (1,323 answers) and
the cases the run used. Every figure of the published cards must come back: entries,
corpus hash, settings, families. The file has no column for the rest of the stack (server
version, context, prompt and parser versions), so only the model and its digest are compared.
The tables of docs/ground_truth/candidates_2026-12.md are checked against the same data.
About 7 s.
"""

import csv
import gzip
import io
import json
import re
from collections import Counter

import pytest
from repo_paths import CORPUS, FIXTURES, REPO, SCRIPTS

from govllm import ChecklistResult, GroundTruthCase, JudgeCard, StackFingerprint, build_card

DATA = REPO / "docs" / "ground_truth" / "candidates_2026-12"
PAGE = REPO / "docs" / "ground_truth" / "candidates_2026-12.md"
CASES = SCRIPTS / "candidate_full_run" / "published_cases.json"
SLUGS = ["qwen3.5-9b", "granite4.2-8b", "luciole-8b"]
ORDERS = {"original": 5, "reversed": 2, "permuted": 2}
QUESTIONS = ("q1", "q2", "q3", "q4")

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="needs the repository checkout")


def read(path):
    text = gzip.decompress(path.read_bytes()).decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


@pytest.fixture(scope="module")
def rows():
    return read(DATA / "candidates_answers.csv.gz")


@pytest.fixture(scope="module")
def published():
    return {s: JudgeCard.from_json((DATA / f"{s}.json").read_text(encoding="utf-8")) for s in SLUGS}


def cards_from(rows, published, slugs=SLUGS):
    expected = {r["case_id"]: json.loads(r["expected"]) for r in rows}
    cases = [GroundTruthCase(id=c["id"], criterion=c["criterion"], prompt=c["prompt"],
                             response=c["response"], expected=expected[c["id"]])
             for c in json.loads(CASES.read_text(encoding="utf-8"))]
    cards = {}
    for slug in slugs:
        card = published[slug]
        results: dict[str, list[ChecklistResult]] = {}
        for r in rows:
            if r["judge_model"] == card.judge_model:
                results.setdefault(r["case_id"], []).append(ChecklistResult(
                    judge_model=r["judge_model"], criterion_id=r["criterion"],
                    question_order=r["question_order"], answers=json.loads(r["answers"]),
                    status=r["status"], latency_ms=0, attempts=1,
                    fingerprint=StackFingerprint(model=r["judge_model"],
                                                 model_digest=r["model_digest"])))
        cards[slug] = build_card(card.judge_model, cases, results, annotators=1,
                                 corpus_name="govllm-49", created=card.created)
    return cards


@pytest.fixture(scope="module")
def rebuilt(rows, published):
    return cards_from(rows, published)


def test_every_answer_is_there(rows, published):
    reference = read(FIXTURES / "gt_all.csv.gz")
    assert list(rows[0]) == list(reference[0])
    assert len({(r["judge_model"], r["run_label"], r["case_id"]) for r in rows}) == len(rows) == 1323
    want = {(c.judge_model, o): 49 * n for c in published.values() for o, n in ORDERS.items()}
    assert Counter((r["judge_model"], r["question_order"]) for r in rows) == want
    # kept apart from the published judges, with the same annotations
    assert not {r["judge_model"] for r in rows} & {r["judge_model"] for r in reference}
    annotations = {r["case_id"]: r["expected"] for r in reference}
    assert all(r["expected"] == annotations[r["case_id"]] for r in rows)


def test_cases_have_the_text_of_the_corpus():
    def texts(path):
        data = json.loads(path.read_text(encoding="utf-8"))
        data = data if isinstance(data, list) else data["cases"]
        return sorted((c["criterion"], c["prompt"], c["response"]) for c in data)
    assert texts(CASES) == texts(CORPUS)


@pytest.mark.parametrize("slug", SLUGS)
def test_card_is_rebuilt_from_the_answers(slug, rebuilt, published):
    got, want = (json.loads(c[slug].to_json()) for c in (rebuilt, published))
    for key in ("card_version", "judge_model", "corpus", "settings", "families", "entries"):
        assert got[key] == want[key], key
    assert got["stack"]["model_digest"] == want["stack"]["model_digest"]


def test_unusable_answers(rows):
    bad = [r for r in rows if r["status"] != "ok"]
    assert {(r["judge_model"].split("/")[-1], r["status"]) for r in bad} == {
        ("Luciole-8B-Instruct-1.1-GGUF:Q4_K_M", "json_error")}
    assert Counter(r["question_order"] for r in bad) == {"original": 5, "reversed": 2, "permuted": 12}
    assert all(r["answers"] == "{}" and r["agreement"] == "" for r in bad)


def test_page_results_table(published):
    page = PAGE.read_text(encoding="utf-8")
    for ref in published[SLUGS[0]].entries:
        entries = [published[s].entries[ref] for s in SLUGS]
        line = re.search(rf"^\| `{ref}`.*$", page, re.M)
        assert line, ref
        cells = [c.strip() for c in line[0].strip("|").split("|")][1:]
        constant = entries[0].vs_constant
        assert constant is not None and cells[0] == f"{100 * constant.constant_agreement:.1f} %"
        for cell, e in zip(cells[1:], entries, strict=True):
            verdict = "**usable**" if e.verdict == "usable" else "not usable"
            assert re.sub(r" \(a\)$", "", cell) == f"{verdict}, {100 * e.agreement.estimate:.1f} %"


def test_page_share_of_true(rows, published):
    page = PAGE.read_text(encoding="utf-8")
    names = {"qwen3.5-9b": "qwen3.5:9b", "granite4.2-8b": "granite4.2:8b", "luciole-8b": "Luciole-8B"}
    for slug, card in published.items():
        for order in ORDERS:
            usable = [json.loads(r["answers"]) for r in rows if r["status"] == "ok"
                      and r["judge_model"] == card.judge_model and r["question_order"] == order]
            line = re.search(rf"^\| {re.escape(names[slug])} \| {order} .*$", page, re.M)
            assert line, (slug, order)
            cells = [c.strip(" *") for c in line[0].strip("|").split("|")][2:]
            share = [f"{100 * sum(a[q] for a in usable) / len(usable):.1f} %" for q in QUESTIONS]
            assert cells == [*share, str(len(usable))], (slug, order)


def test_luciole_verdicts_with_the_badly_formatted_answers(rows, published):
    """The page lists the 19 answers read in the raw texts: accepting them changes no verdict."""
    page = PAGE.read_text(encoding="utf-8")
    nums = {c["id"]: c["case_num"] for c in json.loads(CASES.read_text(encoding="utf-8"))}
    read_by_eye = {
        (m[1], int(m[2]), m[3]): (int(m[4]), {q: v.strip() == "true" for q, v
                                             in zip(QUESTIONS, m[5].split("|"), strict=True)})
        for m in re.finditer(r"^\| `(\w+)` (\d+) \| (\w+) \| (\d) \| (.*) \|$", page, re.M)}
    used: Counter = Counter()
    accepted = []
    for r in rows:
        if r["status"] != "ok":
            key = (r["criterion"], nums[r["case_id"]], r["question_order"])
            used[key] += 1
            r = {**r, "status": "ok", "answers": json.dumps(read_by_eye[key][1])}
        accepted.append(r)
    assert used == {key: n for key, (n, _) in read_by_eye.items()} and sum(used.values()) == 19
    card = cards_from(accepted, published, ["luciole-8b"])["luciole-8b"]
    for ref, e in card.entries.items():
        before = published["luciole-8b"].entries[ref]
        assert e.usable_rate == 1.0
        assert e.verdict == before.verdict == "not_usable" and e.reasons == before.reasons, ref
        assert (f"| `{ref}` | {100 * before.agreement.estimate:.1f} % "
                f"| {100 * e.agreement.estimate:.1f} % |") in page
