#!/bin/sh
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Creates infra/.env on the first start: infra/.env.example with random passwords and
# Langfuse keys. Never changes an existing file, never prints a secret.
# infra/init-env.ps1 does the same on Windows without Git Bash: change both together.
#
#     sh infra/init-env.sh
set -eu
umask 077 # only this user can read the file
here="$(cd "$(dirname "$0")" && pwd)"
target="$here/.env"
example="$here/.env.example"

stop() { printf '%s\n' "$@" >&2; exit 1; }

if [ -e "$target" ] || [ -L "$target" ]; then
  echo "Settings found in infra/.env. Nothing was changed."
  exit 0
fi
[ -f "$example" ] || stop "infra/.env.example is missing. Download GovLLM again."

# A database keeps the password of its first start: new passwords would lock it.
# So Docker must answer before anything is created.
command -v docker >/dev/null 2>&1 ||
  stop "Docker is not installed. Install Docker Desktop, start it, then try again." \
    "Nothing was created."
volumes="$(mktemp)"
tmp="$target.$$.tmp"
trap 'rm -f "$volumes" "$tmp"' EXIT
trap 'exit 130' INT TERM
docker volume ls -q >"$volumes" 2>/dev/null &
pid=$!
seconds="${GOVLLM_DOCKER_TIMEOUT:-30}"
problem=""
left="$seconds" # seconds; a starting Docker can hang without an answer
while kill -0 "$pid" 2>/dev/null; do
  if [ "$left" -le 0 ]; then
    problem="no answer after $seconds seconds"
    kill "$pid" 2>/dev/null || true
    break
  fi
  left=$((left - 1))
  sleep 1
done
code=0
wait "$pid" 2>/dev/null || code=$?
if [ -n "$problem" ] || [ "$code" -ne 0 ]; then
  stop "Docker is not answering. Start Docker Desktop, wait until it is ready, then try again." \
    "Nothing was created. Detail: ${problem:-error code $code}."
fi
volume="${COMPOSE_PROJECT_NAME:-infra}_langfuse_db_data"
if tr -d '\r' <"$volumes" | grep -Fqx "$volume"; then
  stop "GovLLM data already exists on this computer, but infra/.env is missing." \
    "Put your old infra/.env back, then try again. New passwords would not open this data." \
    "Nothing was changed."
fi

secret() { # 32 random hexadecimal characters
  s="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
  [ "${#s}" -eq 32 ] || stop "I could not create a random password. Nothing was changed."
  printf '%s' "$s"
}
litellm="$(secret)"; db="$(secret)"; public="$(secret)"; private="$(secret)"
nextauth="$(secret)"; salt="$(secret)"; login="$(secret)"; grafana="$(secret)"

replaced=0
while IFS= read -r line || [ -n "$line" ]; do
  replaced=$((replaced + 1))
  case "$line" in
    LITELLM_API_KEY=*) line="LITELLM_API_KEY=sk-$litellm" ;;
    LANGFUSE_DB_PASSWORD=*) line="LANGFUSE_DB_PASSWORD=$db" ;;
    ARENA_DB_URL=*) line="ARENA_DB_URL=postgresql://langfuse:$db@langfuse-db:5432/langfuse" ;;
    LANGFUSE_PUBLIC_KEY=*) line="LANGFUSE_PUBLIC_KEY=pk-lf-$public" ;;
    LANGFUSE_SECRET_KEY=*) line="LANGFUSE_SECRET_KEY=sk-lf-$private" ;;
    LANGFUSE_NEXTAUTH_SECRET=*) line="LANGFUSE_NEXTAUTH_SECRET=$nextauth" ;;
    LANGFUSE_SALT=*) line="LANGFUSE_SALT=$salt" ;;
    LANGFUSE_INIT_USER_PASSWORD=*) line="LANGFUSE_INIT_USER_PASSWORD=$login" ;;
    GRAFANA_ADMIN_PASSWORD=*) line="GRAFANA_ADMIN_PASSWORD=$grafana" ;;
    *) replaced=$((replaced - 1)) ;;
  esac
  printf '%s\n' "$line"
done < "$example" > "$tmp"
[ "$replaced" -eq 9 ] || stop "infra/.env.example is not complete. Download GovLLM again. Nothing was changed."

# noclobber: fails if another program created the file in the meantime
(set -C; cat "$tmp" > "$target") 2>/dev/null ||
  stop "I could not write infra/.env. Check that you can write in this folder, then try again."
echo "Created infra/.env with random passwords. Keep this file: it opens your data."
