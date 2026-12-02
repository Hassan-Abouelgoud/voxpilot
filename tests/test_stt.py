import io
import zipfile

import pytest

from voxpilot import stt


class _Resp(io.BytesIO):
    def __init__(self, data, status=200, total=None):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Length": str(len(data) if total is None else total)}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FlakyResp(_Resp):
    """Returns some bytes, then fails like a dropped connection."""

    def __init__(self, data, fail_after):
        super().__init__(data)
        self.fail_after = fail_after

    def read(self, n=-1):
        if self.tell() >= self.fail_after:
            raise TimeoutError("The read operation timed out")
        return super().read(min(n, self.fail_after - self.tell()))


def test_download_resumes_after_timeout(tmp_path, monkeypatch):
    payload = bytes(range(256)) * 400
    calls = []

    def fake_urlopen(req, timeout):
        rng = req.headers.get("Range")
        calls.append(rng)
        if rng is None:
            return _FlakyResp(payload, fail_after=30_000)
        start = int(rng.split("=")[1].rstrip("-"))
        return _Resp(payload[start:], status=206)

    monkeypatch.setattr(stt.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(stt.time, "sleep", lambda s: None)
    dest = tmp_path / "model.zip"
    stt._download_with_resume("https://example.invalid/m.zip", dest)
    assert dest.read_bytes() == payload
    assert calls == [None, "bytes=30000-"]


def test_download_gives_up(tmp_path, monkeypatch):
    def always_fail(req, timeout):
        raise TimeoutError("nope")

    monkeypatch.setattr(stt.urllib.request, "urlopen", always_fail)
    monkeypatch.setattr(stt.time, "sleep", lambda s: None)
    with pytest.raises(TimeoutError):
        stt._download_with_resume("https://example.invalid/m.zip", tmp_path / "x.zip", attempts=3)


def test_download_model_unpacks(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("vosk-model-test/am/final.mdl", "x")
        zf.writestr("vosk-model-test/conf/model.conf", "x")
    monkeypatch.setattr(stt.urllib.request, "urlopen", lambda req, timeout: _Resp(buf.getvalue()))
    monkeypatch.setattr(stt, "models_dir", lambda: tmp_path / "models")
    path = stt.download_model("vosk-model-test")
    assert path == tmp_path / "models" / "vosk-model-test"
    assert stt.find_model("vosk-model-test") == path


def test_rejects_unsafe_archives(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.txt", "x")
    monkeypatch.setattr(stt.urllib.request, "urlopen", lambda req, timeout: _Resp(buf.getvalue()))
    monkeypatch.setattr(stt, "models_dir", lambda: tmp_path / "models")
    with pytest.raises(stt.STTError, match="unsafe"):
        stt.download_model("evil")
    assert not (tmp_path / "evil.txt").exists()


def test_bad_model_names_and_urls():
    with pytest.raises(stt.STTError):
        stt.download_model("../etc")
    with pytest.raises(stt.STTError):
        stt.download_model("ok", url="http://insecure.example/model.zip")


class _FakeRec:
    def __init__(self, partial=None):
        self._partial = partial or {}

    def PartialResult(self):  # noqa: N802 - Vosk API name
        import json
        return json.dumps(self._partial)

    def Reset(self):  # noqa: N802
        pass


def _spotter(partial=None):
    rec = stt.Recognizer.__new__(stt.Recognizer)
    rec._wake = _FakeRec(partial)
    rec._rec = _FakeRec()
    rec._wake_words = {"hassan"}
    rec._wake_hits = []
    rec.last_wake_command = None
    return rec


def _words(*items):
    return [{"word": w, "start": s, "end": e} for w, s, e in items]


def test_name_spotter_cuts_command_after_name():
    rec = _spotter()
    rec._collect_wake({"result": _words(("hassan", 0.0, 0.45))})
    text = rec._finish({"text": "awesome set a timer", "result": _words(
        ("awesome", 0.0, 0.44), ("set", 0.5, 0.7), ("a", 0.7, 0.75), ("timer", 0.8, 1.2))})
    assert text == "awesome set a timer"
    assert rec.last_wake_command == "set a timer"


def test_name_spotter_uses_partial_results():
    rec = _spotter(partial={"partial_result": _words(("hassan", 3.0, 3.4))})
    rec._finish({"text": "and volume up", "result": _words(
        ("and", 3.0, 3.38), ("volume", 3.5, 3.9), ("up", 3.9, 4.1))})
    assert rec.last_wake_command == "volume up"


def test_name_spotter_ignores_old_hits():
    rec = _spotter()
    rec._collect_wake({"result": _words(("hassan", 0.0, 0.4))})
    rec._finish({"text": "open the door", "result": _words(("open", 10.0, 10.3), ("door", 10.5, 10.9))})
    assert rec.last_wake_command is None
    assert rec._wake_hits == []


def test_no_spotter_means_no_wake_command():
    rec = _spotter()
    rec._wake = None
    rec._finish({"text": "hello", "result": _words(("hello", 0, 0.5))})
    assert rec.last_wake_command is None


def _tone_chunk(level, n=3200):
    import math
    import struct
    return struct.pack(f"<{n}h", *(int(level * math.sin(i / 3)) for i in range(n)))


def test_voice_gate_skips_silence_and_keeps_preroll():
    from voxpilot.audio import VoiceGate, rms

    quiet, loud = _tone_chunk(40), _tone_chunk(3000)
    assert rms(quiet) < 50 < rms(loud)
    gate = VoiceGate(block_ms=200, hangover_ms=600, preroll_ms=400)
    assert all(gate.process(quiet) == [] for _ in range(10))      # silence: nothing fed
    out = gate.process(loud)
    assert out == [quiet, quiet, loud]                              # pre-roll + speech
    assert gate.process(loud) == [loud]
    assert [len(gate.process(quiet)) for _ in range(4)] == [1, 1, 1, 0]  # hang-over, then closed
    gate.reset()
    assert not gate.is_open


def test_voice_gate_adapts_to_noisy_room():
    from voxpilot.audio import VoiceGate

    noise = _tone_chunk(400)
    gate = VoiceGate()
    for _ in range(50):
        gate.process(noise)
    assert gate.threshold() > 600             # noise floor learned (3 x ~283)
    assert gate.process(noise) == []          # steady noise doesn't open the gate
    assert gate.process(_tone_chunk(5000))    # clear speech still does
