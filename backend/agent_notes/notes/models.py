from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Literal, Optional


PUBLIC_USER_ID = 0  # sentinel for the anonymous public user
SERVICE_USER_ID = -1  # sentinel for system/agent-driven maintenance actions


class PermLevel(str, Enum):
    READ = "read"
    EDIT = "edit"


class SubjectType(str, Enum):
    USER = "user"           # a specific user_id
    AUTHENTICATED = "auth"  # any logged-in user (subject_id ignored)
    PUBLIC = "public"       # everyone including anonymous (subject_id ignored)


class TargetType(str, Enum):
    DOC = "doc"
    FILE = "file"


@dataclass
class UserContext:
    user_id: int
    email: str = ""
    is_admin: bool = False
    is_service: bool = False  # true only for the note-keeper's maintenance loop

    @property
    def is_public(self) -> bool:
        return self.user_id == PUBLIC_USER_ID

    @property
    def is_authenticated(self) -> bool:
        return self.user_id > 0

    @classmethod
    def public(cls) -> "UserContext":
        return cls(user_id=PUBLIC_USER_ID, email="public", is_admin=False)

    @classmethod
    def service(cls) -> "UserContext":
        return cls(user_id=SERVICE_USER_ID, email="service", is_admin=True, is_service=True)


@dataclass
class Doc:
    id: int
    slug: str
    title: str
    owner_id: int
    is_index: bool
    content: str
    created_at: datetime
    updated_at: datetime


@dataclass
class File:
    id: int
    name: str
    owner_id: int
    mime_type: str
    size: int
    created_at: datetime


@dataclass
class Permission:
    id: int
    target_type: TargetType
    target_id: int
    subject_type: SubjectType
    subject_id: int  # ignored unless subject_type == USER
    level: PermLevel


@dataclass
class Link:
    id: int
    source_doc_id: int
    target_type: TargetType
    target_id: int
    anchor_text: str
    position: int


@dataclass
class DocSummary:
    id: int
    slug: str
    title: str
    owner_id: int
    is_index: bool
    updated_at: datetime
