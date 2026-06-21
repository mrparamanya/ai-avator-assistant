from __future__ import annotations

import os
import tempfile
import time
import struct
from pathlib import Path
from types import TracebackType
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import av
import edge_tts
from edge_tts.exceptions import NoAudioReceived

from app.config import Settings
from app.services.language_router import LanguageRouter
from app.services.stt_service import NoSpeechDetectedError, SpeechToTextService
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
from livekit.agents.voice import Agent, AgentSession, room_io
from livekit.plugins import openai, silero
from livekit import rtc
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.DEBUG)

_VAD_SAMPLE_RATE = int(os.getenv("LIVEKIT_VAD_SAMPLE_RATE", "16000"))
_VAD_ACTIVATION_THRESHOLD = float(os.getenv("LIVEKIT_VAD_ACTIVATION_THRESHOLD", "0.12"))
_VAD_MIN_SPEECH_DURATION = float(os.getenv("LIVEKIT_VAD_MIN_SPEECH_DURATION", "0.08"))
_VAD_MIN_SILENCE_DURATION = float(os.getenv("LIVEKIT_VAD_MIN_SILENCE_DURATION", "0.45"))


class _AudioRmsLogger(rtc.FrameProcessor[rtc.AudioFrame]):
    def __init__(self, label: str, log_every_s: float = 1.0) -> None:
        self._label = label
        self._log_every_s = log_every_s
        self._enabled = True
        self._last_log = 0.0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        if not self._enabled:
            return frame

        now = time.monotonic()
        if now - self._last_log < self._log_every_s:
            return frame

        raw = bytes(frame.data)
        if not raw:
            return frame

        sample_count = len(raw) // 2
        if sample_count == 0:
            return frame

        square_sum = 0
        peak_sample = 0
        for (sample,) in struct.iter_unpack("<h", raw[: sample_count * 2]):
            square_sum += sample * sample
            peak_sample = max(peak_sample, abs(sample))

        rms = (square_sum / sample_count) ** 0.5 / 32768
        peak = peak_sample / 32768
        self._last_log = now

        first_samples = struct.unpack("<" + "h" * min(8, sample_count), raw[: min(8, sample_count) * 2])
        has_nonzero = any(s != 0 for s in first_samples)
        logger.info(
            "[WORKER] Audio level %s rms=%.4f peak=%.4f rate=%s duration=%.3f nonzero=%s first8=%s",
            self._label,
            rms,
            peak,
            frame.sample_rate,
            frame.duration,
            has_nonzero,
            list(first_samples),
        )
        return frame

    def _close(self) -> None:
        return

def _prewarm(process) -> None:
    process.userdata["vad"] = silero.VAD.load(
        sample_rate=_VAD_SAMPLE_RATE,
        activation_threshold=_VAD_ACTIVATION_THRESHOLD,
        min_speech_duration=_VAD_MIN_SPEECH_DURATION,
        min_silence_duration=_VAD_MIN_SILENCE_DURATION,
    )


def _get_vad(ctx: JobContext):
    proc = getattr(ctx, "proc", None)
    if proc is not None:
        vad = getattr(proc, "userdata", {}).get("vad")
        if vad is not None:
            return vad
    return silero.VAD.load(
        sample_rate=_VAD_SAMPLE_RATE,
        activation_threshold=_VAD_ACTIVATION_THRESHOLD,
        min_speech_duration=_VAD_MIN_SPEECH_DURATION,
        min_silence_duration=_VAD_MIN_SILENCE_DURATION,
    )


def _normalize_groq_livekit_base_url(base_url: str) -> str:
    """Ensure the Groq base URL ends with /openai/v1 for the OpenAI-compatible plugin."""
    normalized = base_url.strip().rstrip("/")
    if not normalized:
        return normalized

    parsed = urlsplit(normalized)
    path = parsed.path.rstrip("/")
    # Strip any existing suffix variants so we can re-add the canonical one.
    for suffix in ("/openai/v1", "/v1", "/openai"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break

    # The livekit-plugins-openai LLM class wraps the standard OpenAI client,
    # which expects a base_url that already includes /v1.  For Groq the
    # canonical form is https://api.groq.com/openai/v1.
    path = path + "/openai/v1"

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
        language_code = language if language is not NOT_GIVEN else self._settings.default_language

        try:
            transcript = await self._service.transcribe(merged_frame.to_wav_bytes())
        except NoSpeechDetectedError:
            logger.info("[STT] No speech detected in audio buffer — returning empty transcript")
            return SpeechEvent(
                type=SpeechEventType.FINAL_TRANSCRIPT,
                request_id=uuid4().hex,
                alternatives=[SpeechData(language=language_code, text="")],
            )

        frame_samples = getattr(merged_frame, "samples_per_channel", "unknown")
        frame_rate = getattr(merged_frame, "sample_rate", "unknown")
        frame_channels = getattr(merged_frame, "num_channels", "unknown")
        logger.info(
            "[STT] Transcribed (samples=%s, rate=%s, channels=%s): %s",
            frame_samples,
            frame_rate,
            frame_channels,
            transcript[:100],
        )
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

        temp_fd, temp_name = tempfile.mkstemp(suffix=".mp3")
        os.close(temp_fd)
        temp_path = Path(temp_name)
        try:
            text = " ".join((self._input_text or "").split())
            if not text:
                text = "I am listening."

            # Keep payload small to avoid provider-side no-audio responses on long generations.
            max_chars = 700
            if len(text) > max_chars:
                text = text[:max_chars].rsplit(" ", 1)[0].strip() or text[:max_chars]

            voices_to_try: list[str] = []
            for candidate in (self._voice, "en-US-AriaNeural", "en-US-JennyNeural"):
                if candidate and candidate not in voices_to_try:
                    voices_to_try.append(candidate)

            last_exc: Exception | None = None
            synthesized = False
            for voice in voices_to_try:
                try:
                    logger.info("[TTS] Synthesizing with voice=%s text=%s", voice, text[:100])
                    communicator = edge_tts.Communicate(text=text, voice=voice)
                    await communicator.save(str(temp_path))
                    logger.info("[TTS] Saved synthesized audio voice=%s path=%s", voice, temp_path)
                    synthesized = True
                    break
                except NoAudioReceived as exc:
                    last_exc = exc
                    logger.warning("[TTS] No audio received for voice=%s. Trying next fallback voice.", voice)

            if not synthesized:
                logger.error("[TTS] No audio from all fallback voices. Emitting silence and continuing session.")
                silence_samples = int(self._tts.sample_rate * 0.25)
                output_emitter.push(b"\x00\x00" * silence_samples)
                output_emitter.flush()
                return

            pushed_frames = 0
            with av.open(str(temp_path)) as container:
                if len(container.streams.audio) == 0:
                    raise RuntimeError("No audio stream found in synthesized TTS output.")

                audio_stream = container.streams.audio[0]
                resampler = av.AudioResampler(format="s16", layout="mono", rate=self._tts.sample_rate)

                for frame in container.decode(audio_stream):
                    for resampled_frame in resampler.resample(frame):
                        output_emitter.push(resampled_frame.to_ndarray().tobytes())
                        pushed_frames += 1

            logger.info(
                "[TTS] Decoded synthesized audio frames=%s voice=%s sample_rate=%s",
                pushed_frames,
                self._voice,
                self._tts.sample_rate,
            )

            output_emitter.flush()
        except Exception as e:
            logger.exception(
                "[TTS ERROR] Failed to synthesize audio with voice=%s error=%s input=%s",
                self._voice,
                f"{type(e).__name__}: {e}",
                (self._input_text[:100] if self._input_text else "EMPTY"),
            )
            # Keep the voice session alive even when upstream TTS intermittently fails.
            # Emit ~200ms of silence so the stream completes gracefully.
            silence_samples = int(self._tts.sample_rate * 0.2)
            output_emitter.push(b"\x00\x00" * silence_samples)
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
    room_name = getattr(getattr(ctx, "room", None), "name", "unknown")
    logger.info(f"[WORKER] Connected to LiveKit room: {room_name}")

    @ctx.room.on("track_published")
    def _on_track_published(publication, participant) -> None:
        logger.info(
            "[WORKER] Track published kind=%s source=%s participant=%s",
            getattr(publication, "kind", "unknown"),
            getattr(publication, "source", "unknown"),
            getattr(participant, "identity", "unknown"),
        )

    @ctx.room.on("track_subscribed")
    def _on_track_subscribed(track, publication, participant) -> None:
        logger.info(
            "[WORKER] Track subscribed kind=%s source=%s participant=%s muted=%s",
            getattr(track, "kind", "unknown"),
            getattr(publication, "source", "unknown"),
            getattr(participant, "identity", "unknown"),
            getattr(publication, "muted", "unknown"),
        )

    participant = await ctx.wait_for_participant()
    participant_id = getattr(participant, "identity", "unknown")
    logger.info(f"[WORKER] Participant connected: {participant_id}")

    groq_url = _normalize_groq_livekit_base_url(settings.groq_base_url)
    logger.info("[WORKER] Using Groq LLM at base_url=%s model=%s", groq_url, settings.groq_model)

    llm = openai.LLM(
        base_url=groq_url,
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
        user_away_timeout=None,
    )

    agent = Agent(instructions=settings.livekit_worker_system_prompt)

    logger.info("[WORKER] Starting AgentSession...")
    logger.info(
        "[WORKER] session config room=%s participant=%s stt_provider=%s tts_provider=%s groq_model=%s",
        room_name,
        participant_id,
        settings.stt_provider,
        settings.tts_provider,
        settings.groq_model,
    )
    logger.info(
        "[WORKER] vad config sample_rate=%s activation_threshold=%.2f min_speech=%.2f min_silence=%.2f",
        _VAD_SAMPLE_RATE,
        _VAD_ACTIVATION_THRESHOLD,
        _VAD_MIN_SPEECH_DURATION,
        _VAD_MIN_SILENCE_DURATION,
    )
    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            participant_identity=participant_id,
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=_AudioRmsLogger("browser-mic"),
                pre_connect_audio=False,
            ),
        ),
    )
    session.on("user_state_changed", lambda ev: logger.info(
        "[WORKER] User state %s -> %s",
        ev.old_state,
        ev.new_state,
    ))
    session.on("user_input_transcribed", lambda ev: logger.info(
        "[WORKER] Transcript %s: %s",
        "final" if ev.is_final else "partial",
        (ev.transcript or "")[:120],
    ))
    logger.info("[WORKER] AgentSession started successfully")
    logger.info(f"[WORKER] Saying greeting: {settings.livekit_worker_greeting[:50]}...")
    session.say(settings.livekit_worker_greeting, allow_interruptions=True)
    logger.info("[WORKER] Greeting sent, waiting for user input...")


def main() -> None:
    # Use an ephemeral port by default to avoid startup failures when 8083 is already occupied.
    worker_http_port = int(os.getenv("LIVEKIT_WORKER_HTTP_PORT", "0"))
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=_prewarm,
            port=worker_http_port,
        )
    )


if __name__ == "__main__":
    main()
