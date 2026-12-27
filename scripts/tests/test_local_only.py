# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""The stack is reachable from this machine only, and LiteLLM requires its key.

Most services have no authentication: a port published without an address is open to
the whole network. No Docker needed: these tests read the files of infra/.
"""

import re
from pathlib import Path

import pytest
import yaml

INFRA = Path(__file__).resolve().parents[2] / "infra"
COMPOSE_FILES = sorted(INFRA.glob("*compose*.y*ml"))


class ComposeLoader(yaml.SafeLoader):
    """Also reads Compose's own tags, such as `!override`."""


def _untagged(loader, _suffix, node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


ComposeLoader.add_multi_constructor("!", _untagged)


def open_ports(text: str) -> list[str]:
    """Every way a service is open to the network, as "service: port"."""
    services = yaml.load(text, Loader=ComposeLoader).get("services") or {}  # noqa: S506
    found = []
    for name, service in services.items():
        if (service or {}).get("network_mode") == "host":
            found.append(f"{name}: network_mode host")
        for port in (service or {}).get("ports") or []:
            local = (port.get("host_ip") == "127.0.0.1" if isinstance(port, dict)
                     else str(port).startswith("127.0.0.1:"))
            if not local:
                found.append(f"{name}: {port}")
    return found


def test_compose_files_are_found():
    assert {"docker-compose.yml", "docker-compose.dev.yml", "docker-compose.prod.yml"} <= {
        f.name for f in COMPOSE_FILES}


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda p: p.name)
def test_ports_are_published_on_this_machine_only(path):
    assert open_ports(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("definition", [
    'ports: ["5173:5173"]',
    "ports: [5173]",
    'ports: ["0.0.0.0:5173:5173"]',
    'ports: ["192.168.1.2:5173:5173"]',
    'ports: ["[::]:5173:5173"]',
    'ports: !override ["5173:5173"]',
    'ports: ["${ADDRESS}:5173:5173"]',
    "ports: [{target: 80, published: 5173}]",
    "ports: [{target: 80, published: 5173, host_ip: 0.0.0.0}]",
    "network_mode: host",
])
def test_an_open_port_is_detected(definition):
    assert open_ports(f"services:\n  front:\n    {definition}\n")


def test_litellm_receives_the_key_its_configuration_reads():
    # Under another name, LiteLLM starts without a key and accepts every request
    config = yaml.safe_load((INFRA / "litellm_config.yaml").read_text(encoding="utf-8"))
    variable = re.fullmatch(r"os\.environ/(\w+)", config["general_settings"]["master_key"])[1]
    compose = yaml.load((INFRA / "docker-compose.yml").read_text(encoding="utf-8"), Loader=ComposeLoader)  # noqa: S506
    assert variable in compose["services"]["litellm"]["environment"]
