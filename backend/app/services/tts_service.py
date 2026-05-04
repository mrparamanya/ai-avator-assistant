from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from ..config import Settings


class TextToSpeechService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(self, text: str, voice: str) -> Path:
        if self.settings.tts_provider.lower() != "edge":
            raise RuntimeError(f"Unsupported TTS provider: {self.settings.tts_provider}")

        try:
            import edge_tts
        except ImportError as exc:
            raise RuntimeError("edge-tts is not installed. Install backend requirements first.") from exc

        output_path = self.settings.audio_storage_dir / f"{uuid4().hex}.mp3"
        communicate = edge_tts.Communicate(text=text, voice=voice)
        await communicate.save(str(output_path))
        return output_path
