"""Draw docs/screenshots/leaderboard-{light,dark}.svg, the leaderboard of the README, from
space/data/leaderboard.json (standard library only): every judge, sorted by agreement,
without a rank.

Run from the repository root, after build_leaderboard.py: python scripts/plot_leaderboard.py
"""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "space" / "data" / "leaderboard.json"
OUT = ROOT / "docs" / "screenshots"

THEMES = {
    "light": {"bg": "#ffffff", "border": "#d1d9e0", "ink": "#1f2328", "muted": "#59636e",
              "track": "#eaeef2", "better": "#257de0", "level": "#8c959f"},
    "dark": {"bg": "#0d1117", "border": "#3d444d", "ink": "#f0f6fc", "muted": "#9198a1",
             "track": "#262c36", "better": "#338ced", "level": "#7d8590"},
}
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
W, X0, X1, TOP, ROW = 640, 226, 540, 106, 34


def marks(judge: dict) -> str:
    """The marks explained in the note: ¹ tested later, ² released after the cases."""
    return " ".join("¹" * judge["tested_later"] + "²" * judge["released_after_corpus"])


def render(board: dict, t: dict) -> str:
    out: list[str] = []

    def text(x, y, s, fill="ink", size=15, anchor="start", weight=400):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{t[fill]}" '
                   f'text-anchor="{anchor}" font-weight="{weight}">{s}</text>')

    def bar(y, width, fill):
        out.append(f'<rect x="{X0}" y="{y}" width="{width:.1f}" height="14" rx="4" '
                   f'fill="{t[fill]}"/>')

    judges, constant, corpus = board["judges"], board["baseline"]["agreement"], board["corpus"]
    annotators = "one annotator" if corpus["annotators"] == 1 else f"{corpus['annotators']} annotators"
    text(24, 36, "LLM judge leaderboard", size=19, weight=600)
    text(24, 59, f"Agreement with human ground truth · {corpus['cases']} cases, {annotators}", "muted", 14)
    xc = X0 + (X1 - X0) * constant
    text(xc, TOP - 13, f"Always says “compliant”: {100 * constant:.1f}%", "muted", 13, "middle")
    for i, j in enumerate(judges):
        y = TOP + ROW * i
        mark = f' <tspan fill="{t["muted"]}">{marks(j)}</tspan>' if marks(j) else ""
        text(24, y + 15, escape(j["name"]) + mark)
        bar(y + 3, X1 - X0, "track")
        bar(y + 3, (X1 - X0) * j["agreement"], "better" if j["better_than_baseline"] else "level")
        text(W - 24, y + 15, f"{100 * j['agreement']:.1f}%", anchor="end", weight=600)
    bottom = TOP + ROW * len(judges) - 6
    out.append(f'<path d="M{xc:.1f} {TOP - 6}V{bottom}" stroke="{t["ink"]}" '
               'stroke-width="1.5" stroke-dasharray="5 4"/>')
    notes = list(board["notes"].values())
    for i, note in enumerate(notes):
        text(24, bottom + 29 + 20 * i, escape(note), "muted", 13)
    h = bottom + 47 + 20 * (len(notes) - 1)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" '
            f'height="{h}" role="img" font-family="{FONT}"><title>LLM judge leaderboard</title>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="8" fill="{t["bg"]}" '
            f'stroke="{t["border"]}"/>' + "\n".join(out) + "</svg>\n")


def draw() -> dict[str, str]:
    """The content of each SVG, by file name."""
    board = json.loads(SOURCE.read_text(encoding="utf-8"))
    return {f"leaderboard-{name}.svg": render(board, theme) for name, theme in THEMES.items()}


if __name__ == "__main__":
    for name, svg in draw().items():
        path = OUT / name
        path.write_text(svg, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))
