"""The HTML report of a test: one file, no script, nothing loaded from elsewhere."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from html import escape

from .card import (
    REASON_BELOW_FLOOR,
    REASON_NO_USABLE_ANSWER,
    REASON_NOT_BETTER,
    RESERVE_BORDERLINE,
    CardEntry,
    JudgeCard,
)
from .cases_csv import Case, Format
from .criteria import INDICATOR_NOTICE, Criterion
from .parsing import STATUS_OK
from .schemas import ChecklistResult
from .trial import Share, count, judge_says

SIMPLE_NOTE = (
    'This report gives no "usable" verdict, because one expected result per case does not show '
    "whether the judge is right on each of the four questions it answers. To get a verdict, fill "
    "in the detailed file: govllm template --detailed "
)

_CSS = """
:root{color-scheme:light dark;--line:#8886;--soft:#8881;--good:#1a7f4b;--mid:#9a6700;--bad:#c0362c}
@media(prefers-color-scheme:dark){:root{--good:#4cc38a;--mid:#e2b340;--bad:#ff8a80}}
body{font:16px/1.55 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.6rem}h2{margin-top:2.5rem;font-size:1.25rem}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:.45rem .6rem;
border-bottom:1px solid var(--line);vertical-align:top}
.scroll{overflow-x:auto}.note{background:var(--soft);padding:.8rem 1rem;border-radius:.4rem}
.usable{color:var(--good)}.borderline{color:var(--mid)}.not{color:var(--bad)}
details{border:1px solid var(--line);border-radius:.4rem;margin:.6rem 0;padding:.6rem .9rem}
summary{cursor:pointer}.text{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--soft);
padding:.6rem;border-radius:.3rem}
"""

_REASONS = {
    REASON_NOT_BETTER: "It is not shown to do better than a judge that always gives the same "
                       "answer.",
    REASON_BELOW_FLOOR: "It agrees with the human on too few answers.",
    REASON_NO_USABLE_ANSWER: "It gave no complete answer.",
}
_WORDS = {True: "compliant", False: "violation"}


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _share(s: Share, ranges: bool = True) -> str:
    """"3 of 12 (25%, likely between 9% and 53%)". Without ranges for the detailed format:
    the four answers of a case are not independent, so this interval would be too narrow."""
    if s.interval is None:
        return "no case"
    if not ranges:
        return f"{s.k} of {s.n} ({_pct(s.k / s.n)})"
    low, high = s.interval
    return f"{s.k} of {s.n} ({_pct(s.k / s.n)}, likely between {_pct(low)} and {_pct(high)})"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Cells are HTML already."""
    out = ['<div class="scroll"><table><tr>', *(f"<th>{h}</th>" for h in head), "</tr>"]
    for row in rows:
        out += ["<tr>", *(f"<td>{c}</td>" for c in row), "</tr>"]
    return "".join([*out, "</table></div>"])


def _verdict(e: CardEntry) -> str:
    if e.verdict != "usable":
        return '<strong class="not">not usable</strong>'
    if any(r.code == RESERVE_BORDERLINE for r in e.reserves):
        return '<strong class="borderline">borderline</strong>'
    return '<strong class="usable">usable</strong>'


def _why(e: CardEntry) -> str:
    if e.reasons:
        return " ".join(_REASONS.get(r, escape(r)) for r in e.reasons)
    if any(r.code == RESERVE_BORDERLINE for r in e.reserves):
        return ("It does better than a judge that always gives the same answer, but only just. "
                "Add cases before relying on it.")
    return "It does better than a judge that always gives the same answer."


def _entries(card: JudgeCard, kind: str) -> str:
    rows = []
    for e in card.entries.values():
        if e.kind != kind:
            continue
        a = e.agreement
        agreement = "no answer" if a.estimate is None or a.ci95 is None else (
            # A bootstrap of identical cases has no width: that is not certainty.
            f"{_pct(a.estimate)}, too few differences to give a range" if a.ci95[0] == a.ci95[1]
            else f"{_pct(a.estimate)}, likely between {_pct(a.ci95[0])} and {_pct(a.ci95[1])}")
        rows.append([escape(e.label), _verdict(e), _why(e), agreement, str(e.n_cases)])
    return _table(["Criterion", "Verdict", "Why", "Answers that agree with the human", "Cases"],
                  rows)


def _pairs(case: Case, r: ChecklistResult) -> list[tuple[bool, bool | None]]:
    """(expected, judge): one per case (simple) or per sub-question (detailed)."""
    if not isinstance(case.expected, dict):
        return [(case.expected, judge_says(r))]
    ok = r.status == STATUS_OK
    return [(e, r.answers[q] if ok else None) for q, e in case.expected.items()]


def _errors(cases: Sequence[Case], results: Mapping[str, ChecklistResult], simple: bool) -> str:
    by_criterion: dict[str, tuple[Criterion, list[tuple[bool, bool | None]]]] = {}
    for c in cases:
        by_criterion.setdefault(c.criterion.id, (c.criterion, []))[1].extend(
            _pairs(c, results[c.id]))
    rows = []
    for criterion, pairs in by_criterion.values():
        n = count(pairs)
        row = [escape(criterion.label), _share(n.missed, simple),
               _share(n.false_alarms, simple)]
        if simple:
            row += [_share(n.agreement), f"{n.always_compliant.k} of {n.always_compliant.n}"]
        rows.append([*row, str(n.unreadable)])
    head = ["Criterion", "Violations missed", "False alarms"]
    if simple:
        head += ["Same result as the human", 'A judge that always says "compliant"']
    return _table([*head, "No readable answer"], rows)


def _case(c: Case, r: ChecklistResult) -> str:
    said = judge_says(r)
    rows = []
    for q in c.criterion.questions:
        answer = _WORDS[r.answers[q.id]] if r.status == STATUS_OK else "no readable answer"
        row = [escape(q.judge_text), answer]
        if isinstance(c.expected, dict):
            human = _WORDS[c.expected[q.id]]
            row = [row[0], human, answer if answer == human else f"<strong>{answer}</strong>"]
        rows.append(row)
    if isinstance(c.expected, dict):
        head = ["Question", "Human", "Judge"]
        title = "the judge gave no readable answer" if said is None else (
            f"{sum(r.answers[q] != e for q, e in c.expected.items())} different answer(s)")
    else:
        head = ["Question", "Judge"]
        title = f"human: {_WORDS[c.expected]}, judge: " + (
            "no readable answer" if said is None else _WORDS[said])
    reason = f"<p>Judge's reason: {escape(r.reason)}</p>" if r.reason else ""
    return (f"<details><summary>{escape(c.file)}, row {c.row}, {escape(c.criterion.label)}: "
            f"{title}</summary><p>Question</p><div class=\"text\">{escape(c.question)}</div>"
            f"<p>Answer</p><div class=\"text\">{escape(c.answer)}</div>"
            f"{_table(head, rows)}{reason}</details>")


def _stack(judge: str, r: ChecklistResult | None, created: datetime) -> Iterator[str]:
    yield f"Judge: {escape(judge)}"
    yield f"Date: {created:%Y-%m-%d %H:%M}"
    if r is not None:
        f = r.fingerprint
        yield (f"Ollama {escape(f.inference_server_version or 'unknown')}, model file "
               f"{escape((f.model_digest or 'unknown')[:12])}, govllm "
               f"{escape(f.govllm_version or 'unknown')}")


def render(
    judge: str,
    fmt: Format,
    cases: Sequence[Case],
    results: Mapping[str, ChecklistResult],
    *,
    created: datetime,
    annotators: int,
    long_cases: Sequence[Case] = (),
    card: JudgeCard | None = None,
) -> str:
    """The page. `card` is given with the detailed format only."""
    simple = fmt == "simple"
    wrong = [c for c in cases if any(e != j for e, j in _pairs(c, results[c.id]))]
    people = "1 person" if annotators == 1 else f"{annotators} people"
    format_text = ("simple, one expected result per case. The judge's result is "
                   '"compliant" only if its four answers are.' if simple
                   else "detailed, four expected results per case.")
    first = next(iter(results.values()), None)
    parts = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>Test of {escape(judge)}</title><style>{_CSS}</style></head><body>",
        f"<h1>Can you trust {escape(judge)} as a judge?</h1>",
        f"<p>{len(cases)} case(s), expected results written by {people}.<br>"
        f"File format: {format_text}</p>",
    ]
    if card is not None:
        parts += ["<h2>Where the judge can be trusted</h2>", _entries(card, "criterion")]
        if any(e.kind == "derived_view" for e in card.entries.values()):
            parts += ["<p>Parts of a criterion, read on their own:</p>",
                      _entries(card, "derived_view")]
    else:
        example = cases[0].criterion.id if cases else "data_privacy"
        parts.append(f'<p class="note">{escape(SIMPLE_NOTE + example)}</p>')
    parts += [
        "<h2>Its mistakes</h2>",
        "<p>Counted by case.</p>" if simple else "<p>Counted by question, four per case.</p>",
        _errors(cases, results, simple),
        "<p>A missed violation is a problem the human saw and the judge called compliant. "
        "A false alarm is the opposite. " + (
            "Few cases give wide ranges: read the range, not only the percentage.</p>" if simple
            else "The identity card gives the ranges.</p>"),
    ]
    if long_cases:
        rows = ", ".join(f"{escape(c.file)} row {c.row}" for c in long_cases)
        parts.append(f'<p class="note"><strong>Long answers.</strong> The judge may have read only '
                     f"part of these cases, so do not rely on them: {rows}.</p>")
    parts.append(f"<h2>Where it disagreed with the human ({len(wrong)} of {len(cases)})</h2>")
    parts += [_case(c, results[c.id]) for c in wrong] or ["<p>Nowhere.</p>"]
    parts += [
        "<h2>About this test</h2><ul>",
        *(f"<li>{line}</li>" for line in _stack(judge, first, created)), "</ul>",
        f"<p>{escape(INDICATOR_NOTICE.capitalize())}. These results hold for these cases and this version of "
        "the judge. This page contains your questions and answers: check before sharing it.</p>",
        "</body></html>",
    ]
    return "\n".join(parts) + "\n"
