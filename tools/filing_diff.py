"""Filing diff: shows only what changed between two filings (e.g. Q2 vs Q3 10-Q).

No AI. It splits both filings into sentences, lines them up, and prints:
    ADDED    sentences that are new this quarter
    REMOVED  sentences that were dropped
    CHANGED  sentences that were edited, with the edit marked [-old-]{+new+}
Anything identical is left out, so you only read what moved.

Works on .txt .md .htm/.html (EDGAR downloads) and, if installed, .pdf.

Usage:
    python tools/filing_diff.py OLD_FILE NEW_FILE
    python tools/filing_diff.py OLD NEW --risk-factors          # only "Item 1A. Risk Factors"
    python tools/filing_diff.py OLD NEW --start "Liquidity" --end "Item 4"
    python tools/filing_diff.py OLD NEW --out names/CBRS/notes/q3_vs_q2_diff.md
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawtext import read_text  # noqa: E402

RISK_START = r"item\s*1a\.?\s*[-:–—]?\s*risk\s+factors"
RISK_END = r"item\s*(?:1b|2)\b\.?"
SPLIT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z(\"“•\d])|\n\s*\n")


def section(text: str, start: str | None, end: str | None) -> str:
    """Cut text from the LAST match of `start` that has real content after it, up to `end`.

    Filings often name a section in the table of contents first, so we pick the
    match with the longest body.
    """
    if not start:
        return text
    best = ""
    for m in re.finditer(start, text, re.I):
        rest = text[m.end():]
        e = re.search(end, rest, re.I) if end else None
        body = rest[: e.start()] if e else rest
        if len(body) > len(best):
            best = body
    if not best:
        raise SystemExit(f"Could not find the section start pattern: {start!r}")
    return best


def sentences(text: str) -> list[str]:
    text = text.replace("\r", "")
    parts = SPLIT.split(text)
    out = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) > 3 and not re.fullmatch(r"[\d\s|.\-]+", p):  # drop page numbers and rules
            out.append(p)
    return out


def word_diff(a: str, b: str) -> str:
    aw, bw = a.split(), b.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, aw, bw, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(" ".join(aw[i1:i2]))
        if op in ("delete", "replace"):
            out.append("[-" + " ".join(aw[i1:i2]) + "-]")
        if op in ("insert", "replace"):
            out.append("{+" + " ".join(bw[j1:j2]) + "+}")
    return " ".join(out)


def diff(old_text: str, new_text: str, similar: float = 0.6) -> dict[str, list]:
    """Return {'added': [...], 'removed': [...], 'changed': [(old, new, marked), ...]}."""
    a, b = sentences(old_text), sentences(new_text)
    result = {"added": [], "removed": [], "changed": []}
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        olds, news = a[i1:i2], b[j1:j2]
        # Pair up edited sentences: each old sentence with its most similar new one.
        used = set()
        for o in olds:
            best, best_r = None, 0.0
            for k, n in enumerate(news):
                if k in used:
                    continue
                r = difflib.SequenceMatcher(None, o.split(), n.split(), autojunk=False).ratio()
                if r > best_r:
                    best, best_r = k, r
            if best is not None and best_r >= similar:
                used.add(best)
                result["changed"].append((o, news[best], word_diff(o, news[best])))
            else:
                result["removed"].append(o)
        result["added"].extend(n for k, n in enumerate(news) if k not in used)

    # A sentence that just moved place is not a change.
    moved = set(result["added"]) & set(result["removed"])
    result["added"] = [s for s in result["added"] if s not in moved]
    result["removed"] = [s for s in result["removed"] if s not in moved]
    result["moved"] = sorted(moved)
    return result


def render(res: dict, old_name: str, new_name: str) -> str:
    lines = [
        f"# Filing diff: {old_name} -> {new_name}",
        "",
        f"Added {len(res['added'])}, removed {len(res['removed'])}, changed {len(res['changed'])}"
        f" (moved but unchanged: {len(res['moved'])})",
        "",
        "Edits are marked [-old words-]{+new words+}.",
    ]
    if res["changed"]:
        lines += ["", "## CHANGED", ""] + [f"- {m}" for _, _, m in res["changed"]]
    if res["added"]:
        lines += ["", "## ADDED (new this time)", ""] + [f"- {s}" for s in res["added"]]
    if res["removed"]:
        lines += ["", "## REMOVED (gone this time)", ""] + [f"- {s}" for s in res["removed"]]
    if not (res["changed"] or res["added"] or res["removed"]):
        lines += ["", "No changes."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--risk-factors", action="store_true", help="compare only Item 1A Risk Factors")
    ap.add_argument("--start", help="regex where the section starts")
    ap.add_argument("--end", help="regex where the section ends")
    ap.add_argument("--similar", type=float, default=0.6,
                    help="how alike two sentences must be to count as 'changed' rather than removed+added (0-1)")
    ap.add_argument("--out", help="save the report to this file")
    a = ap.parse_args(argv)
    start, end = (RISK_START, RISK_END) if a.risk_factors else (a.start, a.end)
    old = section(read_text(a.old), start, end)
    new = section(read_text(a.new), start, end)
    text = render(diff(old, new, a.similar), Path(a.old).name, Path(a.new).name)
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"Saved: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
