"""Timers, reminders, notes, typing text and a small spoken calculator."""

from __future__ import annotations

import datetime as dt
import logging
import re
import struct
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from voxpilot.commands.base import Context, Registry
from voxpilot.platform_utils import IS_MAC, IS_WINDOWS, notify, run, session_type, user_folder, which
from voxpilot.textutils import format_number, humanize_duration, parse_duration, words_to_number

log = logging.getLogger(__name__)


# ------------------------------------------------------------------- timers
@dataclass
class _Timer:
    label: str
    ends_at: float
    thread: threading.Timer


class TimerManager:
    MAX_SECONDS = 24 * 3600

    def __init__(self) -> None:
        self._timers: list[_Timer] = []
        self._lock = threading.Lock()

    def start(self, ctx: Context, seconds: int, label: str, message: str) -> None:
        def fire() -> None:
            with self._lock:
                self._timers = [t for t in self._timers if t.thread is not timer]
            notify("VoxPilot", message)
            ctx.announce(message)

        timer = threading.Timer(seconds, fire)
        timer.daemon = True
        with self._lock:
            self._timers.append(_Timer(label, time.monotonic() + seconds, timer))
        timer.start()

    def active(self) -> list[_Timer]:
        with self._lock:
            return sorted(self._timers, key=lambda t: t.ends_at)

    def cancel_all(self) -> int:
        with self._lock:
            timers, self._timers = self._timers, []
        for t in timers:
            t.thread.cancel()
        return len(timers)


TIMERS = TimerManager()


def set_timer(ctx: Context, duration: str) -> str:
    seconds = parse_duration(duration)
    if not seconds:
        return "How long should the timer be? For example, say: set a timer for five minutes."
    if seconds > TimerManager.MAX_SECONDS:
        return "Timers can be at most 24 hours long."
    human = humanize_duration(seconds)
    TIMERS.start(ctx, seconds, f"a timer for {human}", f"Your {human} timer is done!")
    return f"Timer set for {human}."


def set_reminder(ctx: Context, task: str, duration: str) -> str:
    seconds = parse_duration(duration)
    if not seconds:
        return "When should I remind you? For example: remind me to stretch in ten minutes."
    if seconds > TimerManager.MAX_SECONDS:
        return "Reminders can be at most 24 hours away."
    task = re.sub(r"^(?:to )", "", task.strip())
    task = re.sub(r"\bmy\b", "your", task)
    TIMERS.start(ctx, seconds, f"a reminder to {task}", f"Reminder: {task}.")
    return f"Okay, I'll remind you to {task} in {humanize_duration(seconds)}."


def list_timers(ctx: Context) -> str:  # noqa: ARG001
    timers = TIMERS.active()
    if not timers:
        return "You have no timers running."
    now = time.monotonic()
    parts = [f"{t.label}, {humanize_duration(max(1, int(t.ends_at - now)))} left" for t in timers]
    return "You have " + "; ".join(parts) + "."


def cancel_timers(ctx: Context) -> str:  # noqa: ARG001
    count = TIMERS.cancel_all()
    if not count:
        return "There are no timers to cancel."
    return f"Cancelled {count} timer{'s' if count != 1 else ''}."


# -------------------------------------------------------------------- notes
def _notes_path(ctx: Context) -> Path:
    configured = str(ctx.config.get("notes_file") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return user_folder("documents") / "VoxPilot-notes.md"


def take_note(ctx: Context, text: str) -> str:
    path = _notes_path(ctx)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        with open(path, "a", encoding="utf-8") as fh:
            if new:
                fh.write("# VoxPilot notes\n\n")
            fh.write(f"- **{dt.datetime.now():%Y-%m-%d %H:%M}** {text.strip()}\n")
    except OSError as exc:
        return f"I couldn't save the note: {exc.strerror or exc}."
    return "Noted."


def take_note_interactive(ctx: Context) -> str:
    text = ctx.ask("What should the note say?", timeout=12)
    if not text:
        return "Okay, no note."
    return take_note(ctx, text)


def read_notes(ctx: Context) -> str:
    path = _notes_path(ctx)
    try:
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]
    except OSError:
        lines = []
    if not lines:
        return "You don't have any notes yet."
    last = [re.sub(r"^- \*\*[^*]+\*\* ", "", ln) for ln in lines[-3:]]
    intro = "Your last note is" if len(last) == 1 else f"Your last {len(last)} notes are"
    return f"{intro}: " + ". ".join(last) + "."


# ------------------------------------------------------------------- typing
def _type_windows(text: str) -> bool:
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]

    send = ctypes.windll.user32.SendInput  # type: ignore[attr-defined]
    raw = text.replace("\n", "\r").encode("utf-16-le")
    for unit in struct.unpack(f"<{len(raw) // 2}H", raw):  # UTF-16 code units
        for flags in (0x0004, 0x0004 | 0x0002):  # KEYEVENTF_UNICODE, then + KEYUP
            inp = INPUT(type=1)
            inp.union.ki = KEYBDINPUT(0, unit, flags, 0, 0)
            if send(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
                return False
        time.sleep(0.003)
    return True


def _copy_to_clipboard(text: str) -> bool:
    import subprocess  # noqa: PLC0415

    if IS_WINDOWS:
        cmds = [["clip"]]
    elif IS_MAC:
        cmds = [["pbcopy"]]
    elif session_type() == "wayland":
        cmds = [["wl-copy"], ["xclip", "-selection", "clipboard"]]
    else:
        cmds = [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
    for cmd in cmds:
        if not which(cmd[0]):
            continue
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=not IS_WINDOWS)
            proc.communicate(text.encode("utf-16-le" if IS_WINDOWS else "utf-8"), timeout=3)
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


def type_text(ctx: Context, text: str) -> str | None:  # noqa: ARG001
    text = text.strip()
    if not text:
        return "What should I type?"
    time.sleep(0.4)  # give the user a moment to have the right window focused
    if IS_WINDOWS:
        if _type_windows(text):
            return None
    elif IS_MAC:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        if run(["osascript", "-e", f'tell application "System Events" to keystroke "{escaped}"'])[0] == 0:
            return None
    else:
        wtype = ["wtype", "--", text]
        ydotool = ["ydotool", "type", "--", text]
        xdotool = ["xdotool", "type", "--delay", "8", "--", text]
        tools = [wtype, ydotool, xdotool] if session_type() == "wayland" else [xdotool, ydotool]
        for cmd in tools:
            if which(cmd[0]) and run(cmd, timeout=30)[0] == 0:
                return None
    if _copy_to_clipboard(text):
        return "I can't type into this window, so I copied the text. Press Control V to paste it."
    return ("I can't type on this system. On Linux, install wtype or ydotool for Wayland, "
            "or xdotool for X11.")


# ----------------------------------------------------------------- calculator
_OPS = {
    "plus": "+", "add": "+", "+": "+", "minus": "-", "-": "-", "less": "-",
    "times": "*", "multiplied by": "*", "x": "*", "*": "*", "into": "*",
    "divided by": "/", "over": "/", "/": "/", "to the power of": "**", "power": "**",
}
_OP_RE = re.compile(r"\s+(" + "|".join(re.escape(k) for k in sorted(_OPS, key=len, reverse=True)) + r")\s+")


def calculate(ctx: Context, expr: str) -> str:  # noqa: ARG001
    expr = expr.strip().rstrip("?").strip()
    expr = re.sub(r"(\d)\s*([+\-*/])\s*(\d)", r"\1 \2 \3", expr)
    parts = _OP_RE.split(f" {expr} ")
    parts = [p.strip() for p in parts]
    if len(parts) < 3 or len(parts) % 2 == 0:
        return "I couldn't understand that calculation."
    numbers, ops = parts[0::2], parts[1::2]
    values = []
    for n in numbers:
        v = words_to_number(n)
        if v is None:
            return f"I didn't understand the number {n}."
        values.append(v)
    # Evaluate with normal precedence using a tiny safe evaluator (no eval()).
    tokens: list = [values[0]]
    for op, value in zip(ops, values[1:]):
        tokens += [_OPS[op], value]
    try:
        result = _evaluate(tokens)
    except ZeroDivisionError:
        return "You can't divide by zero."
    except OverflowError:
        return "That number is too big for me."
    spoken = " ".join(format_number(t) if isinstance(t, float) else
                      {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "**": "to the power of"}[t]
                      for t in tokens)
    return f"{spoken} is {format_number(result)}."


def _apply(a: float, op: str, b: float) -> float:
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "/":
        if b == 0:
            raise ZeroDivisionError
        return a / b
    if abs(b) > 1000 or (abs(a) > 1e6 and b > 10):
        raise OverflowError
    result = a ** b
    if isinstance(result, complex):
        raise OverflowError
    return float(result)


def _evaluate(tokens: list) -> float:
    """Evaluate [num, op, num, ...] with normal precedence (no eval())."""
    toks = list(tokens)
    i = len(toks) - 2
    while i > 0:  # exponent, right-associative
        if toks[i] == "**":
            toks[i - 1 : i + 2] = [_apply(toks[i - 1], "**", toks[i + 1])]
        i -= 2
    for group in ({"*", "/"}, {"+", "-"}):
        i = 1
        while i < len(toks):
            if toks[i] in group:
                toks[i - 1 : i + 2] = [_apply(toks[i - 1], toks[i], toks[i + 1])]
            else:
                i += 2
    return float(toks[0])


def register(reg: Registry) -> None:
    reg.add("reminder", [
        r"remind me (?:to |that )?(?P<task>.+?) in (?P<duration>.+)",
        r"remind me in (?P<duration2>.+?) to (?P<task2>.+)",
    ], "Reminder after a delay", ["remind me to call mom in 20 minutes"], "Productivity")(set_reminder)
    reg.add("cancel_timers", [
        r"(?:cancel|stop|delete|clear|remove) (?:all )?(?:the |my )?(?:timers?|reminders?|alarms?)",
    ], "Cancel all timers", ["cancel my timers"], "Productivity")(cancel_timers)
    reg.add("list_timers", [
        r"(?:what|which|list|show)(?: are)? (?:my |the )?(?:timers?|reminders?)(?: are running)?",
        r"how (?:much time|long) is left(?: on (?:the|my) timer)?",
        r"(?:do i have )?any timers(?: running)?",
    ], "List running timers", ["how much time is left"], "Productivity")(list_timers)
    reg.add("timer", [
        r"(?:set|start|create|make) (?:a |an )?(?:timer|alarm|countdown)(?: for| of)? (?P<duration>.+)",
        r"(?:set|start) (?:a |an )?(?P<duration2>.+?) (?:timer|countdown)",
        r"(?P<duration3>.+?) timer",
        r"timer (?:for )?(?P<duration4>.+)",
    ], "Countdown timer", ["set a timer for 5 minutes", "ten second timer"], "Productivity")(set_timer)
    reg.add("read_notes", [
        r"(?:read|show|tell me|what are)(?: me)? (?:my |the )?(?:last |latest |recent )?notes?",
    ], "Read your latest notes", ["read my notes"], "Productivity")(read_notes)
    reg.add("take_note_interactive", [
        r"(?:take|make|write|add|create)(?: down)? (?:a )?(?:new )?note",
    ], "Save a note (asks what to write)", [], "Productivity")(take_note_interactive)
    reg.add("take_note", [
        r"(?:take|make|write|add|create)(?: down)? (?:a )?note(?: that| saying|:)? (?P<text>.+)",
        r"(?:note|remember|write down) that (?P<text2>.+)",
        r"note (?P<text3>.+)",
    ], "Save a note", ["take a note buy milk", "remember that the meeting is at 5"],
       "Productivity")(take_note)
    reg.add("type_text", [
        r"(?:type|dictate)(?: out)? (?P<text>.+)",
    ], "Type text into the focused window", ["type hello world"], "Productivity")(type_text)
    reg.add("calculate", [
        r"(?:what is|calculate|compute|how much is|solve) (?P<expr>.+?"
        r"\s(?:plus|add|minus|less|times|multiplied by|x|into|divided by|over|to the power of|power"
        r"|[+\-*/])\s.+)",
    ], "Do arithmetic", ["what is 25 times 4", "calculate 100 divided by 8"], "Productivity")(calculate)
