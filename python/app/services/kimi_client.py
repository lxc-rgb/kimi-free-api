from __future__ import annotations

import asyncio
import random
import string
import time
from typing import Any, AsyncIterator, Optional

import httpx

from app.adapters.connect_codec import encode_connect_body, extract_connect_frames
from app.adapters.openai_adapter import build_chat_request
from app.config import Settings
from app.services.profile_cache import ProfileCache

KIMI_ORIGIN = "https://www.kimi.com"
CHAT_ENDPOINT = f"{KIMI_ORIGIN}/apiv2/kimi.gateway.chat.v1.ChatService/Chat"
USER_ENDPOINT = f"{KIMI_ORIGIN}/api/user"
DEFAULT_LANGUAGE = "zh-CN"
DEFAULT_VERSION = "1.0.0"
RETRYABLE_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}


class KimiAPIError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class KimiClient:
    def __init__(self, settings: Settings, profile_cache: Optional[ProfileCache] = None) -> None:
        self.settings = settings
        self.profile_cache = profile_cache or ProfileCache(settings.profile_cache_ttl_seconds)
        self._device_id = settings.kimi_device_id or self._generate_numeric_id()
        self._session_id = settings.kimi_session_id or self._generate_numeric_id()

    async def get_token_live_status(self, token: str) -> bool:
        try:
            profile = await self.get_user_profile(token)
        except KimiAPIError:
            return False
        return bool(profile["id"])

    async def get_user_profile(self, token: str) -> dict[str, Any]:
        cached = self.profile_cache.get(token)
        if cached:
            return {"id": cached.id}
        response = await self._request_json(
            "GET",
            f"{USER_ENDPOINT}?t={int(time.time() * 1000)}",
            token,
        )
        profile_id = response.get("id")
        if not isinstance(profile_id, str) or not profile_id:
            raise KimiAPIError("请求 Kimi 用户信息失败")
        self.profile_cache.set(token, profile_id)
        return {"id": profile_id}

    async def fetch_completion(self, model: str, messages: list[dict[str, Any]], token: str, use_search: bool, conversation_id: Optional[str]) -> list[bytes]:
        payload = build_chat_request(model, messages, use_search, conversation_id)
        return await self._collect_frames(payload, token)

    async def stream_completion(self, model: str, messages: list[dict[str, Any]], token: str, use_search: bool, conversation_id: Optional[str]) -> AsyncIterator[bytes]:
        payload = build_chat_request(model, messages, use_search, conversation_id)
        profile = await self.get_user_profile(token)
        body = encode_connect_body(payload)
        async for chunk in self._stream_chat(body, token, profile["id"]):
            yield chunk

    async def _collect_frames(self, payload: dict[str, Any], token: str) -> list[bytes]:
        profile = await self.get_user_profile(token)
        body = encode_connect_body(payload)
        collected: list[bytes] = []
        pending = b""
        async for chunk in self._stream_chat(body, token, profile["id"]):
            pending += chunk
            frames, pending = extract_connect_frames(pending)
            collected.extend(frames)
        if pending:
            raise KimiAPIError("Kimi 响应不完整，存在残缺 Connect frame")
        return collected

    async def _stream_chat(self, body: bytes, token: str, traffic_id: str) -> AsyncIterator[bytes]:
        headers = self._build_base_headers(token, traffic_id)
        headers["Content-Length"] = str(len(body))
        last_error: Optional[Exception] = None
        for attempt in range(self.settings.max_retry_count + 1):
            try:
                async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
                    async with client.stream("POST", CHAT_ENDPOINT, headers=headers, content=body) as response:
                        if response.status_code == 401:
                            raise KimiAPIError("Token 已失效", status_code=401)
                        if response.status_code >= 400:
                            raise KimiAPIError(f"请求 Kimi 失败: {response.status_code}", status_code=response.status_code)
                        async for chunk in response.aiter_bytes():
                            if chunk:
                                yield chunk
                        return
            except KimiAPIError as err:
                last_error = err
                if not self._is_retryable_error(err):
                    raise
            except httpx.RemoteProtocolError as err:
                last_error = KimiAPIError(f"Kimi 上游连接异常中断: {err}", status_code=502)
            except httpx.HTTPError as err:
                last_error = KimiAPIError(f"请求 Kimi 失败: {err}")
            if attempt < self.settings.max_retry_count:
                await asyncio.sleep(self.settings.retry_delay_seconds)
        raise last_error or KimiAPIError("请求 Kimi 失败")

    async def _request_json(self, method: str, url: str, token: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.request(method, url, headers=self._build_base_headers(token))
        if response.status_code == 401:
            raise KimiAPIError("Token 已失效", status_code=401)
        if response.status_code >= 400:
            raise KimiAPIError(f"请求 Kimi 失败: {response.status_code}", status_code=response.status_code)
        return response.json()

    @staticmethod
    def _is_retryable_error(err: KimiAPIError) -> bool:
        return err.status_code in RETRYABLE_STATUS_CODES or err.status_code >= 500

    def _build_base_headers(self, token: str, traffic_id: Optional[str] = None) -> dict[str, str]:
        headers = {
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "Accept-Language": f"{DEFAULT_LANGUAGE},zh;q=0.9",
            "Authorization": f"Bearer {token}",
            "Connect-Protocol-Version": "1",
            "Content-Type": "application/connect+json",
            "Cookie": self._build_cookie(token),
            "Origin": KIMI_ORIGIN,
            "Priority": "u=1, i",
            "R-Timezone": "Asia/Shanghai",
            "Referer": self.settings.kimi_referer or f"{KIMI_ORIGIN}/",
            "Sec-Ch-Ua": '"Not;A=Brand";v="99", "Google Chrome";v="139", "Chromium";v="139"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"Windows"',
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36",
            "X-Language": DEFAULT_LANGUAGE,
            "X-Msh-Device-Id": self._device_id,
            "X-Msh-Platform": "web",
            "X-Msh-Session-Id": self._session_id,
            "X-Msh-Version": DEFAULT_VERSION,
        }
        if traffic_id:
            headers["X-Traffic-Id"] = traffic_id
        return headers

    def _build_cookie(self, token: str) -> str:
        custom_cookie = (self.settings.kimi_cookie or "").strip()
        if custom_cookie:
            return custom_cookie if "kimi-auth=" in custom_cookie else f"{custom_cookie}; kimi-auth={token}"
        return f"kimi-auth={token}"

    @staticmethod
    def _generate_numeric_id(length: int = 19) -> str:
        return "".join(random.choice(string.digits) for _ in range(length))
