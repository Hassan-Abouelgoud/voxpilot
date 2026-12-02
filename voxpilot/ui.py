"""Friendly, colourful terminal output (falls back to plain text when not a TTY)."""

from __future__ import annotations

import os
import sys

from voxpilot import __app_name__, __version__


def _supports_color() -> bool:
    if os.environ.get("NO_COLOR") or not hasattr(sys.stdout, "isatty") or not sys.stdout.isatty():
        return False
    if sys.platform == "win32":
        try:
            import ctypes  # noqa: PLC0415

            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
        except Exception:  # noqa: BLE001
            return False
    return True


COLOR = _supports_color()


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def bold(text: str) -> str:
    return _c("1", text)


def dim(text: str) -> str:
    return _c("2", text)


def cyan(text: str) -> str:
    return _c("36", text)


def green(text: str) -> str:
    return _c("32", text)


def yellow(text: str) -> str:
    return _c("33", text)


def red(text: str) -> str:
    return _c("31", text)


def magenta(text: str) -> str:
    return _c("35", text)


def _print(text: str = "") -> None:
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode(), flush=True)


def banner(name: str, mode: str) -> None:
    _print()
    _print(cyan(bold(f"  ╭─ {__app_name__} v{__version__}")))
    _print(cyan("  │ ") + f"Assistant name: {bold(name)}   Mode: {mode}")
    _print(cyan("  ╰─ ") + dim("Press Ctrl+C to quit"))
    _print()


def info(text: str) -> None:
    _print(dim("  · ") + text)


def listening(name: str) -> None:
    _print(green(f"  ● Listening... say \"{name}\" followed by a command"))


def awake() -> None:
    _print(green(bold("  ◉ Yes? I'm listening")))


def heard(text: str) -> None:
    _print(magenta("  🎤 You: ") + text)


def reply(name: str, text: str) -> None:
    _print(cyan(f"  💬 {name}: ") + text)


def warn(text: str) -> None:
    _print(yellow("  ! ") + text)


def error(text: str) -> None:
    _print(red("  ✗ ") + text)


def success(text: str) -> None:
    _print(green("  ✓ ") + text)


def plain(text: str = "") -> None:
    _print(text)
