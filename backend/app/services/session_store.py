from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    active_turn_id: int = 0
    interrupted_turn_id: int = 0
    selected_mode: str = "livekit"


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def start_turn(self, session_id: str) -> int:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            state.active_turn_id += 1
            return state.active_turn_id

    def interrupt(self, session_id: str) -> tuple[bool, int]:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            state.interrupted_turn_id = state.active_turn_id
            return True, state.active_turn_id

    def is_interrupted(self, session_id: str, turn_id: int) -> bool:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            return state.interrupted_turn_id >= turn_id

    def get_messages(self, session_id: str) -> list[dict[str, str]]:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            return list(state.messages)

    def append_turn(self, session_id: str, user_text: str, assistant_text: str, max_messages: int) -> None:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            state.messages.extend(
                [
                    {"role": "user", "content": user_text},
                    {"role": "assistant", "content": assistant_text},
                ]
            )
            state.messages = state.messages[-max_messages:]

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def get_mode(self, session_id: str) -> str:
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            return state.selected_mode

    def set_mode(self, session_id: str, mode: str) -> str:
        if mode not in {"livekit", "http"}:
            raise ValueError("Mode must be either 'livekit' or 'http'")
        with self._lock:
            state = self._sessions.setdefault(session_id, SessionState())
            state.selected_mode = mode
            return state.selected_mode


session_store = SessionStore()
