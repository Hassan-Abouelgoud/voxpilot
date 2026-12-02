"""Microphone capture and short notification sounds (via PortAudio / sounddevice)."""

from __future__ import annotations

import logging
import math
import queue
import struct
import sys
from array import array
from collections import deque
from typing import Any

log = logging.getLogger(__name__)

TARGET_RATE = 16000  # Vosk models are trained on 16 kHz audio


class AudioError(RuntimeError):
    """Raised when the microphone cannot be opened."""


def _sd():
    try:
        import sounddevice as sd  # noqa: PLC0415 - imported lazily (heavy, needs PortAudio)
    except OSError as exc:  # PortAudio library missing
        raise AudioError(
            "PortAudio is not installed. Linux: install 'libportaudio2' (Debian/Ubuntu) or "
            "'portaudio' (Fedora/Arch/openSUSE)."
        ) from exc
    except ImportError as exc:
        raise AudioError("The 'sounddevice' package is missing: pip install sounddevice") from exc
    return sd


def list_input_devices() -> list[dict[str, Any]]:
    sd = _sd()
    devices = []
    try:
        default_in = sd.default.device[0]
    except Exception:  # noqa: BLE001
        default_in = None
    for index, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) > 0:
            devices.append({
                "index": index,
                "name": dev.get("name", f"Device {index}"),
                "rate": int(dev.get("default_samplerate") or TARGET_RATE),
                "default": index == default_in,
            })
    return devices


def resolve_device(device: Any) -> int | str | None:
    """Accept an index, an index as text, or part of a device name."""
    if device is None or device == "":
        return None
    if isinstance(device, int):
        return device
    text = str(device).strip()
    if text.isdigit():
        return int(text)
    for dev in list_input_devices():
        if text.lower() in dev["name"].lower():
            return dev["index"]
    raise AudioError(f"No microphone matches '{text}'. Run `voxpilot mics` to list them.")


class Microphone:
    """Streams 16-bit mono audio chunks into a bounded queue.

    The queue drops the oldest audio if the consumer falls behind (for example while
    VoxPilot is speaking), so memory use stays constant.
    """

    def __init__(self, device: Any = None, block_ms: int = 200, max_seconds: float = 6.0):
        self._sd = _sd()
        self.device = resolve_device(device)
        self.rate = self._pick_rate()
        self.blocksize = int(self.rate * block_ms / 1000)
        max_blocks = max(4, int(max_seconds * 1000 / block_ms))
        self.queue: queue.Queue[bytes] = queue.Queue(maxsize=max_blocks)
        self._stream = None

    def _pick_rate(self) -> int:
        sd = self._sd
        try:
            sd.check_input_settings(device=self.device, samplerate=TARGET_RATE,
                                    channels=1, dtype="int16")
            return TARGET_RATE
        except Exception:  # noqa: BLE001 - device does not support 16 kHz, use its native rate
            try:
                info = sd.query_devices(self.device, "input")
                return int(info["default_samplerate"])
            except Exception as exc:  # noqa: BLE001
                raise AudioError(f"Cannot use the microphone: {exc}") from exc

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ARG002
        if status:
            log.debug("Audio status: %s", status)
        data = bytes(indata)
        try:
            self.queue.put_nowait(data)
        except queue.Full:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.queue.put_nowait(data)
            except queue.Full:
                pass

    def start(self) -> None:
        try:
            self._stream = self._sd.RawInputStream(
                samplerate=self.rate,
                blocksize=self.blocksize,
                device=self.device,
                dtype="int16",
                channels=1,
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:  # noqa: BLE001
            self._stream = None
            raise AudioError(
                f"Could not open the microphone ({exc}). Check that one is connected and "
                "not muted, or pick another with `voxpilot mics`."
            ) from exc

    def read(self, timeout: float) -> bytes | None:
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def clear(self) -> None:
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                return

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None

    def __enter__(self) -> Microphone:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


# -------------------------------------------------------------------- voice gate
def rms(chunk: bytes) -> float:
    """Loudness of a 16-bit little-endian mono chunk."""
    samples = array("h")
    samples.frombytes(chunk[: len(chunk) - len(chunk) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class VoiceGate:
    """Skips the speech recogniser while the room is quiet, which saves most of the CPU.

    It tracks the background noise level and opens when a chunk is clearly louder. A
    short pre-roll keeps the first syllable, and a hang-over keeps feeding silence after
    speech so the recogniser can detect the end of the sentence.
    """

    def __init__(self, block_ms: int = 200, min_level: float = 150.0, ratio: float = 3.0,
                 hangover_ms: int = 1600, preroll_ms: int = 400):
        self.min_level = min_level
        self.ratio = ratio
        self.hang_blocks = max(1, hangover_ms // block_ms)
        self.preroll: deque[bytes] = deque(maxlen=max(1, preroll_ms // block_ms))
        self.floor: float | None = None
        self.active_left = 0

    @property
    def is_open(self) -> bool:
        return self.active_left > 0

    def threshold(self) -> float:
        return max(self.min_level, (self.floor or 0.0) * self.ratio)

    def process(self, chunk: bytes) -> list[bytes]:
        """Return the chunks that should be sent to the recogniser (possibly none)."""
        level = rms(chunk)
        if self.floor is None:
            self.floor = level
        if level > self.threshold():
            out = [*self.preroll, chunk] if not self.is_open else [chunk]
            self.preroll.clear()
            self.active_left = self.hang_blocks
            return out
        self.floor = 0.95 * self.floor + 0.05 * level  # adapt to background noise
        if self.is_open:
            self.active_left -= 1
            return [chunk]
        self.preroll.append(chunk)
        return []

    def reset(self) -> None:
        self.active_left = 0
        self.preroll.clear()


# ------------------------------------------------------------------------ chimes
def _tone(freqs: list[float], ms: int, rate: int = 22050, volume: float = 0.25) -> bytes:
    samples = []
    per_tone = int(rate * ms / 1000)
    fade = max(1, int(rate * 0.008))
    for freq in freqs:
        for i in range(per_tone):
            envelope = min(1.0, i / fade, (per_tone - i) / fade)
            value = volume * envelope * math.sin(2 * math.pi * freq * i / rate)
            samples.append(int(value * 32767))
    return struct.pack(f"<{len(samples)}h", *samples)


_CHIMES = {
    "listen": ([660.0, 880.0], 70),
    "done": ([880.0, 660.0], 70),
    "error": ([300.0, 220.0], 110),
}


def play_chime(kind: str = "listen") -> None:
    """Play a short two-note sound. Silently does nothing if audio output fails."""
    freqs, ms = _CHIMES.get(kind, _CHIMES["listen"])
    try:
        sd = _sd()
        data = _tone(freqs, ms)
        with sd.RawOutputStream(samplerate=22050, channels=1, dtype="int16") as stream:
            stream.write(data)
    except Exception as exc:  # noqa: BLE001 - chimes are cosmetic
        log.debug("Chime failed: %s", exc)
