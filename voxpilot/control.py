"""Shared run-time state between the assistant, the tray icon and the CLI.

Kept deliberately simple (files in the data folder) so it works the same on every OS
and needs no extra libraries:

* ``voxpilot.pid`` - process id of the running assistant
* ``paused``       - exists while listening is paused
"""

from __future__ import annotations

import os
from pathlib import Path

from voxpilot.config import data_dir


def pid_file() -> Path:
    return data_dir() / "voxpilot.pid"


def pause_file() -> Path:
    return data_dir() / "paused"


# ------------------------------------------------------------------- pausing
def is_paused() -> bool:
    return pause_file().exists()


def set_paused(paused: bool) -> None:
    path = pause_file()
    if paused:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def toggle_paused() -> bool:
    """Flip the pause state; returns the new state (True = paused)."""
    set_paused(not is_paused())
    return is_paused()


# --------------------------------------------------------------- running pid
def running_pid() -> int | None:
    """PID of the running voice assistant, or None if it isn't running."""
    try:
        pid = int(pid_file().read_text().strip() or 0)
    except (OSError, ValueError):
        return None
    if not pid:
        return None
    try:
        import psutil  # noqa: PLC0415

        if not psutil.pid_exists(pid):
            return None
        cmd = " ".join(psutil.Process(pid).cmdline()).lower()
    except Exception:  # noqa: BLE001 - process vanished or access denied
        return None
    return pid if "voxpilot" in cmd else None


def stop_assistant(pid: int | None = None) -> bool:
    """Ask the running assistant to quit. Returns True if one was stopped."""
    pid = pid or running_pid()
    if not pid or pid == os.getpid():
        return False
    try:
        import psutil  # noqa: PLC0415

        proc = psutil.Process(pid)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
        return True
    except Exception:  # noqa: BLE001
        return False
