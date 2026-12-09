"""Fact tables cite each source once. Plain Python, no AI.

A fact base row used to carry its source three times: after the value, after the quote and in the Source column.
The [src: ...] tags were close to half the characters of a fact base, read again on every turn by every helper
that gets it. Now the Source column is enough: a row's value and quote may leave the tag out.

    expand(text)   puts the row's Source into the value and quote cells that lack a tag (in memory only), so the
                   checker, the ledger and the clickable source links work the same on old and new files
    compact(text)  the reverse, for bundles: drops a tag that only repeats the row's own Source
"""
from __future__ import annotations

import re

TAG = re.compile(r"\[(?:src|calc|skip|macro|tracker|mark|mine)\b[^\]]*\]", re.I)
SRC = re.compile(r"\s*\[src:\s*([^\]]+)\]")
HAS_NUMBER = re.compile(r"\d")


def _cells(line: str) -> list[str] | None:
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")) or len(s) < 3:
        return None
    return [c.strip() for c in s[1:-1].split("|")]


def _is_rule(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-+:?", c or "-") for c in cells)


def _rows(text: str):
    """Yield (index, cells, quote col, value col, source col) for each body row of a fact table."""
    lines = text.split("\n")
    head = None
    for i, line in enumerate(lines):
        cells = _cells(line)
        if cells is None:
            head = None
            continue
        low = [c.lower() for c in cells]
        if "source" in low and ("exact quote" in low or "quote" in low):
            q = low.index("exact quote") if "exact quote" in low else low.index("quote")
            head = (q, low.index("value") if "value" in low else None, low.index("source"))
            continue
        if head is None or _is_rule(cells):
            continue
        yield lines, i, cells, head


def _source(cell: str) -> str:
    m = SRC.search(cell)
    return (m.group(1) if m else TAG.sub("", cell)).strip().strip("`")


def expand(text: str) -> str:
    if "|" not in text:
        return text
    lines = None
    for lines, i, cells, (q, v, s) in _rows(text):
        if len(cells) <= max(q, s, v or 0):
            continue
        src = _source(cells[s])
        if not src:
            continue
        changed = False
        if cells[q] and not TAG.search(cells[q]):
            cells[q] = f"{cells[q]} [src: {src}]"
            changed = True
        if v is not None and cells[v] and HAS_NUMBER.search(cells[v]) and not TAG.search(cells[v]):
            cells[v] = f"{cells[v]} [src: {src}]"
            changed = True
        if changed:
            lines[i] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) if lines is not None else text


def compact(text: str) -> str:
    if "|" not in text:
        return text
    lines = None
    for lines, i, cells, (q, v, s) in _rows(text):
        if len(cells) <= max(q, s, v or 0):
            continue
        src = _source(cells[s])
        if not src:
            continue
        for c in [q] + ([v] if v is not None else []):
            m = SRC.search(cells[c])
            if m and m.group(1).strip() == src:
                cells[c] = SRC.sub("", cells[c], count=1).strip()
        lines[i] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) if lines is not None else text
