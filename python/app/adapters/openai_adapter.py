from __future__ import annotations

import json
import time
import uuid
from typing import Any, Iterable, Optional

DEFAULT_MODEL = "kimi"


def build_tools(use_search: bool) -> list[dict[str, Any]]:
    if not use_search:
        return []
    return [{"type": "TOOL_TYPE_SEARCH", "search": {}}]


def extract_text_content(content: Any) -> Optional[str]:
    if isinstance(content, str):
        text = content.strip()
        return text or None
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "text":
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    if not parts:
        return None
    return "\n".join(parts)


def get_latest_user_text(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        content = extract_text_content(message.get("content"))
        if content:
            return content
    raise ValueError("缺少有效的用户文本消息")


def build_chat_request(model: str, messages: list[dict[str, Any]], use_search: bool, conversation_id: Optional[str]) -> dict[str, Any]:
    content = get_latest_user_text(messages)
    payload: dict[str, Any] = {
        "scenario": "SCENARIO_K2D5",
        "tools": build_tools(use_search),
        "message": {
            "role": "user",
            "blocks": [{"message_id": "", "text": {"content": content}}],
            "scenario": "SCENARIO_K2D5",
        },
        "options": {"thinking": False},
    }
    if conversation_id:
        payload["chatId"] = conversation_id
    if model and len(model) == 20 and model.isalnum() and model.lower() == model:
        payload["kimiplusId"] = model
    return payload


def parse_patch_event(patch: dict[str, Any]) -> tuple[Optional[str], Optional[tuple[str, str]]]:
    chat_id = patch.get("chat", {}).get("id")
    content = patch.get("block", {}).get("text", {}).get("content")
    if patch.get("op") == "set" and patch.get("mask") == "block.text" and isinstance(content, str) and content:
        return chat_id, ("set", content)
    if patch.get("op") == "append" and patch.get("mask") == "block.text.content" and isinstance(content, str) and content:
        return chat_id, ("append", content)
    return chat_id, None


def aggregate_frames(model: str, frames: Iterable[bytes]) -> dict[str, Any]:
    response_id = str(uuid.uuid4())
    content = ""
    for frame in frames:
        try:
            patch = json.loads(frame.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        chat_id, event = parse_patch_event(patch)
        if chat_id:
            response_id = chat_id
        if not event:
            continue
        mode, text = event
        content = text if mode == "set" else f"{content}{text}"
    return {
        "id": response_id,
        "model": model or DEFAULT_MODEL,
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        "created": int(time.time()),
    }


def build_sse_start_chunk(model: str, response_id: str, created: int) -> bytes:
    payload = {
        "id": response_id,
        "model": model or DEFAULT_MODEL,
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
        "created": created,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


def build_sse_delta_chunk(model: str, response_id: str, created: int, text: str) -> bytes:
    payload = {
        "id": response_id,
        "model": model or DEFAULT_MODEL,
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
        "created": created,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


def build_sse_done_chunk(model: str, response_id: str, created: int) -> bytes:
    payload = {
        "id": response_id,
        "model": model or DEFAULT_MODEL,
        "object": "chat.completion.chunk",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        "created": created,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


def iter_sse_delta_chunks(model: str, frames: Iterable[bytes], response_id: str, created: int) -> tuple[list[bytes], str]:
    chunks: list[bytes] = []
    current_response_id = response_id
    for frame in frames:
        try:
            patch = json.loads(frame.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        chat_id, event = parse_patch_event(patch)
        if chat_id:
            current_response_id = chat_id
        if not event:
            continue
        _, text = event
        chunks.append(build_sse_delta_chunk(model, current_response_id, created, text))
    return chunks, current_response_id
