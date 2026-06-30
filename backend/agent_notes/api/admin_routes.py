from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from ..notes import (
    NoteStore,
    NotFound,
    PermLevel,
    PermissionDenied,
    SubjectType,
    TargetType,
    UserContext,
)
from .schemas import CreateDocIn, DocOut, PermissionIn, UpdateDocIn
from .raw_routes import _to_doc_out


def build_router(*, store_getter, get_user_ctx) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["admin"])

    def _require_user(ctx: UserContext) -> UserContext:
        if not ctx.is_authenticated:
            raise HTTPException(401, "login required")
        return ctx

    @router.post("/docs", response_model=DocOut)
    def create_doc(body: CreateDocIn, ctx: UserContext = Depends(get_user_ctx)):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        try:
            doc = store.create_doc(
                ctx, body.slug, body.title, body.content,
                is_index=body.is_index, public_read=body.public_read,
            )
        except ValueError as e:
            raise HTTPException(400, str(e))
        outbound = store.outbound_links(ctx, doc.id)
        backlinks = store.backlinks(ctx, TargetType.DOC, doc.id)
        return _to_doc_out(doc, outbound, backlinks)

    @router.patch("/docs/{doc_id}", response_model=DocOut)
    def update_doc(doc_id: int, body: UpdateDocIn, ctx: UserContext = Depends(get_user_ctx)):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        try:
            doc = store.update_doc(ctx, doc_id, content=body.content, title=body.title)
        except NotFound:
            raise HTTPException(404, "not found")
        except PermissionDenied:
            raise HTTPException(403, "not editable")
        outbound = store.outbound_links(ctx, doc.id)
        backlinks = store.backlinks(ctx, TargetType.DOC, doc.id)
        return _to_doc_out(doc, outbound, backlinks)

    @router.delete("/docs/{doc_id}")
    def delete_doc(doc_id: int, ctx: UserContext = Depends(get_user_ctx)):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        try:
            store.delete_doc(ctx, doc_id)
        except NotFound:
            raise HTTPException(404, "not found")
        except PermissionDenied:
            raise HTTPException(403, "not editable")
        return {"ok": True}

    @router.post("/files")
    async def upload_file(
        file: UploadFile = File(...),
        public_read: bool = Form(False),
        ctx: UserContext = Depends(get_user_ctx),
    ):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        content = await file.read()
        f = store.upload_file(
            ctx,
            file.filename or "upload",
            file.content_type or "application/octet-stream",
            content,
            public_read=public_read,
        )
        return {"id": f.id, "name": f.name, "mime_type": f.mime_type, "size": f.size}

    @router.post("/permissions")
    def set_permission(body: PermissionIn, ctx: UserContext = Depends(get_user_ctx)):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        try:
            store.set_permission(
                ctx,
                TargetType(body.target_type),
                body.target_id,
                SubjectType(body.subject_type),
                body.subject_id,
                PermLevel(body.level),
            )
        except NotFound:
            raise HTTPException(404, "target not found")
        except PermissionDenied:
            raise HTTPException(403, "only owner/admin can grant")
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @router.delete("/permissions")
    def remove_permission(body: PermissionIn, ctx: UserContext = Depends(get_user_ctx)):
        ctx = _require_user(ctx)
        store: NoteStore = store_getter()
        try:
            store.remove_permission(
                ctx,
                TargetType(body.target_type),
                body.target_id,
                SubjectType(body.subject_type),
                body.subject_id,
            )
        except NotFound:
            raise HTTPException(404, "target not found")
        except PermissionDenied:
            raise HTTPException(403, "only owner/admin can revoke")
        return {"ok": True}

    return router
