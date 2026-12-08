"""Coverage grid: every company you follow against the same fixed questions, in one table. No AI.

Why (research doc idea 6, Zain approved 2026-12-08): one of the three core jobs is tracking 15-20 names with
intimate knowledge of each. With one page per company there was no way to see, across the whole list, which names
are known well and which have gone stale. The grid asks every name the same questions:

    Thesis       have you written your thesis? (your words, 5+ of them)
    Your edge    have you written why you differ from the street?
    Facts        checked facts in the evidence ledger, and whether newer filings have arrived since the fact base
    Street       is a street view or valuation in the report?
    Bear case    has the bear panel run, and have you written a rebuttal?
    Management   is a management track record in the report?
    Rules        precise rules on the rules sheet (and how many are too vague to check)
    Next event   days to the next catalyst on the calendar
    Waiting      drafts waiting for your review
    Themes       how many of your themes name it

Each answer is a cell marked ok, gap or late. Names with the most gaps come first, so the top rows are where
the next hour of work goes. Cells are cached in data/coverage/cells.json per company and only rebuilt when that
company's files (or the day) change.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
from html import escape as e
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
CACHE = "data/coverage/cells.json"
EVENT_DAYS = 90
QUESTIONS = [("thesis", "Thesis", "Have you written your thesis?"),
             ("edge", "Your edge", "Have you written why you differ from the street?"),
             ("facts", "Facts", "Checked facts in the evidence ledger; late if newer filings arrived after the fact base"),
             ("street", "Street", "Is a street view or valuation in the report?"),
             ("bear", "Bear case", "Has the bear panel run, and have you written a rebuttal?"),
             ("mgmt", "Management", "Is a management track record in the report?"),
             ("rules", "Rules", "Precise rules on the rules sheet (vague ones can't be checked)"),
             ("event", "Next event", f"Days to the next catalyst (next {EVENT_DAYS} days)"),
             ("waiting", "Waiting", "Drafts waiting for your review"),
             ("themes", "Themes", "How many of your themes name this company")]
_DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _newest_raw(nd: Path) -> dt.date | None:
    raw = nd / "raw"
    days = [d.name for d in raw.iterdir() if d.is_dir() and _DATE_DIR.match(d.name)] if raw.is_dir() else []
    return dt.date.fromisoformat(max(days)) if days else None


def fingerprint(pod: Path, nd: Path, as_of: dt.date) -> str:
    """What the row depends on: its own files, the ledger, your themes and calendar, and the day."""
    parts = [as_of.isoformat()]
    for rel in ("thesis.md", "notes/why_we_differ.md", "rules_sheet.md", "agents", "report", "raw"):
        p = nd / rel
        parts.append(f"{rel}:{_mtime(p)}")
        if p.is_dir():
            parts += [f"{c.name}:{_mtime(c)}" for c in sorted(p.iterdir())]
    for rel in ("data/facts/ledger.db", "desk/themes", "desk/calendar.csv"):
        p = pod / rel
        parts.append(f"{rel}:{_mtime(p)}")
        if p.is_dir():
            parts += [f"{c.name}:{_mtime(c)}" for c in sorted(p.glob("*.md"))]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def _cell(state: str, text: str, why: str = "") -> dict:
    return {"state": state, "text": text, "why": why}


def row(pod: Path, n: dict, g: dict, as_of: dt.date) -> dict:
    """The answers for one company. n is a dashboard.gather name entry (ticker, dir, status)."""
    import drafts
    import ledger
    import rules_sheet
    import themes
    nd, t = Path(n["dir"]), n["ticker"].upper()
    c = {}
    c["thesis"] = (_cell("ok", "Written") if drafts.zain_filled(nd, "thesis.md")
                   else _cell("gap", "Not yet", "Write it on the company page (Thesis)."))
    c["edge"] = (_cell("ok", "Written") if drafts.zain_filled(nd, "notes/why_we_differ.md")
                 else _cell("gap", "Not yet", "Only you write this: where you part from the street."))
    checked = len([f for f in ledger.facts(pod, t, as_of=as_of, status=("checked",), limit=5000)])
    fb = nd / "agents" / "fact_base.md"
    newest = _newest_raw(nd)
    fb_day = dt.date.fromtimestamp(_mtime(fb)) if fb.exists() else None
    if not fb.exists():
        c["facts"] = _cell("gap", "None", "No fact base yet. Update the research on its page.")
    elif newest and fb_day and newest > fb_day:
        c["facts"] = _cell("late", f"{checked} · new files", f"Files from {newest} arrived after the fact base ({fb_day}).")
    else:
        c["facts"] = _cell("ok" if checked else "late", f"{checked} checked",
                           "" if checked else "The fact base has no facts the ledger could check against raw/.")
    c["street"] = (_cell("ok", "In report") if drafts.approved(nd, "street") or drafts.approved(nd, "valuation")
                   else _cell("gap", "Not yet"))
    bp = nd / "agents" / "bear_panel.md"
    if not bp.exists():
        c["bear"] = _cell("gap", "Not run")
    elif re.search(r"(?m)^\s*Rebuttal:\s*\S", bp.read_text(encoding="utf-8", errors="replace")):
        c["bear"] = _cell("ok", "Answered")
    else:
        c["bear"] = _cell("late", "No rebuttal", "The bear panel ran; your rebuttal is missing.")
    c["mgmt"] = _cell("ok", "In report") if drafts.approved(nd, "management") else _cell("gap", "Not yet")
    rs = nd / "rules_sheet.md"
    if rs.exists():
        try:
            sh = rules_sheet.parse(rs)
            good, vague = len(sh.rules), len([p for p in sh.problems if "too vague" in p])
        except Exception:
            good, vague = 0, 0
        c["rules"] = (_cell("ok" if good and not vague else "late" if good else "gap",
                            f"{good}" + (f" · {vague} vague" if vague else ""),
                            "Every rule needs metric, comparison, value and deadline." if vague else ""))
    else:
        c["rules"] = _cell("gap", "No sheet")
    try:
        import calendar_page
        ev = [x for x in calendar_page.events(pod, g, as_of, EVENT_DAYS) if (x.get("ticker") or "").upper() == t]
    except Exception:
        ev = []
    if ev:
        d = (ev[0]["date"] - as_of).days
        c["event"] = _cell("late" if d <= 7 else "ok", f"in {d}d" if d else "today", ev[0].get("event", "")[:120])
    else:
        c["event"] = _cell("gap", "None", f"Nothing on the calendar in the next {EVENT_DAYS} days.")
    k = len(drafts.pending(pod, nd))
    c["waiting"] = _cell("late" if k else "ok", str(k) if k else "0")
    try:
        nt = sum(1 for _, th in themes.load(pod) if t in th.get("tickers", []))
    except Exception:
        nt = 0
    c["themes"] = _cell("ok" if nt else "gap", str(nt), "" if nt else "Not in any of your themes yet.")
    gaps = sum(1 for v in c.values() if v["state"] != "ok")
    return {"ticker": t, "status": n.get("status", ""), "cells": c, "gaps": gaps}


def grid(pod: Path, g: dict, as_of: dt.date | None = None) -> list[dict]:
    """Every company's row, most gaps first. Rows come from the cache when nothing behind them changed."""
    as_of = as_of or g.get("as_of") or dt.date.today()
    cp = pod / CACHE
    try:
        cache = json.loads(cp.read_text()) if cp.exists() else {}
    except (OSError, ValueError):
        cache = {}
    out, fresh = [], {}
    for n in g.get("names", []):
        fp = fingerprint(pod, Path(n["dir"]), as_of)
        hit = cache.get(n["ticker"].upper())
        r = hit["row"] if hit and hit.get("fp") == fp else row(pod, n, g, as_of)
        fresh[n["ticker"].upper()] = {"fp": fp, "row": r}
        out.append(r)
    if fresh != cache:
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(fresh, indent=1))
    out.sort(key=lambda r: (-r["gaps"], r["ticker"]))
    return out


def html(pod: Path, g: dict, as_of: dt.date | None = None) -> str:
    rows = grid(pod, g, as_of)
    if not rows:
        return "<p class='muted'>No companies yet.</p>"
    head = "".join(f"<th title='{e(w)}'>{e(lbl)}</th>" for _, lbl, w in QUESTIONS)
    body = []
    for r in rows:
        tds = "".join(f"<td class='cv {r['cells'][k]['state']}' title='{e(r['cells'][k]['why'])}'>"
                      f"{e(r['cells'][k]['text'])}</td>" for k, _, _ in QUESTIONS)
        body.append(f"<tr class='cvrow' onclick=\"closeDrawerClean();location.hash='#name-{e(r['ticker'])}'\">"
                    f"<td><b>{e(r['ticker'])}</b> <span class='small muted'>{e(r['status'])}</span></td>"
                    f"<td class='num'>{r['gaps']}</td>{tds}</tr>")
    total = len(rows) * len(QUESTIONS)
    ok = total - sum(r["gaps"] for r in rows)
    return (f"<p class='small muted'>{ok} of {total} answers in place across {len(rows)} companies. Most gaps first. "
            "Hover a cell for why; click a row to open the company.</p>"
            f"<div class='cvwrap'><table class='coverage'><thead><tr><th>Company</th><th title='Questions not yet "
            f"answered'>Gaps</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>")


def block(pod: Path, g: dict) -> str:
    """Hidden source for the drawer, so opening it costs nothing."""
    try:
        inner = html(pod, g)
    except Exception as ex:   # a broken file must not break the Companies tab
        inner = f"<p class='small muted'>The grid couldn't be drawn ({e(ex.__class__.__name__)}).</p>"
    return f"<div id='covsrc' hidden>{inner}</div>"


JS = r"""
/* ---------- Coverage grid (tools/coverage.py) ---------- */
function openCoverage(){ var s=document.getElementById('covsrc'); if(!s) return;
  drawer("<div class='head'><h2>Coverage</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div>"+s.innerHTML);
  document.body.classList.add('drawer-wide'); }
document.addEventListener('keydown',function(ev){ if(ev.key==='g'&&!ev.metaKey&&!ev.ctrlKey&&!ev.altKey&&!typing()&&!drawerOpen()){ ev.preventDefault(); openCoverage(); } });
"""

CSS = (".cvwrap{overflow-x:auto}table.coverage{font-size:12.5px;white-space:nowrap}table.coverage th{font-weight:600}"
       ".cvrow{cursor:pointer}.cvrow:hover td{background:var(--card2,#f4f2ee)}"
       "td.cv.ok{color:var(--good,#2E7D4F)}td.cv.gap{color:var(--muted,#8a857c)}"
       "td.cv.late{color:var(--warn,#B26B00);font-weight:600}")


def main(argv=None) -> int:
    import dashboard
    g = dashboard.gather(POD, dt.date.today())
    for r in grid(POD, g):
        print(f"{r['ticker']:6} gaps {r['gaps']:2}  " + "  ".join(f"{k}={r['cells'][k]['text']}" for k, _, _ in QUESTIONS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
