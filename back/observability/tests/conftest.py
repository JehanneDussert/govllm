# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

"""The tests run without the observability service's environment.

ObservabilitySettings (shared/config.py) requires 8 variables, and main.py and
services/prometheus_client.py read them at import time. Placeholders are set here, only
where a variable is missing (a real environment, e.g. inside the container, wins).
The placeholder hosts use the reserved .invalid TLD: nothing can be reached with them.
"""

import os
import sys
from pathlib import Path

_PLACEHOLDERS = {
    "LANGFUSE_PUBLIC_KEY": "unit-test",
    "LANGFUSE_SECRET_KEY": "unit-test",
    "LANGFUSE_HOST": "http://langfuse.invalid",
    "PROMETHEUS_URL": "http://prometheus.invalid",
    "GRAFANA_URL": "http://grafana.invalid",
    "GRAFANA_SERVICE_TOKEN": "unit-test",
    "BENCHMARK_MODELS": "[]",
    "ALLOWED_ORIGINS": "[]",
}
for _k, _v in _PLACEHOLDERS.items():
    os.environ.setdefault(_k, _v)

# Service root (back/observability) on sys.path: `services.*` and `routers.*` imports
# work without PYTHONPATH=.
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
