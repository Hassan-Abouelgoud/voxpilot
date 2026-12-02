import pytest

from voxpilot import __version__, autostart, cli


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_commands_lists_everything(capsys):
    assert cli.main(["commands"]) == 0
    out = capsys.readouterr().out
    for word in ("Tell the time", "Open any installed app", "Countdown timer", "Search Google"):
        assert word in out


def test_config_path_and_reset(capsys, isolated_dirs, monkeypatch):
    assert cli.main(["config"]) == 0
    path = capsys.readouterr().out.strip()
    assert path.endswith("config.yaml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("assistant:\n  name: Changed\n")
    monkeypatch.setattr("builtins.input", lambda *_: "y")
    assert cli.main(["config", "--reset"]) == 0
    with open(path, encoding="utf-8") as fh:
        assert "name: Hassan" in fh.read()


def test_flags_after_subcommand(capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: (_ for _ in ()).throw(EOFError))
    assert cli.main(["run", "--text", "--mute"]) == 0
    assert "Hassan" in capsys.readouterr().out


def test_text_mode_session(capsys, monkeypatch):
    lines = iter(["what is two plus two", "exit"])
    monkeypatch.setattr("builtins.input", lambda *_: next(lines))
    assert cli.main(["--text", "--mute"]) == 0
    out = capsys.readouterr().out
    assert "2 plus 2 is 4" in out
    assert "Goodbye" in out


def test_autostart_roundtrip(isolated_dirs, monkeypatch):
    monkeypatch.setattr(autostart, "IS_WINDOWS", False)
    monkeypatch.setattr(autostart, "IS_MAC", False)
    assert not autostart.is_enabled()
    path = autostart.enable()
    content = path.read_text(encoding="utf-8")
    assert "Exec=" in content and "voxpilot" in content
    assert autostart.is_enabled()
    assert autostart.disable()
    assert not autostart.is_enabled()


def test_single_instance(isolated_dirs):
    lock = cli.SingleInstance()
    assert lock.acquire()
    lock.release()
    assert not lock.path.exists()
