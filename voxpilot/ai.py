"""Optional AI brain: answers anything the built-in commands don't understand.

Two providers are supported:

* ``ollama`` - a free model running locally (https://ollama.com). Private, no account.
* ``claude`` - Anthropic's Claude API (needs an API key and ``pip install anthropic``).

The model replies with JSON ``{"say": "...", "command": "..."}``. ``command`` is an
optional shell command; VoxPilot always asks the user before running it and refuses
obviously destructive ones.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from voxpilot.platform_utils import IS_WINDOWS, desktop_environment, session_type

log = logging.getLogger(__name__)

DEFAULT_MODELS = {"ollama": "llama3.2:3b", "claude": "claude-opus-5-5"}
MAX_HISTORY_TURNS = 6

# Claude models that accept the server-side refusal fallback and effort settings.
_CLAUDE_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2",
                           "claude-fable-5-1", "claude-sonnet-5-5"}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "string"},
        "command": {"type": "string"},
    },
    "required": ["say", "command"],
    "additionalProperties": False,
}

# Commands VoxPilot refuses to run no matter what the model or user says.
_DANGEROUS = [
    r"\brm\s+(-[a-z]*\s+)*-[a-z]*[rf][a-z]*\s+(-[a-z]*\s+)*(/|~|\$home|\*)(\s|$)",
    r"\brm\s+-[a-z]*\s+--no-preserve-root",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\s+.*\bof=/dev/",
    r">\s*/dev/(sd|nvme|hd|vd)",
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;",          # fork bomb
    r"\bchmod\s+(-[a-z]+\s+)*[0-7]{3,4}\s+/(\s|$)",
    r"\bchown\s+(-[a-z]+\s+)*\S+\s+/(\s|$)",
    r"\bformat\s+[a-z]:",
    r"\bdel\s+(/[a-z]\s+)*[a-z]:\\\s*(\*|$)",
    r"\brd\s+/s\s+(/q\s+)?[a-z]:\\\s*$",
    r"\bremove-item\b.*-recurse.*\s[a-z]:\\\s*$",
    r"\b(diskpart|cipher\s+/w)\b",
    r"\bcurl\b.*\|\s*(sudo\s+)?(ba|z)?sh\b",
    r"\bwget\b.*\|\s*(sudo\s+)?(ba|z)?sh\b",
    r"\bshred\b",
    r"\bwipefs\b",
]


def is_dangerous(command: str) -> bool:
    low = command.lower()
    return any(re.search(p, low) for p in _DANGEROUS)


@dataclass
class AIReply:
    say: str
    command: str = ""


class AIError(RuntimeError):
    pass


def _system_prompt(assistant_name: str, allow_commands: bool) -> str:
    if IS_WINDOWS:
        os_desc = f"Windows {platform.release()}; commands run in cmd.exe"
    else:
        os_desc = (f"{platform.system()} ({_distro()}), desktop {desktop_environment() or 'unknown'}, "
                   f"{session_type()} session; commands run in /bin/sh as the normal user (no sudo)")
    command_rules = (
        "If - and only if - the user asks you to DO something on the computer that needs a shell "
        "command, put one single-line command in \"command\". Prefer safe, read-only or easily "
        "undone commands. Never use sudo, never delete files recursively, never format disks. "
        "For GUI apps, start them in the background. Otherwise set \"command\" to an empty string."
        if allow_commands else
        "You cannot run commands; always set \"command\" to an empty string."
    )
    return (
        f"You are {assistant_name}, a friendly voice assistant running on the user's computer "
        f"({os_desc}). Your replies are spoken aloud by a text-to-speech engine, so: answer in "
        "one to three short sentences, use plain words, no markdown, no lists, no emoji, no URLs. "
        f"{command_rules} "
        "Always reply with a JSON object with exactly two keys: \"say\" (what to speak) and "
        "\"command\" (shell command or empty string)."
    )


def _distro() -> str:
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.release()


def parse_reply(text: str) -> AIReply:
    """Parse the model's JSON reply, tolerating code fences and plain text."""
    text = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if match:
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                data = None
    if not isinstance(data, dict):
        return AIReply(say=text[:600] or "Sorry, I didn't get an answer.")
    say = str(data.get("say") or "").strip()
    command = str(data.get("command") or "").strip()
    if "\n" in command:
        command = command.splitlines()[0].strip()
    return AIReply(say=say or ("Okay." if command else "Sorry, I don't know."), command=command)


class AIBrain:
    def __init__(self, provider: str, model: str = "", assistant_name: str = "Hassan",
                 allow_commands: bool = True, ollama_url: str = "http://localhost:11434",
                 api_key_env: str = "ANTHROPIC_API_KEY", timeout: float = 60):
        self.provider = (provider or "ollama").lower()
        if self.provider not in DEFAULT_MODELS:
            raise AIError(f"Unknown AI provider '{provider}'. Use 'ollama' or 'claude'.")
        self.model = model or DEFAULT_MODELS[self.provider]
        self.allow_commands = allow_commands
        self.ollama_url = ollama_url.rstrip("/")
        self.api_key_env = api_key_env or "ANTHROPIC_API_KEY"
        self.timeout = timeout
        self.system = _system_prompt(assistant_name, allow_commands)
        self.history: list[dict] = []
        self._client = None

    @classmethod
    def from_config(cls, config) -> AIBrain | None:
        if not config.get("ai.enabled"):
            return None
        return cls(
            provider=config.get("ai.provider", "ollama"),
            model=config.get("ai.model", ""),
            assistant_name=config.name,
            allow_commands=bool(config.get("ai.allow_commands", True)),
            ollama_url=config.get("ai.ollama_url", "http://localhost:11434"),
            api_key_env=config.get("ai.api_key_env", "ANTHROPIC_API_KEY"),
            timeout=float(config.get("ai.timeout", 60)),
        )

    def ask(self, question: str) -> AIReply:
        messages = self.history + [{"role": "user", "content": question}]
        raw = self._ask_ollama(messages) if self.provider == "ollama" else self._ask_claude(messages)
        reply = parse_reply(raw)
        if not self.allow_commands:
            reply.command = ""
        self.history = (messages + [{"role": "assistant", "content": json.dumps(
            {"say": reply.say, "command": reply.command})}])[-MAX_HISTORY_TURNS * 2:]
        return reply

    def reset(self) -> None:
        self.history = []

    # ----------------------------------------------------------------- ollama
    def _ask_ollama(self, messages: list[dict]) -> str:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "system", "content": self.system}] + messages,
            "stream": False,
            "format": RESPONSE_SCHEMA,
            "options": {"temperature": 0.4},
        }).encode()
        req = urllib.request.Request(f"{self.ollama_url}/api/chat", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            if exc.code == 404 and "model" in detail.lower():
                raise AIError(f"The Ollama model {self.model} is not installed. "
                              f"Run: ollama pull {self.model}") from exc
            raise AIError(f"Ollama returned an error: {detail or exc}") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            raise AIError("I can't reach Ollama. Is it installed and running?") from exc
        return str((data.get("message") or {}).get("content") or "")

    # ----------------------------------------------------------------- claude
    def _claude(self):
        if self._client is None:
            try:
                import anthropic  # noqa: PLC0415
            except ImportError as exc:
                raise AIError("The Claude provider needs: pip install anthropic") from exc
            key = os.environ.get(self.api_key_env, "").strip()
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self._client

    def _ask_claude(self, messages: list[dict]) -> str:
        import anthropic  # noqa: PLC0415  (after _claude() succeeded it is importable)

        client = self._claude()
        output_config: dict = {"format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}}
        kwargs: dict = {}
        if self.model in _CLAUDE_FALLBACK_MODELS:
            output_config["effort"] = "low"  # quick spoken answers
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"
        try:
            if kwargs:
                response = client.beta.messages.create(
                    model=self.model, max_tokens=4096, system=self.system, messages=messages,
                    output_config=output_config, timeout=self.timeout, **kwargs)
            else:
                response = client.messages.create(
                    model=self.model, max_tokens=4096, system=self.system, messages=messages,
                    output_config=output_config, timeout=self.timeout)
        except anthropic.AuthenticationError as exc:
            raise AIError(f"Claude rejected the API key. Set {self.api_key_env} correctly.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise AIError("This Claude API key isn't allowed to use that model.") from exc
        except anthropic.NotFoundError as exc:
            raise AIError(f"Claude doesn't know the model {self.model}.") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("Claude is rate limiting us. Please try again in a minute.") from exc
        except anthropic.BadRequestError as exc:
            raise AIError(f"Claude rejected the request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise AIError(f"Claude had a server problem ({exc.status_code}). Try again later.") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("I can't reach Claude. Check your internet connection.") from exc
        except TypeError as exc:  # very old SDK without these parameters
            raise AIError("Your anthropic package is too old: pip install -U anthropic") from exc

        if response.stop_reason == "refusal":
            return json.dumps({"say": "Sorry, I can't help with that.", "command": ""})
        return next((b.text for b in response.content if b.type == "text"), "")
