"""Lesezeichen/Gliederung eines PDFs als Baum."""

from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf


@dataclass
class OutlineNode:
    title: str
    page: int  # 0-basiert, -1 wenn das Ziel keine Seite im Dokument ist
    top: float | None = None  # y-Position in Punkt (sichtbare Koordinaten), falls bekannt
    children: list[OutlineNode] = field(default_factory=list)


def get_outline(doc: pymupdf.Document) -> list[OutlineNode]:
    roots: list[OutlineNode] = []
    stack: list[tuple[int, OutlineNode]] = []
    for entry in doc.get_toc(simple=False):
        level, title, page_no = entry[0], entry[1], entry[2]
        dest = entry[3] if len(entry) > 3 and isinstance(entry[3], dict) else {}
        top = None
        to = dest.get("to")
        if to is not None and 1 <= page_no <= doc.page_count:
            try:
                top = float(to.y)
            except (AttributeError, TypeError):
                top = None
        node = OutlineNode((title or "").strip() or "(ohne Titel)", page_no - 1, top)
        while stack and stack[-1][0] >= level:
            stack.pop()
        if stack:
            stack[-1][1].children.append(node)
        else:
            roots.append(node)
        stack.append((level, node))
    return roots
