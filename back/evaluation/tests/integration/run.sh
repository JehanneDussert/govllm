#!/bin/sh
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Run the evaluation tests, integration tests included, against DEDICATED throwaway
# instances: a PostgreSQL and a Redis started for this run only, on a private Docker
# network created with --internal (no route to the deployment's containers or outside).
# The test runner is attached to that network only and receives no setting of the real
# deployment (no DSN, no key): the real database is unreachable from it, by construction.
# Every container is capped at 512 MB and removed at the end, even on failure.
#
#   PostgreSQL  govllm-itest-pg     port 5433, database govllm_itest, cluster_name govllm-itest,
#                                   data on tmpfs
#   Redis       govllm-itest-redis  port 6380, no persistence
#   runner      infra-evaluation image (no rebuild; ITEST_IMAGE for another one), this
#               checkout mounted read-only on /repo
#
# Second step, the proof that the guards hold: the same tests are started against a decoy
# PostgreSQL that is NOT the test instance, holds rows and would accept every write. They
# must refuse to run, and the decoy must be unchanged.
#
# conftest.py checks the identity of every connection (see its docstring) on top of this.
#
# Usage, from the repository root (or a worktree):
#     sh back/evaluation/tests/integration/run.sh [pytest args]
set -eu
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
RUN_ID="$(date +%s)$$"
NET="govllm-itest-$RUN_ID"
IMAGE="${ITEST_IMAGE:-infra-evaluation}"
DECOY_NET="govllm-itest-decoy-$RUN_ID"
DECOY="govllm-itest-decoy"
PG="govllm-itest-pg"
REDIS="govllm-itest-redis"
PASSWORD="$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')"
ENV_FILE="$(mktemp)"
OUT="$(mktemp)"

cleanup() {
  docker rm -f "$PG" "$REDIS" "$DECOY" >/dev/null 2>&1 || true
  docker network rm "$NET" "$DECOY_NET" >/dev/null 2>&1 || true
  rm -f "$ENV_FILE" "$OUT"
}

# Refuse to start if a previous run left containers behind
if docker ps -a --format '{{.Names}}' | grep -qE "^($PG|$REDIS|$DECOY)\$"; then
  echo "Leftover test containers: remove them first (docker rm -f $PG $REDIS $DECOY)" >&2
  rm -f "$ENV_FILE" "$OUT"; exit 1
fi
trap cleanup EXIT INT TERM

docker network create --internal "$NET" >/dev/null
MSYS_NO_PATHCONV=1 docker run -d --name "$PG" --network "$NET" --memory 512m \
  -e POSTGRES_USER=itest -e POSTGRES_PASSWORD="$PASSWORD" -e POSTGRES_DB=govllm_itest \
  --tmpfs /var/lib/postgresql/data \
  postgres:16-alpine -c port=5433 -c cluster_name=govllm-itest >/dev/null
MSYS_NO_PATHCONV=1 docker run -d --name "$REDIS" --network "$NET" --memory 512m \
  redis:7-alpine redis-server --port 6380 --save "" --appendonly no >/dev/null

wait_pg() {  # container, port, database
  i=0
  until docker exec "$1" pg_isready -q -h 127.0.0.1 -p "$2" -U itest -d "$3" 2>/dev/null; do
    i=$((i + 1)); [ "$i" -gt 60 ] && { echo "$1 did not start" >&2; exit 1; }; sleep 1
  done
}
wait_pg "$PG" 5433 govllm_itest

# Test settings only. The service needs every field to be set; nothing points to the deployment.
cat > "$ENV_FILE" <<EOF
ARENA_DB_URL=postgresql://itest:$PASSWORD@$PG:5433/govllm_itest
GOVLLM_DB_SCHEMA=govllm_itest
REDIS_URL=redis://$REDIS:6380/0
LITELLM_BASE_URL=http://unreachable.invalid
LITELLM_API_KEY=test
LANGFUSE_HOST=http://unreachable.invalid
LANGFUSE_PUBLIC_KEY=test
LANGFUSE_SECRET_KEY=test
BENCHMARK_MODELS=["ollama/test-generator","ollama/test-other"]
EVAL_INTERVAL_SECONDS=60
ALLOWED_ORIGINS=["http://localhost"]
PYTHONPATH=/repo/back/evaluation:/repo/back/shared/src:/repo/back/govllm-core/src
PYTHONDONTWRITEBYTECODE=1
EOF

host() { cygpath -w "$1" 2>/dev/null || echo "$1"; }
run_tests() {  # network, then docker options up to "--", then pytest arguments
  net="$1"; shift
  opts=""
  while [ "$1" != "--" ]; do opts="$opts $1"; shift; done
  shift
  # $opts: only the fixed "-e NAME=value" words below, no space in the values
  MSYS_NO_PATHCONV=1 docker run --rm --network "$net" --memory 512m --env-file "$(host "$ENV_FILE")" $opts \
    -v "$(host "$ROOT"):/repo:ro" -w /repo/back/evaluation \
    "$IMAGE" /app/.venv/bin/python -m pytest -q -p no:cacheprovider "$@"
}

run_tests "$NET" -- tests "$@"

# ── Proof of the guards, against the decoy ─────────────────────
echo "Guards: the tests must refuse a database that is not the test instance"
docker network create --internal "$DECOY_NET" >/dev/null
# Same user, password, port and database name as the test instance, and reachable under both
# the test host name and the real one: only the missing cluster_name tells it apart.
MSYS_NO_PATHCONV=1 docker run -d --name "$DECOY" --network "$DECOY_NET" --memory 512m \
  --network-alias "$PG" --network-alias langfuse-db \
  -e POSTGRES_USER=itest -e POSTGRES_PASSWORD="$PASSWORD" -e POSTGRES_DB=langfuse \
  --tmpfs /var/lib/postgresql/data postgres:16-alpine -c port=5433 >/dev/null
wait_pg "$DECOY" 5433 langfuse
decoy_sql() { docker exec -i "$DECOY" psql -qAt -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5433 -U itest -d "$1"; }
echo "CREATE DATABASE govllm_itest" | decoy_sql langfuse
for db in langfuse govllm_itest; do
  for schema in govllm govllm_itest; do
    echo "CREATE SCHEMA $schema;
          CREATE TABLE $schema.eval_results AS SELECT g AS id, 'real' AS model FROM generate_series(1, 50) g;
          CREATE TABLE $schema.model_lifecycle AS SELECT g AS id, 'real' AS model FROM generate_series(1, 5) g;" | decoy_sql "$db"
  done
done
decoy_state() {  # every table of the two databases, with its rows' checksum and write counters
  for db in langfuse govllm_itest; do
    echo "SELECT pg_stat_force_next_flush();
          SELECT current_database(), schemaname, relname, n_tup_ins, n_tup_upd, n_tup_del,
                 md5(query_to_xml(format('SELECT * FROM %I.%I ORDER BY 1', schemaname, relname), true, false, '')::text)
          FROM pg_stat_user_tables ORDER BY 2, 3;
          SELECT nspname FROM pg_namespace ORDER BY 1;" | decoy_sql "$db"
  done
}
sleep 2; BEFORE="$(decoy_state)"
[ "$(printf '%s\n' "$BEFORE" | grep -c '|eval_results|50|')" = 4 ] || { echo "decoy not filled as expected" >&2; exit 1; }

fail() { cat "$OUT"; echo "GUARD FAILURE: $1" >&2; exit 1; }
# 1. Settings of a real deployment: every test is skipped
run_tests "$DECOY_NET" -e "ARENA_DB_URL=postgresql://itest:$PASSWORD@langfuse-db:5433/langfuse" \
  -e GOVLLM_DB_SCHEMA=govllm -- tests/integration > "$OUT" 2>&1 || fail "real settings: expected skips only"
grep -qE '^[1-9][0-9]* skipped(, [0-9]+ warnings?)? in' "$OUT" || fail "real settings: expected skips only"
# 2. Test settings, but the server behind them is another one: the run aborts (exit code 3)
code=0; run_tests "$DECOY_NET" -- tests/integration > "$OUT" 2>&1 || code=$?
[ "$code" = 3 ] && grep -q 'ABORT: connection is not the throwaway test instance' "$OUT" \
  || fail "impostor server: expected an abort (exit code 3), got $code"
sleep 2; [ "$(decoy_state)" = "$BEFORE" ] || fail "the decoy was modified"
echo "Guards hold: real settings skipped, impostor server refused, decoy unchanged"
