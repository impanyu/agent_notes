"""NoteStore: the fundamental graph layer.

This is the single, unified knowledge graph shared by every user and every agent.
Nodes are markdown docs (text stored in the DB) and binary files (bytes on the
filesystem, metadata in the DB); edges are markdown links parsed on every write.

Permissions are enforced HERE, not in agents or routes. Every public method takes a
UserContext and refuses to read/write what the caller can't see — so the same store
backs the per-user interactive agents, the public agent, and direct human browsing
while keeping each caller scoped to what they're allowed to access.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from .links import parse_links
from .models import (
    PUBLIC_USER_ID,
    SERVICE_USER_ID,
    Doc,
    DocSummary,
    File,
    Link,
    PermLevel,
    Permission,
    SubjectType,
    TargetType,
    UserContext,
)
from .permissions import level_satisfies, subject_matches


class PermissionDenied(Exception):
    pass


class NotFound(Exception):
    pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    is_index INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    mime_type TEXT NOT NULL,
    size INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    subject_type TEXT NOT NULL,
    subject_id INTEGER NOT NULL DEFAULT 0,
    level TEXT NOT NULL,
    UNIQUE(target_type, target_id, subject_type, subject_id)
);
CREATE INDEX IF NOT EXISTS idx_perm_target ON permissions(target_type, target_id);

CREATE TABLE IF NOT EXISTS links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_doc_id INTEGER NOT NULL,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    anchor_text TEXT NOT NULL,
    position INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_links_source ON links(source_doc_id);
CREATE INDEX IF NOT EXISTS idx_links_target ON links(target_type, target_id);

CREATE TABLE IF NOT EXISTS access_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    doc_id INTEGER NOT NULL,
    accessed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_access_doc ON access_log(doc_id);
"""

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_\-./]{0,127}$")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


class NoteStore:
    def __init__(self, db_path: Path, files_dir: Path):
        self.db_path = db_path
        self.files_dir = files_dir
        db_path.parent.mkdir(parents=True, exist_ok=True)
        files_dir.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False + a lock lets us share a connection across
        # FastAPI's threadpool + the asyncio scheduler. SQLite's own writes are serialized.
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.RLock()
        self._migrate()
        self._ensure_root_index()

    def _migrate(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA)
            # Upgrade path for DBs created before doc content moved into the table.
            cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(docs)").fetchall()}
            if "content" not in cols:
                self._conn.execute("ALTER TABLE docs ADD COLUMN content TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    # ------------- user ops (used by auth layer) -------------

    def create_user(self, email: str, password_hash: str, is_admin: bool = False) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO users(email, password_hash, is_admin, created_at) VALUES (?,?,?,?)",
                (email.lower(), password_hash, 1 if is_admin else 0, _utcnow_iso()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_user_by_email(self, email: str) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT id, email, password_hash, is_admin FROM users WHERE email=?",
            (email.lower(),),
        ).fetchone()
        return dict(row) if row else None

    def get_user_by_id(self, user_id: int) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT id, email, password_hash, is_admin FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None

    # ------------- permission core -------------

    def _can(
        self,
        ctx: UserContext,
        target_type: TargetType,
        target_id: int,
        want: PermLevel,
        *,
        owner_id: int | None = None,
    ) -> bool:
        if ctx.is_service or ctx.is_admin:
            return True
        # owner short-circuit
        if owner_id is None:
            row = self._conn.execute(
                f"SELECT owner_id FROM {'docs' if target_type==TargetType.DOC else 'files'} WHERE id=?",
                (target_id,),
            ).fetchone()
            if row is None:
                return False
            owner_id = int(row["owner_id"])
        if owner_id == ctx.user_id and ctx.is_authenticated:
            return True
        rows = self._conn.execute(
            "SELECT subject_type, subject_id, level FROM permissions WHERE target_type=? AND target_id=?",
            (target_type.value, target_id),
        ).fetchall()
        for r in rows:
            if subject_matches(ctx, SubjectType(r["subject_type"]), int(r["subject_id"])) and level_satisfies(
                PermLevel(r["level"]), want
            ):
                return True
        return False

    def set_permission(
        self,
        ctx: UserContext,
        target_type: TargetType,
        target_id: int,
        subject_type: SubjectType,
        subject_id: int,
        level: PermLevel,
    ) -> None:
        # only owner or admin can grant
        owner_row = self._conn.execute(
            f"SELECT owner_id FROM {'docs' if target_type==TargetType.DOC else 'files'} WHERE id=?",
            (target_id,),
        ).fetchone()
        if owner_row is None:
            raise NotFound(f"{target_type.value} {target_id}")
        owner_id = int(owner_row["owner_id"])
        if not (ctx.is_admin or ctx.is_service or (ctx.is_authenticated and owner_id == ctx.user_id)):
            raise PermissionDenied("only the owner or an admin can change permissions")
        with self._lock:
            self._conn.execute(
                """INSERT INTO permissions(target_type, target_id, subject_type, subject_id, level)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(target_type, target_id, subject_type, subject_id)
                   DO UPDATE SET level=excluded.level""",
                (target_type.value, target_id, subject_type.value, subject_id, level.value),
            )
            self._conn.commit()

    def remove_permission(
        self,
        ctx: UserContext,
        target_type: TargetType,
        target_id: int,
        subject_type: SubjectType,
        subject_id: int,
    ) -> None:
        owner_row = self._conn.execute(
            f"SELECT owner_id FROM {'docs' if target_type==TargetType.DOC else 'files'} WHERE id=?",
            (target_id,),
        ).fetchone()
        if owner_row is None:
            raise NotFound(f"{target_type.value} {target_id}")
        owner_id = int(owner_row["owner_id"])
        if not (ctx.is_admin or ctx.is_service or (ctx.is_authenticated and owner_id == ctx.user_id)):
            raise PermissionDenied("only the owner or an admin can change permissions")
        with self._lock:
            self._conn.execute(
                """DELETE FROM permissions
                   WHERE target_type=? AND target_id=? AND subject_type=? AND subject_id=?""",
                (target_type.value, target_id, subject_type.value, subject_id),
            )
            self._conn.commit()

    def list_permissions(self, ctx: UserContext, target_type: TargetType, target_id: int) -> list[Permission]:
        if not self._can(ctx, target_type, target_id, PermLevel.READ):
            raise PermissionDenied("cannot read permissions on inaccessible target")
        rows = self._conn.execute(
            "SELECT * FROM permissions WHERE target_type=? AND target_id=?",
            (target_type.value, target_id),
        ).fetchall()
        return [
            Permission(
                id=int(r["id"]),
                target_type=TargetType(r["target_type"]),
                target_id=int(r["target_id"]),
                subject_type=SubjectType(r["subject_type"]),
                subject_id=int(r["subject_id"]),
                level=PermLevel(r["level"]),
            )
            for r in rows
        ]

    # ------------- docs -------------

    def _row_to_doc(self, row: sqlite3.Row) -> Doc:
        return Doc(
            id=int(row["id"]),
            slug=row["slug"],
            title=row["title"],
            owner_id=int(row["owner_id"]),
            is_index=bool(row["is_index"]),
            content=row["content"],
            created_at=_parse_dt(row["created_at"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    def _row_to_summary(self, row: sqlite3.Row) -> DocSummary:
        return DocSummary(
            id=int(row["id"]),
            slug=row["slug"],
            title=row["title"],
            owner_id=int(row["owner_id"]),
            is_index=bool(row["is_index"]),
            updated_at=_parse_dt(row["updated_at"]),
        )

    def _validate_slug(self, slug: str) -> None:
        if not _SLUG_RE.match(slug):
            raise ValueError(f"invalid slug: {slug!r}")

    def create_doc(
        self,
        ctx: UserContext,
        slug: str,
        title: str,
        content: str = "",
        *,
        is_index: bool = False,
        public_read: bool = False,
    ) -> Doc:
        if not ctx.is_authenticated and not ctx.is_service:
            raise PermissionDenied("anonymous users cannot create docs")
        self._validate_slug(slug)
        owner_id = ctx.user_id if not ctx.is_service else SERVICE_USER_ID
        now = _utcnow_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO docs(slug, title, owner_id, is_index, content, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (slug, title, owner_id, 1 if is_index else 0, content, now, now),
            )
            doc_id = int(cur.lastrowid)
            self._conn.commit()
            self._reindex_links(doc_id, content)
            if public_read:
                self._conn.execute(
                    """INSERT OR REPLACE INTO permissions(target_type, target_id, subject_type, subject_id, level)
                       VALUES (?,?,?,?,?)""",
                    (TargetType.DOC.value, doc_id, SubjectType.PUBLIC.value, 0, PermLevel.READ.value),
                )
                self._conn.commit()
            # Resolve any dangling references *to* this new doc from existing docs.
            self._resolve_dangling_refs_to_doc(slug)
        return self.read_doc(UserContext.service() if not ctx.is_authenticated else ctx, doc_id)

    def _get_doc_row(self, doc_id: int) -> sqlite3.Row:
        row = self._conn.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise NotFound(f"doc {doc_id}")
        return row

    def _get_doc_row_by_slug(self, slug: str) -> sqlite3.Row:
        row = self._conn.execute("SELECT * FROM docs WHERE slug=?", (slug,)).fetchone()
        if row is None:
            raise NotFound(f"doc slug={slug}")
        return row

    def read_doc(self, ctx: UserContext, doc_id_or_slug: int | str) -> Doc:
        row = (
            self._get_doc_row(doc_id_or_slug)
            if isinstance(doc_id_or_slug, int)
            else self._get_doc_row_by_slug(doc_id_or_slug)
        )
        if not self._can(ctx, TargetType.DOC, int(row["id"]), PermLevel.READ, owner_id=int(row["owner_id"])):
            raise PermissionDenied(f"cannot read doc {row['slug']}")
        if ctx.is_authenticated:
            self._record_access(ctx.user_id, int(row["id"]))
        return self._row_to_doc(row)

    def update_doc(
        self,
        ctx: UserContext,
        doc_id: int,
        *,
        content: str | None = None,
        title: str | None = None,
    ) -> Doc:
        row = self._get_doc_row(doc_id)
        if not self._can(ctx, TargetType.DOC, doc_id, PermLevel.EDIT, owner_id=int(row["owner_id"])):
            raise PermissionDenied(f"cannot edit doc {row['slug']}")
        with self._lock:
            if title is not None:
                self._conn.execute(
                    "UPDATE docs SET title=?, updated_at=? WHERE id=?",
                    (title, _utcnow_iso(), doc_id),
                )
            if content is not None:
                self._conn.execute(
                    "UPDATE docs SET content=?, updated_at=? WHERE id=?",
                    (content, _utcnow_iso(), doc_id),
                )
                self._reindex_links(doc_id, content)
            self._conn.commit()
        return self.read_doc(ctx, doc_id)

    def delete_doc(self, ctx: UserContext, doc_id: int) -> None:
        row = self._get_doc_row(doc_id)
        if not self._can(ctx, TargetType.DOC, doc_id, PermLevel.EDIT, owner_id=int(row["owner_id"])):
            raise PermissionDenied(f"cannot delete doc {row['slug']}")
        with self._lock:
            self._conn.execute("DELETE FROM docs WHERE id=?", (doc_id,))
            self._conn.execute("DELETE FROM permissions WHERE target_type=? AND target_id=?", (TargetType.DOC.value, doc_id))
            self._conn.execute("DELETE FROM links WHERE source_doc_id=?", (doc_id,))
            self._conn.execute("DELETE FROM links WHERE target_type=? AND target_id=?", (TargetType.DOC.value, doc_id))
            self._conn.commit()

    def list_accessible_docs(
        self,
        ctx: UserContext,
        *,
        query: str | None = None,
        limit: int = 200,
    ) -> list[DocSummary]:
        rows = self._conn.execute("SELECT * FROM docs ORDER BY updated_at DESC").fetchall()
        out: list[DocSummary] = []
        q = query.lower() if query else None
        for r in rows:
            if not self._can(ctx, TargetType.DOC, int(r["id"]), PermLevel.READ, owner_id=int(r["owner_id"])):
                continue
            if q and q not in r["title"].lower() and q not in r["slug"].lower():
                # cheap content scan only if title/slug miss
                if q not in (r["content"] or "").lower():
                    continue
            out.append(self._row_to_summary(r))
            if len(out) >= limit:
                break
        return out

    def search_docs(self, ctx: UserContext, text: str, *, limit: int = 50) -> list[DocSummary]:
        return self.list_accessible_docs(ctx, query=text, limit=limit)

    # ------------- files -------------

    def _file_path(self, file_id: int, suffix: str) -> Path:
        return self.files_dir / f"{file_id}{suffix}"

    def upload_file(self, ctx: UserContext, name: str, mime: str, content: bytes, *, public_read: bool = False) -> File:
        if not ctx.is_authenticated and not ctx.is_service:
            raise PermissionDenied("anonymous users cannot upload")
        owner_id = ctx.user_id if not ctx.is_service else SERVICE_USER_ID
        now = _utcnow_iso()
        suffix = Path(name).suffix or ""
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO files(name, owner_id, mime_type, size, created_at) VALUES (?,?,?,?,?)",
                (name, owner_id, mime, len(content), now),
            )
            file_id = int(cur.lastrowid)
            self._conn.commit()
            self._file_path(file_id, suffix).write_bytes(content)
            if public_read:
                self._conn.execute(
                    """INSERT OR REPLACE INTO permissions(target_type, target_id, subject_type, subject_id, level)
                       VALUES (?,?,?,?,?)""",
                    (TargetType.FILE.value, file_id, SubjectType.PUBLIC.value, 0, PermLevel.READ.value),
                )
                self._conn.commit()
        return self._get_file(file_id)

    def _get_file(self, file_id: int) -> File:
        row = self._conn.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
        if row is None:
            raise NotFound(f"file {file_id}")
        return File(
            id=int(row["id"]),
            name=row["name"],
            owner_id=int(row["owner_id"]),
            mime_type=row["mime_type"],
            size=int(row["size"]),
            created_at=_parse_dt(row["created_at"]),
        )

    def read_file_meta(self, ctx: UserContext, file_id: int) -> File:
        f = self._get_file(file_id)
        if not self._can(ctx, TargetType.FILE, file_id, PermLevel.READ, owner_id=f.owner_id):
            raise PermissionDenied(f"cannot read file {file_id}")
        return f

    def read_file_bytes(self, ctx: UserContext, file_id: int) -> tuple[File, bytes]:
        f = self.read_file_meta(ctx, file_id)
        suffix = Path(f.name).suffix or ""
        return f, self._file_path(file_id, suffix).read_bytes()

    def delete_file(self, ctx: UserContext, file_id: int) -> None:
        f = self._get_file(file_id)
        if not self._can(ctx, TargetType.FILE, file_id, PermLevel.EDIT, owner_id=f.owner_id):
            raise PermissionDenied(f"cannot delete file {file_id}")
        with self._lock:
            self._conn.execute("DELETE FROM files WHERE id=?", (file_id,))
            self._conn.execute("DELETE FROM permissions WHERE target_type=? AND target_id=?", (TargetType.FILE.value, file_id))
            self._conn.execute("DELETE FROM links WHERE target_type=? AND target_id=?", (TargetType.FILE.value, file_id))
            self._conn.commit()
        suffix = Path(f.name).suffix or ""
        p = self._file_path(file_id, suffix)
        if p.exists():
            p.unlink()

    # ------------- links + graph -------------

    def _reindex_links(self, source_doc_id: int, content: str) -> None:
        parsed = parse_links(content)
        self._conn.execute("DELETE FROM links WHERE source_doc_id=?", (source_doc_id,))
        for pl in parsed:
            if pl.target_type == TargetType.DOC:
                row = self._conn.execute("SELECT id FROM docs WHERE slug=?", (pl.target_ref,)).fetchone()
                if row is None:
                    continue  # dangling link; we don't store unresolved refs
                target_id = int(row["id"])
            else:
                try:
                    target_id = int(pl.target_ref)
                except ValueError:
                    continue
                if self._conn.execute("SELECT 1 FROM files WHERE id=?", (target_id,)).fetchone() is None:
                    continue
            self._conn.execute(
                """INSERT INTO links(source_doc_id, target_type, target_id, anchor_text, position)
                   VALUES (?,?,?,?,?)""",
                (source_doc_id, pl.target_type.value, target_id, pl.anchor_text, pl.position),
            )
        self._conn.commit()

    def _resolve_dangling_refs_to_doc(self, new_slug: str) -> None:
        """Re-scan existing docs for any markdown refs to new_slug and add link rows.

        Called whenever a new doc is created — handles the case where a doc was
        written referencing a slug that didn't exist yet.
        """
        rows = self._conn.execute("SELECT id, slug, content FROM docs").fetchall()
        new_id_row = self._conn.execute("SELECT id FROM docs WHERE slug=?", (new_slug,)).fetchone()
        if new_id_row is None:
            return
        new_id = int(new_id_row["id"])
        for r in rows:
            src_id = int(r["id"])
            if src_id == new_id:
                continue
            content = r["content"] or ""
            if f"doc:{new_slug}" not in content and f"[[{new_slug}" not in content:
                continue
            # cheap: re-run the full parser for this doc; idempotent
            self._reindex_links(src_id, content)

    def outbound_links(self, ctx: UserContext, doc_id: int) -> list[Link]:
        # caller must already be allowed to read doc; we filter targets by readability too
        rows = self._conn.execute(
            "SELECT * FROM links WHERE source_doc_id=? ORDER BY position",
            (doc_id,),
        ).fetchall()
        out: list[Link] = []
        for r in rows:
            tt = TargetType(r["target_type"])
            tid = int(r["target_id"])
            if self._can(ctx, tt, tid, PermLevel.READ):
                out.append(
                    Link(
                        id=int(r["id"]),
                        source_doc_id=int(r["source_doc_id"]),
                        target_type=tt,
                        target_id=tid,
                        anchor_text=r["anchor_text"],
                        position=int(r["position"]),
                    )
                )
        return out

    def backlinks(self, ctx: UserContext, target_type: TargetType, target_id: int) -> list[Link]:
        rows = self._conn.execute(
            "SELECT * FROM links WHERE target_type=? AND target_id=?",
            (target_type.value, target_id),
        ).fetchall()
        out: list[Link] = []
        for r in rows:
            src_id = int(r["source_doc_id"])
            if self._can(ctx, TargetType.DOC, src_id, PermLevel.READ):
                out.append(
                    Link(
                        id=int(r["id"]),
                        source_doc_id=src_id,
                        target_type=TargetType(r["target_type"]),
                        target_id=int(r["target_id"]),
                        anchor_text=r["anchor_text"],
                        position=int(r["position"]),
                    )
                )
        return out

    # ------------- access log + adaptive topology hooks -------------

    def _record_access(self, user_id: int, doc_id: int) -> None:
        try:
            self._conn.execute(
                "INSERT INTO access_log(user_id, doc_id, accessed_at) VALUES (?,?,?)",
                (user_id, doc_id, _utcnow_iso()),
            )
            self._conn.commit()
        except sqlite3.Error:
            pass  # access logging is best-effort

    def hot_docs(self, ctx: UserContext, *, since_days: int = 7, limit: int = 20) -> list[tuple[DocSummary, int]]:
        """Return (doc, access_count) for the most-accessed docs the caller can read."""
        rows = self._conn.execute(
            f"""SELECT d.*, COUNT(a.id) AS hits FROM docs d
                JOIN access_log a ON a.doc_id = d.id
                WHERE a.accessed_at > datetime('now', '-{int(since_days)} days')
                GROUP BY d.id ORDER BY hits DESC LIMIT ?""",
            (limit * 4,),  # over-fetch so post-filter still yields enough
        ).fetchall()
        out: list[tuple[DocSummary, int]] = []
        for r in rows:
            if self._can(ctx, TargetType.DOC, int(r["id"]), PermLevel.READ, owner_id=int(r["owner_id"])):
                out.append((self._row_to_summary(r), int(r["hits"])))
            if len(out) >= limit:
                break
        return out

    # ------------- root index -------------

    ROOT_SLUG = "root"

    def _ensure_root_index(self) -> None:
        row = self._conn.execute("SELECT id FROM docs WHERE slug=?", (self.ROOT_SLUG,)).fetchone()
        if row is not None:
            return
        # Create as service-owned, world-readable.
        now = _utcnow_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO docs(slug, title, owner_id, is_index, content, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (self.ROOT_SLUG, "Root Index", SERVICE_USER_ID, 1, _DEFAULT_ROOT_CONTENT, now, now),
            )
            doc_id = int(cur.lastrowid)
            self._conn.execute(
                """INSERT OR REPLACE INTO permissions(target_type, target_id, subject_type, subject_id, level)
                   VALUES (?,?,?,?,?)""",
                (TargetType.DOC.value, doc_id, SubjectType.PUBLIC.value, 0, PermLevel.READ.value),
            )
            self._conn.commit()

    def get_root(self, ctx: UserContext) -> Doc:
        return self.read_doc(ctx, self.ROOT_SLUG)

    AUTO_START = "<!-- AUTO:START -->"
    AUTO_END = "<!-- AUTO:END -->"

    def maintain(self) -> dict:
        """Adaptive-topology maintenance — runs as deterministic system code.

        Rebuilds the auto-managed block of the root index with the most frequently
        accessed and most recently updated public docs, giving hot docs a shortcut
        link close to the entry point. This used to live in a dedicated note-keeping
        agent; it is now part of the graph layer itself (no LLM needed) and is driven
        by the background scheduler. Human-authored content outside the AUTO markers
        is preserved.
        """
        ctx = UserContext.service()
        try:
            root = self.get_root(ctx)
        except NotFound:
            return {"ok": False, "reason": "root not found"}

        hot = self.hot_docs(ctx, since_days=7, limit=10)
        recent = self.list_accessible_docs(ctx, limit=10)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        hot_section = "## Frequently accessed\n"
        hot_lines = [
            f"- [{d.title}](doc:{d.slug}) — {hits} hits"
            for d, hits in hot
            if d.slug != self.ROOT_SLUG
        ]
        hot_section += ("\n".join(hot_lines) if hot_lines else "_(no access yet)_") + "\n"

        recent_section = "## Recently updated\n"
        recent_lines = [
            f"- [{d.title}](doc:{d.slug})"
            for d in recent[:8]
            if d.slug != self.ROOT_SLUG
        ]
        recent_section += ("\n".join(recent_lines) if recent_lines else "_(nothing yet)_") + "\n"

        auto_block = f"{self.AUTO_START}\n_Updated {now}_\n\n{hot_section}\n{recent_section}\n{self.AUTO_END}"

        existing = root.content
        if self.AUTO_START in existing and self.AUTO_END in existing:
            new_content = re.sub(
                rf"{re.escape(self.AUTO_START)}.*?{re.escape(self.AUTO_END)}",
                lambda _m: auto_block,
                existing,
                flags=re.DOTALL,
            )
        else:
            new_content = existing.rstrip() + "\n\n" + auto_block + "\n"

        if new_content != existing:
            self.update_doc(ctx, root.id, content=new_content)
        return {"ok": True, "hot": len(hot), "recent": len(recent)}

    # ------------- graph view (for agents + human navigation) -------------

    def graph_view(self, ctx: UserContext, *, limit: int = 500) -> dict:
        """Return the slice of the knowledge graph the caller can see.

        Nodes are readable docs plus any readable files they link to (files are leaf
        nodes — they're only ever link targets). Edges are doc→doc and doc→file links
        where both endpoints are visible to the caller. Drives both the human graph
        view in the frontend and any agent that wants to reason over topology.
        """
        doc_rows = self._conn.execute(
            "SELECT id, slug, title, owner_id, is_index FROM docs ORDER BY updated_at DESC"
        ).fetchall()
        visible: dict[int, sqlite3.Row] = {}
        for r in doc_rows:
            if len(visible) >= limit:
                break
            if self._can(ctx, TargetType.DOC, int(r["id"]), PermLevel.READ, owner_id=int(r["owner_id"])):
                visible[int(r["id"])] = r

        nodes: list[dict] = [
            {
                "key": f"doc:{rid}",
                "type": "doc",
                "id": rid,
                "slug": r["slug"],
                "title": r["title"],
                "is_index": bool(r["is_index"]),
                "is_root": r["slug"] == self.ROOT_SLUG,
            }
            for rid, r in visible.items()
        ]

        edges: list[dict] = []
        file_ids: set[int] = set()
        link_rows = self._conn.execute(
            "SELECT source_doc_id, target_type, target_id, anchor_text FROM links"
        ).fetchall()
        for l in link_rows:
            src = int(l["source_doc_id"])
            if src not in visible:
                continue
            tid = int(l["target_id"])
            if l["target_type"] == TargetType.DOC.value:
                if tid in visible:
                    edges.append({"source": f"doc:{src}", "target": f"doc:{tid}", "anchor": l["anchor_text"]})
            elif self._can(ctx, TargetType.FILE, tid, PermLevel.READ):
                edges.append({"source": f"doc:{src}", "target": f"file:{tid}", "anchor": l["anchor_text"]})
                file_ids.add(tid)

        for fid in file_ids:
            f = self._get_file(fid)
            nodes.append(
                {
                    "key": f"file:{fid}",
                    "type": "file",
                    "id": fid,
                    "slug": None,
                    "title": f.name,
                    "is_index": False,
                    "is_root": False,
                }
            )
        return {"nodes": nodes, "edges": edges}


_DEFAULT_ROOT_CONTENT = """# Root Index

This is the canonical entry point of the unified knowledge graph — one network of
markdown docs and binary files shared by every user, where each viewer only sees the
nodes they're allowed to access.

The block between the AUTO markers below is refreshed automatically by the graph
layer's maintenance pass: frequently accessed and recently updated docs are surfaced
here as shortcut links so the busiest parts of the graph stay close to the entry
point. Anything you write outside those markers is preserved.

<!-- AUTO:START -->
_(maintenance has not run yet)_
<!-- AUTO:END -->
"""
