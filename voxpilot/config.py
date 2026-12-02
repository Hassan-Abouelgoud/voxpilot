"""Configuration: defaults, file locations, loading, validation and saving."""

from __future__ import annotations

import copy
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

# The commented template is the single source of truth for defaults: it is what a
# new user sees in their config file, and DEFAULTS is parsed from it.
TEMPLATE = """\
# =====================================================================
#  VoxPilot configuration
#  Edit this file, then restart VoxPilot. Run `voxpilot config --reset`
#  to restore the defaults. Full docs: docs/CONFIGURATION.md
# =====================================================================

assistant:
  name: Hassan              # The name your assistant answers to (the wake word).
  wake_aliases: []          # Extra spellings the recognizer may hear for the name.
                            # Filled automatically by `voxpilot train-wake`.
  wake_sensitivity: 0.8     # 0.5 = very loose (more false triggers) ... 1.0 = exact.
  require_wake_word: true   # false = every sentence is treated as a command.
  listen_timeout: 8         # Seconds to wait for a command after hearing the name.
  greeting: true            # Say hello when VoxPilot starts.
  chime: true               # Play a short sound when it starts listening.
  confirm_dangerous: true   # Ask "are you sure?" before shutdown, restart, etc.

stt:                        # Speech-to-text (offline, powered by Vosk)
  model: vosk-model-small-en-us-0.15   # Model name (auto-downloaded) or a folder path.
  model_url: ""             # Custom download URL for the model (optional).
  device: null              # Microphone name or index. null = system default.
                            # List microphones with `voxpilot mics`.
  voice_gate: true          # Skip recognition while the room is quiet (saves CPU).
                            # Set to false if a very quiet microphone isn't heard.

tts:                        # Text-to-speech
  enabled: true
  engine: auto              # auto | espeak-ng | espeak | spd-say | pyttsx3 | powershell | say | none
  rate: 170                 # Words per minute.
  voice: ""                 # Engine-specific voice name, e.g. "en-us+m3" for espeak-ng.
  volume: 1.0               # 0.0 - 1.0

ui:
  tray: false               # Show a pause/resume icon in the taskbar (system tray).
                            # Needs PySide6 (Linux) or pystray + Pillow (Windows/macOS):
                            # see docs/CONFIGURATION.md.

ai:                         # Optional AI brain for anything the built-in commands don't cover.
  enabled: false
  provider: ollama          # ollama (free, local, private) | claude (Anthropic API)
  model: ""                 # Empty = provider default (ollama: llama3.2:3b, claude: claude-opus-5-5)
  ollama_url: http://localhost:11434
  api_key_env: ANTHROPIC_API_KEY   # Environment variable that holds your Claude API key.
  allow_commands: true      # Let the AI suggest shell commands. You are ALWAYS asked first.
  timeout: 60               # Seconds to wait for an answer.

weather:
  city: ""                  # Empty = detect from your IP address.

notes_file: ""              # Where "take a note" writes. Empty = ~/Documents/VoxPilot-notes.md

apps: {}                    # Your own names for apps -> the command to run. Examples:
#  browser: firefox
#  editor: code
#  music: spotify

websites: {}                # Your own names for websites. Examples:
#  my university: https://www.example.edu
#  portfolio: https://github.com/your-name

custom_commands: []         # Your own voice commands. Examples:
#  - phrases: ["start work", "work mode"]
#    say: "Starting your work setup"
#    open: ["https://github.com", "https://mail.google.com"]
#    run: ["code"]
#
#  - phrases: ["search my files for {query}"]   # {query} captures what you say
#    run: ["dolphin --select ~/{query}"]
#
#  - phrases: ["update my system"]
#    run: ["konsole -e sudo apt update"]
#    confirm: true             # Ask before running
"""

DEFAULTS: dict[str, Any] = yaml.safe_load(TEMPLATE)


# --------------------------------------------------------------------------- paths
def config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "VoxPilot"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "VoxPilot"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "voxpilot"


def data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "VoxPilot"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "VoxPilot"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "voxpilot"


def default_config_path() -> Path:
    override = os.environ.get("VOXPILOT_CONFIG")
    return Path(override).expanduser() if override else config_dir() / "config.yaml"


# ----------------------------------------------------------------------- merging
def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


_RANGES = {
    ("assistant", "wake_sensitivity"): (0.5, 1.0),
    ("assistant", "listen_timeout"): (2, 60),
    ("tts", "rate"): (60, 400),
    ("tts", "volume"): (0.0, 1.0),
    ("ai", "timeout"): (5, 600),
}


def _validate(cfg: dict, defaults: dict, path: tuple = ()) -> list[str]:
    """Fix values of the wrong type in place; return human-readable warnings."""
    warnings: list[str] = []
    for key, default in defaults.items():
        here = path + (key,)
        name = ".".join(here)
        value = cfg.get(key)
        if isinstance(default, dict):
            if not isinstance(value, dict):
                if value is not None:
                    warnings.append(f"'{name}' should be a mapping; using defaults.")
                cfg[key] = copy.deepcopy(default)
            elif key not in ("apps", "websites"):
                warnings.extend(_validate(value, default, here))
            continue
        if default is None:
            continue  # any value allowed (e.g. stt.device)
        if value is None and isinstance(default, list):
            cfg[key] = []
            continue
        ok = isinstance(value, type(default))
        if isinstance(default, bool):
            ok = isinstance(value, bool)
        elif isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
            cfg[key] = value = float(value)
            ok = True
        elif isinstance(default, int) and isinstance(value, bool):
            ok = False
        if not ok:
            if value is None and isinstance(default, str):
                cfg[key] = ""
                continue
            warnings.append(f"'{name}' has an invalid value {value!r}; using {default!r}.")
            cfg[key] = copy.deepcopy(default)
            continue
        if here in _RANGES and isinstance(value, (int, float)):
            low, high = _RANGES[here]
            clamped = min(max(value, low), high)
            if clamped != value:
                warnings.append(f"'{name}' must be between {low} and {high}; using {clamped}.")
                cfg[key] = clamped
    return warnings


# ------------------------------------------------------------------------ config
class Config:
    """Merged configuration (defaults + user file) with dotted-key access."""

    def __init__(self, data: dict | None = None, path: Path | None = None):
        self.path = path or default_config_path()
        merged = _deep_merge(DEFAULTS, data or {})
        self.warnings = _validate(merged, DEFAULTS)
        self.data = merged

    # Loading -----------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None, create: bool = True) -> Config:
        path = path or default_config_path()
        if not path.exists():
            if create:
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(TEMPLATE, encoding="utf-8")
                    log.info("Created default config at %s", path)
                except OSError as exc:
                    log.warning("Could not create config file %s: %s", path, exc)
            return cls({}, path)
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            cfg = cls({}, path)
            cfg.warnings.insert(0, f"Could not read {path} ({exc}); using defaults.")
            return cfg
        if not isinstance(raw, dict):
            cfg = cls({}, path)
            cfg.warnings.insert(0, f"{path} is not a valid config file; using defaults.")
            return cfg
        return cls(raw, path)

    # Access ------------------------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value

    @property
    def name(self) -> str:
        return str(self.get("assistant.name") or "Hassan").strip() or "Hassan"

    # Saving ------------------------------------------------------------------
    def persist(self, section: str, key: str, value: Any) -> None:
        """Set ``section.key`` and write it to the config file, keeping comments."""
        self.set(f"{section}.{key}", value)
        try:
            text = self.path.read_text(encoding="utf-8") if self.path.exists() else TEMPLATE
        except OSError:
            text = TEMPLATE
        text = update_yaml_text(text, section, key, value)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")


def _yaml_scalar(value: Any) -> str:
    dumped = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=10_000)
    dumped = dumped.strip()
    if dumped.endswith("\n..."):
        dumped = dumped[: -len("\n...")]
    if dumped.endswith("..."):
        dumped = dumped[:-3].strip()
    return dumped


def update_yaml_text(text: str, section: str, key: str, value: Any) -> str:
    """Replace ``key`` inside top-level ``section`` of a YAML document, keeping comments.

    Only handles the simple two-level layout used by VoxPilot's config file. If the
    section or key is missing it is appended.
    """
    lines = text.splitlines()
    rendered = _yaml_scalar(value)
    section_re = re.compile(rf"^{re.escape(section)}\s*:\s*(#.*)?$")
    key_re = re.compile(rf"^(\s+){re.escape(key)}\s*:(\s*)([^#\n]*?)(\s*#.*)?$")

    start = next((i for i, line in enumerate(lines) if section_re.match(line)), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"{section}:", f"  {key}: {rendered}"]
        return "\n".join(lines) + "\n"

    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.strip() and not line.startswith((" ", "\t", "#")):
            end = i
            break

    for i in range(start + 1, end):
        match = key_re.match(lines[i])
        if match:
            indent, _, _, comment = match.groups()
            lines[i] = f"{indent}{key}: {rendered}" + (f"  {comment.strip()}" if comment else "")
            return "\n".join(lines) + "\n"

    # Key not present: insert right after the section header.
    lines.insert(start + 1, f"  {key}: {rendered}")
    return "\n".join(lines) + "\n"
