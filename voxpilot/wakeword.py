"""Wake-word detection on recognised text.

Speech recognisers often spell names in surprising ways ("Hassan" may come out as
"has son" or "hasan"), so detection compares the sound-alike *letters* of the words,
ignoring spaces, and also accepts trained aliases.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from voxpilot.textutils import normalize

# Spellings a speech model commonly produces for built-in default names.
KNOWN_ALIASES: dict[str, list[str]] = {
    "hassan": ["hassan", "hasan", "has son", "hassen", "hasson", "hussan"],
}

_LEADING = ("hey", "hi", "ok", "okay", "yo", "oh", "a")


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _phonetic(text: str) -> str:
    """Crude sound-alike key: collapse doubled letters and drop most vowels after the first."""
    s = _squash(text)
    s = re.sub(r"(.)\1+", r"\1", s)
    s = s.replace("ph", "f").replace("ck", "k").replace("z", "s").replace("y", "i")
    if not s:
        return s
    return s[0] + re.sub(r"[aeiou]", "", s[1:])


class WakeWordDetector:
    def __init__(self, name: str, aliases: list[str] | None = None, sensitivity: float = 0.8):
        self.name = name.strip() or "Hassan"
        self.sensitivity = min(max(float(sensitivity), 0.5), 1.0)
        forms = {normalize(self.name)}
        forms.update(KNOWN_ALIASES.get(_squash(self.name), []))
        forms.update(normalize(a) for a in (aliases or []) if a and a.strip())
        forms.discard("")
        self.aliases = sorted(forms, key=lambda f: (-len(f.split()), f))
        self._squashed = {_squash(a) for a in self.aliases}
        self._phonetic = {_phonetic(a) for a in self.aliases if len(_squash(a)) >= 3}
        self._max_words = max(len(a.split()) for a in self.aliases)

    def _score(self, candidate: str) -> float:
        squashed = _squash(candidate)
        if not squashed:
            return 0.0
        if squashed in self._squashed:
            return 1.0
        best = 0.0
        for alias in self._squashed:
            best = max(best, SequenceMatcher(None, squashed, alias).ratio())
        phon = _phonetic(candidate)
        if len(phon) >= 2 and phon in self._phonetic and len(squashed) >= 4:
            best = max(best, 0.9)
        return best

    def match(self, text: str) -> tuple[bool, str]:
        """Look for the wake word in ``text``.

        Returns ``(found, command)`` where ``command`` is whatever was said after the
        wake word (may be empty). The wake word must be in the first few words, so
        normal conversation that merely mentions the name later rarely triggers it.
        """
        words = normalize(text).split()
        if not words:
            return False, ""
        start_limit = min(len(words), 3)
        best: tuple[float, int, int] | None = None
        for start in range(start_limit):
            if start > 0 and words[start - 1] not in _LEADING and start > 1:
                continue
            for size in range(1, self._max_words + 2):
                end = start + size
                if end > len(words):
                    break
                score = self._score(" ".join(words[start:end]))
                if score >= self.sensitivity and (best is None or score > best[0]):
                    best = (score, start, end)
            if best and best[0] >= 1.0:
                break
        if best is None:
            return False, ""
        _, _, end = best
        return True, " ".join(words[end:])
