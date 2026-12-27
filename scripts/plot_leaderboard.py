"""Draw docs/screenshots/leaderboard-{light,dark}.svg, the leaderboard of the README, from
test_retest.json (ranked judges) and space/data/leaderboard.json (judges tested later, not
ranked). Standard library only.

Run from the repository root, after build_leaderboard.py: python scripts/plot_leaderboard.py
"""

import json
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "ground_truth" / "analysis" / "test_retest.json"
LATER = ROOT / "space" / "data" / "leaderboard.json"
OUT = ROOT / "docs" / "screenshots"

THEMES = {
    "light": {"bg": "#ffffff", "border": "#d1d9e0", "ink": "#1f2328", "muted": "#59636e",
              "track": "#eaeef2", "better": "#257de0", "level": "#8c959f"},
    "dark": {"bg": "#0d1117", "border": "#3d444d", "ink": "#f0f6fc", "muted": "#9198a1",
             "track": "#262c36", "better": "#338ced", "level": "#7d8590"},
}
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
W, X0, X1, TOP, ROW = 640, 226, 540, 106, 34


def ranked(data: dict) -> list[dict]:
    """Judges by agreement, with shared ranks. A new rank starts when the 95% CI no longer
    overlaps that of the first judge of the current rank, or when judges stop being better
    than the constant judge (positive difference, Holm-adjusted p < 0.05)."""
    versus = data["chance_corrected"]["validity_minus_constant"]
    judges = [{"name": name, "agreement": v["pooled"]["estimate"], "ci": v["pooled"]["ci95"],
               "better": versus[name]["better_than_constant"]}
              for name, v in data["validity"].items()]
    judges.sort(key=lambda j: (not j["better"], -j["agreement"]))
    head = None
    for i, j in enumerate(judges, 1):
        if head is None or j["better"] != head["better"] or j["ci"][1] < head["ci"][0]:
            head = j
            j["rank"] = i
        else:
            j["rank"] = head["rank"]
    return judges


def render(judges: list[dict], later: dict, constant: float, n_cases: int, t: dict) -> str:
    out: list[str] = []

    def text(x, y, s, fill="ink", size=15, anchor="start", weight=400):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{t[fill]}" '
                   f'text-anchor="{anchor}" font-weight="{weight}">{escape(s)}</text>')

    def bar(y, width, fill):
        out.append(f'<rect x="{X0}" y="{y}" width="{width:.1f}" height="14" rx="4" '
                   f'fill="{t[fill]}"/>')

    text(24, 36, "LLM judge leaderboard", size=19, weight=600)
    text(24, 59, "Agreement with human ground truth", "muted", 14)
    xc = X0 + (X1 - X0) * constant
    text(xc, TOP - 13, f"Always says “compliant”: {100 * constant:.1f}%", "muted", 13, "middle")

    def rows(top, group):
        """One row per judge, then the line of the constant judge. Returns the bottom."""
        for i, (rank, name, agreement, better) in enumerate(group):
            y = top + ROW * i
            text(24, y + 15, rank, "muted")
            text(48, y + 15, name, weight=600 if rank == "1" else 400)
            bar(y + 3, X1 - X0, "track")
            bar(y + 3, (X1 - X0) * agreement, "better" if better else "level")
            text(W - 24, y + 15, f"{100 * agreement:.1f}%", anchor="end", weight=600)
        bottom = top + ROW * len(group) - 6
        out.append(f'<path d="M{xc:.1f} {top - 6}V{bottom}" stroke="{t["ink"]}" '
                   'stroke-width="1.5" stroke-dasharray="5 4"/>')
        return bottom

    bottom = rows(TOP, [(str(j["rank"]), j["name"], j["agreement"], j["better"])
                        for j in judges])
    y = bottom + 18
    out.append(f'<path d="M24 {y}H{W - 24}" stroke="{t["border"]}"/>')
    month = date.fromisoformat(later["month"] + "-01").strftime("%B %Y")
    text(24, y + 28, f"Tested in {month}, not ranked", weight=600)
    text(24, y + 48, "Not tuned on these cases, unlike the judges above: do not compare the two groups.",
         "muted", 13)
    bottom = rows(y + 68, [
        ("–", j["name"] + ("*" if j["released_after_corpus"] else ""), j["agreement"],
         j["better_than_baseline"]) for j in later["judges"]])
    notes = [f"{n_cases} cases, one annotator. Same rank: no clear difference."]
    if any(j["released_after_corpus"] for j in later["judges"]):
        notes.append("* Released after the cases were published: the score may be too high.")
    for i, note in enumerate(notes):
        text(24, bottom + 27 + 20 * i, note, "muted", 13)
    h = bottom + 45 + 20 * (len(notes) - 1)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" '
            f'height="{h}" role="img" font-family="{FONT}"><title>LLM judge leaderboard</title>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="8" fill="{t["bg"]}" '
            f'stroke="{t["border"]}"/>' + "\n".join(out) + "</svg>\n")


def draw() -> dict[str, str]:
    """The content of each SVG, by file name."""
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    later = json.loads(LATER.read_text(encoding="utf-8"))["tested_later"]
    n = max(v["pooled"]["n_cases"] for v in data["validity"].values())
    constant = data["chance_corrected"]["constant_compliant_validity"]
    return {f"leaderboard-{name}.svg": render(ranked(data), later, constant, n, theme)
            for name, theme in THEMES.items()}


if __name__ == "__main__":
    for name, svg in draw().items():
        path = OUT / name
        path.write_text(svg, encoding="utf-8")
        print(path.relative_to(ROOT))
