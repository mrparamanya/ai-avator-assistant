from __future__ import annotations

import asyncio
import logging
import struct
import time

from app.config import Settings
from livekit import agents, rtc
from livekit.agents import AgentServer


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


server = AgentServer()


def _frame_levels(frame: rtc.AudioFrame) -> tuple[float, float]:
    raw = bytes(frame.data)
    sample_count = len(raw) // 2
    if sample_count == 0:
        return 0.0, 0.0

    square_sum = 0
    peak_sample = 0
    for (sample,) in struct.iter_unpack("<h", raw[: sample_count * 2]):
        square_sum += sample * sample
        peak_sample = max(peak_sample, abs(sample))

    return (square_sum / sample_count) ** 0.5 / 32768, peak_sample / 32768


async def _read_audio_track(track: rtc.Track, participant_identity: str, track_sid: str) -> None:
    stream = rtc.AudioStream.from_track(
        track=track,
        sample_rate=48000,
        num_channels=1,
        frame_size_ms=50,
    )
    last_log = 0.0
    frame_count = 0
    nonzero_count = 0

    logger.info(
        "[PROBE] reading audio participant=%s track_sid=%s",
        participant_identity,
        track_sid,
    )

    try:
        async for event in stream:
            frame_count += 1
            rms, peak = _frame_levels(event.frame)
            if rms > 0.001 or peak > 0.005:
                nonzero_count += 1

            now = time.monotonic()
            if now - last_log >= 1.0:
                last_log = now
                logger.info(
                    "[PROBE] audio participant=%s track_sid=%s frames=%s nonzero_frames=%s rms=%.4f peak=%.4f rate=%s duration=%.3f",
                    participant_identity,
                    track_sid,
                    frame_count,
                    nonzero_count,
                    rms,
                    peak,
                    event.frame.sample_rate,
                    event.frame.duration,
                )
    finally:
        await stream.aclose()


@server.rtc_session(agent_name="")
async def audio_probe(ctx: agents.JobContext) -> None:
    settings = Settings()
    if not settings.livekit_is_configured:
        raise RuntimeError("Set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET before starting the probe worker.")

    tasks: set[asyncio.Task[None]] = set()
    seen_tracks: set[str] = set()

    def start_probe(track: rtc.Track, publication, participant) -> None:
        track_sid = getattr(publication, "sid", "") or getattr(track, "sid", "")
        kind_name = rtc.TrackKind.Name(getattr(track, "kind", 0))
        source_name = rtc.TrackSource.Name(getattr(publication, "source", 0))
        participant_identity = getattr(participant, "identity", "unknown")

        logger.info(
            "[PROBE] track subscribed participant=%s kind=%s source=%s track_sid=%s muted=%s",
            participant_identity,
            kind_name,
            source_name,
            track_sid,
            getattr(publication, "muted", "unknown"),
        )

        if kind_name != "KIND_AUDIO" or track_sid in seen_tracks:
            return

        seen_tracks.add(track_sid)
        task = asyncio.create_task(_read_audio_track(track, participant_identity, track_sid))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @ctx.room.on("track_subscribed")
    def _on_track_subscribed(track, publication, participant) -> None:
        start_probe(track, publication, participant)

    @ctx.room.on("track_published")
    def _on_track_published(publication, participant) -> None:
        logger.info(
            "[PROBE] track published participant=%s kind=%s source=%s track_sid=%s muted=%s",
            getattr(participant, "identity", "unknown"),
            rtc.TrackKind.Name(getattr(publication, "kind", 0)),
            rtc.TrackSource.Name(getattr(publication, "source", 0)),
            getattr(publication, "sid", ""),
            getattr(publication, "muted", "unknown"),
        )

    await ctx.connect()
    logger.info("[PROBE] connected room=%s", ctx.room.name)

    participant = await ctx.wait_for_participant()
    logger.info("[PROBE] participant ready identity=%s kind=%s", participant.identity, participant.kind)

    for publication in participant.track_publications.values():
        if publication.track:
            start_probe(publication.track, publication, participant)

    try:
        await asyncio.Event().wait()
    finally:
        for task in list(tasks):
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    agents.cli.run_app(server)
