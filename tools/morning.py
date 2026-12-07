"""The Morning tab: what to look at first. No AI, no trading, no clutter.

    Top        greeting, and how the US market is trading (SPY and QQQ's last trade against the last close)
    To-do      big moves in names you hold (click one: what we know about why, and a button to find out),
               new idea pitches, drafts waiting (one quiet line), alerts that need a look
    Asia       optional: overnight facts from Taiwan and other companies on your supply-chain map
Calendar, runs and the rest live on their own tabs.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drafts  # noqa: E402
import ideas  # noqa: E402
import limits  # noqa: E402
import market  # noqa: E402
import read_throughs  # noqa: E402

e = html.escape
BIG_MOVE = 3.0          # % move in a day that makes the to-do list
INDEX = (("SPY", "S&P 500"), ("QQQ", "Nasdaq 100"))


def day_moves(pod: Path) -> dict[str, tuple[float, str]]:
    """{ticker: (% vs previous close, time of the last trade)} from data/prices/latest.json."""
    lat = (market.latest(pod) or {}).get("prices", {})
    out = {}
    for t, p in lat.items():
        try:
            pc, px = float(p.get("prev_close") or 0), float(p.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if pc > 0 and px > 0:
            out[t.upper()] = ((px / pc - 1) * 100, p.get("time", ""))
    return out


def big_moves(pod: Path, held: list[str], moves: dict) -> list[tuple[str, float]]:
    out = [(t, moves[t][0]) for t in held if t in moves and abs(moves[t][0]) >= BIG_MOVE]
    return sorted(out, key=lambda x: -abs(x[1]))


def why_known(pod: Path, t: str, as_of: dt.date) -> list[str]:
    """What the pod already knows that might explain a move: new raw files and read-throughs in the last 3 days."""
    since = as_of - dt.timedelta(days=3)
    out = []
    raw = pod / "names" / t / "raw"
    if raw.exists():
        for d in sorted(raw.glob("20*"), reverse=True):
            try:
                day = dt.date.fromisoformat(d.name[:10])
            except ValueError:
                continue
            if day < since:
                break
            files = [p.name for p in d.iterdir() if p.is_file()]
            if files:
                out.append(f"New file(s) on {day:%d %b}: {', '.join(files[:3])}{' …' if len(files) > 3 else ''}")
    for r in read_throughs.for_name(pod, t, since)[:3]:
        out.append(f"{r['source']}: {r['headline']}")
    return out


def _time(s: str) -> str:
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d.astimezone().strftime("%a %H:%M")
    except (ValueError, AttributeError):
        return ""


def index_tiles(moves: dict) -> str:
    tiles = []
    for sym, name in INDEX:
        if sym not in moves:
            continue
        pct, when = moves[sym]
        tiles.append(f"<div class='stat' title='{e(sym)} last trade {e(_time(when))}, against the last close. Futures "
                     f"aren&#39;t in the free data, so this is the fund that tracks the index.'><b class='"
                     f"{'good' if pct > 0 else 'crit' if pct < 0 else ''}'>{pct:+.1f}%</b><span>{e(name)} ({e(sym)}"
                     f"{', ' + e(_time(when)) if _time(when) else ''})</span></div>")
    return "".join(tiles)


def markets_html(moves: dict, book_pct: float | None = None) -> str:
    """The Markets strip: S&P 500 and Nasdaq 100 (the funds that track them) and your book, today."""
    cells = []
    for sym, name in INDEX:
        if sym in moves:
            pct, when = moves[sym]
            cells.append(f"<div title='{e(sym)} last trade {e(_time(when))}, against the last close. Futures aren&#39;t "
                         f"in the free data, so this is the fund that tracks the index.'><div class='k'>{e(name)}</div>"
                         f"<div class='v {'good' if pct > 0 else 'crit' if pct < 0 else ''}'>{pct:+.2f}%</div>"
                         f"<div class='s'>{e(sym)}{', ' + e(_time(when)) if _time(when) else ''}</div></div>")
        else:
            cells.append(f"<div><div class='k'>{e(name)}</div><div class='v muted'>–</div><div class='s'>no price yet</div></div>")
    if book_pct is not None:
        cells.append(f"<a href='#book' style='text-decoration:none;color:inherit'><div class='k'>Your book</div>"
                     f"<div class='v {'good' if book_pct > 0 else 'crit' if book_pct < 0 else ''}'>{book_pct:+.2f}%</div>"
                     f"<div class='s'>today</div></a>")
    else:
        cells.append("<div><div class='k'>Your book</div><div class='v muted'>–</div><div class='s'>link Alpaca</div></div>")
    return f"<div class='mkts'>{''.join(cells)}</div>"


def _item(kind: str, cls: str, title: str, say: str, primary: str, quiet: list[str], extra: str = "") -> dict:
    return {"kind": kind, "cls": cls, "title": title, "say": say, "primary": primary, "quiet": quiet, "extra": extra}


def desk_items(pod: Path, g: dict, held: list[str], moves: dict, as_of: dt.date, alerts=None) -> list[dict]:
    """Everything that deserves a look this morning, most urgent first. Each has ONE obvious next step."""
    items = []
    for a in alerts or []:
        t = a.ticker
        items.append(_item("Alert", "alert", f"{t}: {a.kind.title()}", a.message,
                           f"<a class='run' href='#name-{e(t)}'>Open {e(t)}</a>",
                           [f"<button class='run ghost' onclick=\"alertAct('ack','{e(t)}','{e(a.kind)}')\" title='Hide while "
                            f"it keeps firing; it comes back if it stops and fires again'>Acknowledge</button>",
                            f"<button class='run ghost' onclick=\"alertAct('snooze','{e(t)}','{e(a.kind)}')\">Snooze 7 days</button>"]))
    held_set = {t.upper() for t in held}
    watch = [n["ticker"] for n in g.get("names", []) if n["ticker"] not in held_set
             and n.get("status") not in ("Avoid", "Closed")]
    for group, kind in ((big_moves(pod, held, moves), "Move in a held name"),
                        (big_moves(pod, watch, moves), "Move on your watchlist")):
        for t, pct in group:
            known = why_known(pod, t, as_of)
            say = ("What the pod knows so far: " + "; ".join(known[:2]) + ".") if known else \
                "Nothing new in the pod for this name in the last 3 days, so the reason is still unknown."
            req = (f"Why did {t} move {pct:+.1f}% on {as_of:%d %b %Y}? Find the news or filing behind it and explain it "
                   "in plain English, with sources, and say whether it touches the thesis.")
            items.append(_item(kind, "move", f"{t} {pct:+.1f}% today", say,
                               f"<button class='run' onclick=\"askAgent('{e(t)}','A9',{e(json.dumps(req))})\">Find out why</button>",
                               [f"<a class='run ghost' href='#name-{e(t)}'>Open company page</a>"]))
    for r in [r for r in ideas.load_log(pod) if r.get("status") == "new"][:3]:
        t = r.get("ticker", "")
        side = (r.get("side") or "").lower()
        items.append(_item("New idea", "idea", f"{t}{(' · ' + side) if side else ''}: {r.get('idea', '')[:90]}",
                           "From the idea finder. A short analyst-to-PM pitch is ready to read; it never says buy or sell.",
                           "<a class='run' href='#ideas'>Open the pitch</a>",
                           [f"<button class='run ghost' onclick=\"ideaAct('{e(r.get('date', ''))}','{e(t)}','later')\">Later</button>",
                            f"<button class='run ghost' onclick=\"ideaAct('{e(r.get('date', ''))}','{e(t)}','pass')\">Pass</button>"]))
    for n in g.get("names", []):
        waiting = drafts.pending(pod, n["dir"])
        if not waiting:
            continue
        t = n["ticker"]
        secs = sorted({drafts.SECTION[d["section"]]["title"] for d in waiting})
        k = len(waiting)
        items.append(_item("AI work ready", "ai", f"{t}: {k} draft{'s' if k > 1 else ''} to review",
                           f"New work for {', '.join(secs)}. Nothing enters the report until you approve it.",
                           f"<a class='run' href='#drafts-{e(t)}'>Review draft{'s' if k > 1 else ''}</a>",
                           [f"<a class='run ghost' href='#name-{e(t)}'>Open company page</a>"]))
    for t, x in limits.alerts(g.get("names", [])):
        items.append(_item("Limits to growth", "limit", f"{t}: {x['title']} is {limits.STATUS_WORD[x['status']].lower()}",
                           f"{limits._fmt(x['value'])} {x['metric']}; it bites at {x['bites_at']}. "
                           f"{limits.STATUS_HELP[x['status']]}",
                           f"<a class='run' href='#sec-{e(t)}-limits' onclick=\"location.hash='#name-{e(t)}'\">Open the limits</a>", []))
    return items


def desk_html(items: list[dict]) -> str:
    if not items:
        return ("<div class='desk'><div class='desk-empty'>Nothing needs you this morning. No big moves in your book, "
                "no new drafts, no alerts.</div></div>")
    rows = []
    for i, x in enumerate(items, 1):
        rows.append(f"<div class='ditem'><div class='num'>{i:02d}</div><div><div class='dt'><i class='{x['cls']}'></i>"
                    f"{e(x['kind'])}</div><h3>{e(x['title'])}</h3><p class='say'>{e(x['say'])}</p>{x['extra']}"
                    f"<div>{x['primary']}{''.join(x['quiet'])}</div></div></div>")
    return f"<div class='desk'>{''.join(rows)}</div>"


def todo_html(pod: Path, g: dict, held: list[str], moves: dict, as_of: dt.date, alerts_html: str = "",
              alerts=None) -> str:
    """Your desk: numbered cards, each with a type tag, one sentence and one dark button for the next step."""
    items = desk_items(pod, g, held, moves, as_of, alerts)
    head = (f"<div class='colhead'><h2>Your desk</h2><span>{len(items)} item{'s' if len(items) != 1 else ''}</span></div>")
    return head + desk_html(items) + (f"<div style='margin-top:14px'>{alerts_html}</div>" if alerts_html else "")


def headline_count(n: int) -> str:
    words = {0: "Nothing needs you", 1: "One thing deserves", 2: "Two things deserve", 3: "Three things deserve",
             4: "Four things deserve", 5: "Five things deserve"}
    return (words.get(n, f"{n} things deserve") + (" your attention before the open." if n else " before the open."))


def asia_html(pod: Path, as_of: dt.date) -> str:
    since = as_of - dt.timedelta(days=2)
    rows = [r for r in read_throughs.load_index(pod) if r["date"] >= since.isoformat()
            and (str(r.get("source", "")).startswith("TW:") or "twrev" in str(r.get("tag", "")))][:5]
    body = ("".join(f"<div class='rowline'><span><b>{e(r['source'])}</b> {e(r['headline'])}</span>"
                    f"<a href='#name-{e(r['target'])}'>{e(r['target'])}</a></div>" for r in rows)
            if rows else "<p class='muted'>Nothing overnight from the Asian companies on your supply-chain map.</p>")
    return (f"<div class='darkcard' id='asia'><div class='row'><span class='kick'>Overnight in Asia</span>"
            f"<span class='kick'>30-second read</span></div><h3>{'What came in overnight' if rows else 'A quiet night'}</h3>"
            f"{body}<p class='small muted' style='margin:14px 0 0'>Facts from Taiwan monthly sales and the Asian companies "
            "you linked on your map. Asian index prices aren't in the free data yet.</p></div>")


def catalysts_week_html(pod: Path, g: dict, as_of: dt.date) -> str:
    """Compact 7-day catalyst list for Morning."""
    import calendar_page
    evs = calendar_page.events(pod, g, as_of, days=7)
    if not evs:
        return ""
    items = "".join(
        f"<li><span class='kick' style='display:inline-block;width:92px'>{x['date']:%a %-d %b}</span>"
        + (f"<a href='#name-{e(x['ticker'])}'><b>{e(x['ticker'])}</b></a> " if x["ticker"] else "")
        + f"{e(x['event'])}</li>" for x in evs[:6]
    )
    return (f"<div class='plain'><div class='kick'>Next 7 days</div><ul>{items}</ul>"
            f"<a class='small' href='#calendar'>The full quarter →</a></div>")


CSS = """
.morning{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}.morning>.a{flex:999 1 560px;min-width:0}
.morning>.b{flex:1 1 320px}.morning h3{font:500 18px/1.3 var(--serif);margin:12px 0 6px}
details.move{border-top:1px solid var(--line);padding:8px 0}details.move summary{cursor:pointer;list-style:none}
details.move .why{background:var(--card2);border-radius:8px;padding:10px 12px;margin-top:6px}
"""
