"""Shared test fixtures. Tests never touch the real config, microphone or speakers."""

from __future__ import annotations

import pytest

from voxpilot.commands.base import Context
from voxpilot.config import Config


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    """Point every config/data location at a temporary folder."""
    monkeypatch.setenv("VOXPILOT_CONFIG", str(tmp_path / "config.yaml"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    return tmp_path


class FakeContext(Context):
    def __init__(self, config: Config | None = None, answers: list[str] | None = None):
        self.config = config or Config({})
        self.said: list[str] = []
        self.questions: list[str] = []
        self.answers = list(answers or [])
        self.announced: list[str] = []
        self.exit_requested = False

    def say(self, text: str) -> None:
        self.said.append(text)

    def ask(self, question: str, timeout: float | None = None) -> str | None:
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else None

    def confirm(self, question: str) -> bool:
        answer = self.ask(question)
        return bool(answer) and answer.lower().startswith("y")

    def announce(self, text: str) -> None:
        self.announced.append(text)

    def request_exit(self) -> None:
        self.exit_requested = True


@pytest.fixture
def ctx(tmp_path):
    return FakeContext(Config({"notes_file": str(tmp_path / "notes.md")}, path=tmp_path / "c.yaml"))
