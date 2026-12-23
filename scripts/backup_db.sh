#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Daily backup of the govllm database (docs/backups.md).
#
#   - pg_dump (custom format, compressed) of the govllm schema and of the Langfuse schema
#     (public), plus the roles (pg_dumpall --globals-only), taken inside the langfuse-db
#     container and copied out with docker cp (no binary data through the shell);
#   - MANIFEST: SHA-256 of every file and the row count of every govllm table and of the
#     main Langfuse tables, taken just before the dump;
#   - a copy is written in partial/ and moved to daily/ only once it is complete: both
#     dumps readable by pg_restore, files identical to those of the container, manifest OK;
#   - every error goes to backup.log; a failed attempt is retried once, and the script
#     exits with an error if the second one fails too (scripts/backup_task.py then alerts);
#   - rotation: 7 daily copies in daily/, 4 weekly copies in weekly/ (the Sunday copy).
#     Only complete copies (with a MANIFEST.sha256) count, and only they are pruned;
#   - every weekly copy is restore-tested in a throwaway instance (backup_restore_test.sh);
#   - off-PC copy, only if configured: an encrypted 7-Zip archive written to OFFSITE_DIR
#     with the password read from PASSWORD_FILE (both set by the operator, never by this
#     script). Without them the off-PC copy is skipped and the log says so.
#
# Read-only on the database. Usage:
#     bash scripts/backup_db.sh                       # BACKUP_DIR defaults below
#     BACKUP_DIR=/d/backups OFFSITE_DIR=/e/govllm PASSWORD_FILE=~/.govllm_backup_pw bash scripts/backup_db.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths (/tmp/...) as they are

BACKUP_DIR="${BACKUP_DIR:-$HOME/Documents/govllm-backups/daily-rotation}"
OFFSITE_DIR="${OFFSITE_DIR:-}"
PASSWORD_FILE="${PASSWORD_FILE:-}"
SEVENZIP="${SEVENZIP:-/c/Program Files/7-Zip/7z.exe}"
CONTAINER="${CONTAINER:-langfuse-db}"
DB_USER="${DB_USER:-langfuse}"
DB_NAME="${DB_NAME:-langfuse}"
KEEP_DAILY=7
KEEP_WEEKLY=4
RETRY_DELAY="${RETRY_DELAY:-90}"  # seconds; at least 60, so that the retry gets its own stamp
HERE="$(cd "$(dirname "$0")" && pwd)"

LOG="$BACKUP_DIR/backup.log"
mkdir -p "$BACKUP_DIR/daily" "$BACKUP_DIR/weekly" "$BACKUP_DIR/partial"
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

# Parent: run the backup as a child process, at most twice. A child process and not a
# function, because `set -e` is ignored inside a function called from `if` or `||`.
if [ "${BACKUP_ATTEMPT:-}" = "" ]; then
  for n in 1 2; do
    status=0
    BACKUP_ATTEMPT=$n bash "$0" 2>> "$LOG" || status=$?
    [ "$status" = 0 ] && exit 0
    log "BACKUP FAILED (attempt $n of 2, exit code $status): see the error above"
    [ "$n" = 1 ] && { log "new attempt in ${RETRY_DELAY} s"; sleep "$RETRY_DELAY"; }
  done
  exit 1
fi

STAMP="$(date +%Y%m%d_%H%M)"
FINAL="$BACKUP_DIR/daily/$STAMP"
DEST="$BACKUP_DIR/partial/$STAMP"
TMP="/tmp/govllm-backup-$STAMP"
STEP="start"
on_exit() {
  local code=$?
  [ "$code" = 0 ] || log "error during step: $STEP"
  rm -rf "$DEST"
  docker exec "$CONTAINER" rm -rf "$TMP" 2>/dev/null || true
}
trap on_exit EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
# leftovers of a run killed before it could clean up (more than a day old)
find "$BACKUP_DIR/partial" -mindepth 1 -maxdepth 1 -type d -mmin +1440 -exec rm -rf {} +
if [ -e "$FINAL" ] || [ -e "$DEST" ]; then log "$STAMP already exists or is being written"; exit 1; fi
mkdir "$DEST"
host() { cygpath -w "$1" 2>/dev/null || echo "$1"; }
psql_ro() { docker exec "$CONTAINER" psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" -At -F ' ' -c "$1"; }

log "backup $STAMP -> $FINAL"

# 1. Row counts just before the dump
STEP="row counts"
{
  echo "# row counts taken before the dump ($STAMP)"
  psql_ro "SELECT 'govllm.' || s.relname, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM govllm.%I', s.relname), false, true, '')))[1]::text FROM pg_stat_user_tables s WHERE s.schemaname = 'govllm' ORDER BY 1;"
  psql_ro "SELECT 'public.' || t, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM public.%I', t), false, true, '')))[1]::text FROM unnest(ARRAY['traces','scores','observations','projects','users']) t WHERE to_regclass('public.' || t) IS NOT NULL ORDER BY 1;"
} > "$DEST/counts.txt"
for t in govllm.groundtruth_results govllm.eval_results public.traces; do
  grep -q "^$t [0-9]" "$DEST/counts.txt" || { log "no row count for $t"; exit 1; }
done

# 2. Dumps inside the container, then docker cp
STEP="dumps"
docker exec "$CONTAINER" mkdir -p "$TMP"
docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc -Z 6 -n govllm -f "$TMP/govllm.dump"
docker exec "$CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc -Z 6 -n public -f "$TMP/langfuse_public.dump"
docker exec "$CONTAINER" sh -c "pg_dumpall -U '$DB_USER' --globals-only > '$TMP/globals.sql'"
STEP="check of the dumps (pg_restore --list)"
for f in govllm.dump langfuse_public.dump; do
  docker exec "$CONTAINER" pg_restore --list "$TMP/$f" > /dev/null
done
STEP="copy out of the container"
docker exec "$CONTAINER" sh -c "cd '$TMP' && sha256sum govllm.dump langfuse_public.dump globals.sql" > "$DEST/MANIFEST.sha256"
for f in govllm.dump langfuse_public.dump globals.sql; do
  MSYS_NO_PATHCONV=1 docker cp "$CONTAINER:$TMP/$f" "$(host "$DEST/$f")"
done

# 3. Manifest (hashes taken in the container + counts), checked on the copied files; only
#    then does the backup get its place in daily/
STEP="manifest"
( cd "$DEST" && sha256sum counts.txt >> MANIFEST.sha256 && sha256sum -c --quiet MANIFEST.sha256 >&2 )
mv "$DEST" "$FINAL"
DEST="$BACKUP_DIR/partial/$STAMP.moved"  # nothing left to remove in on_exit
log "dumps written: $(du -sh "$FINAL" | cut -f1) ($(wc -l < "$FINAL/counts.txt") count lines)"

# 4. Weekly copy (Sunday), restore-tested
if [ "$(date +%u)" = "7" ] || [ "${FORCE_WEEKLY:-0}" = "1" ]; then  # FORCE_WEEKLY=1: test the weekly path
  STEP="weekly copy"
  cp -r "$FINAL" "$BACKUP_DIR/partial/$STAMP.weekly"
  mv "$BACKUP_DIR/partial/$STAMP.weekly" "$BACKUP_DIR/weekly/$STAMP"
  log "weekly copy: weekly/$STAMP"
  if bash "$HERE/backup_restore_test.sh" "$BACKUP_DIR/weekly/$STAMP" >> "$LOG" 2>&1; then
    log "restore test OK: weekly/$STAMP"
  else
    log "RESTORE TEST FAILED: weekly/$STAMP (see above)"
    mv "$BACKUP_DIR/weekly/$STAMP" "$BACKUP_DIR/partial/$STAMP.restore-failed"
    STEP="restore test"
    exit 1
  fi
fi

# 5. Rotation
STEP="rotation"
prune() {  # keep the newest $2 complete copies of directory $1; incomplete ones are not counted
  { find "$1" -mindepth 2 -maxdepth 2 -name MANIFEST.sha256 | sed 's|/MANIFEST.sha256$||' | sort | head -n -"$2"; } | while read -r old; do
    rm -rf "$old"; log "pruned $old"
  done
}
prune "$BACKUP_DIR/daily" "$KEEP_DAILY"
prune "$BACKUP_DIR/weekly" "$KEEP_WEEKLY"

# 6. Off-PC copy, encrypted (only when the operator configured it)
STEP="off-PC copy"
if [ -n "$OFFSITE_DIR" ] && [ -n "$PASSWORD_FILE" ] && [ -r "$PASSWORD_FILE" ] && [ -x "$SEVENZIP" ]; then
  ARCHIVE="$(host "$OFFSITE_DIR/govllm_$STAMP.7z")"
  PW="$(head -n1 "$PASSWORD_FILE")"
  "$SEVENZIP" a -t7z -mx=5 -mhe=on -p"$PW" "$ARCHIVE" "$(host "$FINAL")" > /dev/null
  "$SEVENZIP" t -p"$PW" "$ARCHIVE" > /dev/null && log "off-PC copy OK: $OFFSITE_DIR/govllm_$STAMP.7z"
  unset PW
  # same rotation off-PC: keep the newest KEEP_DAILY + KEEP_WEEKLY archives
  { find "$OFFSITE_DIR" -maxdepth 1 -name 'govllm_*.7z' | sort | head -n -"$((KEEP_DAILY + KEEP_WEEKLY))"; } |
    while read -r old; do rm -f "$old"; log "pruned off-PC $old"; done
else
  log "off-PC copy SKIPPED (OFFSITE_DIR / PASSWORD_FILE not configured)"
fi
log "backup $STAMP done (checked)"
