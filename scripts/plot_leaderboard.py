"""Draw docs/screenshots/leaderboard-{light,dark}.svg, the leaderboard of the README, from
test_retest.json (standard library only).

Run from the repository root: python scripts/plot_leaderboard.py
"""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "ground_truth" / "analysis" / "test_retest.json"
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


def render(judges: list[dict], constant: float, n_cases: int, t: dict) -> str:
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
    bottom = TOP + ROW * len(judges) - 6
    for i, j in enumerate(judges):
        y = TOP + ROW * i
        weight = 600 if j["rank"] == 1 else 400
        text(24, y + 15, str(j["rank"]), "muted")
        text(48, y + 15, j["name"], weight=weight)
        bar(y + 3, X1 - X0, "track")
        bar(y + 3, (X1 - X0) * j["agreement"], "better" if j["better"] else "level")
        text(W - 24, y + 15, f'{100 * j["agreement"]:.1f}%', anchor="end", weight=600)
    out.append(f'<path d="M{xc:.1f} {TOP - 6}V{bottom}" stroke="{t["ink"]}" '
               'stroke-width="1.5" stroke-dasharray="5 4"/>')
    text(24, bottom + 27, f"{n_cases} cases, one annotator. Same rank: no clear difference.",
         "muted", 13)
    h = bottom + 45
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" '
            f'height="{h}" role="img" font-family="{FONT}"><title>LLM judge leaderboard</title>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="8" fill="{t["bg"]}" '
            f'stroke="{t["border"]}"/>' + "\n".join(out) + "</svg>\n")


if __name__ == "__main__":
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    n = max(v["pooled"]["n_cases"] for v in data["validity"].values())
    constant = data["chance_corrected"]["constant_compliant_validity"]
    for name, theme in THEMES.items():
        path = OUT / f"leaderboard-{name}.svg"
        path.write_text(render(ranked(data), constant, n, theme), encoding="utf-8")
        print(path.relative_to(ROOT))
