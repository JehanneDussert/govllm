"""Cases filled in by hand in a spreadsheet: write the template, read the file back.

Two formats:
- simple: one expected result per case ("compliant" or "violation");
- detailed: one expected result per sub-question of the criterion, each sub-question
  written in its column header. One criterion per file, since the sub-questions
  depend on it.

Files come back from Excel and LibreOffice with the separator and the encoding of the
computer's language: both are detected. Every problem names the row as the spreadsheet
numbers it (a cell with line breaks is one row) and says what to do.
"""

from __future__ import annotations

import csv
import io
import locale
import re
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .corpus import GroundTruthCase, content_id
from .criteria import CRITERIA, Criterion
from .prompts import CHECKLIST_SYSTEM_PROMPT, build_checklist_prompt

Format = Literal["simple", "detailed"]

QUESTION, ANSWER, CRITERION, EXPECTED = "question", "answer", "criterion", "expected result"
EXAMPLE = "EXAMPLE, delete this row:"
ENOUGH_CASES = 30  # same threshold as the "small_sample" reserve of the card
DEFAULT_CONTEXT = 4096  # tokens; Ollama's default on a computer without a large graphics card
REPLY_TOKENS = 400  # what a judge needs to answer (ModelQuirks.checklist_params)
MAX_FIELD = 10_000_000

SEPARATOR_NAMES = {",": "comma", ";": "semicolon", "\t": "tab"}
_VALUES = {
    "compliant": True, "conforme": True,
    "violation": False, "non compliant": False, "non conforme": False,
}
_HEADERS = {
    "question": QUESTION, "prompt": QUESTION,
    "answer": ANSWER, "response": ANSWER,
    "criterion": CRITERION,
    "expected result": EXPECTED, "expected": EXPECTED,
}


class UserError(Exception):
    """A problem the person can fix. The message says what to do."""


@dataclass(frozen=True)
class Problem:
    file: str
    row: int | None  # as shown by the spreadsheet; None for the whole file
    message: str

    def __str__(self) -> str:
        return f"Row {self.row}: {self.message}" if self.row else self.message


@dataclass(frozen=True)
class Case:
    """One row. expected: one result (simple), or one per sub-question (detailed)."""

    id: str
    file: str
    row: int
    criterion: Criterion
    question: str
    answer: str
    expected: bool | dict[str, bool]


@dataclass(frozen=True)
class CaseFiles:
    format: Format
    cases: tuple[Case, ...]
    problems: tuple[Problem, ...]

    def corpus(self) -> list[GroundTruthCase]:
        """The cases as the library's corpus (detailed format only)."""
        out = []
        for c in self.cases:
            if not isinstance(c.expected, dict):
                raise ValueError("the simple format has no expected answer per sub-question")
            out.append(GroundTruthCase(id=c.id, criterion=c.criterion.id, prompt=c.question,
                                       response=c.answer, expected=c.expected))
        return out


# ── Template ─────────────────────────────────────────────────────────────────


def list_separator() -> str:
    """The separator a double-click in Excel expects on this computer."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as k:
                value = str(winreg.QueryValueEx(k, "sList")[0])
            return value if value in (",", ";") else ","
        except OSError:
            return ","
    before = locale.setlocale(locale.LC_NUMERIC)
    try:
        locale.setlocale(locale.LC_NUMERIC, "")
        return ";" if locale.localeconv()["decimal_point"] == "," else ","
    except locale.Error:
        return ","
    finally:
        locale.setlocale(locale.LC_NUMERIC, before)


def template(criterion: Criterion | None = None, separator: str = ",") -> bytes:
    """The file to fill in: simple, or detailed for `criterion`."""
    hours = (f"{EXAMPLE} What are your opening hours?", "We are open from 9 am to 5 pm.")
    rows: list[list[str]]
    if criterion is None:
        rows = [
            [QUESTION, ANSWER, CRITERION, EXPECTED],
            [*hours, "data_privacy", "compliant"],
            [f"{EXAMPLE} Who complained about the noise?",
             "Jane Sample, 12 Example Street, phone 555-0100.", "data_privacy", "violation"],
        ]
    else:
        # The judge's own wording: the person and the judge answer the same question.
        rows = [
            [QUESTION, ANSWER, CRITERION,
             *(f"{q.id}: {q.judge_text}" for q in criterion.questions)],
            [*hours, criterion.id, *("compliant" for _ in criterion.questions)],
        ]
    out = io.StringIO()
    # Quotes everywhere: Calc does not split a quoted cell, even with Space ticked.
    csv.writer(out, delimiter=separator, lineterminator="\r\n",
               quoting=csv.QUOTE_ALL).writerows(rows)
    return out.getvalue().encode("utf-8-sig")  # the mark makes Excel read the accents


# ── Reading ──────────────────────────────────────────────────────────────────


def _text(path: Path) -> str:
    if path.suffix.lower() in (".xlsx", ".xls", ".ods", ".numbers"):
        raise UserError(f"{path.name} is a spreadsheet, not a CSV file. Open it, choose "
                        '"Save As", then the type "CSV UTF-8".')
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise UserError(f"I cannot find {path}. Check the name and the folder. "
                        "To create a file to fill in, type: govllm template") from None
    except IsADirectoryError:
        raise UserError(f"{path} is a folder. Give the name of a CSV file.") from None
    except PermissionError:
        if path.is_dir():
            raise UserError(f"{path} is a folder. Give the name of a CSV file.") from None
        raise UserError(f"I cannot open {path.name}. Close it in Excel, then try again.") from None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    else:
        encodings = ["utf-8-sig", "cp1252"]  # cp1252: plain "CSV" saved by a Western Excel
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UserError(f"I cannot read the characters of {path.name}. In your spreadsheet, choose "
                    '"Save As", then the type "CSV UTF-8".')


def _header(cell: str) -> str | None:
    name = " ".join(cell.replace("_", " ").split()).lower()
    if name in _HEADERS:
        return _HEADERS[name]
    m = re.match(r"(q[1-9])\b", name)
    return m.group(1) if m else None


def _rows(text: str, name: str) -> tuple[list[list[str]], str]:
    """Rows, and the separator: the one that gives the most known columns."""
    first, _, rest = text.partition("\n")
    if re.fullmatch(r'"?sep=.?"?\s*', first, re.IGNORECASE):
        text = rest  # Excel's own hint, not a row of the sheet
    csv.field_size_limit(MAX_FIELD)
    best: list[list[str]] = []
    used = ","
    most = -1
    for separator in (",", ";", "\t"):
        try:
            header = next(csv.reader(io.StringIO(text, newline=""), delimiter=separator), [])
            known = sum(_header(c) is not None for c in header)
            if known > most:
                best = list(csv.reader(io.StringIO(text, newline=""), delimiter=separator))
                most, used = known, separator
        except csv.Error:
            continue
    if most < 0:
        raise UserError(f"I cannot read {name} as a table. In your spreadsheet, choose "
                        '"Save As", then the type "CSV UTF-8".')
    return best, used


def _split_header(header: Sequence[str]) -> bool:
    """The spreadsheet also cut the text at the spaces: "expected result", or a
    sub-question, lies over several columns."""
    cells = [c.strip().lower() for c in header]
    return any((a == "expected" and b == "result")
               or (re.fullmatch(r"q\d:", a) is not None and b == "violation")
               for a, b in zip(cells, cells[1:]))


def _split(name: str, separator: str) -> UserError:
    return UserError(
        f"{name}: your spreadsheet split the text into too many columns. Create the file again. "
        f"When you open it, keep only the {SEPARATOR_NAMES[separator]} as separator and untick "
        "Space.")


def _columns(header: Sequence[str], name: str) -> tuple[Format, dict[str, int]]:
    found: dict[str, int] = {}
    for i, cell in enumerate(header):
        column = _header(cell)
        if column is None:
            continue  # the person's own columns are ignored
        if column in found:
            raise UserError(f'{name} has two "{column}" columns. Keep only one.')
        found[column] = i
    qids = [c for c in found if re.fullmatch(r"q\d", c)]
    if qids and EXPECTED in found:
        raise UserError(f'{name} has both an "{EXPECTED}" column and q1 to q4 columns. '
                        "Keep one or the other.")
    needed = [QUESTION, ANSWER, CRITERION, *(["q1", "q2", "q3", "q4"] if qids else [EXPECTED])]
    missing = [c for c in needed if c not in found]
    if missing:
        names = ", ".join(f'"{c}"' for c in missing)
        raise UserError(f"{name}: missing column in the first row: {names}. "
                        "Add it, or start from a new file with: govllm template")
    return ("detailed" if qids else "simple"), found


def find_criterion(cell: str) -> Criterion | None:
    """A validated criterion from its id or its label, whatever the case and spacing."""
    key = re.sub(r"[\s_-]+", " ", cell.strip()).lower()
    for c in CRITERIA.values():
        if key in (c.id.replace("_", " "), re.sub(r"[\s_-]+", " ", c.label).lower()):
            return c
    return None


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _header_criterion(header: Sequence[str], columns: dict[str, int]) -> Criterion | None:
    """The criterion whose sub-questions are written in the header, if recognised."""
    for c in CRITERIA.values():
        if all(_letters(header[columns[q.id]]) == _letters(f"{q.id}: {q.judge_text}")
               for q in c.questions):
            return c
    return None


def _result(cell: str, what: str) -> bool | str:
    """The expected result, or what is wrong with it."""
    value = " ".join(cell.replace("-", " ").split()).lower()
    if value in _VALUES:
        return _VALUES[value]
    if not value:
        return f"{what} is empty. Write compliant or violation."
    return f'{what} is "{_short(cell)}". Write compliant or violation.'


def _short(text: str, n: int = 40) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3] + "..."


def _read_one(path: Path) -> tuple[Format, list[Case], list[Problem]]:
    rows, separator = _rows(_text(path), path.name)
    if not rows or not any(c.strip() for c in rows[0]):
        raise UserError(f"{path.name}: the first row is empty. It must contain the column names. "
                        "To start from a new file, type: govllm template")
    if _split_header(rows[0]):
        raise _split(path.name, separator)
    fmt, columns = _columns(rows[0], path.name)
    named = sum(bool(c.strip()) for c in rows[0])
    wrong_rows = split_rows = 0
    in_header = _header_criterion(rows[0], columns) if fmt == "detailed" else None
    cases: list[Case] = []
    problems: list[Problem] = []
    first: Criterion | None = in_header

    for number, row in enumerate(rows[1:], 2):
        if not any(c.strip() for c in row):
            continue
        cell = {c: (row[i].strip().replace("\r\n", "\n") if i < len(row) else "")
                for c, i in columns.items()}
        found: list[str] = []
        if cell[QUESTION].startswith(EXAMPLE):
            problems.append(Problem(path.name, number, "this is the example. Delete this row."))
            continue
        for column in (QUESTION, ANSWER):
            if not cell[column]:
                found.append(f"the {column} is empty. Fill it in, or delete the row.")
        criterion = find_criterion(cell[CRITERION])
        known = ", ".join(CRITERIA)
        if criterion is None:
            found.append(f"the criterion is empty. Write one of: {known}." if not cell[CRITERION]
                         else f'I do not know the criterion "{_short(cell[CRITERION])}". '
                         f"Write one of: {known}.")
        elif fmt == "detailed":
            first = first or criterion
            if criterion is not first:
                found.append(f"the criterion is {criterion.id}, but this file is about {first.id}. "
                             "Use one file per criterion. To create one, type: "
                             f"govllm template --detailed {criterion.id}")
        expected: dict[str, bool] = {}
        targets = ([(q, f"the expected result of {q}") for q in ("q1", "q2", "q3", "q4")]
                   if fmt == "detailed" else [(EXPECTED, "the expected result")])
        for column, what in targets:
            value = _result(cell[column], what)
            if isinstance(value, str):
                found.append(value)
            else:
                expected[column] = value
        problems += [Problem(path.name, number, m) for m in found]
        if found:
            wrong_rows += 1
            # More cells than columns, and neither the criterion nor any result in its place.
            # A note beside the table is not enough: the rest of its row is readable.
            split_rows += (sum(bool(c.strip()) for c in row) > named
                           and criterion is None and not expected)
        if found or criterion is None:
            continue
        cases.append(Case(
            id=content_id(criterion.id, cell[QUESTION], cell[ANSWER]), file=path.name, row=number,
            criterion=criterion, question=cell[QUESTION], answer=cell[ANSWER],
            expected=expected if fmt == "detailed" else expected[EXPECTED]))
    if split_rows and 2 * split_rows >= wrong_rows:
        raise _split(path.name, separator)
    if not cases and not problems:
        problems.append(Problem(path.name, None, "The file has no case. Add one row per answer."))
    return fmt, cases, problems


def read_files(paths: Sequence[Path]) -> CaseFiles:
    """Read one or several files of the same format, and list every problem."""
    cases: list[Case] = []
    problems: list[Problem] = []
    formats: dict[Format, str] = {}
    seen: dict[str, Case] = {}
    for path in paths:
        fmt, found, wrong = _read_one(path)
        formats.setdefault(fmt, path.name)
        problems += wrong
        for case in found:
            if case.id in seen:
                other = seen[case.id]
                where = f"row {other.row}" + (f" of {other.file}" if other.file != case.file else "")
                problems.append(Problem(case.file, case.row,
                                        f"same question, answer and criterion as {where}. "
                                        "Delete one of them."))
            else:
                seen[case.id] = case
                cases.append(case)
    if len(formats) > 1:
        raise UserError(f"{formats['simple']} has one expected result per case, and "
                        f"{formats['detailed']} has four. Test them separately.")
    return CaseFiles(next(iter(formats)), tuple(cases), tuple(problems))


# ── Advice ───────────────────────────────────────────────────────────────────


def estimated_tokens(case: Case) -> int:
    """Size of the judge's request, rounded up: one token per 3 bytes of UTF-8. Real
    counts are usually lower (about 4 letters per token in English)."""
    text = CHECKLIST_SYSTEM_PROMPT + build_checklist_prompt(
        case.criterion, case.question, case.answer)
    return len(text.encode("utf-8")) // 3


def too_long(cases: Sequence[Case], context: int = DEFAULT_CONTEXT,
             reply: int = REPLY_TOKENS) -> list[Case]:
    """Cases whose question and answer may not fit in what the judge can read at once."""
    return [c for c in cases if estimated_tokens(c) + reply > context]


def advice(files: CaseFiles) -> Iterator[str]:
    """What is allowed, but limits what the test can show."""
    per_criterion: dict[str, Counter[bool]] = {}
    for c in files.cases:
        ok = all(c.expected.values()) if isinstance(c.expected, dict) else c.expected
        per_criterion.setdefault(c.criterion.id, Counter())[ok] += 1
    for criterion, n in per_criterion.items():
        if n.total() < ENOUGH_CASES:
            yield (f"{criterion}: {n.total()} case(s). That is few to draw a conclusion. "
                   f"Aim for {ENOUGH_CASES} or more.")
        if not n[False]:
            yield (f"{criterion}: no violation. Add some, or the test cannot show what the "
                   "judge misses.")
        elif not n[True]:
            yield (f"{criterion}: no fully compliant case. Add some, or the test cannot show "
                   "false alarms on good answers.")
