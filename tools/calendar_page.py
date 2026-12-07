"""The Calendar tab: one quarter ahead, catalyst style. No AI, no trading.

    This week         Monday to Friday, every event in its day box
    Rest of quarter   one dated list: date, event, type, why it matters
Types: Held (names in your Alpaca book, highlighted), Our names (on your watchlist), Read-through (a company linked
to one of your names on your supply-chain map), Macro (FOMC, jobs, CPI...).

Where events come from (nothing is invented):
    desk/calendar.csv                   date,ticker,event,what_it_tests,source (ticker MACRO for macro events)
    rules sheets                        each name's "main catalyst date"
    Taiwan monthly sales                a rule, not a date someone gave us: TWSE-listed companies must report
                                        monthly revenue by the 10th of the next month (for the companies in a
                                        sector pack's tw_revenue list)
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_pack  # noqa: E402
import supply_map  # noqa: E402
import theme  # noqa: E402

e = html.escape
DAYS_AHEAD = 92
KINDS = {"held": "Held", "ours": "Our names", "rt": "Read-through", "macro": "Macro", "other": "Other"}
ORDER = ["held", "ours", "rt", "macro", "other"]


def _rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def events(pod: Path, g: dict, as_of: dt.date, days: int = DAYS_AHEAD) -> list[dict]:
    end = as_of + dt.timedelta(days=days)
    ours = {n["ticker"] for n in g["names"]}
    held = {r["ticker"].upper() for r in (g.get("pos") or (None, None, []))[2]}
    m = supply_map.load(pod)
    linked: dict[str, list[str]] = {}
    if m.get("exists"):
        for t in ours:
            for ln in supply_map.links(m, t):
                linked.setdefault(ln.other, []).append(f"{ln.relation} of {t}")
    out = []

    def add(day, ticker, text, why, source="", kind=None):
        t = (ticker or "").upper()
        if kind is None:
            kind = ("macro" if t in ("MACRO", "") else "held" if t in held else "ours" if t in ours
                    else "rt" if t in linked else "other")
        if kind == "rt" and not why:
            why = "On your map: " + "; ".join(linked.get(t, [])[:2])
        out.append({"date": day, "ticker": t if t != "MACRO" else "", "event": text, "why": why, "kind": kind,
                    "source": source})
    for r in _rows(pod / "desk" / "calendar.csv"):
        try:
            day = dt.date.fromisoformat((r.get("date") or "")[:10])
        except ValueError:
            continue
        if as_of <= day <= end:
            add(day, r.get("ticker", ""), r.get("event", ""), r.get("what_it_tests", ""), r.get("source", ""))
    for n in g["names"]:
        sh = n.get("sheet")
        day = sh.date("main catalyst date") if sh else None
        if day and as_of <= day <= end:
            add(day, n["ticker"], "Main catalyst (your rules sheet)", "The date your thesis says will show it")
    tw = sector_pack.tw_revenue_companies(pod) if (pod / "sectors").exists() else []
    if tw:
        names = ", ".join(str(c.get("name") or c.get("code")) for c in tw[:4]) + (" …" if len(tw) > 4 else "")
        d = dt.date(as_of.year, as_of.month, 10)
        while d <= end:
            if d >= as_of:
                add(d, "", f"Taiwan monthly sales due (by the 10th): {names}",
                    "First read on demand for the chips and servers your names depend on", "TWSE rule", kind="rt")
            d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 10)
    out.sort(key=lambda x: (x["date"], ORDER.index(x["kind"]), x["ticker"]))
    return out


def _tk(x: dict) -> str:
    t = x.get("ticker") or ""
    return f"<a href='#name-{e(t)}'><b>{e(t)}</b></a> " if t else ""


def _tag(kind: str) -> str:
    return f"<span class='ctag {kind}'>{KINDS[kind]}</span>"


def render(pod: Path, g: dict, as_of: dt.date) -> str:
    evs = events(pod, g, as_of)
    monday = as_of - dt.timedelta(days=as_of.weekday())
    if as_of.weekday() >= 5:     # weekend: show the coming week
        monday += dt.timedelta(days=7)
    week = [monday + dt.timedelta(days=i) for i in range(5)]
    boxes = []
    for d in week:
        items = [x for x in evs if x["date"] == d]
        body = "".join(f"<div class='cev {x['kind']}' title='{e(x['why'] or x['source'])}'>"
                       f"{_tk(x)}{e(x['event'])}</div>" for x in items) \
            or "<div class='small muted'>Nothing</div>"
        boxes.append(f"<div class='cday{' today' if d == as_of else ''}'><b>{d:%a} {d.day} {d:%b}</b>{body}</div>")
    rest = [x for x in evs if x["date"] > week[-1] + dt.timedelta(days=2)]
    rows = "".join(f"<tr class='{x['kind']}'><td>{x['date'].day} {x['date']:%b}</td><td>{_tk(x)}"
                   f"{e(x['event'])}</td><td>{_tag(x['kind'])}</td><td class='small muted'>{e(x['why'])}</td></tr>"
                   for x in rest)
    legend = "".join(_tag(k) for k in ORDER[:4])
    return (theme.page_head("Calendar · the next quarter", 'This week' if monday <= as_of else 'Next week',
                            "Earnings, macro and company events for the names you hold and watch. Click a name to open "
                            "its page.", right=legend)
            + f"<div class='cweek'>{''.join(boxes)}</div><h2>Rest of the quarter</h2>"
            + (f"<div class='scroll'><table class='cal'><thead><tr><th>Date</th><th>Event</th><th>Type</th>"
               f"<th>Why it matters</th></tr></thead><tbody>{rows}</tbody></table></div>" if rows else
               "<p class='muted'>Nothing dated yet after this week.</p>")
            + "<p class='small muted'>Add an event as a row in desk/calendar.csv (ticker MACRO for macro events), or a "
              "main catalyst date in a rules sheet. Earnings dates that companies haven't announced yet aren't shown.</p>")


CSS = """
.cweek{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:8px 0 18px}
@media(max-width:900px){.cweek{grid-template-columns:1fr}}
.cday{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:6px;min-height:110px}
.cday.today{border-color:var(--accent);box-shadow:inset 0 3px 0 var(--brand-red)}
.cev{font-size:12.5px;border-radius:6px;padding:6px 8px;background:#EEF1F7;color:var(--ink)}
.cev.held,tr.held td:first-child{box-shadow:inset 3px 0 0 var(--brand-red)}.cev.held{background:#F8E9EB}
.cev.rt{background:#E6F2EC}.cev.macro{background:#EFEAF6}
.ctag{display:inline-block;font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;font-weight:600;padding:3px 8px;border-radius:5px;margin-left:4px;background:#EEF1F7;color:var(--ink2)}
.ctag.held{background:var(--brand-red);color:#fff}.ctag.rt{background:#E6F2EC}.ctag.macro{background:#EFEAF6}
table.cal tr.held td{background:#FCF4F5}
"""
