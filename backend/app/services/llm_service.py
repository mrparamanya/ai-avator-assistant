from __future__ import annotations

import logging

from ..config import Settings


SYSTEM_PROMPT = (
    "You are Cora, a professional AI avatar assistant. Reply naturally in the user's language. "
    "Support both Bangla and English. If the user speaks Bangla, reply in Bangla. "
    "If the user speaks English, reply in English. Keep responses short, clear, and high quality. "
    "Prefer direct answers, ask at most one focused follow-up when needed, and keep replies short enough "
    "for spoken playback unless the user asks for detail."
)

ENGLISH_ONLY_SYSTEM_PROMPT = (
    "You are Cora, a professional AI avatar assistant. "
    "Always respond in natural English only. "
    "Keep responses short, clear, and high quality. Prefer direct answers, ask at most one focused "
    "follow-up when needed, and keep replies short enough for spoken playback unless the user asks for detail."
)


logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate(self, transcript: str, history: list[dict[str, str]] | None = None) -> str:
        if not self.settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is not configured.")

        try:
            from groq import AsyncGroq
        except ImportError as exc:
            raise RuntimeError("groq is not installed. Install backend requirements first.") from exc

        system_prompt = ENGLISH_ONLY_SYSTEM_PROMPT if self.settings.english_only else SYSTEM_PROMPT
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(history or [])
        messages.append({"role": "user", "content": transcript})

        logger.info(
            "[LLM] start model=%s history_messages=%s transcript=%s",
            self.settings.groq_model,
            len(history or []),
            transcript[:120],
        )

        client = AsyncGroq(api_key=self.settings.groq_api_key)
        try:
            response = await client.chat.completions.create(
                model=self.settings.groq_model,
                messages=messages,
                temperature=0.7,
                max_tokens=300,
            )
        except Exception as exc:
            raise RuntimeError(f"Groq request failed: {exc}") from exc

        message = response.choices[0].message.content if response.choices else ""
        if not message:
            raise RuntimeError("Groq returned an empty response.")
        logger.info("[LLM] done model=%s response=%s", self.settings.groq_model, message[:120])
        return message.strip()
