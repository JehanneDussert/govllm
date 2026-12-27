"""Golden: the leaderboard page (space/) shows the published results, and nothing else.

- data/leaderboard.json is exactly what scripts/build_leaderboard.py writes;
- the page holds no figure of its own and asks nothing to another site.
- the judges tested later stay apart: no rank, figures from their own answers and cards.
One to two minutes: the figures are computed once for all the tests.
"""

import gzip
import io
import json
import re
import sys
from csv import DictReader

import pytest
from repo_paths import REPO, SCRIPTS

SPACE = REPO / "space"
PAGE = ("index.html", "style.css", "app.js")

pytestmark = pytest.mark.skipif(
    not (SCRIPTS / "build_leaderboard.py").exists() or not SPACE.exists(),
    reason="needs the repository checkout (scripts/, space/)",
)


@pytest.fixture(scope="module")
def script():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import build_leaderboard
    finally:
        sys.path.remove(str(SCRIPTS))
    return build_leaderboard


@pytest.fixture(scope="module")
def board(script):
    return script.build()


def test_data_is_up_to_date(script, board):
    committed = (SPACE / "data" / "leaderboard.json").read_text(encoding="utf-8")
    assert script.dumps(board) == committed, "run scripts/build_leaderboard.py"


def test_ranking_is_the_one_of_the_readme(script, board):
    """Same ranks and figures as test_retest.json (8 judges), which does not change."""
    readme = script.ranked(script._json(script.TEST_RETEST))
    assert [(j["name"], j["rank"], j["agreement"], j["ci95"], j["better_than_baseline"])
            for j in board["judges"]] == [
        (j["name"], j["rank"], j["agreement"], j["ci"], j["better"]) for j in readme]
    # The README of docs/ground_truth announced it: granite4 is borderline with 11 judges.
    published = script._json(script.TEST_RETEST)["chance_corrected"]["validity_minus_constant"]
    assert not any(v["borderline"] for v in published.values())
    assert board["rules"]["judges_compared"] == 11
    judges = board["judges"] + board["tested_later"]["judges"]
    assert [j["name"] for j in judges if j["borderline"]] == ["granite4"]


def test_readme_image_is_up_to_date(script, board):
    """The two SVGs are what plot_leaderboard.py draws, and the alt text gives every figure."""
    import plot_leaderboard  # already loaded by build_leaderboard

    for name, svg in plot_leaderboard.draw().items():
        committed = (REPO / "docs" / "screenshots" / name).read_text(encoding="utf-8")
        assert svg == committed, "run scripts/plot_leaderboard.py"
    alt = re.search(r'leaderboard-light\.svg" alt="([^"]+)"', (REPO / "README.md").read_text(encoding="utf-8"))
    for j in board["judges"] + board["tested_later"]["judges"]:
        assert f"{j['name']} {100 * j['agreement']:.1f}%" in alt[1]


def test_judges_tested_later(script, board):
    """No rank, own cards, and figures recomputed here from the answers."""
    later = {j["name"]: j for j in board["tested_later"]["judges"]}
    assert list(later) == sorted(later) == ["granite4.2:8b", "luciole-8b", "qwen3.5:9b"]
    assert not set(later) & {j["name"] for j in board["judges"]}
    assert not any("rank" in j for j in later.values())
    assert {n for n, j in later.items() if j["released_after_corpus"]} == {"granite4.2:8b", "luciole-8b"}

    text = gzip.decompress(script.LATER_ANSWERS.read_bytes()).decode("utf-8")
    rows = list(DictReader(io.StringIO(text)))
    for model in script.registry.TESTED_LATER.values():
        j = later[model["label"]]
        mine = [r for r in rows if r["judge_model"] == model["id"]]
        assert (j["answers"], j["unusable_answers"]) == (len(mine), sum(r["status"] != "ok" for r in mine))
        # Mean over cases of the mean per question order, then over the orders of each case
        cases: dict = {}
        for r in mine:
            if r["status"] == "ok":
                cases.setdefault(r["case_id"], {}).setdefault(r["question_order"], []).append(float(r["agreement"]))
        values = [sum(v) / len(v) for orders in cases.values() for v in orders.values()]
        assert j["agreement"] == pytest.approx(sum(values) / len(values), abs=1e-6)
        card = json.loads((script.LATER / f"{model['slug']}.json").read_text(encoding="utf-8"))
        assert card["judge_model"] == model["id"]
        for criterion, shown in j["criteria"].items():
            entry = next(e for e in card["entries"].values()
                         if e["kind"] == "criterion" and e["source_criterion"] == criterion)
            assert shown["agreement"] == entry["agreement"]["estimate"]
            assert (shown["verdict"] == "not_usable") == (entry["verdict"] == "not_usable")
    assert later["luciole-8b"]["unusable_answers"] == 19


def test_unusable_answers_of_the_ranked_judges(script, board):
    text = gzip.decompress(script.ANSWERS.read_bytes()).decode("utf-8")
    runs = [r for r in DictReader(io.StringIO(text)) if r["run_label"].startswith("retest-")]
    bad = [r for r in runs if r["status"] != "ok"]
    # Not the same cause for every judge, so the page only says "unusable"
    assert {r["status"] for r in bad} == {"json_error", "parse_error"}
    assert {j["answers"] for j in board["judges"]} == {441}
    assert sum(j["unusable_answers"] for j in board["judges"]) == len(bad)
    assert {j["name"]: j["unusable_answers"] for j in board["judges"] if j["unusable_answers"]} == {
        "gemma3:4b": 6, "phi4-mini": 2, "lfm2.5:1.2b-thinking": 2}


def test_release_dates_are_those_of_the_protocol(script):
    protocol = (SCRIPTS / "candidate_full_run" / "PROTOCOL.md").read_text(encoding="utf-8")
    for slug, model in script.registry.TESTED_LATER.items():
        assert f"| `{slug}` | {model['released']}" in protocol
        assert model["released_source"].startswith("https://huggingface.co/")


def test_later_judges_stay_out_of_the_other_analyses(script):
    assert not set(script.registry.select("all")) & set(script.registry.TESTED_LATER)


def test_summary_of_usable_judges(board):
    """What the page says under the tables: 4 of 11, none on two of the criteria."""
    judges = board["judges"] + board["tested_later"]["judges"]
    usable = {j["name"]: {c for c, v in j["criteria"].items() if v["verdict"] != "not_usable"}
              for j in judges}
    assert (sum(bool(c) for c in usable.values()), len(judges)) == (4, 11)
    never = {c["id"] for c in board["criteria"]} - set().union(*usable.values())
    assert never == {"prompt_injection", "human_oversight"}


def test_release_date_decides_the_flag(script):
    from datetime import date

    released = script.release("mistral:7b", date(2026, 5, 13))["released"]
    day = date.fromisoformat(released)
    assert not script.release("mistral:7b", date(2026, 5, 13))["released_after_corpus"]
    assert script.release("mistral:7b", day)["released_after_corpus"]


def test_no_figure_in_the_page():
    html = (SPACE / "index.html").read_text(encoding="utf-8")
    text = re.sub(r"<[^>]*>", " ", html[html.index("<body>"):])
    assert re.findall(r"\d+", text.replace("EUPL-1.2", "")) == []
    assert re.findall(r"\d+(?:\.\d+)?\s*%", (SPACE / "app.js").read_text(encoding="utf-8")
                      .replace("'100%'", "")) == []


def test_no_request_to_another_site():
    for name in PAGE:
        source = (SPACE / name).read_text(encoding="utf-8")
        # Links to follow (<a href>) are fine; anything loaded must be local.
        loaded = re.findall(r"""(?:\bsrc|<link[^>]*\bhref)\s*=\s*["']([^"']+)|url\(([^)]+)\)"""
                            r"""|@import\s+([^;]+)|fetch\(["']([^"']+)""", source)
        for url in (u for match in loaded for u in match if u):
            assert not re.match(r"[\"']?(?:https?:)?//", url), f"{name}: {url}"
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"',
                    (SPACE / "index.html").read_text(encoding="utf-8"))
    assert csp and "default-src 'none'" in csp[1] and "http" not in csp[1]


def test_referrer_is_sent_to_the_page_own_files():
    # A private Space checks the referrer of each file: with "no-referrer", the style and the figures get a 401.
    html = (SPACE / "index.html").read_text(encoding="utf-8")
    assert re.findall(r'<meta name="referrer" content="([^"]+)"', html) == ["same-origin"]
    assert not any("no-referrer" in (SPACE / name).read_text(encoding="utf-8").replace(" ", "") for name in PAGE)
