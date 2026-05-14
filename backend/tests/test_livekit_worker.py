from __future__ import annotations

from pathlib import Path

import pytest

import worker.livekit_worker as livekit_worker
from app.config import Settings
from worker.livekit_worker import _normalize_groq_livekit_base_url


def test_livekit_worker_strips_openai_v1_suffix_from_groq_url():
    assert _normalize_groq_livekit_base_url("https://api.groq.com/openai/v1") == "https://api.groq.com/openai/v1"


def test_livekit_worker_keeps_plain_groq_host_unchanged():
    assert _normalize_groq_livekit_base_url("https://api.groq.com") == "https://api.groq.com/openai/v1"


@pytest.mark.asyncio
async def test_non_streaming_tts_does_not_call_start_segment(monkeypatch):
    class FakeCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            self.text = text
            self.voice = voice

        async def save(self, path: str) -> None:
            Path(path).write_bytes(b"fake")

    class FakeContainer:
        def __init__(self) -> None:
            self.streams = type("Streams", (), {"audio": [object()]})()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def decode(self, _audio_stream):
            return []

    class FakeEmitter:
        def __init__(self) -> None:
            self.initialized = False
            self.flushed = False

        def initialize(self, **kwargs) -> None:
            self.initialized = True
            assert kwargs["stream"] is False

        def start_segment(self, **_kwargs) -> None:
            raise AssertionError("start_segment must not be called for stream=False")

        def push(self, _data: bytes) -> None:
            return None

        def flush(self) -> None:
            self.flushed = True

    monkeypatch.setattr(livekit_worker.edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(livekit_worker.av, "open", lambda _path: FakeContainer())

    tts = livekit_worker.BackendEdgeTTS(Settings())
    stream = tts.synthesize("hello")
    emitter = FakeEmitter()

    await stream._run(emitter)

    assert emitter.initialized is True
    assert emitter.flushed is True


@pytest.mark.asyncio
async def test_non_streaming_tts_closes_temp_file_before_edge_tts_save(monkeypatch):
    closed_fds: list[int] = []

    class FakeCommunicate:
        def __init__(self, text: str, voice: str) -> None:
            self.text = text
            self.voice = voice

        async def save(self, path: str) -> None:
            Path(path).write_bytes(b"fake")

    class FakeContainer:
        def __init__(self) -> None:
            self.streams = type("Streams", (), {"audio": [object()]})()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def decode(self, _audio_stream):
            return []

    class FakeEmitter:
        def initialize(self, **_kwargs) -> None:
            return None

        def push(self, _data: bytes) -> None:
            return None

        def flush(self) -> None:
            return None

    monkeypatch.setattr(livekit_worker.edge_tts, "Communicate", FakeCommunicate)
    monkeypatch.setattr(livekit_worker.av, "open", lambda _path: FakeContainer())
    monkeypatch.setattr(livekit_worker.tempfile, "mkstemp", lambda suffix="": (77, str(Path("temp-test.mp3"))))
    monkeypatch.setattr(livekit_worker.os, "close", lambda fd: closed_fds.append(fd))

    tts = livekit_worker.BackendEdgeTTS(Settings())
    stream = tts.synthesize("hello")
    emitter = FakeEmitter()

    await stream._run(emitter)

    assert closed_fds == [77]
