from __future__ import annotations

import json
from typing import Any

CONNECT_FRAME_FLAG = 0


class ConnectProtocolError(ValueError):
    pass


def encode_connect_body(payload: Any) -> bytes:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return bytes([CONNECT_FRAME_FLAG]) + len(body).to_bytes(4, byteorder="big") + body


def extract_connect_frames(buffer: bytes) -> tuple[list[bytes], bytes]:
    frames: list[bytes] = []
    offset = 0
    total = len(buffer)
    while offset + 5 <= total:
        length = int.from_bytes(buffer[offset + 1 : offset + 5], byteorder="big")
        end = offset + 5 + length
        if end > total:
            break
        frames.append(buffer[offset + 5 : end])
        offset = end
    return frames, buffer[offset:]
