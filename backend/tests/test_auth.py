from __future__ import annotations

from agent_notes.auth import decode_token, hash_password, issue_token, verify_password
from agent_notes.config import Settings


def test_password_roundtrip() -> None:
    h = hash_password("secret123")
    assert verify_password("secret123", h)
    assert not verify_password("wrong", h)


def test_jwt_roundtrip(tmp_settings: Settings) -> None:
    tok = issue_token(42, tmp_settings)
    assert decode_token(tok, tmp_settings) == 42
    assert decode_token("garbage", tmp_settings) is None
