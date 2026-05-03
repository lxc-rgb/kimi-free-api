from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
from typing import Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BEARER_RE = re.compile(r"^Bearer\s+", re.IGNORECASE)
PYTHON_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = PYTHON_DIR / ".env"
CONVERSATION_STATE_FILE = PYTHON_DIR / ".conversation_state.json"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = Field(default="0.0.0.0", validation_alias="SERVER_HOST")
    app_port: int = Field(default=8000, validation_alias="SERVER_PORT")
    default_token: Optional[str] = Field(default=None, validation_alias=AliasChoices("REFRESH_TOKEN", "REFRESF_TOKEN"))
    kimi_cookie: Optional[str] = Field(default=None, validation_alias="KIMI_COOKIE")
    kimi_device_id: Optional[str] = Field(default=None, validation_alias="KIMI_DEVICE_ID")
    kimi_session_id: Optional[str] = Field(default=None, validation_alias="KIMI_SESSION_ID")
    kimi_referer: Optional[str] = Field(default=None, validation_alias="KIMI_REFERER")
    auto_conversation_enabled: bool = Field(default=True, validation_alias="AUTO_CONVERSATION_ENABLED")
    initial_conversation_id: Optional[str] = Field(default=None, validation_alias="INITIAL_CONVERSATION_ID")
    request_timeout_seconds: float = 120.0
    profile_cache_ttl_seconds: int = 300
    max_retry_count: int = 3
    retry_delay_seconds: float = 5.0

    def model_post_init(self, __context: object) -> None:
        self.default_token = normalize_access_token(self.default_token)
        self.kimi_cookie = normalize_optional_string(self.kimi_cookie)
        self.kimi_device_id = normalize_optional_string(self.kimi_device_id)
        self.kimi_session_id = normalize_optional_string(self.kimi_session_id)
        self.kimi_referer = normalize_optional_string(self.kimi_referer)
        self.initial_conversation_id = normalize_optional_string(self.initial_conversation_id)


def normalize_access_token(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    token = value.strip()
    if not token:
        return None
    return BEARER_RE.sub("", token).strip() or None


def normalize_optional_string(value: Optional[str]) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
