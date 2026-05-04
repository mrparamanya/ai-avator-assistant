from __future__ import annotations

from ..config import Settings
from ..models.schemas import VoiceResponse
from .language_router import LanguageRouter
from .llm_service import LLMService
from .session_store import SessionStore, session_store
from .stt_service import NoSpeechDetectedError, SpeechToTextService
from .tts_service import TextToSpeechService


class PipelineError(RuntimeError):
    """Raised when a voice pipeline step fails in a user-facing way."""


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        stt: SpeechToTextService | None = None,
        llm: LLMService | None = None,
        tts: TextToSpeechService | None = None,
        language_router: LanguageRouter | None = None,
        sessions: SessionStore | None = None,
    ) -> None:
        self.settings = settings
        self.stt = stt or SpeechToTextService(settings)
        self.llm = llm or LLMService(settings)
        self.tts = tts or TextToSpeechService(settings)
        self.language_router = language_router or LanguageRouter(settings)
        self.sessions = sessions or session_store

    async def respond(self, audio_bytes: bytes, session_id: str) -> VoiceResponse:
        turn_id = self.sessions.start_turn(session_id)
        try:
            transcript = await self.stt.transcribe(audio_bytes)
            if self.sessions.is_interrupted(session_id, turn_id):
                return self._interrupted_response(session_id, turn_id, transcript)

            history = self.sessions.get_messages(session_id)
            response_text = await self.llm.generate(transcript, history=history)
            if self.sessions.is_interrupted(session_id, turn_id):
                return self._interrupted_response(session_id, turn_id, transcript)

            language_choice = self.language_router.choose_voice(response_text or transcript)
            audio_path = await self.tts.synthesize(response_text, language_choice.voice)
            if self.sessions.is_interrupted(session_id, turn_id):
                return self._interrupted_response(session_id, turn_id, transcript)

            self.sessions.append_turn(
                session_id=session_id,
                user_text=transcript,
                assistant_text=response_text,
                max_messages=self.settings.max_memory_messages,
            )
        except NoSpeechDetectedError:
            return self._interrupted_response(session_id, turn_id, "", detected_language="en")
        except Exception as exc:
            raise PipelineError(str(exc)) from exc

        return VoiceResponse(
            transcript=transcript,
            response_text=response_text,
            audio_url=f"/audio/{audio_path.name}",
            detected_language=language_choice.language,
            selected_voice=language_choice.voice,
            session_id=session_id,
            turn_id=turn_id,
        )

    def _interrupted_response(
        self,
        session_id: str,
        turn_id: int,
        transcript: str,
        detected_language: str | None = None,
    ) -> VoiceResponse:
        language_choice = (
            self.language_router.choose_voice(transcript)
            if transcript
            else self.language_router.choose_voice(detected_language or "en")
        )
        return VoiceResponse(
            transcript=transcript,
            response_text="",
            audio_url="",
            detected_language=language_choice.language,
            selected_voice=language_choice.voice,
            session_id=session_id,
            turn_id=turn_id,
            interrupted=True,
        )
