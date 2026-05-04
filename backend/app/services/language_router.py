from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings

BANGLA_RANGES = (
    ("\u0980", "\u09ff"),
)


@dataclass(frozen=True)
class LanguageChoice:
    language: str
    voice: str


class LanguageRouter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def detect(self, text: str) -> str:
        if self.settings.english_only:
            return "en"
        if any(start <= char <= end for char in text for start, end in BANGLA_RANGES):
            return "bn"
        return "en"

    def choose_voice(self, text: str) -> LanguageChoice:
        language = self.detect(text)
        if language == "bn":
            return LanguageChoice(language=language, voice=self.settings.bangla_voice)
        return LanguageChoice(language=language, voice=self.settings.english_voice)
