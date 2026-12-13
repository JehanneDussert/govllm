"""Unit and golden tests run without the evaluation service's environment.

EvaluationSettings (shared/config.py) requires 10 variables, and several service modules
read them at import time (db/database.py, services/inference_stack.py,
services/judge_config.py, jobs/eval_runner.py, ...). The judge engine itself
(services/judge.py) does not: it gets its settings and HTTP client when built. Placeholders are set here, only
where a variable is missing (a real environment, e.g. inside the container, wins).
The placeholder hosts use the reserved .invalid TLD: nothing can be reached with them.
The integration tests keep their own guard (tests/integration/conftest.py): with these
placeholders they are skipped.
"""

import os
import sys
from pathlib import Path

_PLACEHOLDERS = {
    "LITELLM_BASE_URL": "http://litellm.invalid",
    "LITELLM_API_KEY": "unit-test-key",
    "LANGFUSE_PUBLIC_KEY": "unit-test",
    "LANGFUSE_SECRET_KEY": "unit-test",
    "LANGFUSE_HOST": "http://langfuse.invalid",
    "REDIS_URL": "redis://redis.invalid:6379/0",
    "ARENA_DB_URL": "postgresql://unit:test@postgres.invalid:5432/unit_test",
    "BENCHMARK_MODELS": "[]",
    "EVAL_INTERVAL_SECONDS": "60",
    "ALLOWED_ORIGINS": "[]",
}
for _k, _v in _PLACEHOLDERS.items():
    os.environ.setdefault(_k, _v)

# Service root (back/evaluation) on sys.path: `services.*`, `db.*`, `jobs.*` imports
# work without PYTHONPATH=.
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
