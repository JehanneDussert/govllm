# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""No model is called: the real LiteLLM image and the real runner, a fake Ollama.
Needs Docker. Uses the trial-* names, so never run it during a night.

    python scripts/candidate_full_run/tests/integration.py
"""
import contextlib
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import full_run as fr  # noqa: E402

ct = fr.ct
SLUG = "qwen3.5-9b"
out = Path(tempfile.mkdtemp(prefix="fullrun-"))
ctl = out / "ctl"
for d in ("work", "passes", "ctl"):
    (out / d).mkdir()
FAR = dt.datetime.now() + dt.timedelta(hours=1)
failures = []


def scenario(**kw) -> None:
    (ctl / "scenario.json").write_text(json.dumps(
        {"models": {ct.MODELS[s]: fr.DIGESTS[s] for s in fr.SLUGS}, **kw}))
    (ctl / "bodies.jsonl").write_text("")


def bodies() -> list[dict]:
    return [json.loads(x) for x in (ctl / "bodies.jsonl").read_text().splitlines()]


def expect(name: str, good: bool, detail: str = "") -> None:
    print(("PASS " if good else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    if not good:
        failures.append(name)


def one(label: str, order: str, deadline=FAR) -> tuple[str, str]:
    """(what stopped the pass or "", what was printed)"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            fr.run_pass(out, SLUG, label, order, deadline)
            why = ""
        except fr.Stop as e:
            why = str(e)
    return why, buf.getvalue()


def wait_stub(name: str) -> None:
    for _ in range(60):
        if ct.ok("exec", name, "python", "-c", "import urllib.request as u;u.urlopen('http://localhost:11434/api/version')"):
            return
        time.sleep(0.5)
    raise RuntimeError("stub does not answer")


ct.wait_ollama = wait_stub
scenario()
try:
    (out / "work" / "litellm.yaml").write_text(fr.litellm_config(), encoding="utf-8")
    ct.docker("network", "create", "--internal", ct.NET)
    ct.docker("run", "-d", "--name", ct.OLLAMA, "--network", ct.NET, "-v", f"{ctl}:/ctl",
              "-v", f"{Path(__file__).with_name('stub_ollama.py')}:/stub.py:ro", ct.RUNNER_IMAGE, "python", "/stub.py")
    ct.docker("run", "-d", "--name", ct.LITELLM, "--network", ct.NET, "--memory", "1g",
              "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True",
              "-v", f"{out / 'work' / 'litellm.yaml'}:/app/config.yaml:ro", ct.images()[1],
              "--config", "/app/config.yaml", "--port", "4000")

    # 1. A clean pass
    why, text = one("orig-r1", "original")
    clean = bodies()
    d = ct.load_json(out / "passes" / f"{SLUG}_orig-r1.json", {"rows": []})
    first = json.loads(clean[0]["body"]) if clean else {}
    expect("clean pass: 49 cases kept, 10 threads", not why and len(d["rows"]) == 49 and d["threads_in_logs"] == ["10"], why)
    expect("49 calls to Ollama, no hidden retry", len(clean) == 49, str(len(clean)))
    expect("Ollama receives think=false, 10 threads, context 8192, temperature 0, no token limit, no /no_think",
           first.get("think") is False and first["options"] == {"temperature": 0.0, "num_ctx": 8192, "num_thread": 10}
           and "/no_think" not in "".join(b["body"] for b in clean), str(first.get("options")))
    expect("published order of the cases", [r["case_id"] for r in d["rows"]] == [c["id"] for c in fr.load_cases()])
    expect("every row: digest, Ollama version, attempt", all(
        r["result"]["fingerprint"]["model_digest"] == fr.DIGESTS[SLUG] and r["answered_by_attempt"] == 1
        and r["result"]["fingerprint"]["inference_server_version"] == "0.32.15" for r in d["rows"]))
    expect("no answer printed", "RAW_MARKER" not in text and "RAW_MARKER" not in (out / "run.log").read_text(encoding="utf-8"))

    # 2. Failures: case 3 without JSON once, case 5 HTTP 500 twice, case 7 three times without JSON
    #    (checklist calls: case 3 = 3,4 / case 4 = 5 / case 5 = 6,7,8 / case 6 = 9 / case 7 = 10,11,12)
    scenario(fail={"3": "nojson", "6": "http500", "7": "http500", "10": "nojson", "11": "nojson", "12": "nojson"})
    why, text = one("orig-r2", "original")
    rows = ct.load_json(out / "passes" / f"{SLUG}_orig-r2.json", {"rows": []})["rows"]
    got = bodies()
    expect("pass with failures is kept, 49 cases", not why and len(rows) == 49, why)
    expect("attempt that gave the answer is recorded",
           [r["answered_by_attempt"] for r in rows[:8]] == [1, 1, 2, 1, 3, 1, None, 1], str([r["answered_by_attempt"] for r in rows[:8]]))
    expect("unusable answer kept with its status", rows[6]["result"]["status"] == "json_error")
    expect("the case after a retry is marked", [r["previous_case_retried"] for r in rows[2:9]] == [False, True, False, True, False, True, False])
    seq = [b["body"] for b in got if not b["ping"]]
    pings = [b["body"] for b in got if b["ping"]]
    dedup = [b for i, b in enumerate(seq) if i == 0 or b != seq[i - 1]]
    expect("warm-ups: 5, one before each retry", len(pings) == 5, str(len(pings)))
    expect("after a warm-up, bytes received by Ollama are those of the clean pass", dedup == [b["body"] for b in clean])
    ping = json.loads(pings[0])
    print("     warm-up body received by Ollama:", {k: v for k, v in ping.items() if k != "prompt"}, repr(ping["prompt"]))
    expect("warm-up keeps threads and context (no reload)", (ping["options"]["num_thread"], ping["options"]["num_ctx"]) == (10, 8192))
    expect("no answer printed with failures", "RAW_MARKER" not in text)

    # 3. The digest changes during a pass
    scenario(digest_changes_after=4)
    why, text = one("orig-r3", "original")
    expect("changed digest stops the pass, nothing kept", "after 4 cases" in why and "the stack changed" in text
           and not (out / "passes" / f"{SLUG}_orig-r3.json").exists(), why)

    # 4. Cut by the deadline, then redone from the start
    scenario(delay=0.4)
    why, _ = one("rev-r1", "reversed", dt.datetime.now() + dt.timedelta(seconds=14))
    partial = out / "work" / f"{SLUG}_rev-r1.jsonl"
    n = len(partial.read_text(encoding="utf-8").splitlines()) if partial.exists() else 0
    expect("deadline cuts the pass, answers so far are on disk", "reached" in why and 0 < n < 49, f"{n} cases, {why}")
    scenario()
    why, _ = one("rev-r1", "reversed")
    d = ct.load_json(out / "passes" / f"{SLUG}_rev-r1.json", {"rows": []})
    expect("the pass is redone in full, the cut one is kept aside", not why and len(d["rows"]) == 49 and len(bodies()) == 49
           and len(list((out / "aside").glob("*rev-r1_interrupted*"))) == 1, why)

    # 5. Wrong number of threads
    scenario(threads=8)
    why, _ = one("perm-r1", "permuted")
    expect("8 threads: pass set aside, night stopped", "instead of 10" in why and not (out / "passes" / f"{SLUG}_perm-r1.json").exists()
           and len(list((out / "aside").glob("*INVALID_THREADS*"))) == 1, why)

    # 6. The server never answers
    scenario(fail={str(i): "http500" for i in range(1, 200)})
    why, _ = one("perm-r2", "permuted")
    expect("5 cases in a row without the server: stop", "after 5 cases" in why, why)
finally:
    fr.stack_down()
    shutil.rmtree(out, ignore_errors=True)
print("RESULT:", f"{len(failures)} failure(s) {failures}" if failures else "all passed")
sys.exit(bool(failures))
