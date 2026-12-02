"""Command handlers that are safe to run in tests (side effects are mocked)."""

import re
import shlex

import pytest

from voxpilot.commands import apps, custom, general, media, productivity, system, web
from voxpilot.commands.base import Registry
from voxpilot.config import Config


# --- calculator --------------------------------------------------------------
@pytest.mark.parametrize("expr, answer", [
    ("25 times 4", "100"), ("two plus two", "4"), ("10 minus 3 times 2", "4"),
    ("100 divided by 8", "12.5"), ("2 to the power of 10", "1024"), ("7 x 6", "42"),
    ("1 + 2 * 3", "7"), ("2 to the power of 3 to the power of 2", "512"),
])
def test_calculator(ctx, expr, answer):
    assert productivity.calculate(ctx, expr).endswith(f"is {answer}.")


def test_calculator_errors(ctx):
    assert productivity.calculate(ctx, "five divided by zero") == "You can't divide by zero."
    assert "too big" in productivity.calculate(ctx, "10 to the power of 5000")
    assert "didn't understand" in productivity.calculate(ctx, "banana plus 2")


# --- notes ---------------------------------------------------------------------
def test_notes_roundtrip(ctx, tmp_path):
    assert productivity.read_notes(ctx) == "You don't have any notes yet."
    assert productivity.take_note(ctx, "buy milk") == "Noted."
    assert productivity.take_note(ctx, "call Ahmed") == "Noted."
    text = (tmp_path / "notes.md").read_text(encoding="utf-8")
    assert text.startswith("# VoxPilot notes")
    assert productivity.read_notes(ctx) == "Your last 2 notes are: buy milk. call Ahmed."


def test_interactive_note(ctx):
    ctx.answers = ["finish the report"]
    assert productivity.take_note_interactive(ctx) == "Noted."
    assert ctx.questions == ["What should the note say?"]
    ctx.answers = []
    assert productivity.take_note_interactive(ctx) == "Okay, no note."


# --- timers ------------------------------------------------------------------------
def test_timer_fires_and_announces(ctx):
    productivity.TIMERS.cancel_all()
    productivity.TIMERS.start(ctx, 0.05, "a test timer", "Done!")
    for t in productivity.TIMERS.active():
        t.thread.join(2)
    assert ctx.announced == ["Done!"]
    assert productivity.TIMERS.active() == []


def test_timer_validation_and_listing(ctx):
    productivity.TIMERS.cancel_all()
    assert "How long" in productivity.set_timer(ctx, "soon")
    assert "24 hours" in productivity.set_timer(ctx, "30 hours")
    assert productivity.set_timer(ctx, "five minutes") == "Timer set for 5 minutes."
    assert productivity.set_reminder(ctx, "check my email", "ten minutes") == \
        "Okay, I'll remind you to check your email in 10 minutes."
    listing = productivity.list_timers(ctx)
    assert "a timer for 5 minutes" in listing and "a reminder to check your email" in listing
    assert productivity.cancel_timers(ctx) == "Cancelled 2 timers."
    assert productivity.list_timers(ctx) == "You have no timers running."


# --- system info ---------------------------------------------------------------
def test_time_and_date_format(ctx):
    assert re.fullmatch(r"It's \d{1,2}:\d{2} (AM|PM)\.", system.tell_time(ctx))
    assert re.fullmatch(r"Today is \w+, \w+ \d{1,2}(st|nd|rd|th), \d{4}\.", system.tell_date(ctx))


def test_system_status_and_battery(ctx):
    assert "CPU usage" in system.system_status(ctx)
    assert "battery" in system.battery(ctx).lower()


def test_power_needs_confirmation(ctx, monkeypatch):
    called = []
    monkeypatch.setattr(system, "run_first", lambda *a, **k: called.append(a) or True)
    ctx.answers = ["no"]
    assert system._power(ctx, "shutdown") == "Okay, I won't."
    assert called == []
    ctx.answers = ["yes"]
    assert system._power(ctx, "restart") is None
    assert called and ctx.exit_requested


# --- media ---------------------------------------------------------------------
def test_volume_amount_parsing():
    assert media._amount(None) == 10
    assert media._amount("twenty") == 20
    assert media._amount("500 percent") == 100
    assert media._amount("banana") == 10


def test_set_volume_validation(ctx, monkeypatch):
    seen = []
    monkeypatch.setattr(media, "_set_volume", lambda change: seen.append(change) or True)
    assert media.set_volume(ctx, "fifty percent") == "Volume set to 50 percent."
    assert media.set_volume(ctx, "max") == "Volume set to 100 percent."
    assert "between zero" in media.set_volume(ctx, "two hundred")
    assert seen == ["=50", "=100"]


# --- apps ----------------------------------------------------------------------
def test_desktop_file_parsing(tmp_path):
    f = tmp_path / "org.mozilla.firefox.desktop"
    f.write_text(
        "[Desktop Entry]\nType=Application\nName=Firefox Web Browser\nGenericName=Web Browser\n"
        "Exec=env MOZ_X=1 /usr/bin/firefox %u\n\n[Desktop Action new]\nName=New Window\nExec=nope\n",
        encoding="utf-8",
    )
    entry = apps._parse_desktop_file(f)
    assert entry.name == "Firefox Web Browser"
    assert entry.launch == ["/usr/bin/firefox"]
    assert "firefox" in entry.process_names
    assert "web browser" in entry.keys


def test_hidden_desktop_files_are_skipped(tmp_path):
    f = tmp_path / "x.desktop"
    f.write_text("[Desktop Entry]\nType=Application\nName=X\nExec=x\nNoDisplay=true\n", encoding="utf-8")
    assert apps._parse_desktop_file(f) is None


def test_app_index_fuzzy_find(monkeypatch):
    index = apps.AppIndex()
    entries = [
        apps.AppEntry("Firefox Web Browser", ["firefox"], ["firefox web browser", "firefox"], ["firefox"]),
        apps.AppEntry("Visual Studio Code", ["code"], ["visual studio code", "code"], ["code"]),
        apps.AppEntry("Dolphin", ["dolphin"], ["dolphin", "file manager"], ["dolphin"]),
    ]
    monkeypatch.setattr(index, "_build", lambda: entries)
    assert index.find("firefox")[0].name == "Firefox Web Browser"
    assert index.find("visual studio code")[0].name == "Visual Studio Code"
    assert index.find("dolfin")[0].name == "Dolphin"
    assert index.find("photoshop")[0] is None


def test_open_app_prefers_user_alias_then_site(ctx, monkeypatch):
    spawned, opened = [], []
    monkeypatch.setattr(apps, "spawn", lambda cmd, **k: spawned.append(cmd) or True)
    monkeypatch.setattr(apps, "open_target", lambda t: opened.append(t) or True)
    monkeypatch.setattr(apps.APP_INDEX, "find", lambda name, threshold=0.78: (None, 0.0))
    ctx.config = Config({"apps": {"Editor": "code --new-window"}, "websites": {"uni": "https://www.example.edu"}})
    assert apps.open_app(ctx, "editor") == "Opening editor."
    assert spawned[-1] in (["code", "--new-window"], ["code --new-window"])
    assert apps.open_app(ctx, "uni") == "Opening uni."
    assert apps.open_app(ctx, "youtube") == "Opening youtube."
    assert opened == ["https://www.example.edu", "https://www.youtube.com"]
    assert "couldn't find" in apps.open_app(ctx, "zzzz qqq")


def test_open_website_validation(ctx, monkeypatch):
    opened = []
    monkeypatch.setattr(apps, "open_target", lambda t: opened.append(t) or True)
    assert apps.open_website(ctx, "github dot com") == "Opening github.com."
    assert opened == ["https://github.com"]
    assert "doesn't look like" in apps.open_website(ctx, "rm -rf dot")


def test_close_app_refuses_protected(ctx):
    assert "part of the system" in apps.close_app(ctx, "plasmashell")


# --- web -----------------------------------------------------------------------
def test_searches_build_safe_urls(ctx, monkeypatch):
    opened = []
    monkeypatch.setattr(web, "open_target", lambda t: opened.append(t) or True)
    web.search_google(ctx, "c++ & rust")
    web.search_youtube(ctx, "lofi")
    assert opened == ["https://www.google.com/search?q=c%2B%2B+%26+rust",
                      "https://www.youtube.com/results?search_query=lofi"]


def test_weather_temperature_words():
    assert web._speak_temperature("Sunny, +25°C, feels like +27°C") == \
        "Sunny, 25 degrees Celsius, feels like 27 degrees Celsius"


# --- general -------------------------------------------------------------------
def test_rename_persists(ctx, tmp_path):
    ctx.config = Config.load(tmp_path / "cfg.yaml")
    ctx.answers = ["yes"]
    reply = general.rename(ctx, "jarvis")
    assert "call me Jarvis" in reply
    assert Config.load(tmp_path / "cfg.yaml").name == "Jarvis"
    ctx.answers = ["no"]
    assert general.rename(ctx, "friday") == "Okay, I'll keep my name."
    assert "one or two words" in general.rename(ctx, "a very long name")


def test_stop_requests_exit(ctx):
    general.stop_assistant(ctx)
    assert ctx.exit_requested


# --- custom commands -------------------------------------------------------------
def test_custom_commands(ctx, monkeypatch):
    spawned, opened = [], []
    monkeypatch.setattr(custom, "spawn", lambda cmd, **k: spawned.append(cmd) or True)
    monkeypatch.setattr(custom, "open_target", lambda t: opened.append(t) or True)
    monkeypatch.setattr(custom, "IS_WINDOWS", False)
    monkeypatch.setattr(custom, "split_command", shlex.split)
    reg = Registry()
    problems = custom.register(reg, [
        {"phrases": ["Start work!", "work mode"], "say": "Let's go", "open": ["https://github.com"],
         "run": ["code"]},
        {"phrases": ["search my files for {query}"], "run": "grep -r {query} ~/docs"},
        {"phrases": ["nothing to do"]},
        "not a dict",
    ])
    assert len(problems) == 2
    command, args = reg.match("start work")
    assert command.handler(ctx, **args) == "Let's go"
    assert opened == ["https://github.com"] and spawned == [["code"]]
    command, args = reg.match("search my files for my thesis; rm -rf")
    assert args == {"query": "my thesis; rm -rf"}
    command.handler(ctx, **args)
    assert spawned[-1][:3] == ["grep", "-r", "my thesis; rm -rf"]  # quoted - no injection


def test_custom_command_confirmation(ctx, monkeypatch):
    monkeypatch.setattr(custom, "spawn", lambda cmd, **k: True)
    reg = Registry()
    custom.register(reg, [{"phrases": ["update system"], "run": ["true"], "confirm": True}])
    command, args = reg.match("update system")
    ctx.answers = ["no"]
    assert command.handler(ctx) == "Okay, cancelled."
    ctx.answers = ["yes"]
    assert command.handler(ctx) == "Done."


def test_phrase_regex():
    assert custom.normalize_phrase("Open {app} and {file}, please") == "open {app} and {file}"
    assert custom.phrase_to_regex("play {song}") == "play\\ (?P<song>.+?)"
