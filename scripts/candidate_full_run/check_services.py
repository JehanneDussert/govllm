#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Read-only: state and answers of the 12 services of the deployment, database included.

    python check_services.py [seconds to wait for all of them to answer]
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SERVICES = ["redis", "langfuse-db", "ollama", "litellm", "prometheus", "langfuse", "grafana",
            "llm-gateway", "observability", "evaluation", "front", "caddy"]
L = "http://localhost:"
SQL = ("SELECT s.relname||'='||(xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c "
       "FROM govllm.%I', s.relname), false, true, '')))[1]::text "
       "FROM pg_stat_user_tables s WHERE s.schemaname='govllm' ORDER BY 1")
STATE = ('{"id":"{{.Id}}","image":"{{.Image}}","status":"{{.State.Status}}",'
         '"restart":"{{.HostConfig.RestartPolicy.Name}}",'
         '"networks":"{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}",'
         '"mounts":"{{range .Mounts}}{{.Type}}:{{.Destination}} {{end}}"}')


def docker(*a: str) -> str:
    try:
        p = subprocess.run(["docker", *a], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        return "ERR timeout"
    return p.stdout.strip() if p.returncode == 0 else "ERR " + p.stderr.strip()[-200:]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def http(url: str, any_status: bool = False) -> tuple[bool, str]:
    try:
        code = urllib.request.build_opener(NoRedirect).open(url, timeout=15).status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:  # reported, never raised
        return False, f"{type(e).__name__}: {e}"[:150]
    return any_status or code == 200, f"HTTP {code}"


def database() -> tuple[bool, list[str]]:
    r = docker("exec", "langfuse-db", "psql", "-U", "langfuse", "-d", "langfuse", "-At", "-c", SQL).split()
    return bool(r) and all("=" in x for x in r), r


def redis() -> tuple[bool, list[str]]:
    r = [docker("exec", "redis", "redis-cli", *c) for c in (["PING"], ["EXISTS", "config:judge"])]
    return r == ["PONG", "1"], r


CHECKS = {
    "redis": redis, "langfuse-db": database,
    "caddy": lambda: http(L + "80/", any_status=True),
    "ollama": lambda: http(L + "11434/api/version"),
    "litellm": lambda: http(L + "4000/health/liveliness"),
    "prometheus": lambda: http(L + "9090/-/healthy"),
    "grafana": lambda: http(L + "3001/api/health"),
    "langfuse": lambda: http(L + "3000/api/public/health"),
    "front": lambda: http(L + "5173/"),
    "llm-gateway": lambda: http(L + "8001/health"),
    "observability": lambda: http(L + "8002/health"),
    "evaluation": lambda: http(L + "8003/health"),
    "evaluation->redis": lambda: http(L + "8003/config/judge"),
    "evaluation->database": lambda: http(L + "8003/groundtruth/validity"),
}


def collect(wait: float = 0) -> dict:
    end = time.time() + wait
    while True:
        with ThreadPoolExecutor(8) as ex:
            res = dict(zip(CHECKS, ex.map(lambda f: f(), CHECKS.values())))
        if all(ok for ok, _ in res.values()) or time.time() >= end:
            break
        time.sleep(5)
    states = {}
    for n in SERVICES:
        s = docker("inspect", n, "--format", STATE)
        states[n] = json.loads(s) if s.startswith("{") else {"status": s}
    return {"at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ok": all(ok for ok, _ in res.values()) and all(s["status"] == "running" for s in states.values()),
            "checks": {k: {"ok": ok, "detail": d} for k, (ok, d) in res.items()}, "containers": states}


def differences(before: dict, after: dict) -> list[str]:
    """What changed between two collect(): container configuration, table row counts."""
    out = [f"{n}: {k} changed" for n in SERVICES for k in before["containers"][n]
           if before["containers"][n][k] != after["containers"][n].get(k)]
    if before["checks"]["langfuse-db"]["detail"] != after["checks"]["langfuse-db"]["detail"]:
        out.append("langfuse-db: row counts changed")
    return out


def show(r: dict) -> None:
    for k, c in r["checks"].items():
        print("OK  " if c["ok"] else "BAD ", k, c["detail"])
    print(f"{sum(s['status'] == 'running' for s in r['containers'].values())}/12 containers running")


if __name__ == "__main__":
    result = collect(float(sys.argv[1]) if len(sys.argv) > 1 else 0)
    show(result)
    sys.exit(0 if result["ok"] else 1)
