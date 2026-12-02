"""The assistant: listens, detects the wake word, runs commands and talks back."""

from __future__ import annotations

import logging
import queue
import re
import threading
import time
from typing import Callable, Protocol

from voxpilot import ui
from voxpilot.ai import AIBrain, AIError, is_dangerous
from voxpilot.audio import play_chime
from voxpilot.commands import Context, Registry, build_registry
from voxpilot.config import Config
from voxpilot.platform_utils import run, spawn
from voxpilot.textutils import normalize
from voxpilot.tts import Speaker
from voxpilot.wakeword import WakeWordDetector

log = logging.getLogger(__name__)

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "correct",
        "absolutely", "definitely", "affirmative", "go", "do", "right", "please", "certainly"}
_NO = {"no", "nope", "nah", "cancel", "stop", "dont", "don't", "negative", "never", "abort", "wait"}


def classify_yes_no(text: str | None) -> bool | None:
    """True for yes, False for no, None if unclear."""
    if not text:
        return None
    words = re.findall(r"[a-z']+", text.lower())
    if any(w in _NO for w in words) or "not" in words:
        return False
    if any(w in _YES for w in words):
        return True
    return None


class InputSource(Protocol):
    interactive_text: bool

    def listen(self, timeout: float) -> str | None: ...

    def reset(self) -> None: ...


class VoiceSource:
    """Microphone + Vosk recogniser."""

    interactive_text = False

    def __init__(self, mic, recognizer, gate=None):
        self.mic = mic
        self.recognizer = recognizer
        self.gate = gate  # optional VoiceGate: skip recognition while the room is quiet
        self.wake_command: str | None = None  # set when the name spotter heard the name

    def listen(self, timeout: float) -> str | None:
        deadline = time.monotonic() + timeout
        grace_used = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # The user is mid-sentence: give them a little longer, once.
                if not grace_used and self.recognizer.partial():
                    deadline = time.monotonic() + 5
                    grace_used = True
                    continue
                return None
            chunk = self.mic.read(timeout=min(remaining, 0.5))
            if chunk is None:
                continue
            chunks = self.gate.process(chunk) if self.gate is not None else [chunk]
            for piece in chunks:
                text = self.recognizer.accept(piece)
                if text:
                    self.wake_command = getattr(self.recognizer, "last_wake_command", None)
                    return text

    def reset(self) -> None:
        self.mic.clear()
        self.recognizer.reset()
        if self.gate is not None:
            self.gate.reset()
        self.wake_command = None

    def set_wake_phrases(self, phrases: list[str]) -> None:
        setter = getattr(self.recognizer, "set_wake_phrases", None)
        if callable(setter):
            setter(phrases)

    def pause(self) -> None:
        """Release the microphone completely (the OS mic indicator turns off)."""
        self.mic.stop()
        self.reset()

    def resume(self) -> None:
        self.reset()
        self.mic.start()


class TextSource:
    """Keyboard input - for testing, accessibility, or when there is no microphone."""

    interactive_text = True

    def __init__(self) -> None:
        self.closed = False

    def listen(self, timeout: float) -> str | None:  # noqa: ARG002 - waits for the user
        try:
            return input(ui.bold("  ⌨  You: ") if ui.COLOR else "  You: ").strip() or None
        except EOFError:
            self.closed = True
            return None
        except UnicodeDecodeError:
            return None

    def reset(self) -> None:
        pass


class Assistant(Context):
    def __init__(self, config: Config, speaker: Speaker, source: InputSource,
                 registry: Registry | None = None, ai: AIBrain | None = None,
                 chime: bool | None = None, pause_check: Callable[[], bool] | None = None):
        self.config = config
        self.speaker = speaker
        self.source = source
        if registry is None:
            registry, problems = build_registry(config)
            for problem in problems:
                ui.warn(problem)
        self.registry = registry
        self.ai = ai
        self.chime = config.get("assistant.chime", True) if chime is None else chime
        self.chime = bool(self.chime) and not source.interactive_text
        self.pause_check = pause_check  # returns True while the user has paused listening
        self.paused = False
        self._announcements: queue.Queue[str] = queue.Queue()
        self._say_lock = threading.RLock()
        self._running = False
        self._last_reply = ""
        self.wake = self._make_wake_detector()

    # ------------------------------------------------------------- context API
    @property
    def last_reply(self) -> str:
        return self._last_reply

    def say(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        with self._say_lock:
            self._last_reply = text
            ui.reply(self.config.name, text)
            self.speaker.say(text)
            self.source.reset()  # don't let the assistant hear itself

    def ask(self, question: str, timeout: float | None = None) -> str | None:
        self.say(question)
        self._chime("listen")
        answer = self.source.listen(timeout or float(self.config.get("assistant.listen_timeout", 8)))
        if answer:
            ui.heard(answer)
        return answer

    def confirm(self, question: str) -> bool:
        for attempt in range(2):
            answer = self.ask(question if attempt == 0 else "Please say yes or no.")
            decision = classify_yes_no(answer)
            if decision is not None:
                return decision
            if answer is None:
                return False
        return False

    def announce(self, text: str) -> None:
        if self.source.interactive_text:
            # The main thread is blocked waiting for typed input, so speak right away.
            ui.plain()
            self.say(text)
            return
        self._announcements.put(text)

    def request_exit(self) -> None:
        self._running = False

    def rebuild_wake_word(self) -> None:
        self.wake = self._make_wake_detector()
        setter = getattr(self.source, "set_wake_phrases", None)
        if callable(setter):
            setter([normalize(self.config.name)])

    # --------------------------------------------------------------- internals
    def _make_wake_detector(self) -> WakeWordDetector:
        return WakeWordDetector(
            self.config.name,
            aliases=list(self.config.get("assistant.wake_aliases") or []),
            sensitivity=float(self.config.get("assistant.wake_sensitivity", 0.8)),
        )

    def _chime(self, kind: str) -> None:
        if self.chime:
            play_chime(kind)
            self.source.reset()

    def _update_pause(self) -> bool:
        """Apply pause/resume requests (from the tray icon or CLI). Returns True if paused."""
        if self.pause_check is None:
            return False
        try:
            wanted = bool(self.pause_check())
        except Exception:  # noqa: BLE001
            wanted = False
        if wanted == self.paused:
            return self.paused
        self.paused = wanted
        if wanted:
            getattr(self.source, "pause", lambda: None)()
            ui.info("Paused - not listening. Resume from the tray icon or `voxpilot resume`.")
            self._chime("done")
        else:
            try:
                getattr(self.source, "resume", lambda: None)()
            except Exception as exc:  # noqa: BLE001 - e.g. microphone unplugged meanwhile
                ui.error(f"Could not resume listening: {exc}")
                self.paused = True
                return True
            self._chime("listen")
            ui.listening(self.config.name)
        return self.paused

    def _flush_announcements(self) -> None:
        while True:
            try:
                text = self._announcements.get_nowait()
            except queue.Empty:
                return
            self._chime("done")
            self.say(text)

    # ---------------------------------------------------------------- handling
    def handle(self, raw_text: str) -> None:
        text = normalize(raw_text)
        if not text:
            return
        match = self.registry.match(text)
        if not match:
            near = self.registry.match_fuzzy(text)
            if near is not None:
                log.debug("Near match %s for %r", near.name, text)
                match = (near, {})
        if match:
            command, args = match
            log.debug("Matched %s %s", command.name, args)
            try:
                reply = command.handler(self, **args)
            except Exception:  # noqa: BLE001 - one broken command must not kill the assistant
                log.exception("Command %s failed", command.name)
                reply = "Sorry, something went wrong while doing that."
            if reply:
                self.say(reply)
            return
        self._fallback(raw_text)

    def _fallback(self, raw_text: str) -> None:
        if self.ai is None:
            self.say("Sorry, I didn't understand that. Say 'what can you do' for ideas.")
            return
        ui.info("Thinking...")
        try:
            answer = self.ai.ask(raw_text)
        except AIError as exc:
            self.say(str(exc))
            return
        except Exception:  # noqa: BLE001
            log.exception("AI request failed")
            self.say("Sorry, my AI brain had a problem.")
            return
        if answer.say:
            self.say(answer.say)
        if answer.command:
            self._run_ai_command(answer.command)

    def _run_ai_command(self, command: str) -> None:
        ui.info(f"Suggested command: {ui.bold(command)}")
        if is_dangerous(command):
            self.say("I won't run that command because it could damage your system.")
            return
        if not self.confirm("Should I run this command? It is shown on the screen."):
            self.say("Okay, I didn't run it.")
            return
        if command.rstrip().endswith("&"):
            ok = spawn(command.rstrip().rstrip("&"), shell=True)
            self.say("Started." if ok else "The command couldn't be started.")
            return
        code, output = run(command, shell=True, timeout=60)
        if output:
            ui.plain(ui.dim("\n".join("    " + ln for ln in output.splitlines()[:25])))
        first = output.splitlines()[0].strip() if output else ""
        if code == 0:
            self.say(first[:200] if first and len(output) <= 200 else "Done.")
        elif code == 124:
            self.say("The command took too long, so I stopped it.")
        else:
            self.say(f"The command failed. {first[:150]}")

    # -------------------------------------------------------------------- loop
    def run(self) -> None:
        self._running = True
        name = self.config.name
        require_wake = bool(self.config.get("assistant.require_wake_word", True))
        listen_timeout = float(self.config.get("assistant.listen_timeout", 8))
        text_mode = self.source.interactive_text

        if self.config.get("assistant.greeting", True):
            self.say(f"Hi, I'm {name}. How can I help?" if text_mode
                     else f"Hi, I'm {name}. Say my name when you need me.")
        if text_mode:
            ui.info("Type a command and press Enter (Ctrl+D or 'exit' to quit).")
        else:
            ui.listening(name)

        while self._running:
            self._flush_announcements()
            if self._update_pause():
                time.sleep(0.3)
                continue
            heard = self.source.listen(timeout=0.5)
            if heard is None:
                if getattr(self.source, "closed", False):
                    break
                continue

            if text_mode or not require_wake:
                found, rest = self.wake.match(heard)
                command = rest if found and rest else heard
                if not text_mode:
                    ui.heard(heard)
                self.handle(command)
                continue

            found, rest = self.wake.match(heard)
            spotted = getattr(self.source, "wake_command", None)
            if not found and spotted is not None:
                found, rest = True, normalize(spotted)
            if not found:
                log.debug("Ignored (no wake word): %s", heard)
                continue
            ui.heard(heard)
            if not rest:
                ui.awake()
                self._chime("listen")
                rest = self.source.listen(timeout=listen_timeout)
                if not rest:
                    self._chime("done")
                    ui.listening(name)
                    continue
                ui.heard(rest)
            self.handle(rest)
            if self._running:
                ui.listening(name)
