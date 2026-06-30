from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=6)


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    token: str
    user_id: int
    email: str
    is_admin: bool


class MeOut(BaseModel):
    user_id: int
    email: str
    is_admin: bool
    is_public: bool


class DocSummaryOut(BaseModel):
    id: int
    slug: str
    title: str
    owner_id: int
    is_index: bool
    updated_at: datetime


class DocOut(BaseModel):
    id: int
    slug: str
    title: str
    owner_id: int
    is_index: bool
    content: str
    rendered_html: Optional[str] = None
    outbound_links: list[dict] = Field(default_factory=list)
    backlinks: list[dict] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CreateDocIn(BaseModel):
    slug: str
    title: str
    content: str = ""
    is_index: bool = False
    public_read: bool = False


class UpdateDocIn(BaseModel):
    content: Optional[str] = None
    title: Optional[str] = None


class PermissionIn(BaseModel):
    target_type: str  # "doc" | "file"
    target_id: int
    subject_type: str  # "public" | "auth" | "user"
    subject_id: int = 0
    level: str  # "read" | "edit"


class GraphNodeOut(BaseModel):
    key: str          # stable id, e.g. "doc:3" / "file:7"
    type: str         # "doc" | "file"
    id: int
    slug: Optional[str] = None
    title: str
    is_index: bool = False
    is_root: bool = False


class GraphEdgeOut(BaseModel):
    source: str       # node key
    target: str       # node key
    anchor: str = ""


class GraphOut(BaseModel):
    nodes: list[GraphNodeOut] = Field(default_factory=list)
    edges: list[GraphEdgeOut] = Field(default_factory=list)


class AIQueryIn(BaseModel):
    query: str


class AIPageOut(BaseModel):
    blocks: list[dict]
    consulted_docs: list[str]
