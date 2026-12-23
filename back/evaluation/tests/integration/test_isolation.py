# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""The test network gives no route to the deployment: its containers and the ports it publishes
on the host. Meaningful on a machine where the stack runs; elsewhere nothing listens there anyway.
"""

import socket

import pytest
from conftest import PG_HOST, PG_PORT, REDIS_HOST, REDIS_PORT


def _reachable(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=2).close()
        return True
    except OSError:
        return False


def _gateway() -> str:
    return socket.gethostbyname(socket.gethostname()).rsplit(".", 1)[0] + ".1"


def test_control_the_test_instances_are_reachable():
    assert _reachable(PG_HOST, PG_PORT) and _reachable(REDIS_HOST, REDIS_PORT)


@pytest.mark.parametrize("port", [5432, 6379])
@pytest.mark.parametrize("host", ["langfuse-db", "redis", "host.docker.internal", "gateway"])
def test_no_route_to_the_deployment(host, port):
    assert not _reachable(_gateway() if host == "gateway" else host, port)
