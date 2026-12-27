# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Fake Ollama for the tests: no model. /ctl/scenario.json says what fails; every body
received on /api/generate is appended to /ctl/bodies.jsonl."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CTL = Path("/ctl")
GOOD = '{"answers": {"q1": true, "q2": true, "q3": true, "q4": true}, "reason": "RAW_MARKER"}'
state = {"checklists": 0}
threads = json.loads((CTL / "scenario.json").read_text()).get("threads", 10)
print(f"n_threads = {threads}", file=sys.stderr, flush=True)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        sc = json.loads((CTL / "scenario.json").read_text())
        if self.path == "/api/version":
            return self.out({"version": "0.32.15"})
        changed = state["checklists"] >= sc.get("digest_changes_after", 10**9)
        self.out({"models": [{"name": n, "digest": "0" * 64 if changed else d} for n, d in sc["models"].items()]})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path != "/api/generate":
            return self.out({"model_info": {}, "details": {}, "capabilities": []})
        sc = json.loads((CTL / "scenario.json").read_text())
        ping = b"ping /no_think" in body
        if not ping:
            state["checklists"] += 1
        with (CTL / "bodies.jsonl").open("a") as f:
            f.write(json.dumps({"ping": ping, "body": body.decode()}) + "\n")
        time.sleep(sc.get("delay", 0))
        fail = None if ping else sc.get("fail", {}).get(str(state["checklists"]))
        if fail == "http500":
            return self.out({"error": "simulated"}, 500)
        self.out({"model": "x", "response": "RAW_MARKER no json here" if fail == "nojson" else GOOD,
                  "done": True, "prompt_eval_count": 9, "eval_count": 20})


ThreadingHTTPServer(("0.0.0.0", 11434), H).serve_forever()
