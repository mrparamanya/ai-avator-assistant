from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    livekit_configured: bool
    http_fallback_enabled: bool
    groq_configured: bool
    stt_provider: str
    tts_provider: str


class LiveKitTokenRequest(BaseModel):
    room_name: str = Field(..., min_length=1)
    identity: str = Field(..., min_length=1)
    display_name: str | None = None


class LiveKitTokenResponse(BaseModel):
    token: str
    url: str
    room_name: str
    identity: str


class VoiceResponse(BaseModel):
    transcript: str
    response_text: str
    audio_url: str
    detected_language: str
    selected_voice: str
    session_id: str
    turn_id: int
    interrupted: bool = False


class InterruptResponse(BaseModel):
    session_id: str
    interrupted: bool
    active_turn_id: int


class MemoryMessage(BaseModel):
    role: str
    content: str


class SessionMemoryResponse(BaseModel):
    session_id: str
    messages: list[MemoryMessage]


class SessionModeRequest(BaseModel):
    mode: str = Field(..., pattern="^(livekit|http)$")


class SessionModeResponse(BaseModel):
    session_id: str
    mode: str
    http_fallback_enabled: bool
