"""Command-line interface: `voxpilot`, `voxpilot setup`, `voxpilot doctor`, ..."""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import platform
import sys
import time
from pathlib import Path

from voxpilot import __app_name__, __version__, ui
from voxpilot.config import TEMPLATE, Config, data_dir, default_config_path

log = logging.getLogger("voxpilot")


# ------------------------------------------------------------------- helpers
def setup_logging(debug: bool) -> Path | None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    log_path: Path | None = data_dir() / "voxpilot.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(log_path, maxBytes=512_000, backupCount=2,
                                                  encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(fh)
    except OSError:
        log_path = None
    if debug:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(logging.Formatter("  [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(sh)
    return log_path


def load_config(path: str | None) -> Config:
    cfg = Config.load(Path(path).expanduser() if path else None)
    for warning in cfg.warnings:
        ui.warn(f"Config: {warning}")
    return cfg


def prompt(question: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        answer = input(f"  {question}{suffix}: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def prompt_yes(question: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    answer = prompt(f"{question} ({hint})").lower()
    if not answer:
        return default
    return answer.startswith("y")


class SingleInstance:
    """Prevents two voice assistants from fighting over the microphone."""

    def __init__(self) -> None:
        from voxpilot.control import pid_file  # noqa: PLC0415

        self.path = pid_file()
        self.acquired = False

    def acquire(self) -> bool:
        try:
            import psutil  # noqa: PLC0415

            if self.path.exists():
                try:
                    pid = int(self.path.read_text().strip() or 0)
                except ValueError:
                    pid = 0
                if pid and pid != os.getpid() and psutil.pid_exists(pid):
                    try:
                        cmd = " ".join(psutil.Process(pid).cmdline()).lower()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        cmd = ""
                    if "voxpilot" in cmd:
                        return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(str(os.getpid()))
            self.acquired = True
        except OSError:
            pass  # a lock we can't write shouldn't stop the user
        return True

    def release(self) -> None:
        if self.acquired:
            try:
                if self.path.read_text().strip() == str(os.getpid()):
                    self.path.unlink()
            except OSError:
                pass


def _open_voice(cfg: Config):
    """Return (mic, recognizer) or raise AudioError/STTError."""
    from voxpilot.audio import Microphone  # noqa: PLC0415
    from voxpilot.stt import Recognizer, ensure_model  # noqa: PLC0415

    model_path = ensure_model(str(cfg.get("stt.model")), str(cfg.get("stt.model_url") or ""))
    mic = Microphone(cfg.get("stt.device"))
    ui.info("Loading speech model...")
    from voxpilot.textutils import normalize  # noqa: PLC0415

    # Only the exact name: sound-alikes like "has son" would cause false triggers here.
    recognizer = Recognizer(model_path, mic.rate, wake_phrases=[normalize(cfg.name)])
    return mic, recognizer


def _make_speaker(cfg: Config, mute: bool = False):
    from voxpilot.tts import Speaker  # noqa: PLC0415

    return Speaker(
        engine=str(cfg.get("tts.engine", "auto")),
        rate=int(cfg.get("tts.rate", 170)),
        voice=str(cfg.get("tts.voice", "")),
        volume=float(cfg.get("tts.volume", 1.0)),
        enabled=bool(cfg.get("tts.enabled", True)) and not mute,
    )


# ------------------------------------------------------------------ commands
def cmd_run(args: argparse.Namespace) -> int:
    from voxpilot.ai import AIBrain, AIError  # noqa: PLC0415
    from voxpilot.assistant import Assistant, TextSource, VoiceSource  # noqa: PLC0415
    from voxpilot.audio import AudioError  # noqa: PLC0415
    from voxpilot.stt import STTError  # noqa: PLC0415

    cfg = load_config(args.config)
    speaker = _make_speaker(cfg, mute=args.mute)
    try:
        ai = AIBrain.from_config(cfg)
    except AIError as exc:
        ui.warn(f"AI disabled: {exc}")
        ai = None

    if args.text:
        ui.banner(cfg.name, "keyboard")
        assistant = Assistant(cfg, speaker, TextSource(), ai=ai)
        try:
            assistant.run()
        except KeyboardInterrupt:
            pass
        ui.plain()
        return 0

    lock = SingleInstance()
    if not lock.acquire():
        ui.error(f"{__app_name__} is already running. Stop the other one first.")
        return 1
    try:
        ui.banner(cfg.name, "voice")
        attempts = 24 if getattr(args, "wait", False) else 1
        for attempt in range(attempts):
            try:
                mic, recognizer = _open_voice(cfg)
                break
            except (AudioError, STTError) as exc:
                if attempt + 1 < attempts:
                    log.info("Not ready yet (%s); retrying in 5 seconds", exc)
                    time.sleep(5)
                    continue
                ui.error(str(exc))
                ui.info("Tip: run `voxpilot doctor` to find the problem, or `voxpilot --text` to type.")
                return 1
        if not recognizer.wake_phrases and not cfg.get("assistant.wake_aliases"):
            ui.warn(f"The speech model doesn't know the word '{cfg.name}'. If I don't react to "
                    "my name, run `voxpilot train-wake`.")
        if ai:
            ui.info(f"AI brain: {ai.provider} ({ai.model})")
        from voxpilot import control  # noqa: PLC0415
        from voxpilot.audio import VoiceGate  # noqa: PLC0415

        control.set_paused(False)  # always start listening
        _install_sigterm_handler()
        if cfg.get("ui.tray", False):
            _start_tray()
        gate = VoiceGate() if cfg.get("stt.voice_gate", True) else None
        assistant = Assistant(cfg, speaker, VoiceSource(mic, recognizer, gate), ai=ai,
                              pause_check=control.is_paused)
        try:
            mic.start()
        except AudioError as exc:
            ui.error(str(exc))
            return 1
        try:
            assistant.run()
        except KeyboardInterrupt:
            ui.plain()
            ui.info("Goodbye!")
        finally:
            mic.stop()
        return 0
    finally:
        lock.release()


def _install_sigterm_handler() -> None:
    """Treat SIGTERM (e.g. "Quit" in the tray, logout) like Ctrl+C so we clean up."""
    import signal  # noqa: PLC0415

    def handler(signum, frame):  # noqa: ARG001
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, handler)
    except (ValueError, OSError):  # not in the main thread / unsupported
        pass


def _start_tray() -> None:
    from voxpilot.platform_utils import spawn  # noqa: PLC0415

    if not spawn([sys.executable, "-m", "voxpilot", "tray", "--pid", str(os.getpid())]):
        ui.warn("Could not start the tray icon.")


def cmd_pause(args: argparse.Namespace) -> int:
    from voxpilot import control  # noqa: PLC0415

    action = args.command
    if action == "toggle":
        paused = control.toggle_paused()
    else:
        paused = action == "pause"
        control.set_paused(paused)
    if not control.running_pid():
        ui.warn("VoxPilot isn't running right now.")
    ui.success("Listening paused." if paused else "Listening resumed.")
    return 0


def cmd_tray(args: argparse.Namespace) -> int:
    from voxpilot.tray import run_tray  # noqa: PLC0415

    return run_tray(args.pid)


def cmd_mics(args: argparse.Namespace) -> int:  # noqa: ARG001
    from voxpilot.audio import AudioError, list_input_devices  # noqa: PLC0415

    try:
        devices = list_input_devices()
    except AudioError as exc:
        ui.error(str(exc))
        return 1
    if not devices:
        ui.error("No microphones found.")
        return 1
    ui.plain(ui.bold("\n  Microphones:"))
    for dev in devices:
        mark = ui.green(" (default)") if dev["default"] else ""
        ui.plain(f"   {dev['index']:>3}  {dev['name']}{mark}")
    ui.plain(ui.dim("\n  Set one with:  voxpilot setup   or   stt.device in the config file.\n"))
    return 0


def cmd_commands(args: argparse.Namespace) -> int:
    from voxpilot.commands import build_registry  # noqa: PLC0415

    cfg = load_config(args.config)
    registry, problems = build_registry(cfg)
    for problem in problems:
        ui.warn(problem)
    name = cfg.name
    ui.plain(ui.bold(f"\n  Say \"{name}\", then one of these (or say both together):\n"))
    for category, commands in registry.by_category().items():
        ui.plain(ui.cyan(ui.bold(f"  {category}")))
        for command in commands:
            examples = " · ".join(f'"{e}"' for e in command.examples[:3])
            ui.plain(f"    {command.description:<40} {ui.dim(examples)}")
        ui.plain()
    if not cfg.get("ai.enabled"):
        ui.plain(ui.dim("  Tip: enable the AI brain (voxpilot setup) to ask anything else.\n"))
    return 0


def cmd_say(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    speaker = _make_speaker(cfg)
    ui.info(f"Engine: {speaker.engine}")
    speaker.say(" ".join(args.text) or f"Hello, I'm {cfg.name}.")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    path = Path(args.config).expanduser() if args.config else default_config_path()
    if args.reset:
        if path.exists() and not prompt_yes(f"Replace {path} with the defaults?", default=False):
            return 0
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE, encoding="utf-8")
        ui.success(f"Config reset: {path}")
        return 0
    cfg = load_config(str(path))
    if args.edit:
        from voxpilot.platform_utils import IS_WINDOWS, open_target, which  # noqa: PLC0415

        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
        if editor and which(editor.split()[0]):
            import subprocess  # noqa: PLC0415

            return subprocess.call([*editor.split(), str(cfg.path)])
        if IS_WINDOWS:
            import subprocess  # noqa: PLC0415

            return subprocess.call(["notepad", str(cfg.path)])
        return 0 if open_target(str(cfg.path)) else 1
    ui.plain(str(cfg.path))
    return 0


def cmd_train_wake(args: argparse.Namespace) -> int:
    from voxpilot.audio import AudioError, play_chime  # noqa: PLC0415
    from voxpilot.stt import STTError  # noqa: PLC0415
    from voxpilot.textutils import normalize  # noqa: PLC0415
    from voxpilot.wakeword import WakeWordDetector  # noqa: PLC0415

    cfg = load_config(args.config)
    name = cfg.name
    try:
        mic, recognizer = _open_voice(cfg)
        mic.start()
    except (AudioError, STTError) as exc:
        ui.error(str(exc))
        return 1
    ui.plain(ui.bold(f"\n  Let's teach me how you say \"{name}\"."))
    ui.plain("  After each beep, say just the name, clearly, then wait.\n")
    heard: list[str] = []
    try:
        for i in range(1, 5):
            try:
                input(f"  Attempt {i}/4 - press Enter, then speak... ")
            except EOFError:
                break
            mic.clear()
            recognizer.reset()
            play_chime("listen")
            mic.clear()
            from voxpilot.assistant import VoiceSource  # noqa: PLC0415

            text = VoiceSource(mic, recognizer).listen(timeout=4) or recognizer.flush()
            text = normalize(text or "")
            if text and len(text.split()) <= 3:
                ui.success(f"I heard: {ui.bold(text)}")
                heard.append(text)
            else:
                ui.warn("I didn't catch that." if not text else f"Too long: {text}")
    except KeyboardInterrupt:
        ui.plain()
    finally:
        mic.stop()
    if not heard:
        ui.error("Nothing recorded. Check your microphone with `voxpilot mics`.")
        return 1
    existing = [str(a) for a in (cfg.get("assistant.wake_aliases") or [])]
    detector = WakeWordDetector(name, existing, float(cfg.get("assistant.wake_sensitivity", 0.8)))
    common = {"the", "a", "an", "and", "is", "it", "to", "of", "in", "on", "i", "you", "yes",
              "no", "what", "how", "huh", "oh", "uh", "um", "hey", "hi", "ok", "okay", "so", "that"}
    new = []
    for h in dict.fromkeys(heard):
        if h in detector.aliases:
            continue
        if h in common or len(h.replace(" ", "")) < 3 or all(w in common for w in h.split()):
            ui.warn(f"Skipping \"{h}\" - it's too common a word and would cause false triggers.")
            continue
        new.append(h)
    aliases = list(dict.fromkeys(existing + new))[-12:]
    cfg.persist("assistant", "wake_aliases", aliases)
    ui.success(f"Saved {len(aliases)} spelling(s) for \"{name}\": {', '.join(aliases)}")
    return 0


def cmd_autostart(args: argparse.Namespace) -> int:
    from voxpilot import autostart  # noqa: PLC0415

    if args.action == "on":
        path = autostart.enable()
        ui.success(f"VoxPilot will start when you log in ({path}).")
    elif args.action == "off":
        removed = autostart.disable()
        ui.success("Autostart disabled." if removed else "Autostart was not enabled.")
    else:
        ui.plain("enabled" if autostart.is_enabled() else "disabled")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from voxpilot.doctor import run_doctor  # noqa: PLC0415

    return run_doctor(load_config(args.config))


def cmd_setup(args: argparse.Namespace) -> int:
    from voxpilot.setup_wizard import run_wizard  # noqa: PLC0415

    return run_wizard(load_config(args.config), prompt, prompt_yes, cmd_train_wake, args)


# ---------------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="voxpilot",
        description=f"{__app_name__} - control your computer with your voice.",
        epilog="Run without a command to start listening. First time? Run: voxpilot setup",
    )
    parser.add_argument("--version", action="version",
                        version=f"{__app_name__} {__version__} (Python {platform.python_version()})")
    def add_common(p: argparse.ArgumentParser, suppress: bool) -> None:
        kw = {"default": argparse.SUPPRESS} if suppress else {}
        p.add_argument("--config", metavar="PATH", help="use a different config file",
                       **({"default": argparse.SUPPRESS} if suppress else {"default": None}))
        p.add_argument("--debug", action="store_true", help="print detailed logs", **kw)
        p.add_argument("--text", action="store_true", help="type commands instead of speaking", **kw)
        p.add_argument("--mute", action="store_true", help="don't speak replies, only print them", **kw)

    add_common(parser, suppress=False)
    common = argparse.ArgumentParser(add_help=False)
    add_common(common, suppress=True)
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p_run = sub.add_parser("run", parents=[common], help="start the assistant (default)")
    p_run.add_argument("--wait", action="store_true",
                       help="at login: wait up to 2 minutes for the sound system to be ready")
    sub.add_parser("setup", parents=[common], help="guided first-time setup")
    sub.add_parser("train-wake", parents=[common], help="teach the assistant how you say its name")
    sub.add_parser("mics", parents=[common], help="list microphones")
    sub.add_parser("commands", parents=[common], help="list everything you can say")
    sub.add_parser("doctor", parents=[common], help="check that everything is installed correctly")
    p_say = sub.add_parser("say", parents=[common], help="test the voice: voxpilot say hello")
    p_say.add_argument("text", nargs="*")
    p_cfg = sub.add_parser("config", parents=[common], help="show, edit or reset the config file")
    group = p_cfg.add_mutually_exclusive_group()
    group.add_argument("--edit", action="store_true", help="open it in an editor")
    group.add_argument("--reset", action="store_true", help="restore the defaults")
    sub.add_parser("pause", parents=[common], help="pause listening (microphone off)")
    sub.add_parser("resume", parents=[common], help="resume listening")
    sub.add_parser("toggle", parents=[common], help="pause or resume (handy for a keyboard shortcut)")
    p_tray = sub.add_parser("tray", parents=[common], help="show the pause/resume icon in the taskbar")
    p_tray.add_argument("--pid", type=int, default=None, help=argparse.SUPPRESS)
    p_auto = sub.add_parser("autostart", parents=[common], help="start VoxPilot when you log in")
    p_auto.add_argument("action", choices=["on", "off", "status"])
    return parser


COMMANDS = {
    None: cmd_run, "run": cmd_run, "setup": cmd_setup, "train-wake": cmd_train_wake,
    "mics": cmd_mics, "commands": cmd_commands, "doctor": cmd_doctor, "say": cmd_say,
    "config": cmd_config, "autostart": cmd_autostart, "pause": cmd_pause, "resume": cmd_pause,
    "toggle": cmd_pause, "tray": cmd_tray,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    log_path = setup_logging(args.debug)
    if args.debug and log_path:
        ui.info(f"Log file: {log_path}")
    try:
        return COMMANDS[args.command](args)
    except KeyboardInterrupt:
        ui.plain()
        return 130
    except Exception as exc:  # noqa: BLE001 - last-resort friendly error
        log.exception("Unexpected error")
        ui.error(f"Unexpected error: {exc}")
        if log_path:
            ui.info(f"Details were written to {log_path}. Please include them in a bug report.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
