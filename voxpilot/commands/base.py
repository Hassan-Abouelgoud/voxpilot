"""Command registry: maps spoken phrases (regular expressions) to handler functions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Any, Callable, Optional

if TYPE_CHECKING:
    from voxpilot.config import Config

Handler = Callable[..., Optional[str]]

# Commands that must only run on an exact match.
NEVER_FUZZY = {"shutdown", "restart", "sleep", "logout", "lock", "stop_assistant", "cancel",
               "rename"}


def _simple(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower().replace("'s", " is"))


class Context:
    """What a command handler may use. The assistant provides the real implementation."""

    config: Config

    def say(self, text: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def confirm(self, question: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    def ask(self, question: str, timeout: float | None = None) -> str | None:  # pragma: no cover
        """Say ``question`` and return what the user answers (None if nothing)."""
        raise NotImplementedError

    def announce(self, text: str) -> None:
        """Speak ``text`` soon; safe to call from any thread (timers etc.)."""
        raise NotImplementedError  # pragma: no cover - interface

    def request_exit(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def last_reply(self) -> str:  # pragma: no cover - interface
        return ""


@dataclass
class Command:
    name: str
    patterns: list[str]
    handler: Handler
    description: str = ""
    examples: list[str] = field(default_factory=list)
    category: str = "General"
    compiled: list[re.Pattern] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.compiled = [re.compile(p) for p in self.patterns]

    def match(self, text: str) -> dict[str, str] | None:
        for pattern in self.compiled:
            m = pattern.fullmatch(text)
            if m:
                args: dict[str, str] = {}
                for key, value in m.groupdict().items():
                    if value is None:
                        continue
                    base = key.rstrip("0123456789")  # query2 -> query
                    args.setdefault(base, value.strip())
                return args
        return None


class Registry:
    def __init__(self) -> None:
        self.commands: list[Command] = []

    def add(self, name: str, patterns: list[str] | str, description: str = "",
            examples: list[str] | None = None, category: str = "General") -> Callable[[Handler], Handler]:
        """Decorator that registers a handler. Earlier registrations win ties."""
        if isinstance(patterns, str):
            patterns = [patterns]

        def decorator(func: Handler) -> Handler:
            self.commands.append(Command(name, list(patterns), func, description,
                                         list(examples or []), category))
            return func

        return decorator

    def add_command(self, command: Command) -> None:
        self.commands.append(command)

    def match(self, text: str) -> tuple[Command, dict[str, Any]] | None:
        for command in self.commands:
            args = command.match(text)
            if args is not None:
                return command, args
        return None

    def match_fuzzy(self, text: str, threshold: float = 0.84) -> Command | None:
        """Best near-miss for simple commands (no arguments), e.g. "tell be a joke".

        Used only when no pattern matched exactly. Commands that change the system's
        power state or stop the assistant are never matched loosely.
        """
        best, best_score = None, 0.0
        for command in self.commands:
            if command.name in NEVER_FUZZY or not command.examples:
                continue
            if any(p.groupindex for p in command.compiled):
                continue
            for example in command.examples:
                score = SequenceMatcher(None, text, _simple(example)).ratio()
                if score > best_score:
                    best, best_score = command, score
        return best if best_score >= threshold else None

    def get(self, name: str) -> Command | None:
        return next((c for c in self.commands if c.name == name), None)

    def by_category(self) -> dict[str, list[Command]]:
        result: dict[str, list[Command]] = {}
        for command in self.commands:
            if command.examples:
                result.setdefault(command.category, []).append(command)
        return result
