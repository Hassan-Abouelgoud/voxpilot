"""Built-in and custom voice commands.

Order matters: the first command whose pattern matches wins, so specific commands
are registered before generic ones (for example "set a timer" before "open <app>").
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from voxpilot.commands import apps, custom, general, media, productivity, system, web
from voxpilot.commands.base import Command, Context, Registry

if TYPE_CHECKING:
    from voxpilot.config import Config

__all__ = ["Command", "Context", "Registry", "build_registry"]


def build_registry(config: Config) -> tuple[Registry, list[str]]:
    """Create the registry. Returns (registry, problems found in custom commands)."""
    reg = Registry()
    problems = custom.register(reg, config.get("custom_commands"))  # user commands first
    general.register(reg)
    system.register(reg)
    media.register(reg)
    productivity.register(reg)
    web.register(reg)
    apps.register(reg)  # "open X" / "close X" are the most generic, so they go last
    return reg, problems
