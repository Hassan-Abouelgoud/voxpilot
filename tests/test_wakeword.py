import pytest

from voxpilot.wakeword import WakeWordDetector


@pytest.fixture
def hassan():
    return WakeWordDetector("Hassan")


@pytest.mark.parametrize("heard, command", [
    ("hassan open firefox", "open firefox"),
    ("hey hassan what time is it", "what time is it"),
    ("has son open firefox", "open firefox"),
    ("hasan", ""),
    ("ok hassan volume up", "volume up"),
    ("Hassan, tell me a joke.", "tell me a joke"),
])
def test_detects_wake_word(hassan, heard, command):
    found, rest = hassan.match(heard)
    assert found
    assert rest == command


@pytest.mark.parametrize("heard", [
    "open firefox",
    "the weather is nice today",
    "i was talking to my friend and then hassan said hello",  # name too late in sentence
    "has anyone seen my keys",
    "",
])
def test_ignores_other_speech(hassan, heard):
    assert hassan.match(heard)[0] is False


def test_custom_name_and_aliases():
    jarvis = WakeWordDetector("Jarvis", aliases=["java is"])
    assert jarvis.match("jarvis lock the screen") == (True, "lock the screen")
    assert jarvis.match("java is lock the screen") == (True, "lock the screen")
    assert jarvis.match("hassan lock the screen")[0] is False


def test_two_word_name():
    det = WakeWordDetector("Big Brain")
    assert det.match("big brain what time is it") == (True, "what time is it")
    assert det.match("bigbrain what time is it") == (True, "what time is it")


def test_sensitivity_is_clamped():
    assert WakeWordDetector("Hassan", sensitivity=5).sensitivity == 1.0
    assert WakeWordDetector("Hassan", sensitivity=0).sensitivity == 0.5


def test_strict_sensitivity_rejects_near_misses():
    strict = WakeWordDetector("Hassan", sensitivity=1.0)
    assert strict.match("hassan hello")[0]
    assert strict.match("hassim hello")[0] is False
