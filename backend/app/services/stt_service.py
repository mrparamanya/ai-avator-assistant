from __future__ import annotations

import io

from ..config import Settings


class NoSpeechDetectedError(RuntimeError):
    """Raised when STT cannot detect meaningful speech in the uploaded audio."""


class SpeechToTextService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def transcribe(self, audio_bytes: bytes) -> str:
        if self.settings.stt_provider.lower() != "google":
            raise RuntimeError(f"Unsupported STT provider: {self.settings.stt_provider}")

        try:
            import speech_recognition as sr
        except ImportError as exc:
            raise RuntimeError("SpeechRecognition is not installed. Install backend requirements first.") from exc

        recognizer = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
            recognizer.dynamic_energy_threshold = True
            audio_data = recognizer.record(source)

        errors: list[str] = []
        for language in self.settings.stt_languages:
            try:
                transcript = recognizer.recognize_google(audio_data, language=language)
                if transcript.strip():
                    return transcript.strip()
            except sr.UnknownValueError:
                errors.append(f"{language}: no speech recognized")
            except sr.RequestError as exc:
                raise RuntimeError(f"Google STT request failed for {language}: {exc}") from exc

        detail = "; ".join(errors) if errors else "no speech recognized"
        raise NoSpeechDetectedError(
            f"Could not understand the uploaded audio ({detail}). "
            "Please speak a little louder and closer to the microphone."
        )
