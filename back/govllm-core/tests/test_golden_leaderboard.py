"""Golden: the leaderboard page (space/) shows the published results, and nothing else.

- data/leaderboard.json is exactly what scripts/build_leaderboard.py writes;
- the page holds no figure of its own and asks nothing to another site.
About 30 s.
"""

import re
import sys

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


def test_data_is_up_to_date(script):
    committed = (SPACE / "data" / "leaderboard.json").read_text(encoding="utf-8")
    assert script.dumps(script.build()) == committed, "run scripts/build_leaderboard.py"


def test_borderline_comes_from_the_published_analysis(script, monkeypatch):
    read = script._json

    def with_one_borderline(path):
        data = read(path)
        if path == script.TEST_RETEST:
            data["chance_corrected"]["validity_minus_constant"]["granite4"]["borderline"] = True
        return data

    monkeypatch.setattr(script, "_json", with_one_borderline)
    assert [j["name"] for j in script.build()["judges"] if j["borderline"]] == ["granite4"]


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
