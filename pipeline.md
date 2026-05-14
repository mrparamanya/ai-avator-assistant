# End-to-End Workflow

This document describes the full voice pipeline from browser input to assistant output.

## 1. Workflow Goal

The assistant has one shared AI core and two delivery modes:

1. HTTP fallback for simple request/response voice turns.
2. Local LiveKit for real-time room-based audio streaming.

Both modes use the same control chain:

- microphone capture
- speech detection
- speech-to-text
- memory-aware LLM response generation
- language-aware voice selection
- text-to-speech synthesis
- interruption handling

## 2. Main Request Lifecycle

```text
Browser microphone
  -> frontend VAD / session state
  -> route selection
  -> HTTP fallback OR LiveKit room flow
  -> backend AI pipeline
  -> assistant audio response
  -> browser playback
```

The browser decides how to send audio based on the active voice mode:

- If LiveKit is configured and the room flow is available, audio is published to a room.
- If you explicitly switch to HTTP fallback, the browser uses the upload-based HTTP path.

### Main Flow Diagram

```mermaid
flowchart LR
  U[User speaks] --> F[Browser / Frontend]

  F --> R{Route selection}

  R -->|HTTP fallback| H1[AudioWorklet + VAD]
  H1 --> H2[WAV blob]
  H2 --> H3[POST /voice/respond]

  R -->|LiveKit room| L1[Request token from /livekit/token]
  L1 --> L2[Join LiveKit room]
  L2 --> L3[Publish microphone track]
  L3 --> LK[(LiveKit Room)]
  LK --> W[Backend worker joins room]
  W --> W1[Receive user audio]

  H3 --> O[Orchestrator / shared AI core]
  W1 --> O

  O --> S[STT]
  S --> T[Transcript]
  T --> M[LLM + session memory]
  M --> V[Language router]
  V --> X[TTS]
  X --> A[Assistant audio]

  A -->|HTTP fallback| P[Return /audio/<file>.mp3]
  P --> B[Browser plays audio]

  A -->|LiveKit room| LK2[Publish assistant audio back to room]
  LK2 --> B2[Browser subscribes]
  B2 --> B

  B --> I[Interrupt / new speech]
  I --> F

  style LK fill:#eef6ff,stroke:#4a78c2,stroke-width:2px
  style W fill:#fff4e6,stroke:#d98b2b,stroke-width:2px
  style O fill:#eefcef,stroke:#2f8f4e,stroke-width:2px
```

## 3. Full Workflow Stages

### Stage 1: Session setup

1. The browser creates a session id for the conversation.
2. The frontend prepares microphone access and the local VAD monitor.
3. The backend exposes `/health` so the UI can verify whether the voice stack is ready.
4. If LiveKit is enabled, the frontend requests a room token from `/livekit/token`.

### Stage 2: Audio capture

1. The browser captures microphone input.
2. Audio is monitored with VAD so the UI can detect speech start and speech end.
3. The frontend stores local speech buffers until the utterance is complete.
4. If the user interrupts playback, the frontend can stop the current response and return to listening.

### Stage 3: Routing decision

1. The app chooses HTTP fallback when the room flow is not being used.
2. The app chooses LiveKit when real-time room participation is required.
3. Both paths eventually reach the same semantic assistant behavior.

## 4. HTTP Fallback Pipeline

This is the simplest and most deterministic path.

```text
Browser microphone
  -> AudioWorklet PCM capture
  -> frontend VAD decides end of speech
  -> WAV blob
  -> POST /voice/respond
  -> backend Orchestrator
  -> STT
  -> LLM
  -> Language Router
  -> TTS
  -> MP3 saved under backend/storage/audio
  -> browser playback
```

### HTTP step-by-step

1. User starts speaking in the browser.
2. The AudioWorklet captures PCM audio.
3. Frontend VAD decides when the utterance is complete.
4. The frontend uploads the WAV payload to `/voice/respond` with the session id.
5. `backend/app/api/routes.py` validates the upload and creates an `Orchestrator`.
6. `Orchestrator.respond()` starts a new turn in `SessionStore`.
7. `SpeechToTextService` transcribes the audio.
8. `LLMService` generates a memory-aware response using prior messages.
9. `LanguageRouter` picks the voice based on the generated response or the transcript.
10. `TextToSpeechService` synthesizes assistant audio.
11. The audio file is written to `backend/storage/audio` and returned as `/audio/<file>.mp3`.
12. The browser plays the returned audio.

### HTTP interruption behavior

1. If the user speaks again during playback, the frontend can stop playback immediately.
2. The frontend can call `/sessions/{session_id}/interrupt`.
3. `SessionStore` marks the active turn as interrupted.
4. The orchestrator checks interruption state before applying stale results.

## 5. LiveKit Real-Time Pipeline

This is the room-based path for local real-time voice.

```text
Browser microphone
  -> LiveKit room publish
  -> token from POST /livekit/token
  -> backend worker joins room
  -> worker receives user audio
  -> backend STT wrapper
  -> Groq LLM
  -> backend language routing
  -> Edge TTS wrapper
  -> assistant audio published back to room
  -> browser subscribes and plays audio
```

### LiveKit step-by-step

1. The browser requests a room token from `/livekit/token`.
2. `LiveKitService` signs the token with `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET`.
3. The browser joins the room with `livekit-client`.
4. The browser publishes the microphone track into the room.
5. `python -m worker.livekit_worker start` joins the same room as a separate process.
6. The worker listens for user audio and runs the assistant pipeline.
7. The worker uses the backend STT adapter, Groq LLM, language routing, and Edge TTS wrapper.
8. Assistant audio is published back into the room.
9. The browser subscribes to the assistant track and plays it.
10. The VAD and playback logic allow the user to interrupt naturally by speaking again.

## 6. Core Backend Control Flow

The main backend control point is `backend/app/services/orchestrator.py`.

1. `start_turn()` creates a new turn id for the session.
2. STT transcribes the audio.
3. The session is checked for interruption.
4. Existing conversation memory is loaded.
5. The LLM generates the response.
6. The session is checked again for interruption.
7. The language router chooses the final voice.
8. TTS synthesizes the response audio.
9. The session history is updated with user and assistant messages.
10. A `VoiceResponse` object is returned to the caller.

If there is no speech, the pipeline returns an interrupted-style response instead of raising a user-facing failure.

## 7. Supporting Components

- `backend/app/api/routes.py`
  - `GET /health`
  - `POST /livekit/token`
  - `POST /voice/respond`
  - `POST /sessions/{session_id}/interrupt`
  - `GET /sessions/{session_id}/memory`
  - `DELETE /sessions/{session_id}/memory`
- `backend/app/services/orchestrator.py`
  - central STT -> LLM -> TTS pipeline controller
- `backend/app/services/session_store.py`
  - message memory and interruption state
- `backend/app/services/language_router.py`
  - Bangla / English voice selection
- `backend/app/services/livekit_service.py`
  - LiveKit token signing
- `backend/worker/livekit_worker.py`
  - room-based real-time assistant worker
- `frontend/src/main.jsx`
  - microphone capture, VAD, HTTP fallback, and LiveKit room join/playback

## 8. Runtime Order

Start services in this order for local development:

```text
1. LiveKit server
2. FastAPI backend
3. LiveKit worker
4. Frontend
```

Example local LiveKit server:

```powershell
docker run --rm -p 7880:7880 -p 7881:7881 -e LIVEKIT_KEYS="localkey: 0123456789abcdef0123456789abcdef" livekit/livekit-server:latest
```

Worker start command:

```powershell
cd backend
& .\venv\python.exe -m worker.livekit_worker start
```

## 9. Failure and Fallback Rules

1. If LiveKit is not configured, the app should use the HTTP fallback path.
2. If STT fails, the backend should return a user-visible pipeline error.
3. If no speech is detected, the turn is treated as interrupted or empty.
4. If the user interrupts playback, the current turn should not overwrite newer speech.
5. If the backend session is cleared, the next turn starts with empty memory.

## 10. Summary

The full voice flow is:

1. Capture speech in the browser.
2. Decide whether to use HTTP or LiveKit.
3. Run the shared AI pipeline.
4. Select the proper language and voice.
5. Return or stream assistant audio back to the browser.
6. Allow interruption and session memory to keep the conversation responsive.
