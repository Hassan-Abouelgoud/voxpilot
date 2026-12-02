"""Offline speech recognition with Vosk, including automatic model download."""

from __future__ import annotations

import json
import logging
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from voxpilot.config import data_dir

log = logging.getLogger(__name__)

MODEL_BASE_URL = "https://alphacephei.com/vosk/models/"
DEFAULT_MODEL = "vosk-model-small-en-us-0.15"


class STTError(RuntimeError):
    """Raised when the speech model cannot be found, downloaded or loaded."""


def models_dir() -> Path:
    return data_dir() / "models"


def _looks_like_model(path: Path) -> bool:
    return path.is_dir() and ((path / "am").is_dir() or (path / "final.mdl").exists()) and (
        (path / "conf").is_dir() or (path / "graph").is_dir()
    )


def find_model(name_or_path: str) -> Path | None:
    candidate = Path(name_or_path).expanduser()
    if _looks_like_model(candidate):
        return candidate
    local = models_dir() / name_or_path
    if _looks_like_model(local):
        return local
    return None


def _progress(done: int, total: int) -> None:
    if not sys.stdout.isatty():
        return
    if total > 0:
        pct = done * 100 // total
        bar = "#" * (pct // 4)
        sys.stdout.write(f"\r  [{bar:<25}] {pct:3d}%  {done / 1e6:5.1f}/{total / 1e6:.1f} MB")
    else:
        sys.stdout.write(f"\r  {done / 1e6:5.1f} MB")
    sys.stdout.flush()


def _download_with_resume(url: str, dest: Path, attempts: int = 6) -> None:
    """Download ``url`` to ``dest``, resuming after network hiccups (HTTP Range)."""
    total = 0
    last_error: Exception | None = None
    for attempt in range(attempts):
        done = dest.stat().st_size if dest.exists() else 0
        if total and done >= total:
            return
        headers = {"User-Agent": "VoxPilot"}
        if done:
            headers["Range"] = f"bytes={done}-"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                if done and resp.status != 206:  # server ignored Range: start over
                    done = 0
                length = int(resp.headers.get("Content-Length") or 0)
                total = done + length if length else total
                with open(dest, "ab" if done else "wb") as out:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        done += len(chunk)
                        _progress(done, total)
            if not total or done >= total:
                return
        except Exception as exc:  # noqa: BLE001 - retry any network error
            last_error = exc
            log.info("Download interrupted (%s), retrying (%d/%d)", exc, attempt + 1, attempts)
            time.sleep(min(2 * (attempt + 1), 10))
    raise last_error or STTError("download incomplete")


def download_model(name: str, url: str = "") -> Path:
    """Download and unpack a Vosk model into the models folder."""
    if "/" in name or "\\" in name or name.startswith("."):
        raise STTError(f"Model folder not found: {name}")
    url = url or f"{MODEL_BASE_URL}{name}.zip"
    if not url.startswith("https://"):
        raise STTError("Model URL must use https://")
    target_root = models_dir()
    target_root.mkdir(parents=True, exist_ok=True)
    print(f"Downloading speech model '{name}' (one time only)...")
    print(f"  from {url}")

    with tempfile.TemporaryDirectory(dir=target_root) as tmp:
        zip_path = Path(tmp) / "model.zip"
        try:
            _download_with_resume(url, zip_path)
            if sys.stdout.isatty():
                print()
        except Exception as exc:  # noqa: BLE001
            raise STTError(
                f"Could not download the speech model: {exc}\n"
                f"Download it manually from {url}, unzip it into {target_root}, and try again."
            ) from exc

        extract_dir = Path(tmp) / "extract"
        try:
            with zipfile.ZipFile(zip_path) as archive:
                root = extract_dir.resolve()
                for member in archive.infolist():
                    dest = (extract_dir / member.filename).resolve()
                    if root != dest and root not in dest.parents:
                        raise STTError("Refusing to unpack a model archive with unsafe paths.")
                archive.extractall(extract_dir)
        except zipfile.BadZipFile as exc:
            raise STTError("The downloaded model is damaged. Please try again.") from exc

        candidates = [p for p in extract_dir.rglob("*") if _looks_like_model(p)]
        if _looks_like_model(extract_dir):
            candidates.insert(0, extract_dir)
        if not candidates:
            raise STTError("The downloaded archive does not contain a Vosk model.")
        final = target_root / name
        if final.exists():
            shutil.rmtree(final)
        shutil.move(str(candidates[0]), str(final))
    print(f"  Model saved to {final}")
    return final


def ensure_model(name_or_path: str, url: str = "", allow_download: bool = True) -> Path:
    found = find_model(name_or_path)
    if found:
        return found
    if not allow_download:
        raise STTError(f"Speech model '{name_or_path}' is not installed.")
    return download_model(name_or_path, url)


class Recognizer:
    """Vosk speech recogniser plus an optional, tiny "name spotter".

    Rare words such as names are often mis-heard by the open-vocabulary recogniser
    ("Hassan" -> "awesome"). So a second recogniser runs on the same audio with a grammar
    that only contains the wake phrases. Both see identical audio, so their word
    timestamps line up, and we can cut the command that follows the name.
    """

    def __init__(self, model_path: Path, sample_rate: int, wake_phrases: list[str] | None = None):
        try:
            import vosk  # noqa: PLC0415 - lazy import keeps `voxpilot --help` fast
        except ImportError as exc:
            raise STTError("The 'vosk' package is missing: pip install vosk") from exc
        vosk.SetLogLevel(-1)
        try:
            self._model = vosk.Model(str(model_path))
        except Exception as exc:  # noqa: BLE001
            raise STTError(f"Could not load the speech model at {model_path}: {exc}") from exc
        self._vosk = vosk
        self.sample_rate = sample_rate
        self._rec = vosk.KaldiRecognizer(self._model, sample_rate)
        self._rec.SetWords(True)
        self._wake = None
        self._wake_words: set[str] = set()
        self._wake_hits: list[tuple[float, float]] = []  # (start, end) of heard names
        self.wake_phrases: list[str] = []
        #: After accept() returns text: the words spoken after a spotted name, or None.
        self.last_wake_command: str | None = None
        self.set_wake_phrases(wake_phrases or [])

    # ------------------------------------------------------------ vocabulary
    def knows_word(self, word: str) -> bool:
        finder = getattr(self._model, "vosk_model_find_word", None) or getattr(
            self._model, "find_word", None)
        if finder is None:
            return True
        try:
            return finder(word.lower()) != -1
        except Exception:  # noqa: BLE001
            return True

    def set_wake_phrases(self, phrases: list[str]) -> None:
        """Enable name spotting for phrases made only of words the model knows."""
        usable = []
        for phrase in phrases:
            words = phrase.lower().split()
            if words and all(self.knows_word(w) for w in words) and phrase.lower() not in usable:
                usable.append(phrase.lower())
        self.wake_phrases = usable
        self._wake_words = {w for p in usable for w in p.split() if w not in ("hey", "ok", "okay")}
        self._wake_hits = []
        if not usable or not self._wake_words:
            self._wake = None
            return
        grammar = usable + [f"hey {p}" for p in usable if not p.startswith("hey ")] + ["[unk]"]
        self._wake = self._vosk.KaldiRecognizer(self._model, self.sample_rate, json.dumps(grammar))
        self._wake.SetWords(True)
        self._wake.SetPartialWords(True)

    # ---------------------------------------------------------------- audio
    def _collect_wake(self, result: dict, key: str = "result") -> None:
        words = result.get(key) or []
        for i, w in enumerate(words):
            if w.get("word") in self._wake_words:
                # use the end of the whole phrase (e.g. two-word names)
                end = w["end"]
                for nxt in words[i + 1 :]:
                    if nxt.get("word") in self._wake_words:
                        end = nxt["end"]
                    else:
                        break
                hit = (round(w["start"], 2), round(end, 2))
                if hit not in self._wake_hits:
                    self._wake_hits.append(hit)

    def accept(self, chunk: bytes) -> str | None:
        """Feed audio. Returns the final text when an utterance ends, else None."""
        if self._wake is not None and self._wake.AcceptWaveform(chunk):
            self._collect_wake(json.loads(self._wake.Result()))
        if not self._rec.AcceptWaveform(chunk):
            return None
        return self._finish(json.loads(self._rec.Result()))

    def _finish(self, result: dict) -> str | None:
        text = result.get("text", "").strip()
        words = result.get("result") or []
        self.last_wake_command = None
        if self._wake is not None:
            self._collect_wake(json.loads(self._wake.PartialResult()), key="partial_result")
            if words:
                start, end = words[0]["start"], words[-1]["end"]
                hits = [h for h in self._wake_hits if start - 1.0 <= h[0] <= end]
                if hits:
                    name_end = hits[0][1]
                    after = [w["word"] for w in words if (w["start"] + w["end"]) / 2 >= name_end]
                    self.last_wake_command = " ".join(after)
                horizon = end - 1.0
                self._wake_hits = [h for h in self._wake_hits if h[0] > horizon]
        return text or None

    def partial(self) -> str:
        return json.loads(self._rec.PartialResult()).get("partial", "").strip()

    def flush(self) -> str | None:
        return self._finish(json.loads(self._rec.FinalResult()))

    def reset(self) -> None:
        self._rec.Reset()
        if self._wake is not None:
            self._wake.Reset()
        self._wake_hits = []
        self.last_wake_command = None
