from __future__ import annotations

import os
import tempfile
from pathlib import Path
from types import TracebackType
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import av
import edge_tts

from app.config import Settings
from app.services.language_router import LanguageRouter
from app.services.stt_service import SpeechToTextService
from livekit.agents import JobContext, WorkerOptions, cli
from livekit.agents.language import LanguageCode
from livekit.agents.stt import (
    STT as LiveKitSTT,
    SpeechData,
    SpeechEvent,
    SpeechEventType,
    STTCapabilities,
)
from livekit.agents.tts import ChunkedStream, TTS as LiveKitTTS, TTSCapabilities
from livekit.agents.types import APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN
from livekit.agents.utils import merge_frames
from livekit.agents.voice import Agent, AgentSession
from livekit.plugins import openai, silero


def _prewarm(process) -> None:
    process.userdata["vad"] = silero.VAD.load()


def _get_vad(ctx: JobContext):
    proc = getattr(ctx, "proc", None)
    if proc is not None:
        vad = getattr(proc, "userdata", {}).get("vad")
        if vad is not None:
            return vad
    return silero.VAD.load()


def _normalize_groq_livekit_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if not normalized:
        return normalized

    parsed = urlsplit(normalized)
    path = parsed.path.rstrip("/")
    for suffix in ("/openai/v1", "/v1", "/openai"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break

    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment)).rstrip("/")


class BackendSpeechToText(LiveKitSTT[None]):
    def __init__(self, settings: Settings) -> None:
        super().__init__(
            capabilities=STTCapabilities(
                streaming=False,
                interim_results=False,
                diarization=False,
                aligned_transcript=False,
                offline_recognize=True,
            )
        )
        self._settings = settings
        self._service = SpeechToTextService(settings)

    @property
    def model(self) -> str:
        return "speech-recognition"

    @property
    def provider(self) -> str:
        return "backend"

    async def _recognize_impl(
        self,
        buffer,
        *,
        language=NOT_GIVEN,
        conn_options: APIConnectOptions,
    ) -> SpeechEvent:
        merged_frame = merge_frames(buffer)
        transcript = await self._service.transcribe(merged_frame.to_wav_bytes())
        language_code = language if language is not NOT_GIVEN else self._settings.default_language
        return SpeechEvent(
            type=SpeechEventType.FINAL_TRANSCRIPT,
            request_id=uuid4().hex,
            alternatives=[SpeechData(language=language_code, text=transcript)],
        )


class _EdgeTTSChunkedStream(ChunkedStream):
    def __init__(self, *, tts: "BackendEdgeTTS", input_text: str, conn_options: APIConnectOptions, voice: str) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._voice = voice

    async def _run(self, output_emitter) -> None:
        output_emitter.initialize(
            request_id=uuid4().hex,
            sample_rate=self._tts.sample_rate,
            num_channels=self._tts.num_channels,
            mime_type="audio/pcm",
            stream=False,
        )
        output_emitter.start_segment(segment_id=uuid4().hex)

        temp_path = Path(tempfile.mkstemp(suffix=".mp3")[1])
        try:
            communicator = edge_tts.Communicate(text=self._input_text, voice=self._voice)
            await communicator.save(str(temp_path))

            with av.open(str(temp_path)) as container:
                if len(container.streams.audio) == 0:
                    raise RuntimeError("No audio stream found in synthesized TTS output.")

                audio_stream = container.streams.audio[0]
                resampler = av.AudioResampler(format="s16", layout="mono", rate=self._tts.sample_rate)

                for frame in container.decode(audio_stream):
                    for resampled_frame in resampler.resample(frame):
                        output_emitter.push(resampled_frame.to_ndarray().tobytes())

            output_emitter.flush()
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass


class BackendEdgeTTS(LiveKitTTS[None]):
    def __init__(self, settings: Settings) -> None:
        super().__init__(
            capabilities=TTSCapabilities(streaming=False, aligned_transcript=False),
            sample_rate=24000,
            num_channels=1,
        )
        self._settings = settings
        self._language_router = LanguageRouter(settings)

    @property
    def model(self) -> str:
        return "edge-tts"

    @property
    def provider(self) -> str:
        return "backend"

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> ChunkedStream:
        selected_voice = self._language_router.choose_voice(text).voice
        return _EdgeTTSChunkedStream(
            tts=self,
            input_text=text,
            conn_options=conn_options,
            voice=selected_voice,
        )


async def entrypoint(ctx: JobContext) -> None:
    settings = Settings()
    if not settings.livekit_is_configured:
        raise RuntimeError("Set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET before starting the worker.")
    if not settings.groq_api_key:
        raise RuntimeError("Set GROQ_API_KEY before starting the worker.")

    await ctx.connect()

    llm = openai.LLM(
        base_url=_normalize_groq_livekit_base_url(settings.groq_base_url),
        api_key=settings.groq_api_key,
        model=settings.groq_model,
    )
    stt = BackendSpeechToText(settings)
    tts = BackendEdgeTTS(settings)

    session = AgentSession(
        stt=stt,
        llm=llm,
        tts=tts,
        vad=_get_vad(ctx),
    )

    agent = Agent(instructions=settings.livekit_worker_system_prompt)

    await session.start(agent, room=ctx.room)
    session.say(settings.livekit_worker_greeting, allow_interruptions=True)


def main() -> None:
    worker_http_port = int(os.getenv("LIVEKIT_WORKER_HTTP_PORT", "8083"))
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=_prewarm,
            port=worker_http_port,
        )
    )


if __name__ == "__main__":
    main()