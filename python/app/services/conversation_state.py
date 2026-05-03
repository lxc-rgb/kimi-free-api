from __future__ import annotations

import json
from pathlib import Path
from threading import Lock
from typing import Optional


class ConversationStateStore:
    def __init__(self, state_file: Path) -> None:
        self._state_file = state_file
        self._lock = Lock()

    def get_last_conversation_id(self) -> Optional[str]:
        state = self._read_state()
        value = state.get("last_conversation_id")
        return value if isinstance(value, str) and value.strip() else None

    def set_last_conversation_id(self, conversation_id: str) -> None:
        if not isinstance(conversation_id, str) or not conversation_id.strip():
            return
        with self._lock:
            self._write_state({"last_conversation_id": conversation_id.strip()})

    def clear(self) -> None:
        with self._lock:
            if self._state_file.exists():
                self._state_file.unlink()

    def _read_state(self) -> dict:
        with self._lock:
            if not self._state_file.exists():
                return {}
            try:
                return json.loads(self._state_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}

    def _write_state(self, state: dict) -> None:
        self._state_file.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
