from __future__ import annotations

from app.adapters.connect_codec import encode_connect_body, extract_connect_frames


def test_encode_connect_body_prepends_framed_header() -> None:
    payload = {"hello": "world"}
    encoded = encode_connect_body(payload)
    assert encoded[0] == 0
    body_length = int.from_bytes(encoded[1:5], byteorder="big")
    assert body_length == len(encoded[5:])
    assert b'"hello":"world"' in encoded


def test_extract_connect_frames_keeps_remainder() -> None:
    first = encode_connect_body({"value": 1})
    second = encode_connect_body({"value": 2})
    merged = first + second[:7]
    frames, remainder = extract_connect_frames(merged)
    assert len(frames) == 1
    assert remainder == second[:7]


def test_extract_connect_frames_supports_multiple_complete_frames() -> None:
    first = encode_connect_body({"value": 1})
    second = encode_connect_body({"value": 2})
    frames, remainder = extract_connect_frames(first + second)
    assert len(frames) == 2
    assert remainder == b""


def test_extract_connect_frames_ignores_non_zero_flag_when_length_is_valid() -> None:
    frame = encode_connect_body({"value": 1})
    mutated = bytes([2]) + frame[1:]
    frames, remainder = extract_connect_frames(mutated)
    assert len(frames) == 1
    assert remainder == b""
