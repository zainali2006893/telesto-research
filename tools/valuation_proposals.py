"""Proposed changes to your valuation assumptions: read, check, preview, and approve, edit or reject. No AI here.

The valuation checker (skills/a16-valuation-checker) reads your assumptions (names/T/valuation.md), the checked facts
in the evidence ledger and what's new, and may PROPOSE changing an assumption. It never writes your file. Each
proposal in names/T/agents/valuation_proposals.md is one block:

    ## Proposal 1: Sales growth a year
    - Change: 35% -> 30%
    - Fact: "Backlog fell to $1.2 billion from $1.5 billion" [src: raw/2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]
    - Arithmetic: backlog down 20% on the quarter; at today's sales of $600m a year that covers 2.0 years instead
      of 2.5 [calc]
    Reasoning:
    1. ...
    2. ...
    3. ... (ends with the weakest link)

or, when nothing new supports a change, a '## No change' section saying why.

The rules (checked by tools/check_agent_output.py A16, same answer every time):
    - the assumption is one of the rows in your file, and "old" is what your file says now
    - "new" is a number written like 30% or 8, and differs from old
    - the Fact line carries a quote in double quotes and a source tag ([src: ...], [tracker: ...] or [macro: ...])
    - the Arithmetic line shows how the number follows from the fact, tagged [calc]
    - at least 3 numbered Reasoning steps
    - at most 3 proposals: the ones that move the value most

Each proposal is shown next to what today's price assumes for the same driver (tools/pie.py, with your other numbers),
so you can see whether the evidence moves you towards the market or away from it.

What you do with one (the review queue, or the Valuation section of the company page):
    Approve   the new number goes into the Value cell of that row; your reason is left exactly as you wrote it
    Edit      you type your own number instead; that goes in
    Reject    nothing changes; it is kept as rejected so it doesn't come back
Each approve or edit is logged in names/T/models/valuation_log.csv with the fact as the reason.

Usage:
    python3 tools/valuation_proposals.py names/CBRS      # list proposals and what each would do to the value
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import valuation  # noqa: E402

POD = Path(__file__).resolve().parent.parent
FILE = "agents/valuation_proposals.md"
STATE = "models/proposals_state.json"
MAX = 3
QUOTE = re.compile(r"[\"“][^\"”]{8,}[\"”]")
SOURCE_TAG = re.compile(r"\[(?:src|tracker|macro):\s*[^\]]+\]")
ARROW = re.compile(r"^(.*?)\s*(?:->|→|to)\s*(.*?)$")


def _sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?m)^##\s+(.+)$", text)
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def _field(sec: str, name: str) -> str:
    """'- Change: 35% -> 30%' -> '35% -> 30%'. A field may wrap onto indented lines below it."""
    lines = sec.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"(?i)^\s*(?:[-*]\s*)?\**{re.escape(name)}\**\s*:\s*(.*)$", line)
        if m:
            out = [m.group(1).strip()]
            for nxt in lines[i + 1:]:
                if re.match(r"^\s{2,}\S", nxt) and not re.match(r"^\s*(?:[-*]\s|\d+[.)]\s)", nxt):
                    out.append(nxt.strip())
                else:
                    break
            return " ".join(out).strip()
    return ""


def pid(title: str, change: str, fact: str) -> str:
    return hashlib.sha256(f"{title}|{change}|{fact}".encode()).hexdigest()[:12]


def parse(text: str) -> list[dict]:
    out = []
    for title, sec in _sections(text):
        m = re.match(r"(?i)^proposal\s*(\d+)\s*:\s*(.+)$", title)
        if not m:
            continue
        label = m.group(2).strip()
        key = valuation._key(label)
        change = _field(sec, "Change")
        old_raw, new_raw = "", ""
        cm = ARROW.match(change)
        if cm:
            old_raw, new_raw = cm.group(1).strip(), cm.group(2).strip()
        kind = valuation.ASSUMPTIONS[key][2] if key else "pct"
        fact = _field(sec, "Fact")
        steps = sec.split("Reasoning", 1)[1] if "Reasoning" in sec else ""
        out.append({"n": int(m.group(1)), "title": label, "key": key, "change": change, "old_raw": old_raw,
                    "new_raw": new_raw, "old": valuation.parse_value(old_raw, kind) if old_raw else None,
                    "new": valuation.parse_value(new_raw, kind) if new_raw else None, "fact": fact,
                    "arithmetic": _field(sec, "Arithmetic"),
                    "reasoning": [re.sub(r"^\s*\d{1,2}[.)]\s+", "", x).strip() for x in steps.splitlines()
                                  if re.match(r"^\s*\d{1,2}[.)]\s+\S", x)],
                    "id": pid(label, change, fact)})
    return out


def _same(a, b) -> bool:
    if a is None or b is None or a == "auto" or b == "auto":
        return a == b
    return abs(float(a) - float(b)) < 1e-9


def check(text: str, name_dir: Path | None = None) -> list[str]:
    """Problems with a proposals file; empty = fine. With name_dir, 'old' is checked against your file."""
    props = parse(text)
    titles = [t.lower() for t, _ in _sections(text)]
    out = []
    if not props and not any(t.startswith("no change") for t in titles):
        return ["needs '## Proposal N: <assumption>' blocks, or a '## No change' section saying why"]
    if len(props) > MAX:
        out.append(f"{len(props)} proposals: at most {MAX} (the ones that move the value most)")
    current = valuation.load(name_dir) if name_dir is not None else None
    if name_dir is not None and current is None and props:
        out.append("there is no valuation file (names/T/valuation.md) to propose changes to")
    for p in props:
        tag = f"Proposal {p['n']}"
        if not p["key"]:
            out.append(f"{tag}: '{p['title']}' is not one of the assumptions in your valuation file")
            continue
        if not p["change"] or not p["new_raw"]:
            out.append(f"{tag}: needs '- Change: old -> new'")
        elif p["new"] is None or p["new"] == "auto":
            out.append(f"{tag}: the new value '{p['new_raw']}' must be a number like 30% or 8")
        elif _same(p["old"], p["new"]):
            out.append(f"{tag}: the new value is the same as the old one")
        if current is not None and p["key"]:
            now = current["rows"].get(p["key"], {}).get("value")
            if not _same(now, p["old"]) and not (now is None and p["old_raw"].lower() in ("", "blank", "-", "none")):
                out.append(f"{tag}: says the old value is '{p['old_raw']}' but your file says "
                           f"'{valuation.fmt(p['key'], now) or 'blank'}'")
        if not QUOTE.search(p["fact"]) or not SOURCE_TAG.search(p["fact"]):
            out.append(f"{tag}: the Fact line needs the exact quote in double quotes and its source tag "
                       f"([src: ...], [tracker: ...] or [macro: ...]): no fact, no proposal")
        if "[calc]" not in p["arithmetic"]:
            out.append(f"{tag}: needs '- Arithmetic: ...' showing how the new number follows from the fact, tagged [calc]")
        if len(p["reasoning"]) < 3:
            out.append(f"{tag}: needs 'Reasoning:' with at least 3 numbered steps ending with the weakest link")
    return out


# ---------- your decisions ----------

def _state(name_dir: Path) -> dict:
    p = name_dir / STATE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def _save_state(name_dir: Path, st: dict) -> None:
    p = name_dir / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, indent=1), encoding="utf-8")


def preview(pod: Path, name_dir: Path, p: dict, value=None, as_of: dt.date | None = None) -> dict:
    """Your value now and with this one change (everything else as in your file)."""
    parsed = valuation.load(name_dir)
    if parsed is None or not p.get("key"):
        return {}
    before = valuation.compute(pod, name_dir, as_of, parsed)
    rows = {k: dict(v) for k, v in parsed["rows"].items()}
    rows.setdefault(p["key"], {"why": "", "raw": "", "label": valuation.ASSUMPTIONS[p["key"]][0]})
    rows[p["key"]]["value"] = p["new"] if value is None else value
    after = valuation.compute(pod, name_dir, as_of, {**parsed, "rows": rows})
    priced = None
    if before.get("ok") and p["key"] in ("growth", "margin", "cap", "invest"):
        import pie
        priced = pie.solve(before["sv"], before["a"], p["key"]).get("value")
    return {"before": before.get("value"), "after": after.get("value"), "price": before.get("price"),
            "priced": priced, "old": before.get("a", {}).get(p["key"])}


def pending(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> list[dict]:
    """Proposals you haven't decided, that still apply to your file as it is now."""
    f = name_dir / FILE
    cur = valuation.load(name_dir)
    if not f.exists() or cur is None:
        return []
    text = f.read_text(encoding="utf-8", errors="replace")
    st = _state(name_dir)
    out = []
    for p in parse(text):
        if p["id"] in st or not p["key"] or p["new"] in (None, "auto"):
            continue
        now = cur["rows"].get(p["key"], {}).get("value")
        if not _same(now, p["old"]) and not (now is None and p["old_raw"].lower() in ("", "blank", "-", "none")):
            continue        # your file moved on since the proposal was written
        p = dict(p, preview=preview(pod, name_dir, p, as_of=as_of), when=dt.datetime.fromtimestamp(f.stat().st_mtime),
                 ticker=name_dir.name, label=valuation.ASSUMPTIONS[p["key"]][0])
        out.append(p)
    return out


def decide(pod: Path, name_dir: Path, proposal_id: str, action: str, value: str = "",
           now: dt.datetime | None = None) -> dict:
    """approve | edit (with your own value) | reject. Only approve and edit touch your file, and only the Value cell."""
    import structured_forms as sf
    now = now or dt.datetime.now()
    p = next((x for x in pending(pod, name_dir) if x["id"] == proposal_id), None)
    if p is None:
        return {"ok": False, "message": "That proposal is no longer open (decided already, or your file changed)."}
    st = _state(name_dir)
    if action == "reject":
        st[proposal_id] = {"status": "rejected", "when": now.isoformat(timespec="seconds"), "title": p["title"],
                           "change": p["change"]}
        _save_state(name_dir, st)
        return {"ok": True, "message": f"Rejected: {p['label']} stays as it is."}
    if action not in ("approve", "edit"):
        return {"ok": False, "message": "Unknown action."}
    kind = valuation.ASSUMPTIONS[p["key"]][2]
    if action == "edit":
        v = valuation.parse_value(value, kind)
        if v is None or v == "auto":
            return {"ok": False, "message": "Type a number like 30% or 8."}
        new_text = value.strip()
    else:
        v, new_text = p["new"], valuation.fmt(p["key"], p["new"])
    path = name_dir / valuation.FILE
    text = path.read_text(encoding="utf-8")
    out = valuation.set_value(text, p["key"], new_text)
    if out is None:   # the row isn't in your table yet: add it at the end of the table
        lines = text.splitlines(keepends=True)
        last = max(i for i, x in enumerate(lines) if x.strip().startswith("|"))
        lines.insert(last + 1, f"| {valuation.ASSUMPTIONS[p['key']][0]} | {new_text} | |\n")
        out = "".join(lines)
    sf._safe_write(pod, path, out, now)
    src = "proposal approved" if action == "approve" else "your number after a proposal"
    why = p["fact"] + (f" | {p['arithmetic']}" if p["arithmetic"] else "")
    valuation.record(pod, name_dir, src, why={p["key"]: why}, now=now)
    st[proposal_id] = {"status": "approved" if action == "approve" else "edited", "value": new_text,
                       "when": now.isoformat(timespec="seconds"), "title": p["title"], "change": p["change"]}
    _save_state(name_dir, st)
    return {"ok": True, "message": f"{p['label']} is now {valuation.fmt(p['key'], v)}. The value is recalculated "
                                   f"and the change is in the log."}


def all_pending(pod: Path, as_of: dt.date | None = None) -> list[dict]:
    names = pod / "names"
    out = []
    for nd in sorted(names.iterdir()) if names.exists() else []:
        if nd.is_dir():
            out += pending(pod, nd, as_of)
    return out


def api(pod: Path, data: dict) -> dict:
    t = (data.get("ticker") or "").strip().upper()
    nd = pod / "names" / t
    if not t or not nd.is_dir():
        return {"ok": False, "message": "Unknown company."}
    return decide(pod, nd, (data.get("id") or "").strip(), (data.get("action") or "").strip(), data.get("value") or "")


def card(p: dict) -> dict:
    """What the review queue shows for one proposal (plain fields; the page escapes them)."""
    pv = p.get("preview") or {}
    money = lambda v: "" if v is None else f"${v:,.2f}"  # noqa: E731
    priced, toward = "", ""
    if pv.get("priced") is not None and pv.get("old") is not None and p["new"] not in (None, "auto"):
        priced = valuation.fmt(p["key"], pv["priced"])
        toward = ("towards what's priced in" if abs(p["new"] - pv["priced"]) < abs(pv["old"] - pv["priced"])
                  else "further from what's priced in")
    return {"kind": "proposal", "ticker": p["ticker"], "id": p["id"], "section": f"Valuation: {p['label']}",
            "who": "Valuation checker", "when": p["when"].strftime("%a %d %b %H:%M"), "ts": p["when"].timestamp(),
            "verdict": f"{p['label']}: {p['old_raw'] or 'blank'} → {p['new_raw']}", "fact": p["fact"], "fact_html": html.escape(p["fact"]),
            "arithmetic": p["arithmetic"], "reasoning": p["reasoning"], "old": p["old_raw"], "new": p["new_raw"],
            "value_before": money(pv.get("before")), "value_after": money(pv.get("after")),
            "price": money(pv.get("price")), "priced": priced, "toward": toward, "asked": "", "held": False, "revision": False, "problems": 0}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    nd = Path(a.name_dir) if Path(a.name_dir).is_absolute() else pod / a.name_dir
    ps = pending(pod, nd)
    if not ps:
        print("No open proposals.")
    for p in ps:
        pv = p["preview"]
        print(f"{p['label']}: {p['change']}  (value ${pv.get('before') or 0:,.2f} -> ${pv.get('after') or 0:,.2f})")
        print(f"   {p['fact']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
