from __future__ import annotations

import json

import pytest

from app.adapters.connect_codec import encode_connect_body
from app.adapters.openai_adapter import (
    aggregate_frames,
    build_chat_request,
    build_sse_done_chunk,
    build_sse_start_chunk,
    extract_text_content,
    iter_sse_delta_chunks,
)


def test_extract_text_content_returns_plain_string() -> None:
    assert extract_text_content(" hello ") == "hello"


def test_extract_text_content_extracts_text_from_content_array() -> None:
    content = [
        {"type": "text", "text": "第一段"},
        {"type": "image_url", "image_url": {"url": "https://example.com/test.png"}},
        {"type": "text", "text": "第二段"},
    ]
    assert extract_text_content(content) == "第一段\n第二段"


def test_build_chat_request_maps_conversation_and_search() -> None:
    payload = build_chat_request(
        "abcdefghijklmnopqrst",
        [{"role": "user", "content": " hello "}],
        True,
        "conv-1",
    )
    assert payload["chatId"] == "conv-1"
    assert payload["kimiplusId"] == "abcdefghijklmnopqrst"
    assert payload["tools"] == [{"type": "TOOL_TYPE_SEARCH", "search": {}}]
    assert payload["message"]["blocks"][0]["text"]["content"] == "hello"


def test_build_chat_request_extracts_text_from_multimodal_content() -> None:
    payload = build_chat_request(
        "kimi",
        [{"role": "user", "content": [{"type": "text", "text": "hi"}, {"type": "image_url", "image_url": {"url": "https://example.com/x.png"}}]}],
        True,
        None,
    )
    assert payload["message"]["blocks"][0]["text"]["content"] == "hi"


def test_build_chat_request_rejects_multimodal_content_without_text() -> None:
    with pytest.raises(ValueError, match="缺少有效的用户文本消息"):
        build_chat_request("kimi", [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.com/x.png"}}]}], True, None)


def test_aggregate_frames_builds_openai_completion() -> None:
    frames = [
        encode_connect_body({"chat": {"id": "chat-1"}, "op": "set", "mask": "block.text", "block": {"text": {"content": "你好"}}})[5:],
        encode_connect_body({"op": "append", "mask": "block.text.content", "block": {"text": {"content": "，世界"}}})[5:],
    ]
    response = aggregate_frames("kimi", frames)
    assert response["id"] == "chat-1"
    assert response["choices"][0]["message"]["content"] == "你好，世界"


def test_aggregate_frames_ignores_invalid_json_frame() -> None:
    response = aggregate_frames("kimi", [b"not-json"])
    assert response["choices"][0]["message"]["content"] == ""


def test_sse_helpers_output_done_marker() -> None:
    created = 123456
    response_id = "chat-1"
    start = build_sse_start_chunk("kimi", response_id, created)
    frames = [encode_connect_body({"chat": {"id": response_id}, "op": "append", "mask": "block.text.content", "block": {"text": {"content": "Hi"}}})[5:]]
    delta_chunks, current_response_id = iter_sse_delta_chunks("kimi", frames, response_id, created)
    done = build_sse_done_chunk("kimi", current_response_id, created)
    assert start.startswith(b"data: ")
    assert done.startswith(b"data: ")
    payload = json.loads(delta_chunks[0].decode("utf-8").removeprefix("data: ").strip())
    assert payload["choices"][0]["delta"]["content"] == "Hi"


def test_iter_sse_delta_chunks_updates_response_id() -> None:
    created = 123456
    frames = [encode_connect_body({"chat": {"id": "chat-2"}, "op": "append", "mask": "block.text.content", "block": {"text": {"content": "Hello"}}})[5:]]
    _, response_id = iter_sse_delta_chunks("kimi", frames, "chat-1", created)
    assert response_id == "chat-2"
