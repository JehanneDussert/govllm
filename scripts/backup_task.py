# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Windowless launcher of backup_db.sh for the Windows scheduled task (docs/backups.md).

The task used to start bash.exe, which opens a terminal window: closing that window stops
the backup. Started with pythonw.exe, this launcher has no window, and it starts bash
without one (CREATE_NO_WINDOW).

If the backup fails, it alerts twice: a file on the Desktop, which stays there until the
next successful backup, and a message box. Its exit code is the one of the backup, so the
Task Scheduler shows the failure too. Standard library only.

    pythonw.exe scripts/backup_task.py
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("backup_db.sh")
BASH = os.environ.get("GOVLLM_BASH", r"C:\Program Files\Git\bin\bash.exe")
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR") or Path.home() / "Documents/govllm-backups/daily-rotation")
ALERT_NAME = "GOVLLM BACKUP FAILED.txt"
TIMEOUT_S = float(os.environ.get("GOVLLM_BACKUP_TIMEOUT_S") or 45 * 60)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def desktop() -> Path:
    """The real Desktop folder (OneDrive may have moved it)."""
    if os.environ.get("GOVLLM_ALERT_DIR"):
        return Path(os.environ["GOVLLM_ALERT_DIR"])
    try:
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0]))
    except (ImportError, OSError):
        return Path.home() / "Desktop"


class Tree:
    """A process and all its descendants, stopped together.

    Git\\bin\\bash.exe is only a launcher: killing it leaves the real bash and its children
    alive. On Windows they are held in a job object, because `taskkill /T` follows parent
    links and misses a child whose parent has already exited. Elsewhere: a new session.
    """

    def __init__(self, command: list[str], stderr) -> None:
        self.job = None
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=stderr, creationflags=NO_WINDOW,
                                        start_new_session=sys.platform != "win32")
        if sys.platform == "win32":
            self.k = ctypes.WinDLL("kernel32", use_last_error=True)
            self.k.CreateJobObjectW.restype = ctypes.c_void_p
            job = ctypes.c_void_p(self.k.CreateJobObjectW(None, None))
            if self.k.AssignProcessToJobObject(job, ctypes.c_void_p(int(self.process._handle))):
                self.job = job

    def kill(self) -> None:
        if self.job is not None:
            self.k.TerminateJobObject(self.job, 124)
        elif sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                           timeout=60)
        else:
            os.killpg(self.process.pid, signal.SIGKILL)


def run_backup() -> tuple[int, str]:
    """(exit code, error seen by the launcher itself)."""
    # Errors go to a file, not to a pipe: a surviving child that kept a pipe open would
    # block the launcher, and the alert with it.
    with tempfile.TemporaryFile() as err:
        try:
            # a login shell, for the PATH; the script path is an argument, never shell text
            tree = Tree([BASH, "-lc", 'exec bash "$1"', "backup", SCRIPT.as_posix()], err)
        except OSError as e:
            return 127, f"could not start {BASH}: {e}"
        try:
            code = tree.process.wait(TIMEOUT_S)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                tree.kill()
            return 124, f"stopped after {TIMEOUT_S / 60:g} minutes"
        err.seek(0)
        return code, err.read().decode("utf-8", "replace").strip()


def complete_copies() -> set[str]:
    return {p.parent.name for p in (BACKUP_DIR / "daily").glob("*/MANIFEST.sha256")}


def message(code: int, error: str, new_copies: set[str]) -> str:
    log = BACKUP_DIR / "backup.log"
    tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:] if log.exists() else []
    return "\n".join([
        f"The govllm database backup of {dt.datetime.now():%Y-%m-%d %H:%M} failed (exit code {code}).",
        (f"A new copy was made (daily/{max(new_copies)}) and its files were checked, but a later step "
         "failed: weekly copy and restore test, rotation or off-PC copy. Read the log before relying on it."
         if new_copies else "There is no new copy. Earlier copies are kept."),
        *([f"\nLauncher: {error}"] if error else []),
        f"\nLog: {log}", *tail,
        "\nTo run it again: bash scripts/backup_db.sh",
        "This file is removed by the next successful backup.", ""])


def alert(text: str) -> None:
    try:
        (desktop() / ALERT_NAME).write_text(text, encoding="utf-8")
    except OSError as e:
        text += f"\n(alert file not written: {e})"
    if sys.platform == "win32" and not os.environ.get("GOVLLM_NO_MESSAGE_BOX"):
        # MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST
        ctypes.windll.user32.MessageBoxW(None, text, "govllm backup failed", 0x10 | 0x10000 | 0x40000)


def main() -> int:
    before = complete_copies()
    code, error = run_backup()
    if code == 0:
        (desktop() / ALERT_NAME).unlink(missing_ok=True)
    else:
        alert(message(code, error, complete_copies() - before))
    return code


if __name__ == "__main__":
    sys.exit(main())
