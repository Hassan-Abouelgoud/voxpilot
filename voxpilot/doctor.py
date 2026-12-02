"""`voxpilot doctor` - checks the installation and explains how to fix problems."""

from __future__ import annotations

import importlib
import json
import os
import platform
import sys
import urllib.request

from voxpilot import __version__, ui
from voxpilot.config import Config
from voxpilot.platform_utils import (
    IS_LINUX,
    desktop_environment,
    session_type,
    which,
)


def _package_manager() -> tuple[str, dict[str, str]]:
    """Return the install command prefix and a map of tool -> package name."""
    if which("apt-get"):
        return "sudo apt install", {"portaudio": "libportaudio2", "playerctl": "playerctl"}
    if which("dnf"):
        return "sudo dnf install", {"portaudio": "portaudio", "playerctl": "playerctl"}
    if which("pacman"):
        return "sudo pacman -S", {"portaudio": "portaudio", "playerctl": "playerctl"}
    if which("zypper"):
        return "sudo zypper install", {"portaudio": "portaudio", "playerctl": "playerctl"}
    if which("xbps-install"):
        return "sudo xbps-install", {"portaudio": "portaudio", "playerctl": "playerctl"}
    if which("emerge"):
        return "sudo emerge", {"portaudio": "media-libs/portaudio", "playerctl": "media-sound/playerctl"}
    if which("eopkg"):
        return "sudo eopkg install", {"portaudio": "portaudio", "playerctl": "playerctl"}
    return "install", {}


class Report:
    def __init__(self) -> None:
        self.problems = 0
        self.warnings = 0

    def ok(self, label: str, detail: str = "") -> None:
        ui.success(f"{label}" + (ui.dim(f"  {detail}") if detail else ""))

    def bad(self, label: str, fix: str) -> None:
        self.problems += 1
        ui.error(f"{label}")
        ui.plain(ui.dim(f"      fix: {fix}"))

    def meh(self, label: str, fix: str) -> None:
        self.warnings += 1
        ui.warn(f"{label}")
        ui.plain(ui.dim(f"      optional: {fix}"))


def run_doctor(cfg: Config) -> int:
    r = Report()
    pm, pkgs = _package_manager()

    def pkg(tool: str) -> str:
        return f"{pm} {pkgs.get(tool, tool)}"

    ui.plain(ui.bold(f"\n  VoxPilot {__version__} health check\n"))
    ui.info(f"{platform.system()} {platform.release()} · Python {platform.python_version()}"
            + (f" · {desktop_environment() or 'unknown desktop'} ({session_type()})" if IS_LINUX else ""))
    ui.plain()

    # Python packages ------------------------------------------------------
    if sys.version_info < (3, 9):
        r.bad("Python 3.9 or newer is required", "install a newer Python")
    for module, pip_name in (("yaml", "PyYAML"), ("psutil", "psutil"), ("vosk", "vosk")):
        try:
            importlib.import_module(module)
            r.ok(f"Python package {pip_name}")
        except Exception:  # noqa: BLE001
            r.bad(f"Python package {pip_name} is missing", f"pip install {pip_name}")

    # Audio ----------------------------------------------------------------
    try:
        from voxpilot.audio import AudioError, list_input_devices  # noqa: PLC0415

        devices = list_input_devices()
        if devices:
            default = next((d["name"] for d in devices if d["default"]), devices[0]["name"])
            r.ok("Microphone found", default)
        else:
            r.bad("No microphone found", "connect a microphone and check it isn't muted")
    except AudioError as exc:
        fix = pkg("portaudio") if IS_LINUX else "pip install --force-reinstall sounddevice"
        r.bad(f"Audio system: {exc}", fix)

    # Speech model ---------------------------------------------------------
    from voxpilot.stt import find_model, models_dir  # noqa: PLC0415

    model = str(cfg.get("stt.model"))
    found = find_model(model)
    if found:
        r.ok("Speech model installed", str(found))
    else:
        r.meh(f"Speech model '{model}' not downloaded yet",
              f"it downloads automatically on first start (into {models_dir()})")

    # Text to speech -------------------------------------------------------
    from voxpilot.tts import Speaker  # noqa: PLC0415

    engine = Speaker(engine=str(cfg.get("tts.engine", "auto"))).engine
    if engine == "none":
        fix = pkg("espeak-ng") if IS_LINUX else "pip install pyttsx3"
        r.bad("No text-to-speech engine (replies will only be printed)", fix)
    else:
        r.ok("Text-to-speech", engine)

    # Desktop integration (Linux) -----------------------------------------
    if IS_LINUX:
        if which("wpctl", "pactl", "amixer"):
            r.ok("Volume control", which("wpctl", "pactl", "amixer") or "")
        else:
            r.meh("No volume tool found", pkg("pulseaudio-utils") if "apt" in pm else pkg("pipewire"))
        if which("playerctl"):
            r.ok("Media control", "playerctl")
        else:
            r.meh("playerctl not installed (media keys use a slower fallback)", pkg("playerctl"))
        if which("notify-send"):
            r.ok("Desktop notifications", "notify-send")
        else:
            r.meh("notify-send missing (no pop-up notifications)",
                  pkg("libnotify-bin") if "apt" in pm else pkg("libnotify"))
        wayland = session_type() == "wayland"
        typers = ["wtype", "ydotool"] if wayland else ["xdotool", "ydotool"]
        if which(*typers):
            r.ok("Typing text", which(*typers) or "")
        else:
            r.meh("No typing tool ('type ...' will copy to the clipboard instead)", pkg(typers[0]))
        shots = ["spectacle", "gnome-screenshot", "xfce4-screenshooter", "grim", "scrot", "maim"]
        if which(*shots):
            r.ok("Screenshots", which(*shots) or "")
        else:
            r.meh("No screenshot tool", pkg("grim" if wayland else "scrot"))
        if which("brightnessctl", "light"):
            r.ok("Brightness control", which("brightnessctl", "light") or "")
        else:
            r.meh("brightnessctl missing (no brightness control)", pkg("brightnessctl"))

    # Tray icon ------------------------------------------------------------
    if cfg.get("ui.tray"):
        from voxpilot.tray import available_backend  # noqa: PLC0415

        backend = available_backend()
        if backend:
            r.ok("Taskbar pause icon", "Qt" if backend == "qt" else "pystray")
        else:
            r.bad("ui.tray is on but no tray library is installed",
                  "pip install PySide6-Essentials   (or: pip install pystray Pillow)")

    # AI -------------------------------------------------------------------
    if cfg.get("ai.enabled"):
        provider = str(cfg.get("ai.provider", "ollama")).lower()
        if provider == "ollama":
            url = str(cfg.get("ai.ollama_url", "http://localhost:11434")).rstrip("/")
            try:
                with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as resp:
                    models = [m.get("name", "") for m in json.loads(resp.read()).get("models", [])]
                from voxpilot.ai import DEFAULT_MODELS  # noqa: PLC0415

                wanted = str(cfg.get("ai.model") or DEFAULT_MODELS["ollama"])
                if any(m == wanted or m.split(":")[0] == wanted for m in models):
                    r.ok("AI brain (Ollama)", wanted)
                else:
                    r.bad(f"Ollama is running but model '{wanted}' isn't installed",
                          f"ollama pull {wanted}")
            except Exception:  # noqa: BLE001
                r.bad("AI brain: can't reach Ollama", "install it from https://ollama.com and start it")
        elif provider == "claude":
            try:
                importlib.import_module("anthropic")
                env = str(cfg.get("ai.api_key_env", "ANTHROPIC_API_KEY"))
                if os.environ.get(env):
                    r.ok("AI brain (Claude)", f"API key found in ${env}")
                else:
                    r.bad(f"AI brain: ${env} is not set",
                          f"get a key at https://console.anthropic.com and set {env}")
            except ImportError:
                r.bad("AI brain: the anthropic package is missing", "pip install anthropic")
        else:
            r.bad(f"Unknown AI provider '{provider}'", "set ai.provider to ollama or claude")
    else:
        ui.info("AI brain is off (optional - enable it with `voxpilot setup`)")

    for warning in cfg.warnings:
        r.meh(f"Config: {warning}", f"edit {cfg.path}")

    ui.plain()
    if r.problems:
        ui.error(f"{r.problems} problem(s) found. Fix them and run `voxpilot doctor` again.")
    else:
        ui.success("Everything needed is working!"
                   + (f" ({r.warnings} optional extra(s) above)" if r.warnings else ""))
    ui.plain()
    return 1 if r.problems else 0
