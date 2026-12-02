"""Phrase -> command matching. Nothing is executed here."""

import pytest

from voxpilot.commands import build_registry
from voxpilot.config import Config
from voxpilot.textutils import normalize


@pytest.fixture(scope="module")
def registry():
    reg, problems = build_registry(Config({}))
    assert problems == []
    return reg


def match(registry, phrase):
    result = registry.match(normalize(phrase))
    if result is None:
        return None, {}
    command, args = result
    return command.name, args


@pytest.mark.parametrize("phrase, name, args", [
    ("what time is it", "time", {}),
    ("What's the time?", "time", {}),
    ("what's the date today", "date", {}),
    ("what day is it", "date", {}),
    ("how much battery do I have", "battery", {}),
    ("how is my computer doing", "system_status", {}),
    ("what's my IP address", "ip_address", {}),
    ("lock the screen", "lock", {}),
    ("shut down the computer", "shutdown", {}),
    ("turn off the pc", "shutdown", {}),
    ("restart", "restart", {}),
    ("put the computer to sleep", "sleep", {}),
    ("log out", "logout", {}),
    ("take a screenshot", "screenshot", {}),
    ("open firefox", "open_app", {"name": "firefox"}),
    ("launch visual studio code", "open_app", {"name": "visual studio code"}),
    ("open the spotify app", "open_app", {"name": "spotify"}),
    ("close firefox", "close_app", {"name": "firefox"}),
    ("open downloads", "open_folder", {"folder": "downloads"}),
    ("open my documents folder", "open_folder", {"folder": "documents"}),
    ("go to github dot com", "open_website", {"site": "github dot com"}),
    ("open github.com", "open_website", {"site": "github.com"}),
    ("volume up", "volume_up", {}),
    ("increase the volume by twenty", "volume_up", {"amount": "twenty"}),
    ("turn it down", "volume_down", {}),
    ("set volume to 50 percent", "set_volume", {"level": "50 percent"}),
    ("volume fifty percent", "set_volume", {"level": "fifty"}),
    ("mute", "mute", {"action": "mute"}),
    ("unmute the sound", "mute", {"action": "unmute"}),
    ("pause the music", "media_pause", {}),
    ("play", "media_pause", {}),
    ("next song", "media_next", {}),
    ("skip", "media_next", {}),
    ("previous track", "media_previous", {}),
    ("brightness up", "brightness_up", {}),
    ("set brightness to 70 percent", "set_brightness", {"level": "70 percent"}),
    ("set a timer for five minutes", "timer", {"duration": "five minutes"}),
    ("ten second timer", "timer", {"duration": "ten second"}),
    ("start a timer for 1 hour", "timer", {"duration": "1 hour"}),
    ("remind me to call mom in 20 minutes", "reminder", {"task": "call mom", "duration": "20 minutes"}),
    ("remind me in 5 minutes to stretch", "reminder", {"duration": "5 minutes", "task": "stretch"}),
    ("cancel my timers", "cancel_timers", {}),
    ("how much time is left", "list_timers", {}),
    ("take a note buy milk", "take_note", {"text": "buy milk"}),
    ("take a note", "take_note_interactive", {}),
    ("remember that the meeting is at 5", "take_note", {"text": "the meeting is at 5"}),
    ("read my notes", "read_notes", {}),
    ("type hello world", "type_text", {"text": "hello world"}),
    ("what is 25 times 4", "calculate", {"expr": "25 times 4"}),
    ("calculate 100 divided by 8", "calculate", {"expr": "100 divided by 8"}),
    ("play lofi music on youtube", "youtube", {"query": "lofi music"}),
    ("youtube python tutorial", "youtube", {"query": "python tutorial"}),
    ("wikipedia albert einstein", "wikipedia", {"query": "albert einstein"}),
    ("what's the weather", "weather", {}),
    ("what's the weather in cairo", "weather", {"city": "cairo"}),
    ("search for best python books", "google", {"query": "best python books"}),
    ("google how to cook rice", "google", {"query": "how to cook rice"}),
    ("show me cairo on the map", "maps", {"query": "cairo"}),
    ("tell me a joke", "joke", {}),
    ("flip a coin", "coin", {}),
    ("roll a dice", "dice", {}),
    ("hello", "greet", {}),
    ("how are you", "how_are_you", {}),
    ("thank you", "thanks", {}),
    ("who are you", "who_are_you", {}),
    ("what can you do", "help", {}),
    ("change your name to jarvis", "rename", {"name": "jarvis"}),
    ("repeat that", "repeat", {}),
    ("never mind", "cancel", {}),
    ("goodbye", "stop_assistant", {}),
    ("stop listening", "stop_assistant", {}),
])
def test_phrase_matches(registry, phrase, name, args):
    got_name, got_args = match(registry, phrase)
    assert got_name == name, f"{phrase!r} matched {got_name!r}"
    assert got_args == args


@pytest.mark.parametrize("phrase", [
    "what is the meaning of life",
    "explain quantum physics",
    "blah blah",
])
def test_unknown_phrases_fall_through(registry, phrase):
    assert match(registry, phrase)[0] is None


def test_every_example_matches_its_own_command(registry):
    for command in registry.commands:
        for example in command.examples:
            got, _ = match(registry, example)
            assert got == command.name, f"example {example!r} of {command.name} matched {got!r}"


def test_categories_cover_all_documented_commands(registry):
    listed = [c for cmds in registry.by_category().values() for c in cmds]
    assert all(c.examples for c in listed)
    assert len(listed) >= 40


@pytest.mark.parametrize("heard, name", [
    ("tell be a joke", "joke"),
    ("how much battery do my have", "battery"),
    ("what time is in", "time"),
    ("take a screen shut", "screenshot"),
])
def test_fuzzy_near_misses(registry, heard, name):
    assert registry.match(normalize(heard)) is None
    command = registry.match_fuzzy(normalize(heard))
    assert command is not None and command.name == name


@pytest.mark.parametrize("heard", [
    "shut down the computers now", "restart the computers", "lock the screens",
    "good bye", "explain black holes", "open the door",
])
def test_fuzzy_never_matches_dangerous_or_unrelated(registry, heard):
    command = registry.match_fuzzy(normalize(heard))
    assert command is None or command.name not in {"shutdown", "restart", "lock", "stop_assistant"}
    if heard in ("explain black holes", "open the door"):
        assert command is None
