from __future__ import annotations

import json
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse

from app.adapters.connect_codec import ConnectProtocolError, extract_connect_frames
from app.adapters.openai_adapter import (
    aggregate_frames,
    build_chat_request,
    build_sse_done_chunk,
    build_sse_start_chunk,
    iter_sse_delta_chunks,
)
from app.config import Settings, get_settings, CONVERSATION_STATE_FILE
from app.schemas import ChatCompletionRequest
from app.services.conversation_state import ConversationStateStore
from app.services.kimi_client import KimiAPIError, KimiClient

router = APIRouter(prefix="/v1/chat", tags=["chat"])


def get_kimi_client(settings: Settings = Depends(get_settings)) -> KimiClient:
    return KimiClient(settings)


def get_conversation_store() -> ConversationStateStore:
    return ConversationStateStore(CONVERSATION_STATE_FILE)


def resolve_token(settings: Settings) -> str:
    token = settings.default_token
    if not token:
        raise HTTPException(status_code=401, detail="缺少默认环境变量 token，请配置 REFRESH_TOKEN 或 REFRESF_TOKEN")
    return token


def resolve_conversation_id(
    payload: ChatCompletionRequest,
    settings: Settings,
    store: ConversationStateStore,
) -> str | None:
    if payload.reset_conversation:
        return None
    if payload.conversation_id:
        return payload.conversation_id
    if settings.auto_conversation_enabled:
        last_id = store.get_last_conversation_id()
        if last_id:
            return last_id
        if settings.initial_conversation_id:
            return settings.initial_conversation_id
    return None


def persist_conversation_id(
    conversation_id: str | None,
    payload: ChatCompletionRequest,
    settings: Settings,
    store: ConversationStateStore,
) -> None:
    if not settings.auto_conversation_enabled or not conversation_id:
        return
    store.set_last_conversation_id(conversation_id)


def build_sse_error_chunk(message: str) -> bytes:
    payload = {
        "error": {
            "message": message,
            "type": "api_error",
        }
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


@router.post("/completions")
async def create_completion(
    payload: ChatCompletionRequest,
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
    client: KimiClient = Depends(get_kimi_client),
    store: ConversationStateStore = Depends(get_conversation_store),
):
    _ = authorization
    token = resolve_token(settings)
    messages = [message.model_dump() for message in payload.messages]
    resolved_conversation_id = resolve_conversation_id(payload, settings, store)
    try:
        build_chat_request(payload.model, messages, payload.use_search, resolved_conversation_id)
        if payload.stream:
            async def event_stream():
                pending = b""
                created = int(time.time())
                response_id = str(uuid.uuid4())
                yield build_sse_start_chunk(payload.model, response_id, created)
                try:
                    async for chunk in client.stream_completion(payload.model, messages, token, payload.use_search, resolved_conversation_id):
                        pending += chunk
                        frames, pending = extract_connect_frames(pending)
                        sse_delta_chunks, response_id = iter_sse_delta_chunks(payload.model, frames, response_id, created)
                        for sse_chunk in sse_delta_chunks:
                            yield sse_chunk
                    frames, pending = extract_connect_frames(pending)
                    if pending:
                        raise KimiAPIError("Kimi 流响应不完整，存在残缺 Connect frame")
                    sse_delta_chunks, response_id = iter_sse_delta_chunks(payload.model, frames, response_id, created)
                    for sse_chunk in sse_delta_chunks:
                        yield sse_chunk
                    persist_conversation_id(response_id, payload, settings, store)
                    yield build_sse_done_chunk(payload.model, response_id, created)
                    yield b"data: [DONE]\n\n"
                except (ConnectProtocolError, KimiAPIError) as err:
                    yield build_sse_error_chunk(str(err))
            return StreamingResponse(event_stream(), media_type="text/event-stream")
        frames = await client.fetch_completion(payload.model, messages, token, payload.use_search, resolved_conversation_id)
        response = aggregate_frames(payload.model, frames)
        persist_conversation_id(response.get("id"), payload, settings, store)
        return response
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except ConnectProtocolError as err:
        raise HTTPException(status_code=502, detail=str(err)) from err
    except KimiAPIError as err:
        raise HTTPException(status_code=err.status_code, detail=str(err)) from err
