"""The govllm command: test a judge on your own file, without writing code.

govllm template              create the file to fill in
govllm check cases.csv       list the rows to fix
govllm test cases.csv --judge ministral-3:8b

Every message is for someone who does not code: what happened, then what to do.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
import traceback
import webbrowser
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import httpx

from ._version import __version__
from .cases_csv import (
    REPLY_TOKENS,
    SEPARATOR_NAMES,
    Case,
    CaseFiles,
    UserError,
    advice,
    find_criterion,
    list_separator,
    read_files,
    template,
    too_long,
)
from .client import OpenAICompatible
from .criteria import CRITERIA
from .judge import Judge
from .report import SIMPLE_NOTE, render, summary
from .trial import Ollama, Progress, context_size, duration, find_judge, run
from .validation import build_card

OLLAMA_URL = "http://127.0.0.1:11434"
ISSUES = "https://github.com/JehanneDussert/govllm/issues"
MAX_SHOWN = 50


def say(text: str = "") -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


class _Progress:
    """One line that updates in a terminal, one line per step elsewhere."""

    def __init__(self) -> None:
        self.live = sys.stdout.isatty()
        self.width = 0

    def show(self, text: str) -> None:
        if not self.live:
            say(text)
            return
        sys.stdout.write("\r" + text.ljust(self.width))
        sys.stdout.flush()
        self.width = len(text)

    def end(self) -> None:
        if self.live and self.width:
            say()
            self.width = 0


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UserError(f"I did not understand the command: {message}.\n"
                        f"For help, type: {self.prog} --help")


def _people(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("write a number of people, 1 or more")
    return int(text)


def _parser() -> argparse.ArgumentParser:
    p = _Parser(prog="govllm", description="Test whether an AI judge can be trusted, on your "
                "own cases. Start with: govllm template")
    p.add_argument("--version", action="version", version=f"govllm {__version__}")
    sub = p.add_subparsers(dest="command", title="commands", metavar="")

    t = sub.add_parser("template", help="create a file to fill in",
                       description="Create a file to fill in with Excel or LibreOffice.")
    t.add_argument("--detailed", metavar="CRITERION",
                   help="four expected results per case, needed for a verdict. One of: "
                   + ", ".join(CRITERIA))
    t.add_argument("--output", metavar="FILE", type=Path, help="name of the file to create")

    c = sub.add_parser("check", help="list the rows to fix in your file",
                       description="List the rows to fix in your file. No judge is used.")
    c.add_argument("files", nargs="+", type=Path, metavar="FILE")

    r = sub.add_parser("test", help="test a judge on your file",
                       description="Test a judge on your file, and write a report. Your file stays "
                       "on this computer.")
    r.add_argument("files", nargs="+", type=Path, metavar="FILE")
    r.add_argument("--judge", metavar="NAME", help="model to test, for example ministral-3:8b")
    r.add_argument("--annotators", type=_people, default=1, metavar="N",
                   help="how many people wrote the expected results (default: 1)")
    r.add_argument("--restart", action="store_true",
                   help="forget the saved answers and ask every case again")
    r.add_argument("--allow-long", action="store_true",
                   help="test long answers too, even if the judge may read only part of them")
    r.add_argument("--no-open", action="store_true", help="do not open the report")
    r.add_argument("--ollama-url", default=OLLAMA_URL, metavar="URL",
                   help=f"address of Ollama (default: {OLLAMA_URL})")
    return p


# ── template ─────────────────────────────────────────────────────────────────


def _template(args: argparse.Namespace) -> int:
    criterion = None
    if args.detailed is not None:
        criterion = find_criterion(args.detailed)
        if criterion is None:
            raise UserError(f'I do not know the criterion "{args.detailed}". '
                            f"Choose one of: {', '.join(CRITERIA)}")
    path: Path = args.output or Path(f"cases-{criterion.id}.csv" if criterion else "cases.csv")
    separator = list_separator()
    try:
        with path.open("xb") as f:  # never replaces a file
            f.write(template(criterion, separator))
    except FileExistsError:
        raise UserError(f"{path} already exists, and I did not change it. To create another file, "
                        "add a name, for example: --output my-cases.csv") from None
    say(f"Created: {path}")
    say("1. Open it in Excel, LibreOffice or OpenOffice.")
    say("   LibreOffice and OpenOffice first show a window: keep only the "
        f"{SEPARATOR_NAMES[separator]} as separator and untick Space.")
    say("2. Delete the example rows, then add one row per answer.")
    if criterion is None:
        say(f"   Criteria you can use: {', '.join(CRITERIA)}")
    say("   Expected results: compliant or violation")
    say(f"3. Save it as CSV, then type: govllm check {_quoted(path)}")
    return 0


def _quoted(path: Path) -> str:
    return f'"{path}"' if " " in str(path) else str(path)


# ── check ────────────────────────────────────────────────────────────────────


def _problems(files: CaseFiles, several: bool) -> None:
    say(f"{len(files.problems)} thing(s) to fix:")
    for p in files.problems[:MAX_SHOWN]:
        say(f"  {p.file}, {p}" if several else f"  {p}")
    if len(files.problems) > MAX_SHOWN:
        say(f"  ... and {len(files.problems) - MAX_SHOWN} more. Fix these first.")


def _where(cases: Sequence[Case], several: bool) -> str:
    shown = [f"{c.file} row {c.row}" if several else f"row {c.row}" for c in cases[:MAX_SHOWN]]
    more = len(cases) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more else "")


def _check(args: argparse.Namespace) -> int:
    files = read_files(args.files)
    several = len(args.files) > 1
    if files.problems:
        _problems(files, several)
        say("Fix them in your spreadsheet, save, then check again.")
        return 1
    say(f"{len(files.cases)} case(s), no row to fix. Format: {files.format}.")
    notes = list(advice(files))
    long = too_long(files.cases)
    if long:
        notes.append(
            f"Too long for a judge with Ollama's usual settings: {_where(long, several)}. "
            "Shorten these answers. The test will stop rather than cut them without telling you.")
    if notes:
        say("Good to know:")
        for note in notes:
            say(f"  {note}")
    names = " ".join(_quoted(p) for p in args.files)
    say(f"Next, type: govllm test {names} --judge ministral-3:8b")
    return 0


# ── test ─────────────────────────────────────────────────────────────────────


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._]+", "-", text).strip("-")


async def _test(args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None) -> int:
    files = read_files(args.files)
    several = len(args.files) > 1
    if files.problems:
        _problems(files, several)
        say("Fix them in your spreadsheet, save, then try again. Nothing was sent to the judge.")
        return 1

    first: Path = args.files[0]
    # trust_env=False: a company proxy must not receive calls meant for this computer.
    async with httpx.AsyncClient(transport=transport, trust_env=False) as http:
        ollama = Ollama(args.ollama_url, http)
        version = await ollama.version()
        name = args.judge.removeprefix("ollama/") if args.judge else None
        found = await find_judge(ollama, name)
        judge_name = name or found.name
        client = OpenAICompatible(f"{ollama.url}/v1", http_client=http)
        judge = Judge(judge_name, client, inference_server="ollama",
                      inference_server_version=version, model_digest=found.digest)
        base = first.stem + (f"-and-{len(args.files) - 1}-more" if several else "")
        stem = f"{base}.{_slug(judge_name)}"
        progress = Progress(first.with_name(f"{stem}.answers.jsonl"), judge)
        progress.load(args.restart)

        say(f"{len(files.cases)} case(s), format: {files.format}. Judge: {judge_name}.")
        say("Loading the judge. This can take a few minutes the first time.")
        await judge.warmup()
        context = await context_size(ollama, judge_name)
        judge.num_ctx = context
        reply = judge.quirks.checklist_params(judge_name).get("max_tokens", REPLY_TOKENS)
        long = too_long(files.cases, context, min(int(reply), context // 2))
        if long and not args.allow_long:
            raise UserError(
                f"Too long for this judge: {_where(long, several)}. It would read only part of "
                "them, so I stopped before the test.\n"
                "Shorten these answers, or raise \"Context length\" in the settings of the Ollama "
                "app.\nTo test them anyway, add: --allow-long. The report will name them.")

        saved = sum(c.id in progress.results for c in files.cases)
        if saved:
            say(f"{saved} answer(s) already saved are used again. To ask every case again, add: "
                "--restart")
        progress.start()
        line = _Progress()
        began = datetime.now()
        try:
            await run(judge, ollama, files.cases, progress, line.show)
        finally:
            line.end()
        if saved < len(files.cases):
            say(f"Done in {duration((datetime.now() - began).total_seconds())}.")

    results = {c.id: progress.results[c.id] for c in files.cases}
    outputs: list[tuple[str, Path]] = []
    card = None
    if files.format == "detailed":
        say("Calculating the verdicts.")
        card = build_card(judge_name, files.corpus(), {k: [r] for k, r in results.items()},
                          annotators=args.annotators,
                          corpus_name=", ".join(p.name for p in args.files))
        for suffix, text in (("card.json", card.to_json()), ("card.md", card.to_markdown())):
            path = first.with_name(f"{stem}.{suffix}")
            path.write_text(text, encoding="utf-8")
            outputs.append(("Identity card", path))
    page = first.with_name(f"{stem}.report.html")
    page.write_text(render(judge_name, files.format, files.cases, results,
                           created=datetime.now(), annotators=args.annotators, long_cases=long,
                           card=card), encoding="utf-8")
    for sentence in summary(files.cases, results, card):
        say(sentence)
    say(f"Report: {page}")
    for label, path in outputs:
        say(f"{label}: {path}")
    if card is None:
        say(SIMPLE_NOTE + files.cases[0].criterion.id)
    if not args.no_open and sys.stdout.isatty():
        webbrowser.open(page.resolve().as_uri())
    return 0


# ── entry point ──────────────────────────────────────────────────────────────


def _unexpected(e: Exception) -> str:
    """Where it failed, without the message: it could contain the person's text."""
    frames = traceback.extract_tb(e.__traceback__)
    where = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "unknown"
    return (f"Something unexpected happened. Your file was not changed.\n"
            f"Please report it at {ISSUES} with this line: "
            f"govllm {__version__}, {type(e).__name__}, {where}")


def main(argv: Sequence[str] | None = None, *,
         transport: httpx.AsyncBaseTransport | None = None) -> int:
    """Run a command and return its exit code. `transport` replaces the network in tests."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")  # an accent never stops an old Windows terminal
    try:
        parser = _parser()
        args = parser.parse_args(argv)
        if args.command == "template":
            return _template(args)
        if args.command == "check":
            return _check(args)
        if args.command == "test":
            return asyncio.run(_test(args, transport))
        parser.print_help()
        return 0
    except UserError as e:
        sys.stderr.write(f"{e}\n")
        return 1
    except KeyboardInterrupt:
        sys.stderr.write("\nStopped. The answers already given are saved. To continue, type the "
                         "same command.\n")
        return 130
    except OSError as e:
        name = e.filename or "a file"
        sys.stderr.write(f"I cannot read or write {name}. Close it if it is open elsewhere, check "
                         "that the folder exists and that there is free disk space, then try "
                         "again.\n")
        return 1
    except Exception as e:
        if os.environ.get("GOVLLM_DEBUG"):
            raise
        sys.stderr.write(_unexpected(e) + "\n")
        return 1
