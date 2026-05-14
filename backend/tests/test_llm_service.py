import pytest

from app.config import Settings
from app.services.llm_service import ENGLISH_ONLY_SYSTEM_PROMPT, SYSTEM_PROMPT


@pytest.fixture
def anyio_backend():
    return "asyncio"


class _FakeCompletionChoice:
    def __init__(self, content: str) -> None:
        self.message = type("Message", (), {"content": content})()


class _FakeCompletionResponse:
    def __init__(self, content: str) -> None:
        self.choices = [_FakeCompletionChoice(content)]


class _FakeChatCompletions:
    def __init__(self) -> None:
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return _FakeCompletionResponse("hello from groq")


class _FakeAsyncGroq:
    def __init__(self, *args, **kwargs) -> None:
        self.chat = type("Chat", (), {"completions": _FakeChatCompletions()})()


def test_system_prompt_sets_cora_bilingual_style():
    assert "Cora" in SYSTEM_PROMPT
    assert "Bangla" in SYSTEM_PROMPT
    assert "English" in SYSTEM_PROMPT
    assert "short, clear, and high quality" in SYSTEM_PROMPT


def test_english_only_prompt_sets_cora_concise_style():
    assert "Cora" in ENGLISH_ONLY_SYSTEM_PROMPT
    assert "natural English only" in ENGLISH_ONLY_SYSTEM_PROMPT
    assert "short, clear, and high quality" in ENGLISH_ONLY_SYSTEM_PROMPT


@pytest.mark.anyio
async def test_llm_service_uses_text_response_format_for_groq(monkeypatch):
    import groq

    fake_client = _FakeAsyncGroq()
    monkeypatch.setattr(groq, "AsyncGroq", lambda *args, **kwargs: fake_client)

    service = type("Service", (), {})()
    service.settings = Settings(groq_api_key="test-key", groq_model="llama-3.1-8b-instant")

    from app.services.llm_service import LLMService

    result = await LLMService.generate(service, "hello")

    assert result == "hello from groq"
    assert "response_format" not in fake_client.chat.completions.kwargs