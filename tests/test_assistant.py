"""End-to-end assistant loop with a scripted 'microphone' and a silent speaker."""

from voxpilot.ai import AIReply
from voxpilot.assistant import Assistant, classify_yes_no
from voxpilot.config import Config


class SilentSpeaker:
    engine = "none"

    def __init__(self):
        self.spoken = []

    def say(self, text):
        self.spoken.append(text)


class ScriptedSource:
    """Plays back a list of utterances; None entries simulate silence/timeouts."""

    interactive_text = False

    def __init__(self, utterances):
        self.utterances = list(utterances)
        self.resets = 0

    def listen(self, timeout):
        if not self.utterances:
            return "hassan goodbye"
        return self.utterances.pop(0)

    def reset(self):
        self.resets += 1


class SpottingSource(ScriptedSource):
    """Like the real VoiceSource when the name spotter heard the name."""

    def __init__(self, utterances, spotted):
        super().__init__(utterances)
        self.spotted = list(spotted)
        self.wake_command = None

    def listen(self, timeout):
        text = super().listen(timeout)
        self.wake_command = self.spotted.pop(0) if self.spotted else None
        return text


class FakeAI:
    provider, model = "fake", "fake"

    def __init__(self, reply):
        self.reply = reply
        self.questions = []

    def ask(self, question):
        self.questions.append(question)
        return self.reply


def make(utterances, ai=None, **cfg):
    config = Config({"assistant": {"greeting": False, "chime": False, **cfg}})
    speaker = SilentSpeaker()
    assistant = Assistant(config, speaker, ScriptedSource(utterances), ai=ai)
    return assistant, speaker


def test_ignores_speech_without_wake_word():
    assistant, speaker = make(["what time is it", "open firefox"])
    assistant.run()
    assert speaker.spoken == ["Goodbye! Run VoxPilot again whenever you need me."]


def test_wake_word_with_command_in_one_sentence():
    assistant, speaker = make(["hassan tell me a joke"])
    assistant.run()
    assert len(speaker.spoken) == 2  # joke + goodbye


def test_wake_word_then_command():
    assistant, speaker = make(["hassan", "flip a coin"])
    assistant.run()
    assert speaker.spoken[0] in ("It's heads.", "It's tails.")


def test_wake_word_then_silence_goes_back_to_sleep():
    assistant, speaker = make(["hassan", None, "what's up"])
    assistant.run()
    assert speaker.spoken == ["Goodbye! Run VoxPilot again whenever you need me."]


def test_no_wake_word_mode():
    assistant, speaker = make(["roll a dice"], require_wake_word=False)
    assistant.run()
    assert speaker.spoken[0].startswith("You rolled a ")


def test_unknown_command_without_ai():
    assistant, speaker = make(["hassan explain black holes"])
    assistant.run()
    assert "didn't understand" in speaker.spoken[0]


def test_ai_answer():
    brain = FakeAI(AIReply(say="Black holes are very dense."))
    assistant, speaker = make(["hassan explain black holes"], ai=brain)
    assistant.run()
    assert brain.questions == ["explain black holes"]
    assert speaker.spoken[0] == "Black holes are very dense."


def test_ai_command_requires_confirmation(monkeypatch):
    import voxpilot.assistant as mod

    ran = []
    monkeypatch.setattr(mod, "run", lambda cmd, **k: ran.append(cmd) or (0, "file1"))
    brain = FakeAI(AIReply(say="Listing your files.", command="ls ~"))
    assistant, speaker = make(["hassan list my files", "no"], ai=brain)
    assistant.run()
    assert ran == []
    assert "Okay, I didn't run it." in speaker.spoken

    assistant, speaker = make(["hassan list my files", "yes please"], ai=brain)
    assistant.run()
    assert ran == ["ls ~"]
    assert "file1" in speaker.spoken


def test_dangerous_ai_command_is_refused(monkeypatch):
    import voxpilot.assistant as mod

    ran = []
    monkeypatch.setattr(mod, "run", lambda cmd, **k: ran.append(cmd) or (0, ""))
    brain = FakeAI(AIReply(say="Cleaning up.", command="rm -rf ~"))
    assistant, speaker = make(["hassan clean everything", "yes"], ai=brain)
    assistant.run()
    assert ran == []
    assert any("could damage" in s for s in speaker.spoken)


def test_broken_command_does_not_crash(monkeypatch):
    assistant, speaker = make(["hassan tell me a joke"])
    command = assistant.registry.get("joke")
    monkeypatch.setattr(command, "handler", lambda ctx: 1 / 0)
    assistant.run()
    assert speaker.spoken[0] == "Sorry, something went wrong while doing that."


def test_speaking_resets_microphone():
    assistant, _ = make(["hassan hello"])
    assistant.run()
    assert assistant.source.resets >= 2


def test_announcements_are_spoken():
    assistant, speaker = make([None, None])
    assistant.announce("Your timer is done!")
    assistant.run()
    assert speaker.spoken[0] == "Your timer is done!"


def test_classify_yes_no():
    assert classify_yes_no("yes") is True
    assert classify_yes_no("yeah do it") is True
    assert classify_yes_no("no") is False
    assert classify_yes_no("please don't") is False
    assert classify_yes_no("do not do it") is False
    assert classify_yes_no("banana") is None
    assert classify_yes_no(None) is None


def test_name_spotter_triggers_when_text_missed_the_name():
    config = Config({"assistant": {"greeting": False, "chime": False}})
    speaker = SilentSpeaker()
    source = SpottingSource(["awesome roll a dice", "awesome open the door"], ["roll a dice", None])
    Assistant(config, speaker, source).run()
    assert speaker.spoken[0].startswith("You rolled a ")
    assert len(speaker.spoken) == 2  # dice + goodbye; second sentence ignored
