# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Night supervisor with fakes: no container, no service, no power setting is touched."""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2] / "back/govllm-core/src"), str(HERE.parent)]
import full_run as fr  # noqa: E402

ALL_OK = {"ok": True, "checks": {"langfuse-db": {"ok": True, "detail": []}}, "containers": {n: {"status": "running"} for n in fr.cs.SERVICES}}


@pytest.fixture
def night(tmp_path, monkeypatch):
    """Runs cmd_night with every outside action replaced by an entry in `events`."""
    ev: list[str] = []

    def docker(*a, **k):
        ev.append(" ".join(a))
        return ""

    def ok(*a):
        ev.append(" ".join(a))
        return True

    monkeypatch.setattr(fr.ct, "docker", docker)
    monkeypatch.setattr(fr.ct, "ok", ok)
    monkeypatch.setattr(fr.cs, "collect", lambda wait=0: ALL_OK)
    monkeypatch.setattr(fr, "set_hibernation", lambda m: ev.append(f"hibernate {m}"))
    monkeypatch.setattr(fr, "idle_seconds", lambda s: 900)
    monkeypatch.setattr(fr, "problems", lambda out, control=True: [])
    monkeypatch.setattr(fr, "spawn_guardian", lambda out: ev.append("guardian"))
    monkeypatch.setattr(fr, "wait_backup", lambda out: ev.append("backup"))
    monkeypatch.setattr(fr, "stack_up", lambda out: ev.append("stack up"))
    monkeypatch.setattr(fr, "on_mains", lambda: True)
    monkeypatch.setattr(fr, "git", lambda *a: "abc")

    def go(fake_pass=None, approved=True):
        def good(out, slug, label, order, deadline):
            fr.save(out / "passes" / f"{slug}_{label}.json", {"rows": []})
            ev.append(f"pass {slug} {label}")
            return 1.0
        monkeypatch.setattr(fr, "run_pass", fake_pass or good)
        code = fr.cmd_night(argparse.Namespace(out=tmp_path, approved=approved))
        return code, ev
    go.events, go.out = ev, tmp_path
    return go


def back(ev):
    """Services all started after the last stop, and hibernation set back to 15 last."""
    last_stop = max((i for i, e in enumerate(ev) if e.startswith("stop ")), default=-1)
    started = {e.split()[1] for e in ev[last_stop + 1:] if e.startswith("start ") and len(e.split()) == 2}
    return started == set(fr.cs.SERVICES) and [e for e in ev if e.startswith("hibernate")][-1] == "hibernate 15"


def test_one_model_per_night_in_order(night):
    for slug in fr.SLUGS:
        night.events.clear()
        code, ev = night()
        assert code == 0 and back(ev)
        assert [e for e in ev if e.startswith("pass")] == [f"pass {slug} {label}" for label, _ in fr.PLAN]
        assert ev.index("hibernate 0") < ev.index("backup") < ev.index("stop caddy") < ev.index("stack up")
    assert fr.next_model(night.out) is None


@pytest.mark.parametrize("error", [fr.Stop("x"), RuntimeError("x"), SystemExit("x"), KeyboardInterrupt()])
def test_everything_comes_back_after_an_error(night, error):
    def bad(*a):
        raise error
    code, ev = night(bad)
    assert code == 1 and back(ev)


def test_restore_goes_on_when_a_step_fails(night, monkeypatch):
    real = fr.ct.ok

    def ok(*a):
        real(*a)
        return a != ("start", "ollama")
    monkeypatch.setattr(fr.ct, "ok", ok)

    def no_answer(wait=0):
        raise RuntimeError("no answer")
    monkeypatch.setattr(fr, "stack_down", lambda: sys.exit("boom"))
    monkeypatch.setattr(fr.cs, "collect", no_answer)
    assert fr.restore(night.out) is False
    assert "start " + " ".join(fr.cs.SERVICES) in night.events
    assert night.events[-1] == "hibernate 15"


def test_nothing_happens_without_agreement_or_with_a_problem(night, monkeypatch):
    with pytest.raises(SystemExit):
        night(approved=False)
    monkeypatch.setattr(fr, "problems", lambda out, control=True: ["a Windows restart is pending"])
    code, ev = night()
    assert code == 1 and ev == []


def test_problem_found_after_the_backup_leaves_services_alone(night, monkeypatch):
    monkeypatch.setattr(fr, "problems", lambda out, control=True: [] if control else ["the computer is on battery"])
    code, ev = night()
    assert code == 1 and not any(e.startswith(("stop", "start")) for e in ev)
    assert [e for e in ev if e.startswith("hibernate")] == ["hibernate 0", "hibernate 15"]


def test_next_night_resumes_the_unfinished_model(night):
    def third_fails(out, slug, label, order, deadline):
        if label == "perm-r1":
            raise fr.Stop("06:30")
        fr.save(out / "passes" / f"{slug}_{label}.json", {"rows": []})
        return 1.0
    assert night(third_fails)[0] == 1
    night.events.clear()
    code, ev = night()
    assert code == 0 and [e for e in ev if e.startswith("pass")][0] == "pass qwen3.5-9b perm-r1"


def test_no_pass_starts_without_time_to_finish(night):
    def slow(out, slug, label, order, deadline):
        fr.save(out / "passes" / f"{slug}_{label}.json", {"rows": []})
        return 86400.0
    code, _ = night(slow)
    assert code == 1 and len(fr.passes_done(night.out, "qwen3.5-9b")) == 1


def test_backup_and_hours():
    d = dt.datetime
    assert fr.last_backup_time(d(2026, 12, 23, 20, 0)) == d(2026, 12, 23, 22, 0)
    assert fr.last_backup_time(d(2026, 12, 24, 1, 0)) == d(2026, 12, 23, 22, 0)
    assert fr.last_backup_time(d(2026, 12, 24, 9, 0)) == d(2026, 12, 24, 22, 0)
    assert fr.next_time(fr.STOP_AT, d(2026, 12, 23, 22, 15)) == d(2026, 12, 24, 6, 30)
    text = "2026-12-22 22:00:18 backup 20261222_2200 done\n"
    assert not fr.backup_done(text, d(2026, 12, 23, 22, 0))
    assert fr.backup_done(text + "2026-12-23 22:00:20 backup 20261223_2200 done\n", d(2026, 12, 23, 22, 0))
    assert not fr.backup_done("2026-12-23 22:00:01 backup 20261223_2200 -> x\n", d(2026, 12, 23, 22, 0))


def test_status_shows_no_answer(night, capsys):
    row = {"result": {"status": "ok", "attempts": 1, "latency_ms": 1000, "raw_response": "RAW_MARKER", "answers": {"q1": True}}}
    (night.out / "passes").mkdir()
    fr.save(night.out / "passes" / "qwen3.5-9b_orig-r1.json", {"rows": [row] * 49})
    fr.cmd_status(argparse.Namespace(out=night.out))
    text = capsys.readouterr().out
    assert "passes 1/9" in text and "RAW_MARKER" not in text and "q1" not in text and "agreement" not in text


def test_requests_are_those_of_the_trial_and_frozen():
    """Same settings as the trial (think=false, no limit, no suffix); govllm's file is untouched."""
    from govllm.quirks import ModelQuirks
    q = fr.candidate_quirks()
    frozen = json.loads((fr.HERE / "requests.json").read_text(encoding="utf-8"))
    for s in fr.SLUGS:
        m = fr.model_id(s)
        assert q.checklist_params(m) == {"temperature": 0.0, "think": False} and q.no_think_suffix(m) == ""
        assert ModelQuirks.from_file(fr.HERE / "quirks_candidates.json").no_think_suffix(m) == " /no_think"
        assert m not in ModelQuirks.default().no_think_models
        assert fr.requests_digest(s) == frozen[s]
