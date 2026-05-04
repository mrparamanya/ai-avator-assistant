from pathlib import Path

import pytest

from app.config import Settings
from app.services.orchestrator import Orchestrator
from app.services.session_store import SessionStore


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakeStt:
    async def transcribe(self, audio_bytes: bytes) -> str:
        assert audio_bytes == b"audio"
        return "hello"


class FakeLlm:
    def __init__(self) -> None:
        self.history = None

    async def generate(self, transcript: str, history=None) -> str:
        assert transcript == "hello"
        self.history = history
        return "Hi there"


class FakeTts:
    async def synthesize(self, text: str, voice: str) -> Path:
        assert text == "Hi there"
        assert voice == "en-test"
        return Path("reply.mp3")


@pytest.mark.anyio
async def test_orchestrator_runs_stt_llm_tts_in_order():
    settings = Settings(english_voice="en-test", bangla_voice="bn-test")
    llm = FakeLlm()
    sessions = SessionStore()
    orchestrator = Orchestrator(settings, stt=FakeStt(), llm=llm, tts=FakeTts(), sessions=sessions)

    response = await orchestrator.respond(audio_bytes=b"audio", session_id="session-1")

    assert response.transcript == "hello"
    assert response.response_text == "Hi there"
    assert response.audio_url == "/audio/reply.mp3"
    assert response.detected_language == "en"
    assert response.selected_voice == "en-test"
    assert response.session_id == "session-1"
    assert response.turn_id == 1
    assert llm.history == []
    assert sessions.get_messages("session-1") == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "Hi there"},
    ]


@pytest.mark.anyio
async def test_orchestrator_uses_existing_session_memory():
    settings = Settings(english_voice="en-test", bangla_voice="bn-test")
    llm = FakeLlm()
    sessions = SessionStore()
    sessions.append_turn("session-1", "previous user", "previous assistant", max_messages=12)
    orchestrator = Orchestrator(settings, stt=FakeStt(), llm=llm, tts=FakeTts(), sessions=sessions)

    await orchestrator.respond(audio_bytes=b"audio", session_id="session-1")

    assert llm.history == [
        {"role": "user", "content": "previous user"},
        {"role": "assistant", "content": "previous assistant"},
    ]
