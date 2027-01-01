# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""The integration tests never run against anything but their throwaway instances.

They empty tables: on 2026-10-24 an earlier version emptied the deployment's
(docs/incident_2026-10-24_eval_results.md). Here they are started with other settings, and must
all be skipped without opening a single connection. No Docker needed. run.sh completes this
proof with a decoy PostgreSQL that accepts writes.
"""

import os
import re
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

EVALUATION = Path(__file__).resolve().parents[1]
TEST_SETTINGS = {
    "ARENA_DB_URL": "postgresql://itest:x@govllm-itest-pg:5433/govllm_itest",
    "GOVLLM_DB_SCHEMA": "govllm_itest",
    "REDIS_URL": "redis://govllm-itest-redis:6380/0",
}


@pytest.fixture
def server():
    """A listener in place of the real servers; records each connection it receives."""
    s = socket.create_server(("127.0.0.1", 0))
    connections = []

    def accept():
        while True:
            try:
                c, peer = s.accept()
            except OSError:
                return
            connections.append(peer)
            c.close()

    threading.Thread(target=accept, daemon=True).start()
    yield s.getsockname()[1], connections
    s.close()


@pytest.mark.parametrize("changed", [
    # a real deployment: other host, port, database, schema and Redis
    {"ARENA_DB_URL": "postgresql://langfuse:x@127.0.0.1:{port}/langfuse", "GOVLLM_DB_SCHEMA": "govllm",
     "REDIS_URL": "redis://127.0.0.1:{port}/0"},
    # one wrong setting is enough
    {"ARENA_DB_URL": "postgresql://itest:x@127.0.0.1:{port}/govllm_itest"},
    {"GOVLLM_DB_SCHEMA": "govllm"},
    {"REDIS_URL": "redis://127.0.0.1:{port}/0"},
], ids=["deployment", "database", "schema", "redis"])
def test_other_settings_skip_every_test_without_connecting(changed, server):
    port, connections = server
    env = {**os.environ, **TEST_SETTINGS, **{k: v.format(port=port) for k, v in changed.items()}}
    r = subprocess.run([sys.executable, "-m", "pytest", "tests/integration", "-q", "-p", "no:cacheprovider"],
                       cwd=EVALUATION, env=env, capture_output=True, text=True, timeout=120)
    last = r.stdout.strip().splitlines()[-1]
    assert r.returncode == 0 and re.search(r"\b[1-9]\d* skipped\b", last), r.stdout + r.stderr
    assert not any(w in last for w in ("passed", "failed", "error")), last
    assert connections == []
