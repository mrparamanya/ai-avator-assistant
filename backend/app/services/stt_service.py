from __future__ import annotations

import asyncio
import audioop
import io
import logging
import wave

from ..config import Settings


logger = logging.getLogger(__name__)

_GROQ_TRANSCRIPTION_MODELS = {"whisper-large-v3", "whisper-large-v3-turbo"}


class NoSpeechDetectedError(RuntimeError):
    """Raised when STT cannot detect meaningful speech in the uploaded audio."""


class SpeechToTextService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _log_audio_stats(self, audio_bytes: bytes) -> None:
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
                channels = wav.getnchannels()
                sample_width = wav.getsampwidth()
                sample_rate = wav.getframerate()
                total_frames = wav.getnframes()
                duration_s = total_frames / sample_rate if sample_rate else 0.0

                # Read up to 2 seconds for quick RMS/peak estimation.
                max_frames = min(total_frames, sample_rate * 2)
                frames = wav.readframes(max_frames)
                rms = audioop.rms(frames, sample_width) if frames else 0
                peak = audioop.max(frames, sample_width) if frames else 0

                logger.info(
                    "[STT] audio stats channels=%s width=%s rate=%s frames=%s duration=%.2fs rms=%s peak=%s",
                    channels,
                    sample_width,
                    sample_rate,
                    total_frames,
                    duration_s,
                    rms,
                    peak,
                )
        except wave.Error as exc:
            logger.warning("[STT] audio stats unavailable (not wav): %s", exc)
        except Exception as exc:
            logger.warning("[STT] audio stats failed: %s", exc)

    def _resolve_groq_stt_model(self) -> str:
        candidate = (self.settings.groq_stt_model or "").strip()
        if candidate in _GROQ_TRANSCRIPTION_MODELS:
            return candidate

        normalized = candidate.lower()
        if normalized.startswith("llama") or normalized.startswith("openai/gpt"):
            logger.warning(
                "[STT] invalid groq_stt_model=%s; falling back to whisper-large-v3",
                candidate,
            )
            return "whisper-large-v3"

        if candidate:
            logger.warning(
                "[STT] unrecognized groq_stt_model=%s; falling back to whisper-large-v3",
                candidate,
            )
        return "whisper-large-v3"

    async def transcribe(self, audio_bytes: bytes) -> str:
        provider = (self.settings.stt_provider or "").strip().lower()
        logger.info("[STT] start provider=%s audio_bytes=%s", provider, len(audio_bytes))
        self._log_audio_stats(audio_bytes)

        if provider == "google":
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
                    transcript = await asyncio.to_thread(
                        recognizer.recognize_google,  # type: ignore[attr-defined]
                        audio_data,
                        language=language,
                    )
                    if transcript.strip():
                        logger.info("[STT] google transcript language=%s text=%s", language, transcript[:120])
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

        if provider == "groq":
            try:
                from groq import Groq
            except Exception as exc:  # pragma: no cover - import/runtime errors
                raise RuntimeError("Groq client is not installed. Add 'groq' to backend requirements.") from exc

            stt_model = self._resolve_groq_stt_model()
            logger.info("[STT] groq transcription model=%s base_url=%s", stt_model, self.settings.groq_base_url)

            def _call_groq():
                # instantiate with api key if supported; fall back to no-arg constructor
                try:
                    client = Groq(api_key=self.settings.groq_api_key, base_url=self.settings.groq_base_url)
                except TypeError:
                    client = Groq()

                # Use a sensible filename; Groq API expects a (name, bytes) tuple
                filename = "audio.wav"
                resp = client.audio.transcriptions.create(
                    file=(filename, audio_bytes),
                    model=stt_model,
                    temperature=0,
                    response_format="text",
                )
                # Attempt to extract text from various response shapes
                text = None
                if hasattr(resp, "text"):
                    text = getattr(resp, "text")
                elif isinstance(resp, dict):
                    # response_format verbose_json may return dict with 'text' or 'transcription'
                    text = resp.get("text") or resp.get("transcription")
                else:
                    # Try attribute access fallback
                    text = getattr(resp, "transcription", None)

                return text or ""

            # call Groq in a thread to avoid blocking
            transcription = await asyncio.to_thread(_call_groq)
            if not transcription.strip():
                raise NoSpeechDetectedError("Groq STT returned empty transcription.")
            logger.info("[STT] groq transcript text=%s", transcription[:120])
            return transcription.strip()

        raise RuntimeError(f"Unsupported STT provider: {self.settings.stt_provider}")
