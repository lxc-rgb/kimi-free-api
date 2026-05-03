from __future__ import annotations

import json
from pathlib import Path

from app.services.conversation_state import ConversationStateStore


def test_conversation_state_store_reads_and_writes(tmp_path) -> None:
    state_file = tmp_path / ".conversation_state.json"
    store = ConversationStateStore(state_file)
    assert store.get_last_conversation_id() is None
    store.set_last_conversation_id("chat-1")
    assert store.get_last_conversation_id() == "chat-1"
    assert json.loads(state_file.read_text(encoding="utf-8"))["last_conversation_id"] == "chat-1"


def test_conversation_state_store_clear(tmp_path) -> None:
    state_file = tmp_path / ".conversation_state.json"
    state_file.write_text('{"last_conversation_id":"chat-1"}', encoding="utf-8")
    store = ConversationStateStore(state_file)
    store.clear()
    assert not state_file.exists()


def test_conversation_state_store_handles_invalid_json(tmp_path) -> None:
    state_file = tmp_path / ".conversation_state.json"
    state_file.write_text("not-json", encoding="utf-8")
    store = ConversationStateStore(state_file)
    assert store.get_last_conversation_id() is None
