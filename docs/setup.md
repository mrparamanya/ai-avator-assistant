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

The backend reads:

- `CORS_ORIGINS`
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- `GROQ_API_KEY`, `GROQ_MODEL`
- `STT_LANGUAGES`, default `en-US`
- `MAX_MEMORY_MESSAGES`, default `12`
- `ENGLISH_VOICE`, `BANGLA_VOICE`
- `AUDIO_STORAGE_DIR`
