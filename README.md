# AI Avatar Assistant

Greenfield full-stack scaffold for a real-time AI avatar assistant.

The current implementation delivers the Phase 1 voice MVP foundation:

- FastAPI backend with modular LiveKit, STT, LLM, TTS, language routing, and orchestration services.
- React frontend that records microphone audio, sends it to the backend, plays the synthesized reply, and exposes clear conversation states.
- Test coverage for health, token validation, language routing, and orchestration behavior.

## Quick Start

See [docs/setup.md](docs/setup.md) for environment variables and run commands.

## Project Layout

```text
backend/   FastAPI app and AI pipeline services
frontend/  React + Vite browser app
docs/      Setup and architecture notes
```

## Full Voice Run (local)

Follow these steps to run the full voice loop locally (LiveKit + backend + worker + frontend).

1. Copy environment template and edit values:

```powershell
cp .env.example .env
# Edit .env and set GROQ_API_KEY, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
# Optional: set STT_PROVIDER=groq, GROQ_MODEL=llama-3.3-70b-versatile, and GROQ_STT_MODEL=whisper-large-v3
# to keep chat and speech transcription on separate Groq models
```

2. Start the local LiveKit server with the repo compose file:

```powershell
docker compose up -d
```

If you prefer `docker run`, the key format must include a space after the colon:

```powershell
docker run --rm -p 7880:7880 -p 7881:7881 -e LIVEKIT_KEYS="localkey: 0123456789abcdef0123456789abcdef" livekit/livekit-server:latest
```

3. Backend: create venv, install, and run the API server:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

4. In a separate terminal, start the LiveKit worker (joins room and runs assistant pipeline):

```powershell
cd backend
& .\.venv\python.exe -m worker.livekit_worker start
```

Notes:

- Use `LIVEKIT_URL=ws://localhost:7880` for a local server, or `wss://...` for LiveKit Cloud.
- Ensure `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` match your LiveKit instance.
- The local LiveKit server uses `localkey` and a 32-character secret.
- If you access the browser from another machine on the LAN, set `LIVEKIT_NODE_IP` to the host's reachable LAN IP instead of `127.0.0.1`.
- Room-only mode is the default. Set `HTTP_FALLBACK_ENABLED=true` and `VITE_HTTP_FALLBACK_ENABLED=true` only if you intentionally want HTTP fallback.
- In HTTP fallback mode, the frontend also offers a direct push-to-talk capture option that skips VAD/interrupt handling and sends a full voice message to `/voice/respond`.

5. Frontend (in another terminal):

```powershell
cd frontend
npm install
npm.cmd run dev -- --port 5173
```

6. Verify the system:

- Health: `GET http://localhost:8000/health`
- HTTP fallback test (upload a WAV):

```bash
curl -X POST -F "audio=@/path/to/example.wav" -F "session_id=default" http://localhost:8000/voice/respond
```

- LiveKit test: open the frontend, enable LiveKit mode (Connect) and speak — the worker should appear in logs and assistant audio should stream to the room.

## Troubleshooting

- If the worker prints a `registered worker` line with a `wss://` URL, it connected to LiveKit Cloud.
- If you see connection errors, confirm `LIVEKIT_URL` uses `ws://` (local) or `wss://` (cloud) and the server is running.
- If no speech is detected, check the frontend VAD settings and upload a short WAV to `/voice/respond` to isolate STT/LLM/TTS.
- If Groq STT is configured with a chat model by mistake, the backend will fall back to `whisper-large-v3` automatically.
- If LiveKit room audio is unstable, switch to HTTP fallback explicitly and use the direct push-to-talk capture mode to bypass VAD while keeping the voice pipeline available.
