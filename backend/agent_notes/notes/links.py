from __future__ import annotations

import re
from dataclasses import dataclass

from .models import TargetType

# Markdown-style links: [anchor](doc:slug)  or  [anchor](file:42)
# Plus wiki-style: [[slug]] or [[slug|anchor]]
_MD_LINK = re.compile(r"\[([^\]]+)\]\(\s*(doc|file):([A-Za-z0-9_\-./]+)\s*\)")
_WIKI_LINK = re.compile(r"\[\[\s*([A-Za-z0-9_\-./]+)(?:\|([^\]]+))?\s*\]\]")


@dataclass
class ParsedLink:
    target_type: TargetType
    target_ref: str  # slug for docs, id-as-string for files (resolved later)
    anchor_text: str
    position: int


def parse_links(markdown: str) -> list[ParsedLink]:
    out: list[ParsedLink] = []
    for m in _MD_LINK.finditer(markdown):
        anchor, kind, ref = m.group(1), m.group(2), m.group(3)
        out.append(
            ParsedLink(
                target_type=TargetType.DOC if kind == "doc" else TargetType.FILE,
                target_ref=ref,
                anchor_text=anchor,
                position=m.start(),
            )
        )
    for m in _WIKI_LINK.finditer(markdown):
        slug = m.group(1)
        anchor = m.group(2) or slug
        out.append(
            ParsedLink(
                target_type=TargetType.DOC,
                target_ref=slug,
                anchor_text=anchor,
                position=m.start(),
            )
        )
    out.sort(key=lambda l: l.position)
    return out
