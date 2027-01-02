# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Checks of the CI job "new-installation" (.github/workflows/ci.yml), on a throwaway runner.

Reads infra/.env and never prints a value from it. Standard library only.
"""

import base64
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LANGFUSE = "http://127.0.0.1:3000"
SERVICES = {"llm-gateway": 8001, "observability": 8002, "evaluation": 8003}
SECRETS = ("LITELLM_API_KEY", "LANGFUSE_DB_PASSWORD", "LANGFUSE_SECRET_KEY",
           "LANGFUSE_NEXTAUTH_SECRET", "LANGFUSE_SALT", "LANGFUSE_INIT_USER_PASSWORD",
           "GRAFANA_ADMIN_PASSWORD")


def settings() -> dict[str, str]:
    lines = Path("infra/.env").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and line[0] != "#")


def wait(url: str, seconds: int = 180) -> None:
    end = time.monotonic() + seconds
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    print(f"ok: {url}")
                    return
        except OSError:
            pass
        if time.monotonic() > end:
            raise SystemExit(f"FAILED: no answer from {url}")
        time.sleep(2)


def projects(public: str, secret: str) -> tuple[int, list[str]]:
    token = base64.b64encode(f"{public}:{secret}".encode()).decode()
    request = urllib.request.Request(f"{LANGFUSE}/api/public/projects",
                                     headers={"Authorization": f"Basic {token}"})
    try:
        with urllib.request.urlopen(request, timeout=20) as r:
            return r.status, [p["name"] for p in json.load(r)["data"]]
    except urllib.error.HTTPError as e:
        return e.code, []


def signed_in(email: str, password: str) -> bool:
    jar = http.cookiejar.CookieJar()
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base = "http://localhost:3000/api/auth"  # NEXTAUTH_URL: the cookies belong to this name
    token = json.load(browser.open(f"{base}/csrf", timeout=20))["csrfToken"]
    form = {"csrfToken": token, "email": email, "password": password, "json": "true"}
    try:
        browser.open(f"{base}/callback/credentials", urllib.parse.urlencode(form).encode(),
                     timeout=20).close()
    except urllib.error.HTTPError:
        return False
    user = json.load(browser.open(f"{base}/session", timeout=20)).get("user") or {}
    return user.get("email") == email


def check(what: str, ok: bool) -> None:
    print(f"{'ok' if ok else 'FAILED'}: {what}")
    if not ok:
        raise SystemExit(1)


def main() -> None:
    if os.environ.get("CI") != "true":
        raise SystemExit("For CI only: this checks the services started by the CI job.")
    env = settings()
    mode = sys.argv[1]
    if mode == "--no-secret-in":
        log = Path(sys.argv[2]).read_text(encoding="utf-8", errors="replace")
        check("the log is not empty", bool(log.strip()))
        for name in SECRETS:
            check(f"{name} is not in the logs", env[name] not in log)
        return
    wait(f"{LANGFUSE}/api/public/health")
    status, names = projects(env["LANGFUSE_PUBLIC_KEY"], env["LANGFUSE_SECRET_KEY"])
    if mode == "--nothing-created":
        check("no project and no key were created", status == 401)
        return
    check("the generated keys open the GovLLM project", (status, names) == (200, ["GovLLM"]))
    check("another key is refused", projects(env["LANGFUSE_PUBLIC_KEY"], "sk-lf-no")[0] == 401)
    email = env["LANGFUSE_INIT_USER_EMAIL"]
    check("the generated account signs in", signed_in(email, env["LANGFUSE_INIT_USER_PASSWORD"]))
    check("another password is refused", not signed_in(email, "not-the-password"))
    for port in SERVICES.values():
        wait(f"http://127.0.0.1:{port}/health", 90)


if __name__ == "__main__":
    main()
