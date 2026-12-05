"""Decision journal and pre-mortem: what you thought, how sure you were and how you felt, written when you
make a call. No AI: it only stores your own words, dated, and never edits an earlier entry.

Each name has one journal: names/TICKER/notes/journal.md (it lives in notes/, so agents can't edit it and
the bear panel never sees it; A8's post-mortem reads it). An entry holds:
    Date, call id, decision (in your words), confidence %, why (in your words), mood
    Pre-mortem: "It's 6 months later and this lost 20%. Why?" Three reasons, in your words.

The pre-mortem reasons are the natural kill rules: if one of them can be measured, put it in the rules sheet.

Usage:
    python3 tools/journal.py add names/CBRS --decision "..." --confidence 65 --why "..." --mood calm \\
        --premortem "..." --premortem "..." --premortem "..." [--call-id C07]
    python3 tools/journal.py show names/CBRS
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

MOODS = ["calm", "confident", "excited", "anxious", "FOMO", "tired", "frustrated", "other"]
PREMORTEM_Q = "It's 6 months later and this lost 20%. Why?"
HEADER = ("# Decision journal: {t}\n\n<!-- Your words only, one dated entry per decision. Entries are never edited: "
          "add a new one instead. The pod app and tools/journal.py add entries; agents never write here. -->\n")
ENTRY_RE = re.compile(r"(?m)^## (\d{4}-\d{2}-\d{2})")


def path(name_dir: Path) -> Path:
    return Path(name_dir) / "notes" / "journal.md"


def _clean(text: str, limit: int = 2000) -> str:
    text = (text or "").replace("\r", "").strip()
    text = re.sub(r"(?m)^#", r"\\#", text)       # your text can't fake a new entry heading
    return text[:limit]


def add(name_dir: str | Path, decision: str, confidence: float | None, why: str, mood: str,
        premortem: list[str], call_id: str = "", when: dt.datetime | None = None) -> Path:
    d = Path(name_dir)
    reasons = [" ".join(_clean(r, 500).split()) for r in premortem if (r or "").strip()]
    if not (decision or "").strip():
        raise ValueError("write the decision")
    if confidence is None or not 0 <= confidence <= 100:
        raise ValueError("confidence must be a % from 0 to 100")
    if len(reasons) < 3:
        raise ValueError("the pre-mortem needs three reasons")
    mood = mood if mood in MOODS else "other"
    when = when or dt.datetime.now()
    p = path(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(HEADER.format(t=d.name), encoding="utf-8")
    entry = [f"\n## {when:%Y-%m-%d %H:%M}" + (f" · call {_clean(call_id, 20)}" if call_id.strip() else ""), "",
             f"- Decision: {' '.join(_clean(decision, 600).split())}", f"- Confidence: {confidence:g}%", f"- Mood: {mood}",
             f"- Why: {' '.join(_clean(why).split())}", "", f"Pre-mortem ({PREMORTEM_Q})", ""]
    entry += [f"{i}. {r}" for i, r in enumerate(reasons[:5], 1)]
    with open(p, "a", encoding="utf-8") as f:
        f.write("\n".join(entry) + "\n")
    return p


def entries(name_dir: str | Path) -> list[dict]:
    p = path(Path(name_dir))
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8")
    out = []
    parts = ENTRY_RE.split(text)
    # parts = [preamble, date1, body1, date2, body2, ...]
    for i in range(1, len(parts) - 1, 2):
        body = parts[i + 1]
        conf = re.search(r"(?m)^- Confidence:\s*([\d.]+)", body)
        reasons = re.findall(r"(?m)^\d+\.\s+(.+)$", body.split("Pre-mortem", 1)[1]) if "Pre-mortem" in body else []
        dec = re.search(r"(?m)^- Decision:\s*(.+)$", body)
        mood = re.search(r"(?m)^- Mood:\s*(.+)$", body)
        call = re.search(r"call (\S+)", body.splitlines()[0] if body else "")
        out.append({"date": parts[i], "decision": dec.group(1) if dec else "",
                    "confidence": float(conf.group(1)) if conf else None, "mood": mood.group(1) if mood else "",
                    "premortem": reasons, "call_id": call.group(1) if call else ""})
    return out


def has_premortem(name_dir: str | Path) -> bool:
    return any(len(e["premortem"]) >= 3 for e in entries(name_dir))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_add = sub.add_parser("add")
    a_add.add_argument("name_dir")
    a_add.add_argument("--decision", required=True)
    a_add.add_argument("--confidence", type=float, required=True)
    a_add.add_argument("--why", default="")
    a_add.add_argument("--mood", default="other", choices=MOODS)
    a_add.add_argument("--premortem", action="append", default=[])
    a_add.add_argument("--call-id", default="")
    a_show = sub.add_parser("show")
    a_show.add_argument("name_dir")
    a = ap.parse_args(argv)
    if a.cmd == "add":
        try:
            p = add(a.name_dir, a.decision, a.confidence, a.why, a.mood, a.premortem, a.call_id)
        except ValueError as ex:
            print(f"Not saved: {ex}")
            return 1
        print(f"Saved in {p}")
        return 0
    for e in entries(a.name_dir):
        print(f"{e['date']}  {e['confidence']}%  {e['mood']}: {e['decision']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
