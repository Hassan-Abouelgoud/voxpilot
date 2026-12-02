"""Pause / resume: shared state, CLI commands, the assistant loop and tray helpers."""

import os

from voxpilot import cli, control, tray
from voxpilot.assistant import Assistant
from voxpilot.config import Config


def test_pause_state_roundtrip():
    assert control.is_paused() is False
    control.set_paused(True)
    assert control.is_paused() is True
    assert control.toggle_paused() is False
    assert control.toggle_paused() is True
    control.set_paused(False)
    control.set_paused(False)  # idempotent
    assert not control.pause_file().exists()


def test_running_pid():
    assert control.running_pid() is None
    control.pid_file().parent.mkdir(parents=True, exist_ok=True)
    control.pid_file().write_text("99999999")
    assert control.running_pid() is None           # no such process
    control.pid_file().write_text("garbage")
    assert control.running_pid() is None
    assert control.stop_assistant(os.getpid()) is False  # never stops itself


def test_cli_pause_resume_toggle(capsys):
    assert cli.main(["pause"]) == 0
    assert control.is_paused()
    assert cli.main(["resume"]) == 0
    assert not control.is_paused()
    assert cli.main(["toggle"]) == 0
    assert control.is_paused()
    out = capsys.readouterr().out
    assert "paused" in out.lower() and "resumed" in out.lower()


class _Speaker:
    engine = "none"

    def __init__(self):
        self.spoken = []

    def say(self, text):
        self.spoken.append(text)


class _PausableSource:
    interactive_text = False

    def __init__(self, script, flags):
        self.script = list(script)       # utterances returned while listening
        self.flags = flags               # pause_check results, one per loop
        self.events = []
        self.listens = 0

    def listen(self, timeout):
        self.listens += 1
        return self.script.pop(0) if self.script else "hassan goodbye"

    def reset(self):
        pass

    def pause(self):
        self.events.append("pause")

    def resume(self):
        self.events.append("resume")


def test_assistant_releases_mic_while_paused(monkeypatch):
    import voxpilot.assistant as mod

    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    flags = iter([False, True, True, True, False, False, False])
    source = _PausableSource(["hassan flip a coin"], None)
    config = Config({"assistant": {"greeting": False, "chime": False}})
    speaker = _Speaker()
    assistant = Assistant(config, speaker, source, pause_check=lambda: next(flags, False))
    assistant.run()
    assert source.events == ["pause", "resume"]
    assert source.listens == 2          # never listened during the 3 paused loops
    assert speaker.spoken[0] in ("It's heads.", "It's tails.")


def test_resume_failure_stays_paused(monkeypatch):
    import voxpilot.assistant as mod

    monkeypatch.setattr(mod.time, "sleep", lambda s: None)

    class Broken(_PausableSource):
        def resume(self):
            raise OSError("microphone unplugged")

    flags = iter([True, False, False])
    source = Broken([], None)
    config = Config({"assistant": {"greeting": False, "chime": False}})
    assistant = Assistant(config, _Speaker(), source, pause_check=lambda: next(flags, True))
    calls = {"n": 0}

    def stop_after_a_few():
        calls["n"] += 1
        if calls["n"] > 5:
            assistant.request_exit()
        return next(flags, True)

    assistant.pause_check = stop_after_a_few
    assistant.run()
    assert assistant.paused is True
    assert source.listens == 0


def test_tray_texts_and_backend_detection():
    assert "paused" in tray.tooltip(True) and "listening" in tray.tooltip(False)
    assert tray.toggle_label(True) == "Resume listening"
    assert tray.toggle_label(False) == "Pause listening"
    assert tray.available_backend() in (None, "qt", "pystray")


def test_tray_without_backend(monkeypatch, capsys):
    monkeypatch.setattr(tray, "_load_qt", lambda: None)

    def no_pystray(pid):
        raise ImportError("pystray")

    monkeypatch.setattr(tray, "_run_pystray", no_pystray)
    assert tray.run_tray(None) == 1
    assert "PySide6" in capsys.readouterr().out
