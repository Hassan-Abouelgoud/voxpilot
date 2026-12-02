"""Small cross-platform helpers: OS detection, running programs, opening things, notifications."""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")


def session_type() -> str:
    """Return 'wayland', 'x11', 'windows', 'mac' or 'unknown'."""
    if IS_WINDOWS:
        return "windows"
    if IS_MAC:
        return "mac"
    kind = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if kind in ("wayland", "x11"):
        return kind
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


def desktop_environment() -> str:
    """Lower-case desktop name, e.g. 'kde', 'gnome', 'xfce' ('' if unknown)."""
    raw = (
        os.environ.get("XDG_CURRENT_DESKTOP")
        or os.environ.get("DESKTOP_SESSION")
        or os.environ.get("XDG_SESSION_DESKTOP")
        or ""
    ).lower()
    for name in ("kde", "gnome", "xfce", "cinnamon", "mate", "lxqt", "lxde", "budgie",
                 "pantheon", "deepin", "hyprland", "sway", "unity"):
        if name in raw:
            return name
    return raw.split(":")[0] if raw else ""


def which(*names: str) -> str | None:
    """Return the path of the first program found on PATH."""
    for name in names:
        path = shutil.which(name)
        if path:
            return path
    return None


def _no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def run(cmd: Sequence[str] | str, timeout: float = 10, shell: bool = False) -> tuple[int, str]:
    """Run a command and wait for it. Returns (exit_code, combined_output).

    Never raises for a missing program or timeout - returns a non-zero code instead.
    """
    try:
        proc = subprocess.run(
            cmd,
            shell=shell,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            text=True,
            errors="replace",
            creationflags=_no_window_flags(),
        )
        return proc.returncode, (proc.stdout or "").strip()
    except FileNotFoundError:
        return 127, f"Program not found: {cmd if isinstance(cmd, str) else cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "The command took too long and was stopped."
    except OSError as exc:
        return 1, str(exc)


def run_first(commands: Sequence[Sequence[str]], timeout: float = 10) -> bool:
    """Try each command in order (skipping missing programs) until one succeeds."""
    for cmd in commands:
        if not cmd or not which(cmd[0]):
            continue
        code, out = run(list(cmd), timeout=timeout)
        if code == 0:
            return True
        log.debug("%s failed (%s): %s", cmd[0], code, out)
    return False


def spawn(cmd: Sequence[str] | str, shell: bool = False, cwd: str | None = None) -> bool:
    """Start a program in the background, fully detached from VoxPilot."""
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "shell": shell,
        "cwd": cwd or str(Path.home()),
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x8)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        )
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(cmd, **kwargs)  # noqa: S603 - intended
        return True
    except (OSError, ValueError) as exc:
        log.warning("Could not start %s: %s", cmd, exc)
        return False


def split_command(command: str) -> list[str]:
    """Split a command line the way the current OS would."""
    if IS_WINDOWS:
        return [command]  # let Windows parse it (used with shell=True)
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def open_target(target: str) -> bool:
    """Open a URL, file or folder with the default application."""
    target = str(target)
    if target.startswith(("http://", "https://", "mailto:")):
        try:
            if webbrowser.open(target, new=2):
                return True
        except webbrowser.Error:
            pass
    if IS_WINDOWS:
        try:
            os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
            return True
        except OSError as exc:
            log.warning("Could not open %s: %s", target, exc)
            return False
    opener = which("open") if IS_MAC else which("xdg-open", "gio", "kde-open", "gnome-open")
    if not opener:
        return False
    cmd = [opener, "open", target] if opener.endswith("gio") else [opener, target]
    return spawn(cmd)


def notify(title: str, message: str) -> None:
    """Show a desktop notification (best effort, never raises)."""
    try:
        if IS_LINUX and which("notify-send"):
            spawn(["notify-send", "--app-name=VoxPilot", "--icon=audio-input-microphone",
                   title, message])
        elif IS_MAC:
            script = f'display notification {_applescript_str(message)} with title {_applescript_str(title)}'
            spawn(["osascript", "-e", script])
        elif IS_WINDOWS:
            _windows_toast(title, message)
    except Exception as exc:  # noqa: BLE001 - notifications are cosmetic
        log.debug("Notification failed: %s", exc)


def _applescript_str(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ps_str(text: str) -> str:
    """Quote a string for PowerShell single-quoted literals."""
    return "'" + text.replace("'", "''") + "'"


def _windows_toast(title: str, message: str) -> None:
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] | Out-Null;"
        "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$x = $t.GetElementsByTagName('text');"
        f"$x.Item(0).AppendChild($t.CreateTextNode({_ps_str(title)})) | Out-Null;"
        f"$x.Item(1).AppendChild($t.CreateTextNode({_ps_str(message)})) | Out-Null;"
        "$n = [Windows.UI.Notifications.ToastNotification]::new($t);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'VoxPilot').Show($n);"
    )
    powershell(script, wait=False)


def powershell(script: str, wait: bool = True, timeout: float = 15) -> tuple[int, str]:
    exe = which("powershell", "pwsh") or "powershell"
    cmd = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]
    if not wait:
        spawn(cmd)
        return 0, ""
    return run(cmd, timeout=timeout)


def user_folder(kind: str) -> Path:
    """Return a well-known user folder: home, desktop, documents, downloads, music, pictures, videos."""
    home = Path.home()
    kind = kind.lower()
    if kind == "home":
        return home
    xdg_names = {
        "desktop": "DESKTOP", "documents": "DOCUMENTS", "downloads": "DOWNLOAD",
        "music": "MUSIC", "pictures": "PICTURES", "videos": "VIDEOS",
    }
    if IS_LINUX and kind in xdg_names and which("xdg-user-dir"):
        code, out = run(["xdg-user-dir", xdg_names[kind]], timeout=3)
        if code == 0 and out and Path(out).is_dir() and Path(out) != home:
            return Path(out)
    fallback = {
        "desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
        "music": "Music", "pictures": "Pictures", "videos": "Videos",
    }
    return home / fallback.get(kind, kind.capitalize())
