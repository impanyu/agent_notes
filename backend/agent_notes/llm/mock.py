"""Deterministic mock LLM provider.

Lets the whole agent loop run without an API key. It's intentionally rule-based —
keyword-driven tool selection — so tests and dev flows are reproducible.
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from .provider import Message, Response, Tool, ToolCall


def _new_id() -> str:
    return f"tool_{uuid.uuid4().hex[:8]}"


def _last_user_text(messages: list[Message]) -> str:
    for m in reversed(messages):
        if m.role == "user":
            return m.content
    return ""


def _tool_result(messages: list[Message], name: str) -> str | None:
    for m in reversed(messages):
        if m.role == "tool" and m.tool_name == name:
            return m.content
    return None


def _tools_by_name(tools: list[Tool]) -> dict[str, Tool]:
    return {t.name: t for t in tools}


class MockProvider:
    """Pattern-matching mock.

    Behavior is intentionally narrow: covers "save this", "take notes",
    "what do I know about X", and basic doc lookup. Falls through to a polite
    text answer when no pattern matches.
    """

    def chat(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[Tool],
        max_tokens: int = 1024,
    ) -> Response:
        text = _last_user_text(messages).strip()
        lower = text.lower()
        names = _tools_by_name(tools)

        # If we already invoked a tool in this loop, summarize the result and stop.
        last_tool_msg = next((m for m in reversed(messages) if m.role == "tool"), None)
        if last_tool_msg is not None:
            summary = self._summarize_tool_result(last_tool_msg, text)
            return Response(text=summary, tool_calls=[], stop_reason="end_turn")

        # "take notes" / "save this" / "remember"
        if any(kw in lower for kw in ("take notes", "save this", "save these", "remember this", "note this")):
            if "take_notes" in names:
                return Response(
                    text="",
                    tool_calls=[
                        ToolCall(id=_new_id(), name="take_notes", args={"content": text, "hints": ""})
                    ],
                    stop_reason="tool_use",
                )
            if "create_doc" in names:
                slug = _slugify(text)[:40] or f"note-{uuid.uuid4().hex[:6]}"
                return Response(
                    text="",
                    tool_calls=[
                        ToolCall(
                            id=_new_id(),
                            name="create_doc",
                            args={"slug": slug, "title": text[:80] or "Untitled", "content": text},
                        )
                    ],
                    stop_reason="tool_use",
                )

        # "what do I know about ..." / "find ..." / "search ..."
        if any(kw in lower for kw in ("what do i know", "find ", "search ", "look up", "tell me about")):
            query = text
            for prefix in ("what do i know about", "find", "search", "look up", "tell me about"):
                idx = lower.find(prefix)
                if idx >= 0:
                    query = text[idx + len(prefix):].strip(" ?:.")
                    break
            if "list_docs" in names:
                return Response(
                    text="",
                    tool_calls=[ToolCall(id=_new_id(), name="list_docs", args={"query": query or text})],
                    stop_reason="tool_use",
                )

        # "maintain" / "tidy" / "restructure" — note-keeper maintenance hint
        if any(kw in lower for kw in ("maintain", "tidy", "restructure", "reorganize")):
            if "get_access_stats" in names:
                return Response(
                    text="",
                    tool_calls=[ToolCall(id=_new_id(), name="get_access_stats", args={})],
                    stop_reason="tool_use",
                )

        # default: a short text answer (no tools)
        if not text:
            return Response(text="(empty query)", tool_calls=[], stop_reason="end_turn")
        return Response(
            text=f"[mock] I read your message: {text[:160]}",
            tool_calls=[],
            stop_reason="end_turn",
        )

    def _summarize_tool_result(self, tool_msg: Message, original_user_text: str) -> str:
        # Try to render the JSON result compactly; fall back to raw text.
        try:
            data = json.loads(tool_msg.content)
            if isinstance(data, dict):
                if "doc_id" in data or "slug" in data:
                    return f"Saved: {data.get('title', data.get('slug'))} ({data.get('slug') or data.get('doc_id')})"
                if "answer" in data:
                    return str(data["answer"])
                if "docs" in data and isinstance(data["docs"], list):
                    lines = [f"- [{d.get('title', d.get('slug'))}](doc:{d['slug']})" for d in data["docs"][:10]]
                    if not lines:
                        return "I didn't find any matching docs you can read."
                    return "Here is what I found:\n" + "\n".join(lines)
            return f"Done. ({tool_msg.tool_name})"
        except Exception:
            return tool_msg.content[:400]


def _slugify(text: str) -> str:
    import re

    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s or "note"
