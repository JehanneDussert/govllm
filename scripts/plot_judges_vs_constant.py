"""Draw docs/screenshots/judges-vs-constant-{light,dark}.svg from test_retest.json (standard library only).

Run from the repository root: python scripts/plot_judges_vs_constant.py
"""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "ground_truth" / "analysis" / "test_retest.json"
OUT = ROOT / "docs" / "screenshots"

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#191919", "muted": "#666666", "grid": "#e4e4e4",
              "above": "#257de0", "level": "#8a8a8a"},
    "dark": {"bg": "#191919", "ink": "#efefef", "muted": "#9c9c9c", "grid": "#383838",
             "above": "#338ced", "level": "#8a8a8a"},
}
W, LEFT, RIGHT, TOP, ROW = 840, 190, 770, 138, 34
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"


def x(v: float) -> float:
    """Horizontal position of an agreement rate, axis from 30% to 100%."""
    return LEFT + (v - 0.3) / 0.7 * (RIGHT - LEFT)


def render(data: dict, theme: dict) -> str:
    constant = data["chance_corrected"]["constant_compliant_validity"]
    versus = data["chance_corrected"]["validity_minus_constant"]
    judges = sorted(((name, v["pooled"]["estimate"], v["pooled"]["ci95"],
                      versus[name]["better_than_constant"])
                     for name, v in data["validity"].items()), key=lambda j: -j[1])
    level = sum(not j[3] for j in judges)
    bottom = TOP + ROW * len(judges)
    height = bottom + 82
    out: list[str] = []

    def text(px, py, s, size=13, fill="ink", anchor="start", weight=400):
        out.append(f'<text x="{px:.1f}" y="{py:.1f}" font-size="{size}" fill="{theme[fill]}" '
                   f'text-anchor="{anchor}" font-weight="{weight}">{escape(s)}</text>')

    title = f"{level} of {len(judges)} small LLM judges do no better than always answering “compliant”"
    text(24, 34, title, 18, weight=600)
    text(24, 57, "Agreement with human ground truth, 95% confidence interval", 13, "muted")
    for cx, key, label in ((30, "above", "Better than the constant judge"),
                           (262, "level", "Not better")):
        shape = (f'<circle cx="{cx}" cy="82" r="5" fill="{theme[key]}"/>' if key == "above" else
                 f'<circle cx="{cx}" cy="82" r="4.5" fill="{theme["bg"]}" '
                 f'stroke="{theme[key]}" stroke-width="2"/>')
        out.append(shape)
        text(cx + 12, 86.5, label, 12.5, "muted")
    for t in (30, 40, 50, 60, 70, 80, 90, 100):
        out.append(f'<line x1="{x(t / 100):.1f}" x2="{x(t / 100):.1f}" y1="{TOP}" y2="{bottom}" '
                   f'stroke="{theme["grid"]}"/>')
        text(x(t / 100), bottom + 20, f"{t}%", 12, "muted", "middle")
    out.append(f'<line x1="{x(constant):.1f}" x2="{x(constant):.1f}" y1="{TOP - 6}" y2="{bottom}" '
               f'stroke="{theme["muted"]}" stroke-width="1.5" stroke-dasharray="6 4"/>')
    text(x(constant), TOP - 14, f"Always answers “compliant”: {100 * constant:.1f}%", 12.5,
         "ink", "middle")
    for i, (name, est, (lo, hi), better) in enumerate(judges):
        y = TOP + ROW * (i + 0.5)
        color = theme["above" if better else "level"]
        text(LEFT - 16, y + 4.5, name, 13, "ink", "end")
        out.append(f'<line x1="{x(lo):.1f}" x2="{x(hi):.1f}" y1="{y}" y2="{y}" stroke="{color}" '
                   'stroke-width="2" stroke-linecap="round"/>')
        out.append(f'<circle cx="{x(est):.1f}" cy="{y}" r="6" stroke-width="2" ' + (
            f'fill="{color}" stroke="{theme["bg"]}"/>' if better else
            f'fill="{theme["bg"]}" stroke="{color}"/>'))
        text(W - 16, y + 4.5, f"{100 * est:.1f}%", 13, "ink", "end")
    text(24, height - 32, "49 cases, one annotator, five criteria pooled, three question orders. "
         "Pinned Ollama 0.32.15, temperature 0.", 12, "muted")
    text(24, height - 14, f"“Better”: positive difference, Holm-adjusted p < 0.05 over the {len(judges)} judges. "
         "Small corpus: wide intervals.", 12, "muted")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" '
            f'height="{height}" role="img" font-family="{FONT}"><title>{escape(title)}</title>'
            f'<rect width="{W}" height="{height}" rx="8" fill="{theme["bg"]}"/>'
            + "\n".join(out) + "</svg>\n")


if __name__ == "__main__":
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    for name, theme in THEMES.items():
        path = OUT / f"judges-vs-constant-{name}.svg"
        path.write_text(render(data, theme), encoding="utf-8")
        print(path.relative_to(ROOT))
