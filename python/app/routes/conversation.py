from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings, CONVERSATION_STATE_FILE
from app.services.conversation_state import ConversationStateStore

router = APIRouter(prefix="/conversation", tags=["conversation"])


def get_conversation_store() -> ConversationStateStore:
    return ConversationStateStore(CONVERSATION_STATE_FILE)


@router.get("/current")
async def get_current_conversation(
    settings: Settings = Depends(get_settings),
    store: ConversationStateStore = Depends(get_conversation_store),
) -> dict[str, str | None | bool]:
    current = store.get_last_conversation_id()
    if current:
        return {
            "conversation_id": current,
            "source": "state_file",
            "auto_conversation_enabled": settings.auto_conversation_enabled,
        }
    if settings.initial_conversation_id:
        return {
            "conversation_id": settings.initial_conversation_id,
            "source": "initial_conversation_id",
            "auto_conversation_enabled": settings.auto_conversation_enabled,
        }
    return {
        "conversation_id": None,
        "source": "none",
        "auto_conversation_enabled": settings.auto_conversation_enabled,
    }


@router.post("/reset")
async def reset_conversation(
    store: ConversationStateStore = Depends(get_conversation_store),
) -> dict[str, bool]:
    store.clear()
    return {"ok": True}
