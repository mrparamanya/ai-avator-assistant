# Local LiveKit Integration

## Goal

Run the avatar assistant with a self-hosted LiveKit server so the browser publishes microphone audio into a room, a separate worker processes the conversation, and assistant audio is streamed back to the room.

## Current Shape

- `POST /livekit/token` already issues room tokens for a configured LiveKit server.
- `backend/worker/livekit_worker.py` is the assistant worker entrypoint.
- `frontend/src/main.jsx` can connect to a room, publish the local mic track, and play remote assistant audio.
- The existing `/voice/respond` HTTP upload path remains as a fallback while the room flow is stabilized.

## Local Runtime Order

1. Start the LiveKit server locally.
2. Start the FastAPI backend.
3. Start the LiveKit worker.
4. Start the frontend.
5. Connect from the browser and join the same room as the worker.

## Environment Variables

- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`
- `GROQ_API_KEY`
- `GROQ_MODEL`
- `GROQ_BASE_URL`
- `LIVEKIT_WORKER_GREETING`
- `LIVEKIT_WORKER_SYSTEM_PROMPT`

## What Still Uses HTTP

- Health checks.
- Token generation.
- The existing upload-based voice fallback.

## What Uses LiveKit

- Room join and authentication.
- Local microphone publishing.
- Assistant audio playback in the browser.
- Real-time interruption through the worker and browser audio handling.
