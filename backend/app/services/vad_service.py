from __future__ import annotations


class VoiceActivityService:
    """Phase 2 placeholder for Silero VAD integration."""

    def should_process_after_silence(self, audio_level: float, silence_ms: int) -> bool:
        return audio_level < 0.01 and silence_ms >= 700
