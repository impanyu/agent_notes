from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from ..auth import hash_password, issue_token, verify_password
from ..config import Settings
from ..notes import NoteStore, UserContext
from .schemas import LoginIn, MeOut, RegisterIn, TokenOut


def build_router(*, store_getter, settings_getter, get_user_ctx) -> APIRouter:
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/register", response_model=TokenOut)
    def register(body: RegisterIn):
        store: NoteStore = store_getter()
        settings: Settings = settings_getter()
        if store.get_user_by_email(body.email):
            raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")
        user_id = store.create_user(body.email, hash_password(body.password))
        token = issue_token(user_id, settings)
        return TokenOut(token=token, user_id=user_id, email=body.email.lower(), is_admin=False)

    @router.post("/login", response_model=TokenOut)
    def login(body: LoginIn):
        store: NoteStore = store_getter()
        settings: Settings = settings_getter()
        u = store.get_user_by_email(body.email)
        if not u or not verify_password(body.password, u["password_hash"]):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid credentials")
        token = issue_token(int(u["id"]), settings)
        return TokenOut(token=token, user_id=int(u["id"]), email=u["email"], is_admin=bool(u["is_admin"]))

    @router.get("/me", response_model=MeOut)
    def me(ctx: UserContext = Depends(get_user_ctx)):
        return MeOut(
            user_id=ctx.user_id,
            email=ctx.email,
            is_admin=ctx.is_admin,
            is_public=ctx.is_public,
        )

    return router
