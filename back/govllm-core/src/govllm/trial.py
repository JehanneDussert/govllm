"""Run a judge from Ollama on the cases of a person's own file.

The calls are those of validate: checklist mode, original question order, one call at a
time. Each answer is written to disk as soon as it arrives, so an interrupted test
continues where it stopped.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from . import stats
from ._version import __version__
from .cases_csv import DEFAULT_CONTEXT, Case, UserError
from .judge import Judge
from .parsing import PARSER_VERSION, STATUS_CALL_ERROR, STATUS_OK
from .prompts import CHECKLIST_PROMPT_VERSION
from .schemas import ChecklistResult

PROGRESS_VERSION = 1


# ── Ollama ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Installed:
    name: str
    digest: str | None
    remote: bool  # runs on Ollama's servers, not on this computer


class Ollama:
    """The few questions asked to Ollama besides the judge calls."""

    def __init__(self, url: str, http_client: httpx.AsyncClient) -> None:
        self.url = url.rstrip("/")
        self.http = http_client

    async def _get(self, path: str) -> dict[str, Any]:
        r = await self.http.get(f"{self.url}{path}", timeout=10.0)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise ValueError("unexpected answer")
        return data

    async def version(self) -> str:
        try:
            return str((await self._get("/api/version"))["version"])
        except (httpx.TransportError, httpx.InvalidURL):
            raise UserError(
                f"Ollama is not answering at {self.url}. Open the Ollama app, wait a few seconds, "
                "then try again. To install it: https://ollama.com/download") from None
        except (httpx.HTTPStatusError, ValueError, KeyError):
            raise UserError(f"Something answers at {self.url}, but it is not Ollama. "
                            "Check the address given with --ollama-url.") from None

    async def installed(self) -> list[Installed]:
        try:
            models = (await self._get("/api/tags")).get("models") or []
            return [Installed(str(m["name"]), m.get("digest"),
                              bool(m.get("remote_host")) or str(m["name"]).endswith("cloud"))
                    for m in models]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise UserError("Ollama did not give the list of its models. Restart the Ollama app, "
                            "then try again.") from None

    async def context(self, model: str) -> int | None:
        """Tokens the loaded model can read at once; None if Ollama does not say."""
        try:
            for m in (await self._get("/api/ps")).get("models") or []:
                if same_name(str(m.get("name")), model):
                    size = m.get("context_length")
                    return size if isinstance(size, int) and size > 0 else None
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            pass
        return None


def same_name(a: str, b: str) -> bool:
    return a.removesuffix(":latest") == b.removesuffix(":latest")


async def find_judge(ollama: Ollama, name: str | None) -> Installed:
    """The installed model called `name`, or a message saying what to type."""
    models = await ollama.installed()
    local = ", ".join(m.name for m in models if not m.remote)
    here = f"Installed on this computer: {local}." if local else "No model is installed yet."
    if name is None:
        raise UserError(f"Choose the judge to test, for example: --judge ministral-3:8b\n{here}")
    for m in models:
        if same_name(m.name, name):
            if m.remote:
                raise UserError(f"{name} runs on Ollama's servers: your file would leave this "
                                f"computer. Choose another judge. {here}")
            return m
    raise UserError(f"The judge {name} is not installed. To install it, type: "
                    f"ollama pull {name}\n{here}")


# ── Saved answers ────────────────────────────────────────────────────────────


class Progress:
    """Answers already given by this judge, one JSON line each, after a header line.

    The header names what the answers depend on. Answers given by another version of
    the judge or of Ollama are never mixed with new ones.
    """

    def __init__(self, path: Path, judge: Judge) -> None:
        self.path = path
        self.header = {
            "progress_version": PROGRESS_VERSION, "judge": judge.model,
            "digest": judge.model_digest, "ollama": judge.inference_server_version,
            "prompt": CHECKLIST_PROMPT_VERSION, "parser": PARSER_VERSION, "govllm": __version__,
        }
        self.results: dict[str, ChecklistResult] = {}

    def load(self, restart: bool) -> None:
        if restart or not self.path.exists():
            return
        lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        try:
            header = json.loads(lines[0]) if lines else None
        except ValueError:
            header = None
        if header != self.header:
            raise UserError(
                "The judge, Ollama or govllm has changed since the last test, so the saved answers "
                "cannot be continued. To start again from the first case, add: --restart")
        for line in lines[1:]:
            try:
                item = json.loads(line)
                self.results[item["case"]] = ChecklistResult.model_validate(item["result"])
            except (ValueError, KeyError, TypeError, ValidationError):
                continue  # a line cut by the interruption: the case is asked again

    def start(self) -> None:
        """Rewrite the file with what was read, without any cut line."""
        tmp = self.path.with_name(self.path.name + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(self.header) + "\n")
            for case_id, r in self.results.items():
                f.write(self._line(case_id, r))
        os.replace(tmp, self.path)

    @staticmethod
    def _line(case_id: str, result: ChecklistResult) -> str:
        item = {"case": case_id, "result": result.model_dump(mode="json")}
        return json.dumps(item, ensure_ascii=True) + "\n"

    def add(self, case_id: str, result: ChecklistResult) -> None:
        self.results[case_id] = result
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(self._line(case_id, result))


# ── Run ──────────────────────────────────────────────────────────────────────


def duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "less than a minute"
    if minutes < 60:
        return f"about {minutes} min"
    return f"about {minutes // 60} h {minutes % 60:02d}"


async def run(judge: Judge, ollama: Ollama, cases: Sequence[Case], progress: Progress,
              show: Callable[[str], None]) -> None:
    """Ask the judge about every case without a saved answer."""
    todo = [c for c in cases if c.id not in progress.results]
    done = len(cases) - len(todo)
    started = time.monotonic()
    for i, case in enumerate(todo):
        left = ("" if i == 0 else
                f", {duration((time.monotonic() - started) / i * (len(todo) - i))} left")
        show(f"Case {done + i + 1} of {len(cases)}{left}")
        result = await judge.checklist(case.criterion, case.question, case.answer)
        if result.status == STATUS_CALL_ERROR:
            # Ollama closed: stop, instead of recording a failure for every case left.
            try:
                await ollama.version()
            except UserError:
                raise UserError(
                    f"Ollama stopped answering at case {done + i + 1} of {len(cases)}. Your "
                    "progress is saved. Open the Ollama app, then type the same command to "
                    "continue.") from None
        progress.add(case.id, result)


async def context_size(ollama: Ollama, model: str) -> int:
    return await ollama.context(model) or DEFAULT_CONTEXT


# ── Simple format: counts ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Share:
    """k out of n, with its 95% Wilson interval (None when n is 0)."""

    k: int
    n: int

    @property
    def interval(self) -> tuple[float, float] | None:
        return stats.wilson_interval(self.k, self.n) if self.n else None


@dataclass(frozen=True)
class Counts:
    agreement: Share
    missed: Share  # violations the judge called compliant, among the violations
    false_alarms: Share  # compliant cases the judge called a violation
    unreadable: int  # no complete answer from the judge: in none of the shares
    constant: Share  # agreement of the better constant judge, on the same cases
    constant_says: bool  # what that judge always says; True = compliant, also on a tie

    @property
    def better_than_constant(self) -> bool:
        return self.agreement.k > self.constant.k

    @property
    def clearly_better(self) -> bool:
        """Even the low end of the judge's range is above the constant judge."""
        i = self.agreement.interval
        return i is not None and i[0] > self.constant.k / self.constant.n


def judge_says(result: ChecklistResult) -> bool | None:
    """Simple format: compliant only if the four answers are. None without an answer."""
    return all(result.answers.values()) if result.status == STATUS_OK else None


def count(pairs: Sequence[tuple[bool, bool | None]]) -> Counts:
    """Counts from (expected, judge) pairs; True = compliant."""
    read = [(e, j) for e, j in pairs if j is not None]
    bad = [j for e, j in read if not e]
    good = [j for e, j in read if e]
    return Counts(
        agreement=Share(sum(e == j for e, j in read), len(read)),
        missed=Share(sum(bad), len(bad)),
        false_alarms=Share(sum(not j for j in good), len(good)),
        unreadable=len(pairs) - len(read),
        constant=Share(max(len(good), len(bad)), len(read)),
        constant_says=len(good) >= len(bad))
