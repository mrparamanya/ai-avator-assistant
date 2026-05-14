from __future__ import annotations

import logging
from pathlib import Path
from uuid import uuid4

from ..config import Settings


logger = logging.getLogger(__name__)


class TextToSpeechService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(self, text: str, voice: str) -> Path:
        if self.settings.tts_provider.lower() != "edge":
            raise RuntimeError(f"Unsupported TTS provider: {self.settings.tts_provider}")

        logger.info("[TTS] start provider=%s voice=%s text=%s", self.settings.tts_provider, voice, text[:120])

        try:
            import edge_tts
        except ImportError as exc:
            raise RuntimeError("edge-tts is not installed. Install backend requirements first.") from exc

        output_path = self.settings.audio_storage_dir / f"{uuid4().hex}.mp3"
        communicate = edge_tts.Communicate(text=text, voice=voice)
        await communicate.save(str(output_path))
        logger.info("[TTS] done voice=%s output_path=%s", voice, output_path)
        return output_path
