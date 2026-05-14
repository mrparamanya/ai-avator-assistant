from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ..config import Settings, get_settings
from ..models.schemas import (
    HealthResponse,
    InterruptResponse,
    LiveKitTokenRequest,
    LiveKitTokenResponse,
    MemoryMessage,
    SessionMemoryResponse,
    SessionModeRequest,
    SessionModeResponse,
    VoiceResponse,
)
from ..services.livekit_service import LiveKitService
from ..services.orchestrator import Orchestrator, PipelineError
from ..services.session_store import session_store

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        livekit_configured=settings.livekit_is_configured,
        http_fallback_enabled=settings.http_fallback_enabled,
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
        response = service.create_token(request)
        logger.info(
            "LiveKit token issued for room=%s identity=%s url=%s",
            response.room_name,
            response.identity,
            response.url,
        )
        return response
    except ValueError as exc:
        logger.warning("LiveKit token request failed: %s", exc)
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

    logger.info(
        "[API] voice request received session_id=%s filename=%s content_type=%s size=%s",
        session_id,
        audio.filename or "unknown",
        audio.content_type or "unknown",
        len(audio_bytes),
    )

    orchestrator = Orchestrator(settings)
    try:
        response = await orchestrator.respond(audio_bytes=audio_bytes, session_id=session_id)
        logger.info(
            "[API] voice response completed session_id=%s turn_id=%s interrupted=%s voice=%s transcript_len=%s response_len=%s",
            session_id,
            response.turn_id,
            response.interrupted,
            response.selected_voice,
            len(response.transcript or ""),
            len(response.response_text or ""),
        )
        return response
    except PipelineError as exc:
        logger.error("[API] voice pipeline failed session_id=%s error=%s", session_id, exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/interrupt", response_model=InterruptResponse)
async def interrupt_session(session_id: str) -> InterruptResponse:
    interrupted, active_turn_id = session_store.interrupt(session_id)
    logger.info("[API] session interrupted session_id=%s active_turn_id=%s interrupted=%s", session_id, active_turn_id, interrupted)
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
    logger.info("[API] session memory cleared session_id=%s", session_id)
    return SessionMemoryResponse(session_id=session_id, messages=[])


@router.get("/sessions/{session_id}/mode", response_model=SessionModeResponse)
async def get_session_mode(
    session_id: str,
    settings: Settings = Depends(get_settings),
) -> SessionModeResponse:
    mode = session_store.get_mode(session_id)
    if mode == "http" and not settings.http_fallback_enabled:
        mode = "livekit"
    return SessionModeResponse(
        session_id=session_id,
        mode=mode,
        http_fallback_enabled=settings.http_fallback_enabled,
    )


@router.put("/sessions/{session_id}/mode", response_model=SessionModeResponse)
async def set_session_mode(
    session_id: str,
    request: SessionModeRequest,
    settings: Settings = Depends(get_settings),
) -> SessionModeResponse:
    if request.mode == "http" and not settings.http_fallback_enabled:
        raise HTTPException(status_code=400, detail="HTTP fallback is disabled in backend configuration")

    try:
        mode = session_store.set_mode(session_id, request.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    logger.info("[API] session mode updated session_id=%s mode=%s", session_id, mode)
    return SessionModeResponse(
        session_id=session_id,
        mode=mode,
        http_fallback_enabled=settings.http_fallback_enabled,
    )
