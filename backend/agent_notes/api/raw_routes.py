from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse

from ..notes import NoteStore, NotFound, PermissionDenied, TargetType, UserContext
from .markdown_render import render_markdown
from .schemas import DocOut, DocSummaryOut, GraphOut


def _to_doc_out(doc, outbound: list, backlinks: list) -> DocOut:
    return DocOut(
        id=doc.id,
        slug=doc.slug,
        title=doc.title,
        owner_id=doc.owner_id,
        is_index=doc.is_index,
        content=doc.content,
        rendered_html=render_markdown(doc.content),
        outbound_links=[
            {
                "target_type": l.target_type.value,
                "target_id": l.target_id,
                "anchor_text": l.anchor_text,
            }
            for l in outbound
        ],
        backlinks=[
            {
                "source_doc_id": l.source_doc_id,
                "anchor_text": l.anchor_text,
            }
            for l in backlinks
        ],
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def build_router(*, store_getter, get_user_ctx) -> APIRouter:
    router = APIRouter(prefix="/api/raw", tags=["raw"])

    @router.get("/root", response_model=DocOut)
    def root_index(ctx: UserContext = Depends(get_user_ctx)):
        store: NoteStore = store_getter()
        try:
            doc = store.get_root(ctx)
        except PermissionDenied:
            raise HTTPException(403, "root not accessible")
        outbound = store.outbound_links(ctx, doc.id)
        backlinks = store.backlinks(ctx, TargetType.DOC, doc.id)
        return _to_doc_out(doc, outbound, backlinks)

    @router.get("/graph", response_model=GraphOut)
    def graph(limit: int = 500, ctx: UserContext = Depends(get_user_ctx)):
        """The slice of the knowledge graph the caller can see (nodes + edges)."""
        store: NoteStore = store_getter()
        return store.graph_view(ctx, limit=limit)

    @router.get("/docs", response_model=list[DocSummaryOut])
    def list_docs(q: str | None = None, limit: int = 100, ctx: UserContext = Depends(get_user_ctx)):
        store: NoteStore = store_getter()
        return [
            DocSummaryOut(
                id=d.id, slug=d.slug, title=d.title, owner_id=d.owner_id,
                is_index=d.is_index, updated_at=d.updated_at,
            )
            for d in store.list_accessible_docs(ctx, query=q, limit=limit)
        ]

    @router.get("/docs/{slug:path}", response_model=DocOut)
    def get_doc(slug: str, ctx: UserContext = Depends(get_user_ctx)):
        store: NoteStore = store_getter()
        try:
            doc = store.read_doc(ctx, slug)
        except NotFound:
            raise HTTPException(404, "doc not found")
        except PermissionDenied:
            raise HTTPException(403, "not accessible")
        outbound = store.outbound_links(ctx, doc.id)
        backlinks = store.backlinks(ctx, TargetType.DOC, doc.id)
        return _to_doc_out(doc, outbound, backlinks)

    @router.get("/files/{file_id}")
    def get_file(file_id: int, ctx: UserContext = Depends(get_user_ctx)):
        store: NoteStore = store_getter()
        try:
            meta, content = store.read_file_bytes(ctx, file_id)
        except NotFound:
            raise HTTPException(404, "file not found")
        except PermissionDenied:
            raise HTTPException(403, "not accessible")
        headers = {"Content-Disposition": f'inline; filename="{meta.name}"'}
        return Response(content=content, media_type=meta.mime_type or "application/octet-stream", headers=headers)

    return router
