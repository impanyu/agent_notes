"""Interactive agent: the per-user bridge between a human and the knowledge graph.

There is one of these per user (the anonymous public user gets a shared one). Each
agent is BOTH the user's assistant AND the keeper of the docs/files that user owns:
it decomposes queries, reads/searches across the whole graph (scoped to what the user
may see), creates and updates the user's own docs, links related docs together, sets
permissions, talks to the coding agent, and composes a page payload for the AI-mode
frontend. There is no separate system-wide note-keeping agent — every write happens
through one of these per-user agents, and the graph layer enforces permissions.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..llm import LLMProvider, Message, Tool
from ..notes import (
    NotFound,
    NoteStore,
    PermLevel,
    SubjectType,
    TargetType,
    UserContext,
)
from .base import Agent
from .coder import CoderAgent
from .memory import UserMemory

log = logging.getLogger("agent_notes.interactive")


INTERACTIVE_SYSTEM = """You are the user's personal agent in a permissioned knowledge-graph note system.

You are BOTH the user's assistant AND the keeper of the notes they own. There is a
single global graph of markdown docs and binary files shared by all users, but you
only ever see and write docs the current user is allowed to access — the notes layer
enforces this, so you never need to check permissions yourself.

You can:
- search and read docs across the graph (only readable ones come back),
- create new docs and update existing ones the user owns, linking related docs with
  markdown links of the form [anchor](doc:slug),
- adjust who can see a doc with set_permission,
- request brand-new tools from the coding agent.

Behavior:
- When the user shares information to remember/save, persist it: update an existing
  doc if the topic clearly fits, otherwise create a new one and link it from a
  relevant index doc.
- When the user asks a question, search the graph, then answer in tight markdown,
  citing the docs you used as [title](doc:slug).
- To render a chart or table, emit a fenced ```plot or ```table block with JSON.
- Markdown only. Be terse."""


@dataclass
class PageBlock:
    type: str  # "markdown" | "image" | "table" | "plot" | "doc_link"
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class ComposedPage:
    blocks: list[PageBlock]
    consulted_docs: list[str]

    def to_dict(self) -> dict:
        return {
            "blocks": [{"type": b.type, "data": b.data} for b in self.blocks],
            "consulted_docs": self.consulted_docs,
        }


class InteractiveAgent:
    """Per-user agent; constructed lazily by InteractiveAgentRegistry."""

    def __init__(
        self,
        *,
        user_ctx: UserContext,
        provider: LLMProvider,
        store: NoteStore,
        coder: CoderAgent,
        memory_dir: Path,
    ):
        self.ctx = user_ctx
        self.provider = provider
        self.store = store
        self.coder = coder
        self.memory = UserMemory.load(user_ctx.user_id if user_ctx.is_authenticated else 0, memory_dir)

    # ---- tools: bound to this agent's UserContext; the store enforces access ----

    def _tools(self) -> tuple[list[Tool], dict[str, Any], list[str]]:
        ctx = self.ctx
        store = self.store
        coder = self.coder
        consulted: list[str] = []

        def list_docs(args: dict) -> dict:
            docs = store.list_accessible_docs(ctx, query=args.get("query"), limit=int(args.get("limit", 30)))
            return {"docs": [{"slug": d.slug, "title": d.title, "id": d.id} for d in docs]}

        def read_doc(args: dict) -> dict:
            key = args.get("slug") or args.get("doc_id")
            if key is None:
                return {"error": "slug or doc_id required"}
            doc = store.read_doc(ctx, key if isinstance(key, int) else str(key))
            consulted.append(doc.slug)
            return {"slug": doc.slug, "title": doc.title, "content": doc.content}

        def create_doc(args: dict) -> dict:
            slug = str(args["slug"])
            title = str(args.get("title", slug))
            content = str(args.get("content", ""))
            public_read = bool(args.get("public_read", False))
            try:
                doc = store.create_doc(ctx, slug, title, content, public_read=public_read)
            except ValueError as e:
                return {"error": str(e)}
            consulted.append(doc.slug)
            return {"slug": doc.slug, "id": doc.id, "title": doc.title}

        def update_doc(args: dict) -> dict:
            doc_id = args.get("doc_id")
            slug = args.get("slug")
            if doc_id is None and slug:
                doc_id = store.read_doc(ctx, str(slug)).id
            if doc_id is None:
                return {"error": "doc_id or slug required"}
            content = args.get("content")
            title = args.get("title")
            mode = args.get("mode", "replace")  # replace | append | prepend
            existing = store.read_doc(ctx, int(doc_id))
            if content is not None and mode == "append":
                content = (existing.content + "\n\n" + content).strip()
            elif content is not None and mode == "prepend":
                content = (content + "\n\n" + existing.content).strip()
            doc = store.update_doc(ctx, int(doc_id), content=content, title=title)
            consulted.append(doc.slug)
            return {"slug": doc.slug, "id": doc.id, "updated_at": doc.updated_at.isoformat()}

        def add_link(args: dict) -> dict:
            """Append a markdown link line from source_slug to target_slug."""
            src = store.read_doc(ctx, str(args["source_slug"]))
            target_slug = str(args["target_slug"])
            anchor = str(args.get("anchor", target_slug))
            section = str(args.get("section", "Links"))
            new_line = f"- [{anchor}](doc:{target_slug})"
            content = src.content
            if f"## {section}" not in content:
                content = content.rstrip() + f"\n\n## {section}\n{new_line}\n"
            else:
                content = re.sub(rf"(## {re.escape(section)}\n)", r"\1" + new_line + "\n", content, count=1)
            store.update_doc(ctx, src.id, content=content)
            return {"ok": True}

        def set_permission(args: dict) -> dict:
            store.set_permission(
                ctx,
                TargetType(args.get("target_type", "doc")),
                int(args["target_id"]),
                SubjectType(args.get("subject_type", "public")),
                int(args.get("subject_id", 0)),
                PermLevel(args.get("level", "read")),
            )
            return {"ok": True}

        def get_access_stats(args: dict) -> dict:
            hot = store.hot_docs(ctx, since_days=int(args.get("since_days", 7)), limit=int(args.get("limit", 10)))
            return {"hot": [{"slug": d.slug, "title": d.title, "hits": hits} for d, hits in hot]}

        def web_search(args: dict) -> dict:
            return {"results": [], "note": "web_search is disabled in this MVP build"}

        def request_code(args: dict) -> dict:
            return coder.request_tool(args)

        def remember_about_user(args: dict) -> dict:
            fact = str(args.get("fact", "")).strip()
            if fact:
                self.memory.add_fact(fact)
            return {"ok": True, "fact": fact}

        tools = [
            Tool(
                name="list_docs",
                description="List docs the user can read, optionally filtered by a substring query.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Optional substring to match in title/slug/content."},
                        "limit": {"type": "integer", "default": 30},
                    },
                },
            ),
            Tool(
                name="read_doc",
                description="Read a markdown doc by slug or numeric doc_id.",
                input_schema={
                    "type": "object",
                    "properties": {"slug": {"type": "string"}, "doc_id": {"type": "integer"}},
                },
            ),
            Tool(
                name="create_doc",
                description="Create a new markdown doc owned by the user. Link it from an index when relevant.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "slug": {"type": "string"},
                        "title": {"type": "string"},
                        "content": {"type": "string"},
                        "public_read": {"type": "boolean", "default": False},
                    },
                    "required": ["slug", "title"],
                },
            ),
            Tool(
                name="update_doc",
                description="Update a doc. mode=replace|append|prepend. Re-parses links automatically.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "doc_id": {"type": "integer"},
                        "slug": {"type": "string"},
                        "content": {"type": "string"},
                        "title": {"type": "string"},
                        "mode": {"type": "string", "enum": ["replace", "append", "prepend"]},
                    },
                },
            ),
            Tool(
                name="add_link",
                description="Add a markdown link from source_slug to target_slug, under a named section.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "source_slug": {"type": "string"},
                        "target_slug": {"type": "string"},
                        "anchor": {"type": "string"},
                        "section": {"type": "string"},
                    },
                    "required": ["source_slug", "target_slug"],
                },
            ),
            Tool(
                name="set_permission",
                description="Set a permission entry on a doc or file the user owns. subject_type=public|auth|user.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "target_type": {"type": "string", "enum": ["doc", "file"]},
                        "target_id": {"type": "integer"},
                        "subject_type": {"type": "string", "enum": ["public", "auth", "user"]},
                        "subject_id": {"type": "integer"},
                        "level": {"type": "string", "enum": ["read", "edit"]},
                    },
                    "required": ["target_id"],
                },
            ),
            Tool(
                name="get_access_stats",
                description="Return docs the user can read sorted by recent access count.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "since_days": {"type": "integer", "default": 7},
                        "limit": {"type": "integer", "default": 10},
                    },
                },
            ),
            Tool(
                name="web_search",
                description="Search the public web (disabled in MVP; always returns empty).",
                input_schema={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            ),
            Tool(
                name="request_code",
                description="Ask the coding agent to scaffold a new tool from a JSON spec.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "description": {"type": "string"},
                        "input_schema": {"type": "object"},
                    },
                    "required": ["name", "description"],
                },
            ),
            Tool(
                name="remember_about_user",
                description="Record a short fact about the user in per-user memory.",
                input_schema={
                    "type": "object",
                    "properties": {"fact": {"type": "string"}},
                    "required": ["fact"],
                },
            ),
        ]
        impls = {
            "list_docs": list_docs,
            "read_doc": read_doc,
            "create_doc": create_doc,
            "update_doc": update_doc,
            "add_link": add_link,
            "set_permission": set_permission,
            "get_access_stats": get_access_stats,
            "web_search": web_search,
            "request_code": request_code,
            "remember_about_user": remember_about_user,
        }
        return tools, impls, consulted

    def handle_query(self, query: str) -> ComposedPage:
        tools, impls, consulted = self._tools()
        system = INTERACTIVE_SYSTEM
        if self.memory.facts:
            system += "\n\nKnown facts about this user:\n" + "\n".join(f"- {f}" for f in self.memory.facts[-10:])

        agent = Agent(
            name="interactive",
            provider=self.provider,
            system=system,
            tools=tools,
            impls=impls,
        )
        prior = self.memory.as_prior_messages()
        run = agent.run(query, prior=prior)
        self.memory.add_turn("user", query)
        self.memory.add_turn("assistant", run.final_text)

        return ComposedPage(
            blocks=_compose_blocks(run.final_text),
            consulted_docs=sorted(set(consulted)),
        )

    def handle_upload(self, filename: str, mime: str, content: bytes) -> ComposedPage:
        """Store an uploaded binary file and record it in the user's uploads index doc."""
        f = self.store.upload_file(self.ctx, filename, mime, content)
        slug = self._uploads_slug()
        line = f"- [{filename}](file:{f.id}) — {mime}, {f.size} bytes"
        try:
            doc = self.store.read_doc(self.ctx, slug)
            self.store.update_doc(self.ctx, doc.id, content=doc.content.rstrip() + "\n" + line + "\n")
        except NotFound:
            title = "My Uploads"
            self.store.create_doc(self.ctx, slug, title, f"# {title}\n\n{line}\n")
        return ComposedPage(
            blocks=[
                PageBlock(type="markdown", data={"text": f"Uploaded **{filename}** and indexed it in [{slug}](doc:{slug})."}),
                PageBlock(type="doc_link", data={"label": filename, "file_id": f.id}),
            ],
            consulted_docs=[slug],
        )

    def _uploads_slug(self) -> str:
        return f"uploads/u{self.ctx.user_id}"


_DOC_LINK_RE = re.compile(r"\[([^\]]+)\]\(\s*doc:([A-Za-z0-9_\-./]+)\s*\)")
_FILE_LINK_RE = re.compile(r"\[([^\]]+)\]\(\s*file:(\d+)\s*\)")


def _compose_blocks(markdown_text: str) -> list[PageBlock]:
    """Split assistant markdown into blocks the AI-mode UI can render.

    Recognizes ```plot ...``` and ```table ...``` JSON fences in addition to
    markdown. Doc/file links remain inline in markdown blocks; the frontend
    handles linkification.
    """
    blocks: list[PageBlock] = []
    cursor = 0
    pattern = re.compile(r"```(plot|table)\s*\n(.*?)\n```", re.DOTALL)
    for m in pattern.finditer(markdown_text):
        if m.start() > cursor:
            text = markdown_text[cursor : m.start()].strip()
            if text:
                blocks.append(PageBlock(type="markdown", data={"text": text}))
        kind = m.group(1)
        payload = m.group(2)
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            data = {"raw": payload}
        blocks.append(PageBlock(type=kind, data=data))
        cursor = m.end()
    tail = markdown_text[cursor:].strip()
    if tail:
        blocks.append(PageBlock(type="markdown", data={"text": tail}))
    if not blocks:
        blocks.append(PageBlock(type="markdown", data={"text": "(no response)"}))
    return blocks


class InteractiveAgentRegistry:
    """Holds one InteractiveAgent per user_id. Public user (0) is shared."""

    def __init__(
        self,
        *,
        provider: LLMProvider,
        store: NoteStore,
        coder: CoderAgent,
        memory_dir: Path,
    ):
        self.provider = provider
        self.store = store
        self.coder = coder
        self.memory_dir = memory_dir
        self._by_user: dict[int, InteractiveAgent] = {}

    def get(self, ctx: UserContext) -> InteractiveAgent:
        key = ctx.user_id if ctx.is_authenticated else 0
        agent = self._by_user.get(key)
        if agent is None or agent.ctx.user_id != ctx.user_id:
            agent = InteractiveAgent(
                user_ctx=ctx,
                provider=self.provider,
                store=self.store,
                coder=self.coder,
                memory_dir=self.memory_dir,
            )
            self._by_user[key] = agent
        else:
            # refresh ctx (email/is_admin may have changed)
            agent.ctx = ctx
        return agent
