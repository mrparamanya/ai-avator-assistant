import pytest

from app.config import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


class _FakeTranscriptions:
    def __init__(self) -> None:
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return type("Resp", (), {"text": "hello from groq stt"})()


class _FakeAudio:
    def __init__(self) -> None:
        self.transcriptions = _FakeTranscriptions()


class _FakeGroq:
    def __init__(self, *args, **kwargs) -> None:
        self.audio = _FakeAudio()


@pytest.mark.anyio
async def test_groq_stt_uses_text_response_format(monkeypatch):
    import groq

    fake_client = _FakeGroq()
    monkeypatch.setattr(groq, "Groq", lambda *args, **kwargs: fake_client)

    from app.services.stt_service import SpeechToTextService

    service = SpeechToTextService(
        Settings(
            stt_provider="groq",
            groq_api_key="test-key",
            groq_model="openai/gpt-oss-120b",
            groq_stt_model="whisper-large-v3",
        )
    )

    result = await service.transcribe(b"fake-audio-bytes")

    assert result == "hello from groq stt"
    assert fake_client.audio.transcriptions.kwargs["model"] == "whisper-large-v3"
    assert fake_client.audio.transcriptions.kwargs["response_format"] == "text"


@pytest.mark.anyio
async def test_groq_stt_falls_back_when_chat_model_is_configured(monkeypatch):
    import groq

    fake_client = _FakeGroq()
    monkeypatch.setattr(groq, "Groq", lambda *args, **kwargs: fake_client)

    from app.services.stt_service import SpeechToTextService

    service = SpeechToTextService(
        Settings(
            stt_provider="groq",
            groq_api_key="test-key",
            groq_model="openai/gpt-oss-120b",
            groq_stt_model="llama-3.3-70b-versatile",
        )
    )

    result = await service.transcribe(b"fake-audio-bytes")

    assert result == "hello from groq stt"
    assert fake_client.audio.transcriptions.kwargs["model"] == "whisper-large-v3"