from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_load_env_file(_PROJECT_ROOT / ".env")
_load_env_file(_PROJECT_ROOT.parent / ".env")


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "AI Avatar Assistant"
    backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))
    cors_origins: tuple[str, ...] = tuple(
        _split_csv(os.getenv("CORS_ORIGINS", "http://localhost:5173"))
    )
    livekit_url: str = os.getenv("LIVEKIT_URL", "")
    livekit_api_key: str = os.getenv("LIVEKIT_API_KEY", "")
    livekit_api_secret: str = os.getenv("LIVEKIT_API_SECRET", "")
    http_fallback_enabled: bool = os.getenv("HTTP_FALLBACK_ENABLED", "false").lower() == "true"
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    groq_stt_model: str = os.getenv("GROQ_STT_MODEL", "whisper-large-v3")
    default_language: str = os.getenv("DEFAULT_LANGUAGE", "en")
    english_only: bool = os.getenv("ENGLISH_ONLY", "false").lower() == "true"
    english_voice: str = os.getenv("ENGLISH_VOICE", "en-US-AriaNeural")
    bangla_voice: str = os.getenv("BANGLA_VOICE", "bn-IN-TanishaaNeural")
    stt_languages: tuple[str, ...] = tuple(_split_csv(os.getenv("STT_LANGUAGES", "en-US")))
    max_memory_messages: int = int(os.getenv("MAX_MEMORY_MESSAGES", "12"))
    stt_provider: str = os.getenv("STT_PROVIDER", "google")
    tts_provider: str = os.getenv("TTS_PROVIDER", "edge")
    livekit_worker_greeting: str = os.getenv(
        "LIVEKIT_WORKER_GREETING",
        "হ্যালো! আপনার লোকাল এআই অ্যাসিস্ট্যান্ট এখন রেডি।",
    )
    livekit_worker_system_prompt: str = os.getenv(
        "LIVEKIT_WORKER_SYSTEM_PROMPT",
        (
            "আপনি Cora, একজন পেশাদার এআই অ্যাসিস্ট্যান্ট। ছোট, পরিষ্কার, এবং উচ্চমানের উত্তর দিন। "
            "Bangla বা English এ ব্যবহারকারীর ভাষা অনুযায়ী উত্তর দিন। প্রয়োজন হলে একটি সংক্ষিপ্ত follow-up প্রশ্ন করুন।"
        ),
    )
    audio_storage_dir: Path = Path(os.getenv("AUDIO_STORAGE_DIR", "backend/storage/audio"))

    @property
    def livekit_is_configured(self) -> bool:
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)

    @property
    def room_only_mode(self) -> bool:
        return self.livekit_is_configured and not self.http_fallback_enabled

    @property
    def groq_is_configured(self) -> bool:
        return bool(self.groq_api_key)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.audio_storage_dir.mkdir(parents=True, exist_ok=True)
    return settings
