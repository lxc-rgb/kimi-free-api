from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict


class ChatMessage(BaseModel):
    role: str
    content: Any


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    model: str = "kimi"
    messages: list[ChatMessage]
    stream: bool = False
    use_search: bool = True
    conversation_id: Optional[str] = None
    reset_conversation: bool = False


class TokenCheckRequest(BaseModel):
    token: str


class ModelCard(BaseModel):
    id: str
    object: Literal["model"] = "model"
    owned_by: str = "kimi-free-api"


class ModelsResponse(BaseModel):
    data: list[ModelCard]


class ErrorResponse(BaseModel):
    detail: str
