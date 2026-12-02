"""Text-to-speech with automatic engine selection per operating system."""

from __future__ import annotations

import logging
import re

from voxpilot.platform_utils import IS_LINUX, IS_MAC, IS_WINDOWS, powershell, run, which

log = logging.getLogger(__name__)

ENGINES = ("espeak-ng", "espeak", "spd-say", "pyttsx3", "powershell", "say", "none")


def _clean(text: str) -> str:
    """Remove things that sound bad when read aloud (markdown, URLs, emoji)."""
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"[*_`#>|]+", " ", text)
    text = re.sub(r"[^\w\s.,!?;:'\"%()+\-/°&@]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class Speaker:
    def __init__(self, engine: str = "auto", rate: int = 170, voice: str = "",
                 volume: float = 1.0, enabled: bool = True):
        self.rate = int(rate)
        self.voice = voice or ""
        self.volume = max(0.0, min(1.0, float(volume)))
        self._pyttsx3 = None
        self.engine = self._choose(engine if enabled else "none")
        log.info("Text-to-speech engine: %s", self.engine)

    # ------------------------------------------------------------ engine choice
    def _choose(self, requested: str) -> str:
        requested = (requested or "auto").lower()
        if requested != "auto":
            if requested == "none" or self._available(requested):
                return requested
            log.warning("TTS engine '%s' is not available; choosing automatically.", requested)
        if IS_WINDOWS:
            order = ["pyttsx3", "powershell"]
        elif IS_MAC:
            order = ["say", "pyttsx3"]
        else:
            order = ["espeak-ng", "espeak", "spd-say", "pyttsx3"]
        for engine in order:
            if self._available(engine):
                return engine
        log.warning("No text-to-speech engine found; replies will only be printed.")
        return "none"

    def _available(self, engine: str) -> bool:
        if engine in ("espeak-ng", "espeak", "spd-say", "say"):
            return which(engine) is not None
        if engine == "powershell":
            return IS_WINDOWS and which("powershell", "pwsh") is not None
        if engine == "pyttsx3":
            if IS_LINUX and not which("espeak-ng", "espeak"):
                return False  # pyttsx3 needs espeak on Linux anyway
            try:
                import pyttsx3  # noqa: PLC0415

                self._pyttsx3 = pyttsx3.init()
                self._pyttsx3.setProperty("rate", self.rate)
                self._pyttsx3.setProperty("volume", self.volume)
                if self.voice:
                    for v in self._pyttsx3.getProperty("voices"):
                        if self.voice.lower() in (v.name or "").lower() or self.voice == v.id:
                            self._pyttsx3.setProperty("voice", v.id)
                            break
                return True
            except Exception as exc:  # noqa: BLE001
                log.debug("pyttsx3 unavailable: %s", exc)
                self._pyttsx3 = None
                return False
        return False

    # ------------------------------------------------------------------ speaking
    def say(self, text: str) -> None:
        """Speak text and block until finished. Never raises."""
        text = _clean(text)
        if not text or self.engine == "none":
            return
        try:
            getattr(self, "_say_" + self.engine.replace("-", "_"))(text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Speech failed with %s: %s", self.engine, exc)

    def _say_espeak_ng(self, text: str, exe: str = "espeak-ng") -> None:
        cmd = [exe, "-s", str(self.rate), "-a", str(int(self.volume * 100))]
        if self.voice:
            cmd += ["-v", self.voice]
        run(cmd + ["--", text], timeout=120)

    def _say_espeak(self, text: str) -> None:
        self._say_espeak_ng(text, exe="espeak")

    def _say_spd_say(self, text: str) -> None:
        # spd-say rate is -100..100 with 0 = normal (~175 wpm)
        rate = max(-100, min(100, int((self.rate - 175) / 1.5)))
        volume = int(self.volume * 200 - 100)
        cmd = ["spd-say", "-w", "-r", str(rate), "-i", str(volume)]
        if self.voice:
            cmd += ["-y", self.voice]
        run(cmd + ["--", text], timeout=120)

    def _say_say(self, text: str) -> None:
        cmd = ["say", "-r", str(self.rate)]
        if self.voice:
            cmd += ["-v", self.voice]
        run(cmd + ["--", text], timeout=120)

    def _say_pyttsx3(self, text: str) -> None:
        if self._pyttsx3 is None:
            return
        self._pyttsx3.say(text)
        self._pyttsx3.runAndWait()

    def _say_powershell(self, text: str) -> None:
        # SAPI rate is -10..10 with 0 = normal (~175 wpm)
        rate = max(-10, min(10, int((self.rate - 175) / 15)))
        safe = text.replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.Rate = {rate}; $s.Volume = {int(self.volume * 100)};"
        )
        if self.voice:
            script += f"try {{ $s.SelectVoice('{self.voice.replace(chr(39), '')}') }} catch {{}};"
        script += f"$s.Speak('{safe}');"
        powershell(script, timeout=120)
