"""Start VoxPilot automatically when the user logs in."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from voxpilot.platform_utils import IS_MAC, IS_WINDOWS


def _launch_command() -> list[str]:
    exe = shutil.which("voxpilot")
    if exe:
        return [exe, "run", "--wait"]
    python = sys.executable
    if IS_WINDOWS:
        pythonw = Path(python).with_name("pythonw.exe")
        if pythonw.exists():
            python = str(pythonw)
    return [python, "-m", "voxpilot", "run", "--wait"]


def _linux_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart" / "voxpilot.desktop"


def _windows_path() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "VoxPilot.vbs"


def _mac_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "io.github.voxpilot.plist"


def path() -> Path:
    if IS_WINDOWS:
        return _windows_path()
    if IS_MAC:
        return _mac_path()
    return _linux_path()


def _desktop_quote(arg: str) -> str:
    if not any(c in arg for c in ' \t"\'\\$`'):
        return arg
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def enable() -> Path:
    cmd = _launch_command()
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:
        if cmd[0].lower().endswith("voxpilot.exe"):
            # Use pythonw so no console window appears at login.
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            if pythonw.exists():
                cmd = [str(pythonw), "-m", "voxpilot", "run", "--wait"]
        quoted = " ".join(f'""{c}""' if " " in c else c for c in cmd)
        target.write_text(
            'Set shell = CreateObject("WScript.Shell")\r\n'
            f'shell.Run "{quoted}", 0, False\r\n',
            encoding="utf-8",
        )
    elif IS_MAC:
        args = "".join(f"<string>{c}</string>" for c in cmd)
        target.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>'
            "<key>Label</key><string>io.github.voxpilot</string>"
            f"<key>ProgramArguments</key><array>{args}</array>"
            "<key>RunAtLoad</key><true/></dict></plist>\n",
            encoding="utf-8",
        )
    else:
        exec_line = " ".join(_desktop_quote(c) for c in cmd)
        target.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=VoxPilot\n"
            "Comment=Voice assistant\n"
            f"Exec={exec_line}\n"
            "Icon=audio-input-microphone\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
            "X-GNOME-Autostart-Delay=5\n"
            "X-KDE-autostart-after=panel\n",
            encoding="utf-8",
        )
    return target


def disable() -> bool:
    target = path()
    if target.exists():
        target.unlink()
        return True
    return False


def is_enabled() -> bool:
    return path().exists()
