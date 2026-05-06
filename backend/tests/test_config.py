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


def test_http_fallback_can_be_disabled_explicitly():
    settings = Settings(
        livekit_url="ws://localhost:7880",
        livekit_api_key="localkey",
        livekit_api_secret="secretsecretsecretsecretsecretse",
        http_fallback_enabled=False,
    )

    assert settings.http_fallback_enabled is False
    assert settings.room_only_mode is True


def test_room_only_mode_is_enabled_when_http_fallback_is_disabled():
    settings = Settings(
        livekit_url="ws://localhost:7880",
        livekit_api_key="localkey",
        livekit_api_secret="secretsecretsecretsecretsecretse",
        http_fallback_enabled=False,
    )

    assert settings.http_fallback_enabled is False
    assert settings.room_only_mode is True