from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..agents.interactive import InteractiveAgentRegistry
from ..notes import UserContext
from .schemas import AIPageOut, AIQueryIn


def build_router(*, registry_getter, store_getter, get_user_ctx) -> APIRouter:
    router = APIRouter(prefix="/api/ai", tags=["ai"])

    @router.post("/query", response_model=AIPageOut)
    def query(body: AIQueryIn, ctx: UserContext = Depends(get_user_ctx)):
        registry: InteractiveAgentRegistry = registry_getter()
        agent = registry.get(ctx)
        page = agent.handle_query(body.query)
        return AIPageOut(**page.to_dict())

    @router.post("/upload", response_model=AIPageOut)
    async def upload(
        file: UploadFile = File(...),
        ctx: UserContext = Depends(get_user_ctx),
    ):
        if not ctx.is_authenticated:
            raise HTTPException(401, "login required to upload")
        registry: InteractiveAgentRegistry = registry_getter()
        agent = registry.get(ctx)
        content = await file.read()
        page = agent.handle_upload(
            file.filename or "upload",
            file.content_type or "application/octet-stream",
            content,
        )
        return AIPageOut(**page.to_dict())

    return router
