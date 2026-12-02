"""Interactive first-time setup: `voxpilot setup`."""

from __future__ import annotations

import argparse
from typing import Callable

from voxpilot import autostart, ui
from voxpilot.config import Config


def run_wizard(cfg: Config, prompt: Callable[..., str], prompt_yes: Callable[..., bool],
               train_wake: Callable[[argparse.Namespace], int], args: argparse.Namespace) -> int:
    ui.plain(ui.cyan(ui.bold("\n  Welcome to VoxPilot setup!")))
    ui.plain(ui.dim(f"  Settings are saved in {cfg.path}\n"))

    # 1. Name -------------------------------------------------------------
    ui.plain(ui.bold("  1. Name"))
    name = prompt("What should your assistant be called?", cfg.name).strip()
    name = " ".join(w.capitalize() for w in name.split())[:30] or cfg.name
    if name != cfg.name:
        cfg.persist("assistant", "name", name)
        cfg.persist("assistant", "wake_aliases", [])
    ui.success(f"Your assistant is called {name}.\n")

    # 2. Microphone -------------------------------------------------------
    ui.plain(ui.bold("  2. Microphone"))
    try:
        from voxpilot.audio import AudioError, list_input_devices  # noqa: PLC0415

        devices = list_input_devices()
        for dev in devices:
            mark = ui.green(" (default)") if dev["default"] else ""
            ui.plain(f"     {dev['index']:>3}  {dev['name']}{mark}")
        choice = prompt("Microphone number (Enter = system default)", "")
        if choice.strip():
            if choice.strip().isdigit() and any(d["index"] == int(choice) for d in devices):
                cfg.persist("stt", "device", int(choice))
                ui.success("Microphone saved.\n")
            else:
                ui.warn("Not a valid number - keeping the system default.\n")
        else:
            cfg.persist("stt", "device", None)
            ui.success("Using the system default microphone.\n")
    except AudioError as exc:
        ui.error(f"{exc}\n")

    # 3. Speech model -------------------------------------------------------
    ui.plain(ui.bold("  3. Speech recognition model"))
    from voxpilot.stt import STTError, ensure_model  # noqa: PLC0415

    try:
        path = ensure_model(str(cfg.get("stt.model")), str(cfg.get("stt.model_url") or ""))
        ui.success(f"Model ready: {path}\n")
    except STTError as exc:
        ui.error(f"{exc}\n")

    # 4. Voice -------------------------------------------------------------
    ui.plain(ui.bold("  4. Voice"))
    from voxpilot.tts import Speaker  # noqa: PLC0415

    speaker = Speaker(engine=str(cfg.get("tts.engine", "auto")), rate=int(cfg.get("tts.rate", 170)),
                      voice=str(cfg.get("tts.voice", "")), volume=float(cfg.get("tts.volume", 1.0)))
    if speaker.engine == "none":
        ui.warn("No speech engine found. Run `voxpilot doctor` to see how to install one.\n")
    else:
        speaker.say(f"Hello! I'm {name}.")
        if prompt_yes("Did you hear me?", default=True):
            ui.success(f"Voice works ({speaker.engine}).\n")
        else:
            ui.warn("Check your speakers and volume. `voxpilot say hello` tests the voice again.\n")

    # 5. Wake word training ---------------------------------------------------
    ui.plain(ui.bold("  5. Teach me my name (recommended, 20 seconds)"))
    if prompt_yes(f"Record how you say \"{name}\" now?", default=True):
        train_wake(args)
        cfg = Config.load(cfg.path)
    ui.plain()

    # 6. AI ---------------------------------------------------------------
    ui.plain(ui.bold("  6. AI brain (optional)"))
    ui.plain("     Lets you ask anything: questions, explanations, or tasks without a built-in command.")
    ui.plain("       0 = off   1 = Ollama (free, runs on your PC)   2 = Claude (Anthropic API key)")
    current = {"ollama": "1", "claude": "2"}.get(str(cfg.get("ai.provider")), "0")
    choice = prompt("Choose", current if cfg.get("ai.enabled") else "0")
    if choice == "1":
        cfg.persist("ai", "enabled", True)
        cfg.persist("ai", "provider", "ollama")
        ui.success("Ollama enabled. Install it from https://ollama.com, then run: ollama pull llama3.2:3b\n")
    elif choice == "2":
        cfg.persist("ai", "enabled", True)
        cfg.persist("ai", "provider", "claude")
        ui.success("Claude enabled. Run `pip install anthropic` in VoxPilot's environment and set "
                   "the ANTHROPIC_API_KEY environment variable.\n")
    else:
        cfg.persist("ai", "enabled", False)
        ui.success("AI brain is off.\n")

    # 7. Tray icon -----------------------------------------------------------
    from voxpilot.tray import available_backend  # noqa: PLC0415

    ui.plain(ui.bold("  7. Taskbar pause button"))
    if available_backend():
        if prompt_yes("Show a pause/resume icon in the taskbar?", default=bool(cfg.get("ui.tray"))):
            cfg.persist("ui", "tray", True)
            ui.success("Tray icon enabled: click it to pause or resume listening.\n")
        else:
            cfg.persist("ui", "tray", False)
            ui.plain()
    else:
        ui.plain(ui.dim("     Install PySide6-Essentials (or pystray + Pillow) to get a tray icon.\n"))

    # 8. Autostart -----------------------------------------------------------
    ui.plain(ui.bold("  8. Start automatically"))
    if prompt_yes("Start VoxPilot when you log in?", default=autostart.is_enabled()):
        ui.success(f"Autostart enabled ({autostart.enable()}).\n")
    elif autostart.disable():
        ui.success("Autostart disabled.\n")
    else:
        ui.plain()

    ui.plain(ui.green(ui.bold("  All done!")))
    example = '"' + name + ', what can you do?"'
    ui.plain(f"  Start VoxPilot with {ui.bold('voxpilot')}, then say {ui.bold(example)}")
    ui.plain(f"  Run {ui.bold('voxpilot doctor')} if anything doesn't work.\n")
    return 0
