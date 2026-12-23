# Database backups

The govllm database stores three kinds of data that cannot be rebuilt. These are the ground-truth results and their repeated runs, the evaluation history behind the Matrix and AUTO routing (`eval_results`), and the Langfuse traces. In October 2026, `eval_results` was emptied with no backup to restore from ([docs/incident_2026-10-24_eval_results.md](incident_2026-10-24_eval_results.md)). This procedure exists so that it cannot happen again.

## What a backup contains

`scripts/backup_db.sh` writes one directory per run, `daily/<YYYYMMDD_HHMM>/`:

| File | Content |
|---|---|
| `govllm.dump` | `pg_dump -Fc` of the `govllm` schema (ground truth, evaluation results, lifecycle, Arena) |
| `langfuse_public.dump` | `pg_dump -Fc` of the `public` schema (Langfuse: traces, scores, projects, users) |
| `globals.sql` | roles (`pg_dumpall --globals-only`) |
| `counts.txt` | row count of every `govllm` table and of the main Langfuse tables, taken just before the dump |
| `MANIFEST.sha256` | SHA-256 of the four files above |

The dumps are taken inside the `langfuse-db` container and copied out with `docker cp`. The script only reads the database.

## When a backup fails

- **A copy is all or nothing.** It is written in `partial/` and moved to `daily/` only once both dumps are readable by `pg_restore --list` and every file has the same hash as in the container.
- **Errors go to `backup.log`**, with the step that failed. The script tries once more after 90 seconds, then exits with an error.
- **Alert:** the scheduled task leaves `GOVLLM BACKUP FAILED.txt` on the Desktop (removed by the next successful backup) and shows a message box. It says whether a new copy exists: a failed restore test or rotation leaves the copy of the day in place. After 45 minutes, a blocked backup is stopped with all its child processes, then the alert is given.
- A successful run ends with `backup <stamp> done (checked)`.

On 18, 20 and 21 December 2026, three backups stopped within seconds and nothing reported it. Probable cause, not proven: the task opened a terminal window, and closing it stopped the script. The task now runs without a window.

## Rotation

Only complete copies (with a `MANIFEST.sha256`) count; an incomplete directory never pushes out a good copy.

- **daily:** 7 copies in `daily/`; one run per day.
- **weekly:** 4 copies in `weekly/`. The Sunday copy is also stored there, and it is **restore-tested automatically** (see below). The result is in `backup.log`; a copy that fails the test is not kept in `weekly/`, and the run counts as failed.
- **off-PC:** an encrypted 7-Zip archive (`-mhe=on`: contents and file names), tested after writing. 11 archives are kept (7 + 4). This step runs only when the operator sets both:
  - `OFFSITE_DIR`: a folder synced off the PC (cloud storage) or an external drive;
  - `PASSWORD_FILE`: a file whose first line is the archive password, readable only by the operator. Keep the password somewhere other than the PC as well: without it, the archives cannot be opened.

  Without them, the log says `off-PC copy SKIPPED`. The script never chooses a destination or a password. Note: the password is passed to 7-Zip on its command line, so it is briefly visible to other processes of the same user.

## Restore test

```bash
bash scripts/backup_restore_test.sh <backup directory>
```

1. It checks every hash of `MANIFEST.sha256`.
2. It starts a throwaway PostgreSQL 16: no network, 512 MB, data on tmpfs.
3. It restores the roles and both dumps, stopping at the first error.
4. It compares the row count of every table with `counts.txt`. A difference means a write happened between the count and the dump; it is reported, and the test fails.

The container is removed at the end, even on failure. Exit code 0 = OK.

Check of 2026-10-26: backup of 4.4 MB; restore OK; the 12 counted tables were identical (`eval_results` 3,064, `groundtruth_results` 4,704, `traces` 3,912, `scores` 4,552, …). Also checked:
- rotation (7 / 4 / 11 kept);
- encrypted off-PC copy, refused with a wrong password;
- weekly path (`FORCE_WEEKLY=1`).

## Restoring for real

Restore into a throwaway instance first, as above, and compare. Then, with the services stopped (`docker stop evaluation llm-gateway observability langfuse`):

```bash
D=~/Documents/govllm-backups/daily-rotation/daily/<stamp>
docker cp "$D/govllm.dump" langfuse-db:/tmp/govllm.dump
docker exec langfuse-db pg_restore -U langfuse -d langfuse --clean --if-exists --exit-on-error /tmp/govllm.dump
# Langfuse, only if it is lost too:
docker cp "$D/langfuse_public.dump" langfuse-db:/tmp/langfuse_public.dump
docker exec langfuse-db pg_restore -U langfuse -d langfuse --clean --if-exists --exit-on-error /tmp/langfuse_public.dump
```

Then restart the services and rebuild the Matrix cache:

```bash
docker exec -w /app evaluation python scripts/backfill_matrix_cache.py
```

## Scheduling (Windows)

The script needs Docker to be running. To register a daily task at 22:00 (run once by the operator, in PowerShell):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1 -Pythonw "C:\path\to\pythonw.exe"
```

The task starts `scripts/backup_task.py` with `pythonw.exe` (any Python 3.9 or later): no window opens. It also runs on battery, and as soon as possible after a missed start. `-WhatIf` shows the task without registering it.

Once the off-PC destination is chosen, set `OFFSITE_DIR` and `PASSWORD_FILE` as user environment variables. Check `backup.log` in `BACKUP_DIR` (default `~/Documents/govllm-backups/daily-rotation`).
