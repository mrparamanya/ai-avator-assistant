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
