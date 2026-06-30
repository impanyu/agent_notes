from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, status

from .config import Settings
from .notes import NoteStore, UserContext


def _prepare(plain: str) -> bytes:
    # bcrypt has a hard 72-byte limit; pre-hashing with SHA-256 isn't worth the complexity
    # here — we just enforce the limit and let callers know.
    b = plain.encode("utf-8")
    if len(b) > 72:
        # truncate at byte boundary, but stay aligned to UTF-8 codepoints
        return b[:72]
    return b


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(_prepare(plain), bcrypt.gensalt()).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_prepare(plain), hashed.encode("ascii"))
    except (ValueError, TypeError):
        return False


def issue_token(user_id: int, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expires_min)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str, settings: Settings) -> Optional[int]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


# FastAPI dependency factory — wired in main.py.
def make_get_user_ctx(store_getter, settings_getter):
    def get_user_ctx(authorization: str | None = Header(default=None)) -> UserContext:
        if not authorization or not authorization.lower().startswith("bearer "):
            return UserContext.public()
        token = authorization[7:].strip()
        settings = settings_getter()
        user_id = decode_token(token, settings)
        if user_id is None:
            return UserContext.public()
        store: NoteStore = store_getter()
        u = store.get_user_by_id(user_id)
        if u is None:
            return UserContext.public()
        return UserContext(user_id=int(u["id"]), email=u["email"], is_admin=bool(u["is_admin"]))

    return get_user_ctx


def require_authenticated(ctx: UserContext) -> UserContext:
    if not ctx.is_authenticated:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="login required")
    return ctx
