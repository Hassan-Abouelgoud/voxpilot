"""User-defined voice commands from the ``custom_commands`` section of the config."""

from __future__ import annotations

import logging
import re
import shlex
from pathlib import Path
from typing import Any

from voxpilot.commands.base import Command, Context, Registry
from voxpilot.platform_utils import IS_WINDOWS, open_target, spawn, split_command
from voxpilot.textutils import normalize

log = logging.getLogger(__name__)

_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


def phrase_to_regex(phrase: str) -> str:
    """Turn "search my files for {query}" into a regex with a named group."""
    parts = _PLACEHOLDER.split(normalize_phrase(phrase))
    regex = ""
    for i, part in enumerate(parts):
        if i % 2 == 0:
            regex += re.escape(part)
        else:
            regex += f"(?P<{part}>.+?)"
    return regex


def normalize_phrase(phrase: str) -> str:
    """Normalise a phrase the same way speech is normalised, keeping {placeholders}."""
    names: list[str] = []

    def stash(m: re.Match) -> str:
        names.append(m.group(1))
        return f" vxph{len(names) - 1}x "

    text = normalize(_PLACEHOLDER.sub(stash, phrase))
    for i, name in enumerate(names):
        text = text.replace(f"vxph{i}x", "{" + name + "}")
    return text


def _quote(value: str) -> str:
    if IS_WINDOWS:
        return '"' + value.replace('"', "") + '"'
    return shlex.quote(value)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)] if str(value).strip() else []


def make_handler(spec: dict):
    say = str(spec.get("say") or "").strip()
    runs = _as_list(spec.get("run"))
    opens = _as_list(spec.get("open"))
    confirm = bool(spec.get("confirm", False))

    def handler(ctx: Context, **args: str) -> str | None:
        if confirm and not ctx.confirm(f"Should I {spec['phrases'][0]}?"):
            return "Okay, cancelled."
        failures = 0
        for target in opens:
            target = _fill(target, args, quote=False)
            if not target.startswith(("http://", "https://")):
                expanded = Path(target).expanduser()
                target = str(expanded) if expanded.exists() else target
            if not open_target(target):
                failures += 1
        for command in runs:
            command = _fill(command, args, quote=True)
            command = command.replace("~/", str(Path.home()) + "/") if not IS_WINDOWS else command
            if not spawn(split_command(command), shell=IS_WINDOWS):
                failures += 1
        if failures:
            return (say + " " if say else "") + "Some parts of that command didn't work."
        return say or "Done."

    return handler


def _fill(template: str, args: dict[str, str], quote: bool) -> str:
    def repl(m: re.Match) -> str:
        value = args.get(m.group(1), "")
        return _quote(value) if quote else value
    return _PLACEHOLDER.sub(repl, template)


def register(reg: Registry, specs: Any) -> list[str]:
    """Register custom commands. Returns a list of problems found in the config."""
    problems: list[str] = []
    if not specs:
        return problems
    if not isinstance(specs, list):
        return ["'custom_commands' must be a list."]
    for i, spec in enumerate(specs, 1):
        if not isinstance(spec, dict):
            problems.append(f"custom_commands #{i} must be a mapping.")
            continue
        phrases = _as_list(spec.get("phrases") or spec.get("phrase"))
        if not phrases:
            problems.append(f"custom_commands #{i} has no 'phrases'.")
            continue
        if not (spec.get("say") or spec.get("run") or spec.get("open")):
            problems.append(f"custom_commands #{i} needs at least one of 'say', 'run' or 'open'.")
            continue
        spec = dict(spec, phrases=phrases)
        try:
            patterns = [phrase_to_regex(p) for p in phrases]
            command = Command(
                name=f"custom:{normalize_phrase(phrases[0])}",
                patterns=patterns,
                handler=make_handler(spec),
                description=str(spec.get("description") or "Custom command"),
                examples=[phrases[0]],
                category="Your commands",
            )
        except re.error as exc:
            problems.append(f"custom_commands #{i} has an invalid phrase: {exc}")
            continue
        reg.add_command(command)
    return problems
