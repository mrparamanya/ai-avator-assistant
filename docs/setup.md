# Setup

## Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Required for the full voice loop:

- `GROQ_API_KEY`
- Internet access for Google Speech Recognition and Edge TTS

Required for LiveKit room tokens:

- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`
- `HTTP_FALLBACK_ENABLED` (`false` by default; set to `true` only if you want HTTP fallback)

Local LiveKit worker and room flow:

1. Start a self-hosted LiveKit server on `localhost`.
2. Start the FastAPI backend so `/livekit/token` is available.
3. Start the LiveKit worker in a separate terminal.
4. Start the frontend and join the room from the browser.

Example local LiveKit server:

```powershell
docker run --rm -p 7880:7880 -p 7881:7881 -e LIVEKIT_KEYS="localkey: 0123456789abcdef0123456789abcdef" livekit/livekit-server:latest
```

Set `LIVEKIT_URL=ws://localhost:7880` in your backend `.env` before starting the worker.

Or use the repo compose file from the project root:

```powershell
docker compose up -d
```

Important: `LIVEKIT_KEYS` must include a space after the colon and use a secret that is at least 32 characters long.
For local-only testing, `LIVEKIT_NODE_IP=127.0.0.1` is fine. If the browser is on another machine, set `LIVEKIT_NODE_IP` to the host's LAN IP so LiveKit advertises a reachable ICE candidate.

Required for the local LiveKit worker:

- `GROQ_BASE_URL`, default `https://api.groq.com/openai/v1`
- `GROQ_API_KEY`
- `GROQ_MODEL`
- `LIVEKIT_WORKER_GREETING`
- `LIVEKIT_WORKER_SYSTEM_PROMPT`

Run the worker from `backend/` in a separate terminal:

```powershell
python -m worker.livekit_worker start
```

## Frontend

```powershell
cd frontend
npm install
npm.cmd run dev -- --port 5173
```

Open `http://localhost:5173`.

## Environment

Copy `.env.example` to `.env` at the repo root or inside `backend/`, then restart `uvicorn`.

The frontend reads:

- `VITE_API_BASE_URL`, default `http://localhost:8000`
- When using Vite dev, blank `VITE_API_BASE_URL` uses the `/api` proxy to backend port `8000`
- `VITE_LIVEKIT_URL`, reserved for the LiveKit room UI
- `VITE_HTTP_FALLBACK_ENABLED`, default `false`; set to `true` only if you want HTTP fallback in the browser

The backend reads:

- `CORS_ORIGINS`
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `GROQ_API_KEY`, `GROQ_MODEL`
- `STT_LANGUAGES`, default `en-US`
- `MAX_MEMORY_MESSAGES`, default `12`
- `ENGLISH_VOICE`, `BANGLA_VOICE`
- `AUDIO_STORAGE_DIR`
