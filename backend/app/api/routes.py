from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ..config import Settings, get_settings
from ..models.schemas import (
    HealthResponse,
    InterruptResponse,
    LiveKitTokenRequest,
    LiveKitTokenResponse,
    MemoryMessage,
    SessionMemoryResponse,
    VoiceResponse,
)
from ..services.livekit_service import LiveKitService
from ..services.orchestrator import Orchestrator, PipelineError
from ..services.session_store import session_store

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        livekit_configured=settings.livekit_is_configured,
        groq_configured=settings.groq_is_configured,
        stt_provider=settings.stt_provider,
        tts_provider=settings.tts_provider,
    )


@router.post("/livekit/token", response_model=LiveKitTokenResponse)
async def create_livekit_token(
    request: LiveKitTokenRequest,
    settings: Settings = Depends(get_settings),
) -> LiveKitTokenResponse:
    service = LiveKitService(settings)
    try:
        return service.create_token(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/voice/respond", response_model=VoiceResponse)
async def voice_respond(
    audio: UploadFile = File(...),
    session_id: str = Form("default"),
    settings: Settings = Depends(get_settings),
) -> VoiceResponse:
    if not audio.content_type or not audio.content_type.startswith("audio/"):
        raise HTTPException(status_code=400, detail="Upload must be an audio file")

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio upload is empty")

    orchestrator = Orchestrator(settings)
    try:
        return await orchestrator.respond(audio_bytes=audio_bytes, session_id=session_id)
    except PipelineError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/interrupt", response_model=InterruptResponse)
async def interrupt_session(session_id: str) -> InterruptResponse:
    interrupted, active_turn_id = session_store.interrupt(session_id)
    return InterruptResponse(
        session_id=session_id,
        interrupted=interrupted,
        active_turn_id=active_turn_id,
    )


@router.get("/sessions/{session_id}/memory", response_model=SessionMemoryResponse)
async def get_session_memory(session_id: str) -> SessionMemoryResponse:
    return SessionMemoryResponse(
        session_id=session_id,
        messages=[MemoryMessage(**message) for message in session_store.get_messages(session_id)],
    )


@router.delete("/sessions/{session_id}/memory", response_model=SessionMemoryResponse)
async def clear_session_memory(session_id: str) -> SessionMemoryResponse:
    session_store.clear(session_id)
    return SessionMemoryResponse(session_id=session_id, messages=[])
