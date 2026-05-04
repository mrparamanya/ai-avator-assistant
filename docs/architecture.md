# Architecture

## Real-Time Voice MVP

The current implementation uses browser VAD to turn short speech segments into reliable backend requests:

```text
Browser microphone + VAD
  -> WAV blob
  -> FastAPI /voice/respond
  -> Google STT with English/Bangla language attempts
  -> Groq LLM with session memory
  -> language router
  -> Edge TTS
  -> MP3 URL
  -> browser playback
```

The frontend automatically submits after speech ends. During assistant playback, microphone VAD can interrupt playback and immediately restart listening.

LiveKit is scaffolded through `/livekit/token`. The browser can add full LiveKit room publishing/subscribing without changing the AI pipeline adapters.

The local real-time implementation starts with a separate LiveKit worker process that joins rooms, runs the assistant pipeline, and publishes assistant audio back into the room.

## Backend Modules

- `config`: environment settings
- `api.routes`: public HTTP API
- `livekit_service`: LiveKit token creation
- `stt_service`: Google Speech Recognition adapter
- `llm_service`: Groq adapter
- `tts_service`: Edge TTS adapter
- `language_router`: Bangla/English voice selection
- `session_store`: in-memory conversation memory and interruption state
- `orchestrator`: STT to memory-aware LLM to TTS pipeline control

## Frontend States

- `idle`: ready to record
- `connecting`: requesting microphone access
- `listening`: capturing audio
- `processing`: backend pipeline is running
- `speaking`: synthesized response is playing
- `error`: user-visible failure state

## Public API

- `GET /health`
- `POST /livekit/token`
- `POST /voice/respond`
- `POST /sessions/{session_id}/interrupt`
- `GET /sessions/{session_id}/memory`
- `DELETE /sessions/{session_id}/memory`

## Next Implementation Steps

- Add LiveKit publishing and subscription in the frontend.
- Add a React Three Fiber avatar component with Ready Player Me `.glb` support.
- Replace amplitude-only mouth movement with viseme or blendshape timing.
