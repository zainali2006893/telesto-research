"""Desk memory: what every helper has already said about one company, in one short page. Plain Python, no AI.

The test drive found the helpers blind to each other: the 30-second answer said "nothing breaks the thesis"
while the bear panel's draft said the opposite, and the sparring partner never saw the bear panel's best point.
This page fixes that. It is built fresh before every run on a name and goes into the helper's reading pack.

For each helper's latest draft or approved section it lists:
    the one-line verdict (if it gave one)
    its key claims: the lines that carry a number and a source tag (up to MAX_CLAIMS)
    whether Zain approved it, set it aside or hasn't read it yet, and when it was written
plus "Numbers that disagree" from tools/conflicts.py.

The rule printed at the top: these are LEADS, never evidence. A helper must check a number against the filings
before using it, and must never cite another helper's draft as a source (check_agent_output fails a
[src: agents/...] tag). Zain's own files (notes, thesis, rules sheet...) are not in here.

Usage:
    python3 tools/desk_memory.py names/ANT
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drafts  # noqa: E402

POD = Path(__file__).resolve().parent.parent
MAX_CLAIMS = 8
_TAG = re.compile(r"\[(?:src|calc|tracker|macro|mark):?[^\]]*\]", re.I)
_NUM = re.compile(r"\d")


def claims(text: str, limit: int = MAX_CLAIMS) -> list[str]:
    """Lines that carry a number and a source tag, shortest form first, plumbing removed."""
    out = []
    for ln in drafts.deplumb(text).splitlines():
        s = ln.strip().lstrip("-*> ").strip()
        if not s or s.startswith("#") or not _TAG.search(s) or not _NUM.search(_TAG.sub("", s)):
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            s = " · ".join(c for c in cells if c)
        s = " ".join(s.split())
        if len(s) > 260:
            s = s[:257] + "..."
        if s not in out:
            out.append(s)
        if len(out) >= limit:
            break
    return out


def entries(name_dir: Path, exclude_agent: str = "") -> list[dict]:
    """One entry per helper output on this name: drafts (read or not) and approved report sections."""
    st = drafts.load_state(name_dir)
    out = []
    for p in drafts.agent_files(name_dir):
        agent = drafts.OUTPUT_AGENT[p.name]
        if agent == exclude_agent:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            continue
        h = drafts.sha(text)
        seen = st["files"].get(p.name, {})
        status = ("approved by Zain" if h == seen.get("approved") else
                  "set aside by Zain as not useful" if h == seen.get("dismissed") else "draft, not yet reviewed")
        out.append({"who": drafts.AGENT_NAME[agent], "file": p.name, "status": status,
                    "when": dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "verdict": drafts.verdict_line(text), "claims": claims(text),
                    "earlier": len(drafts.history(name_dir, p.name))})
    return out


def render(name_dir: Path, pod: Path = POD, exclude_agent: str = "", as_of: dt.date | None = None) -> str:
    t = name_dir.name.upper()
    es = entries(name_dir, exclude_agent)
    try:
        import conflicts
        cs = conflicts.find(name_dir, pod, as_of)
    except Exception:
        cs = []
    if not es and not cs:
        return ""
    L = [f"# Desk memory: what the other helpers have said about {t}", "",
         "RULES FOR USING THIS PAGE: these are other helpers' drafts. Treat every line as a lead to check, never as "
         "evidence. Before you use a number from here, find it in the filings in your reading pack and cite the "
         "filing. Never cite this page or another helper's draft as a source. If your work disagrees with a line "
         "here, say so plainly and why: Zain wants the disagreement, not a smooth answer.", ""]
    for x in es:
        L.append(f"## {x['who']} ({x['status']}, {x['when']})")
        if x["verdict"]:
            L.append(f"- Verdict it gave: {x['verdict']}")
        L += [f"- Claim: {c}" for c in x["claims"]]
        if not x["verdict"] and not x["claims"]:
            L.append("- (no verdict line or sourced numbers to list)")
        if x["earlier"]:
            L.append(f"- {x['earlier']} earlier version(s) kept; numbers may have changed between runs.")
        L.append("")
    if cs:
        L += ["## Numbers that disagree (found mechanically; check them against the filings)", ""]
        L += [f"- {c['say']}" for c in cs]
        L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return 1
    print(render(Path(argv[0])) or "Nothing from the helpers on this name yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
