from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock
from typing import Optional


@dataclass
class CachedProfile:
    id: str
    refresh_at: float


class ProfileCache:
    def __init__(self, ttl_seconds: int = 300) -> None:
        self._ttl_seconds = ttl_seconds
        self._cache: dict[str, CachedProfile] = {}
        self._lock = Lock()

    def get(self, token: str) -> Optional[CachedProfile]:
        with self._lock:
            profile = self._cache.get(token)
            if not profile:
                return None
            if profile.refresh_at <= time.time():
                self._cache.pop(token, None)
                return None
            return profile

    def set(self, token: str, profile_id: str) -> CachedProfile:
        profile = CachedProfile(id=profile_id, refresh_at=time.time() + self._ttl_seconds)
        with self._lock:
            self._cache[token] = profile
        return profile
