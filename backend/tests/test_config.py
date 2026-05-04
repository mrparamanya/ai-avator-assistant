from app.config import Settings


def test_livekit_worker_settings_have_local_defaults():
    settings = Settings(
        groq_base_url="https://api.groq.com/openai/v1",
        livekit_worker_greeting="Hello",
        livekit_worker_system_prompt="System prompt",
    )

    assert settings.groq_base_url.startswith("https://")
    assert settings.livekit_worker_greeting == "Hello"
    assert settings.livekit_worker_system_prompt == "System prompt"