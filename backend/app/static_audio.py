from __future__ import annotations

from fastapi.staticfiles import StaticFiles

from .config import get_settings


def mount_audio_storage(app) -> None:
    settings = get_settings()
    app.mount("/audio", StaticFiles(directory=settings.audio_storage_dir), name="audio")
