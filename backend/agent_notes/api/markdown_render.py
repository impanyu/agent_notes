"""Tiny markdown→HTML renderer for raw mode.

Intentionally minimal — no external dep. Handles headings, paragraphs, lists,
inline `code`, **bold**, *italic*, and our doc:/file: link forms (and wikilinks).
"""
from __future__ import annotations

import html
import re


_DOC_LINK = re.compile(r"\[([^\]]+)\]\(\s*doc:([A-Za-z0-9_\-./]+)\s*\)")
_FILE_LINK = re.compile(r"\[([^\]]+)\]\(\s*file:(\d+)\s*\)")
_WIKI_LINK = re.compile(r"\[\[\s*([A-Za-z0-9_\-./]+)(?:\|([^\]]+))?\s*\]\]")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITAL = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_CODE = re.compile(r"`([^`]+)`")


def _inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = _DOC_LINK.sub(lambda m: f'<a class="doc-link" href="/raw/{m.group(2)}">{m.group(1)}</a>', text)
    text = _FILE_LINK.sub(lambda m: f'<a class="file-link" href="/api/raw/files/{m.group(2)}">{m.group(1)}</a>', text)
    text = _WIKI_LINK.sub(lambda m: f'<a class="doc-link" href="/raw/{m.group(1)}">{m.group(2) or m.group(1)}</a>', text)
    text = _CODE.sub(r"<code>\1</code>", text)
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _ITAL.sub(r"<em>\1</em>", text)
    return text


def render_markdown(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        # Heading
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
            continue
        # HTML comment passthrough
        if stripped.startswith("<!--") and stripped.endswith("-->"):
            i += 1
            continue
        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < len(lines) and re.match(r"^[-*+]\s+", lines[i].strip()):
                items.append(_inline(re.sub(r"^[-*+]\s+", "", lines[i].strip())))
                i += 1
            out.append("<ul>" + "".join(f"<li>{it}</li>" for it in items) + "</ul>")
            continue
        # Paragraph (collect until blank)
        paragraph: list[str] = []
        while i < len(lines) and lines[i].strip():
            paragraph.append(lines[i])
            i += 1
        out.append("<p>" + _inline(" ".join(p.strip() for p in paragraph)) + "</p>")
    return "\n".join(out)
