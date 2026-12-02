import pytest

from voxpilot.textutils import (
    format_number,
    humanize_duration,
    normalize,
    parse_duration,
    parse_int,
    words_to_number,
)


@pytest.mark.parametrize("raw, expected", [
    ("What's the time?", "what is the time"),
    ("Could you please open Firefox for me", "open firefox"),
    ("Hey, OK, open github.com.", "open github.com"),
    ("  Can you   tell me a joke please  ", "tell me a joke"),
    ("please", ""),
    ("", ""),
    ("I'm here", "i am here"),
    ("set volume to 50%", "set volume to 50%"),
    ("Don't stop", "do not stop"),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize("text, value", [
    ("five", 5), ("twenty five", 25), ("twenty-five", 25), ("one hundred and five", 105),
    ("three thousand two hundred", 3200), ("42", 42), ("2.5", 2.5), ("two point five", 2.5),
    ("half", 0.5), ("zero", 0), ("a hundred", 100), ("ninety nine", 99),
])
def test_words_to_number(text, value):
    assert words_to_number(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["banana", "", "five apples", "point"])
def test_words_to_number_rejects(text):
    assert words_to_number(text) is None


def test_parse_int_rounds():
    assert parse_int("two point six") == 3
    assert parse_int("nope") is None


@pytest.mark.parametrize("text, seconds", [
    ("five minutes", 300), ("a minute", 60), ("1 hour and 30 minutes", 5400),
    ("ninety seconds", 90), ("half an hour", 1800), ("two hours", 7200),
    ("one and a half hours", 5400), ("10 sec", 10), ("5min", 300), ("for ten minutes", 600),
])
def test_parse_duration(text, seconds):
    assert parse_duration(text) == seconds


@pytest.mark.parametrize("text", ["", "soon", "banana minutes", "zero seconds"])
def test_parse_duration_invalid(text):
    assert parse_duration(text) is None


def test_humanize_duration():
    assert humanize_duration(1) == "1 second"
    assert humanize_duration(60) == "1 minute"
    assert humanize_duration(3725) == "1 hour, 2 minutes and 5 seconds"
    assert humanize_duration(0) == "0 seconds"


def test_format_number():
    assert format_number(4.0) == "4"
    assert format_number(2.5) == "2.5"
    assert format_number(1 / 3) == "0.33"
