from __future__ import annotations

from fastapi.testclient import TestClient

from app.adapters.connect_codec import encode_connect_body
from app.config import get_settings
from app.main import app
from app.routes.chat import get_conversation_store, get_kimi_client as get_chat_kimi_client
from app.routes.conversation import get_conversation_store as get_conversation_management_store
from app.routes.token import get_kimi_client as get_token_kimi_client
from app.services.kimi_client import KimiAPIError


class FakeKimiClient:
    def __init__(self, *, stream_chunks=None, completion_frames=None, live=True, completion_error=None, stream_error=None):
        self.stream_chunks = stream_chunks or [
            encode_connect_body({"chat": {"id": "chat-1"}, "op": "append", "mask": "block.text.content", "block": {"text": {"content": "Hi"}}})
        ]
        self.completion_frames = completion_frames or [
            '{"chat":{"id":"chat-1"},"op":"set","mask":"block.text","block":{"text":{"content":"你好"}}}'.encode("utf-8"),
            '{"op":"append","mask":"block.text.content","block":{"text":{"content":"，Python"}}}'.encode("utf-8"),
        ]
        self.live = live
        self.completion_error = completion_error
        self.stream_error = stream_error
        self.last_call = None

    async def get_token_live_status(self, token: str) -> bool:
        return self.live and token == "good-token"

    async def fetch_completion(self, model, messages, token, use_search, conversation_id):
        self.last_call = {
            "model": model,
            "messages": messages,
            "token": token,
            "use_search": use_search,
            "conversation_id": conversation_id,
        }
        if self.completion_error:
            raise self.completion_error
        return self.completion_frames

    async def stream_completion(self, model, messages, token, use_search, conversation_id):
        self.last_call = {
            "model": model,
            "messages": messages,
            "token": token,
            "use_search": use_search,
            "conversation_id": conversation_id,
        }
        for chunk in self.stream_chunks:
            yield chunk
        if self.stream_error:
            raise self.stream_error


class FakeConversationStore:
    def __init__(self, last_conversation_id: str | None = None):
        self.last_conversation_id = last_conversation_id
        self.saved_conversation_id = None
        self.clear_called = False

    def get_last_conversation_id(self):
        return self.last_conversation_id

    def set_last_conversation_id(self, conversation_id: str):
        self.saved_conversation_id = conversation_id
        self.last_conversation_id = conversation_id

    def clear(self):
        self.clear_called = True
        self.last_conversation_id = None


fake_client = FakeKimiClient()
fake_store = FakeConversationStore()
app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
app.dependency_overrides[get_token_kimi_client] = lambda: fake_client
app.dependency_overrides[get_conversation_store] = lambda: fake_store
app.dependency_overrides[get_conversation_management_store] = lambda: fake_store
client = TestClient(app)


def test_models_route() -> None:
    response = client.get("/v1/models")
    assert response.status_code == 200
    assert response.json()["data"][0]["id"] == "moonshot-v1"


def test_token_check_route() -> None:
    response = client.post("/token/check", json={"token": "good-token"})
    assert response.status_code == 200
    assert response.json() == {"live": True}


def test_get_current_conversation_from_state_file() -> None:
    settings = get_settings()
    original_initial = settings.initial_conversation_id
    original_auto = settings.auto_conversation_enabled
    settings.initial_conversation_id = None
    settings.auto_conversation_enabled = True
    fake_store.last_conversation_id = "chat-1"
    try:
        response = client.get("/conversation/current")
    finally:
        settings.initial_conversation_id = original_initial
        settings.auto_conversation_enabled = original_auto
    assert response.status_code == 200
    assert response.json() == {
        "conversation_id": "chat-1",
        "source": "state_file",
        "auto_conversation_enabled": True,
    }


def test_get_current_conversation_from_initial_conversation_id() -> None:
    settings = get_settings()
    original_initial = settings.initial_conversation_id
    original_auto = settings.auto_conversation_enabled
    settings.initial_conversation_id = "seed-conv"
    settings.auto_conversation_enabled = True
    fake_store.last_conversation_id = None
    try:
        response = client.get("/conversation/current")
    finally:
        settings.initial_conversation_id = original_initial
        settings.auto_conversation_enabled = original_auto
    assert response.status_code == 200
    assert response.json() == {
        "conversation_id": "seed-conv",
        "source": "initial_conversation_id",
        "auto_conversation_enabled": True,
    }


def test_get_current_conversation_returns_none_when_no_state() -> None:
    settings = get_settings()
    original_initial = settings.initial_conversation_id
    original_auto = settings.auto_conversation_enabled
    settings.initial_conversation_id = None
    settings.auto_conversation_enabled = False
    fake_store.last_conversation_id = None
    try:
        response = client.get("/conversation/current")
    finally:
        settings.initial_conversation_id = original_initial
        settings.auto_conversation_enabled = original_auto
    assert response.status_code == 200
    assert response.json() == {
        "conversation_id": None,
        "source": "none",
        "auto_conversation_enabled": False,
    }


def test_reset_conversation_endpoint() -> None:
    fake_store.last_conversation_id = "chat-1"
    fake_store.clear_called = False
    response = client.post("/conversation/reset")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert fake_store.clear_called is True
    assert fake_store.last_conversation_id is None


def test_chat_completion_route_uses_default_env_token() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    fake_store.last_conversation_id = None
    fake_store.saved_conversation_id = None
    try:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False, "use_search": False, "conversation_id": "conv-1"},
        )
    finally:
        settings.default_token = original
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "chat-1"
    assert data["choices"][0]["message"]["content"] == "你好，Python"
    assert fake_client.last_call["token"] == "env-default-token"
    assert fake_client.last_call["use_search"] is False
    assert fake_client.last_call["conversation_id"] == "conv-1"
    assert fake_store.saved_conversation_id == "chat-1"


def test_chat_completion_uses_last_conversation_id_when_not_provided() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    fake_store.last_conversation_id = "last-conv"
    try:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False},
        )
    finally:
        settings.default_token = original
    assert response.status_code == 200
    assert fake_client.last_call["conversation_id"] == "last-conv"


def test_chat_completion_uses_initial_conversation_id_when_no_history() -> None:
    settings = get_settings()
    original_token = settings.default_token
    original_initial = settings.initial_conversation_id
    original_auto = settings.auto_conversation_enabled
    settings.default_token = "env-default-token"
    settings.initial_conversation_id = "seed-conv"
    settings.auto_conversation_enabled = True
    fake_store.last_conversation_id = None
    try:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False},
        )
    finally:
        settings.default_token = original_token
        settings.initial_conversation_id = original_initial
        settings.auto_conversation_enabled = original_auto
    assert response.status_code == 200
    assert fake_client.last_call["conversation_id"] == "seed-conv"


def test_chat_completion_reset_conversation_forces_new_chat() -> None:
    settings = get_settings()
    original_token = settings.default_token
    settings.default_token = "env-default-token"
    fake_store.last_conversation_id = "last-conv"
    try:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False, "reset_conversation": True},
        )
    finally:
        settings.default_token = original_token
    assert response.status_code == 200
    assert fake_client.last_call["conversation_id"] is None
    assert fake_store.saved_conversation_id == "chat-1"


def test_chat_completion_stream_route() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    fake_store.last_conversation_id = None
    fake_store.saved_conversation_id = None
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": True},
        ) as response:
            body = b"".join(response.iter_bytes())
    finally:
        settings.default_token = original
    assert response.status_code == 200
    assert b"text/event-stream" in response.headers["content-type"].encode()
    assert b"[DONE]" in body
    assert fake_client.last_call["token"] == "env-default-token"
    assert fake_store.saved_conversation_id == "chat-1"


def test_chat_completion_requires_default_token() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = None
    try:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False},
        )
    finally:
        settings.default_token = original
    assert response.status_code == 401


def test_chat_completion_extracts_text_from_multimodal_input() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    try:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "kimi",
                "stream": False,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "你好"},
                            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
                            {"type": "text", "text": "请继续"},
                        ],
                    }
                ],
            },
        )
    finally:
        settings.default_token = original
    assert response.status_code == 200
    assert fake_client.last_call["messages"][0]["content"][0]["text"] == "你好"


def test_chat_completion_rejects_multimodal_input_without_text() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    try:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "kimi",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}
                        ],
                    }
                ],
                "stream": True,
            },
        )
    finally:
        settings.default_token = original
    assert response.status_code == 400
    assert "缺少有效的用户文本消息" in response.json()["detail"]


def test_chat_completion_maps_upstream_error() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    fake_store.saved_conversation_id = None
    error_client = FakeKimiClient(completion_error=KimiAPIError("请求 Kimi 失败: 502", status_code=502))
    app.dependency_overrides[get_chat_kimi_client] = lambda: error_client
    try:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": False},
        )
    finally:
        settings.default_token = original
        app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
    assert response.status_code == 502
    assert fake_store.saved_conversation_id is None


def test_chat_stream_accepts_non_zero_connect_flag_from_upstream() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    frame = encode_connect_body({"chat": {"id": "chat-1"}, "op": "append", "mask": "block.text.content", "block": {"text": {"content": "Hi"}}})
    non_zero_flag_client = FakeKimiClient(stream_chunks=[bytes([2]) + frame[1:]])
    app.dependency_overrides[get_chat_kimi_client] = lambda: non_zero_flag_client
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": True},
        ) as response:
            body = b"".join(response.iter_bytes())
    finally:
        settings.default_token = original
        app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
    assert response.status_code == 200
    assert b'"content": "Hi"' in body or b'"content":"Hi"' in body
    assert b"[DONE]" in body


def test_chat_stream_returns_sse_error_for_truncated_frame() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    truncated_chunk = encode_connect_body({"chat": {"id": "chat-1"}, "op": "append", "mask": "block.text.content", "block": {"text": {"content": "Hi"}}})[:-2]
    truncated_stream_client = FakeKimiClient(stream_chunks=[truncated_chunk])
    app.dependency_overrides[get_chat_kimi_client] = lambda: truncated_stream_client
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": True},
        ) as response:
            body = b"".join(response.iter_bytes())
    finally:
        settings.default_token = original
        app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
    assert response.status_code == 200
    assert b'"error"' in body
    assert b"[DONE]" not in body


def test_chat_stream_returns_sse_error_for_upstream_stream_error() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    stream_error_client = FakeKimiClient(stream_error=KimiAPIError("请求 Kimi 失败: 502", status_code=502))
    app.dependency_overrides[get_chat_kimi_client] = lambda: stream_error_client
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers={"Authorization": "Bearer request-token"},
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": True},
        ) as response:
            body = b"".join(response.iter_bytes())
    finally:
        settings.default_token = original
        app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
    assert response.status_code == 200
    assert b'"error"' in body
    assert b"[DONE]" not in body


def test_chat_stream_returns_sse_error_for_remote_protocol_error() -> None:
    settings = get_settings()
    original = settings.default_token
    settings.default_token = "env-default-token"
    remote_protocol_client = FakeKimiClient(stream_error=KimiAPIError("Kimi 上游连接异常中断: incomplete chunked read", status_code=502))
    app.dependency_overrides[get_chat_kimi_client] = lambda: remote_protocol_client
    try:
        with client.stream(
            "POST",
            "/v1/chat/completions",
            json={"model": "kimi", "messages": [{"role": "user", "content": "你好"}], "stream": True},
        ) as response:
            body = b"".join(response.iter_bytes())
    finally:
        settings.default_token = original
        app.dependency_overrides[get_chat_kimi_client] = lambda: fake_client
    assert response.status_code == 200
    assert b'"error"' in body
    assert b"[DONE]" not in body
