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


def todo_html(pod: Path, g: dict, held: list[str], moves: dict, as_of: dt.date, alerts_html: str = "") -> str:
    t_held = big_moves(pod, held, moves)
    held_set = {t.upper() for t in held}
    watch_tickers = [n["ticker"] for n in g.get("names", []) if n["ticker"] not in held_set and n.get("status") not in ("Avoid", "Closed")]
    t_watch = big_moves(pod, watch_tickers, moves)
    rows = []

    def _move_rows(items: list[tuple[str, float]], tag_label: str) -> list[str]:
        out = []
        for t, pct in items:
            known = why_known(pod, t, as_of)
            facts = ("".join(f"<li>{e(k)}</li>" for k in known) if known else
                     "<li class='muted'>Nothing new in the pod for this name in the last 3 days.</li>")
            req = (f"Why did {t} move {pct:+.1f}% on {as_of:%d %b %Y}? Find the news or filing behind it and explain it "
                   "in plain English, with sources, and say whether it touches the thesis.")
            out.append(f"<details class='move'><summary><b>{e(t)}</b> <span class='small muted'>{e(tag_label)}</span> "
                       f"<b class='{'good' if pct > 0 else 'crit'}' style='float:right'>{pct:+.1f}%</b></summary>"
                       f"<div class='why'><b>What we know so far:</b><ul class='small'>{facts}</ul>"
                       f"<a class='run' style='text-decoration:none;display:inline-block' href='#name-{e(t)}'>"
                       f"Open company page</a><button class='run ghost' onclick=\"askAgent('{e(t)}','A9',"
                       f"{e(json.dumps(req))})\">Find out why</button></div></details>")
        return out

    if t_held:
        rows.append("<h3>Big moves in your book</h3>")
        rows.extend(_move_rows(t_held, "held"))
    if t_watch:
        rows.append("<h3>Big moves on your radar &amp; watchlist</h3>")
        rows.extend(_move_rows(t_watch, "radar / watch"))
    fresh = [r for r in ideas.load_log(pod) if r.get("status") == "new"]
    if fresh:
        names = ", ".join(f"<b>{e(r['ticker'])}</b> ({e(r.get('side', '').lower() or '?')})" for r in fresh[:3])
        rows.append(f"<h3>New ideas</h3><div class='row'><span>{len(fresh)} new pitch{'es' if len(fresh) > 1 else ''} "
                    f"from the idea finder: {names}</span><a class='run' style='text-decoration:none' href='#ideas'>"
                    "Read pitches</a></div>")
    if alerts_html:
        rows.append("<h3>Alerts</h3>" + alerts_html)
    near = limits.alerts(g["names"])
    if near:
        rows.append("<h3>Limits to growth</h3>" + "".join(
            f"<div class='row'><span><b>{e(t)}</b> {e(x['title'])}: <b class='{limits.STATUS_CLASS[x['status']]}'>"
            f"{limits.STATUS_WORD[x['status']].lower()}</b> <span class='small muted'>({e(limits._fmt(x['value']))} "
            f"{e(x['metric'])}, bites {e(x['bites_at'])}; {e(limits.STATUS_HELP[x['status']])})</span></span>"
            f"<a class='run ghost' style='text-decoration:none' href='#name-{e(t)}'>Open</a></div>" for t, x in near))
    waiting = [(n["ticker"], len(drafts.pending(pod, n["dir"]))) for n in g["names"]]
    waiting = [(t, k) for t, k in waiting if k]
    if waiting:
        links = " · ".join(f"<a href='#name-{e(t)}'>{e(t)}</a>, {k} draft{'s' if k > 1 else ''}" for t, k in waiting)
        rows.append(f"<div class='small muted' style='border-top:1px solid var(--line);padding-top:10px;margin-top:10px'>"
                    f"Drafts waiting: {links}</div>")
    if not rows:
        rows.append("<p class='muted'>Nothing needs you this morning. No big moves in your book, no new drafts.</p>")
    return "<div class='card'><div class='lbl small muted'>YOUR TO-DO LIST</div>" + "".join(rows) + "</div>"


def asia_html(pod: Path, as_of: dt.date) -> str:
    since = as_of - dt.timedelta(days=2)
    rows = [r for r in read_throughs.load_index(pod) if r["date"] >= since.isoformat()
            and (str(r.get("source", "")).startswith("TW:") or "twrev" in str(r.get("tag", "")))][:5]
    body = ("".join(f"<li><b>{e(r['source'])}</b> {e(r['headline'])} <span class='muted'>(matters for "
                    f"<a href='#name-{e(r['target'])}'>{e(r['target'])}</a>)</span></li>" for r in rows)
            if rows else "<li class='muted'>Nothing overnight from the Asian companies on your supply-chain map.</li>")
    return (f"<details class='card' id='asia'><summary><b>Overnight in Asia</b> <span class='small muted'>(optional, "
            f"30-second read)</span></summary><ul class='small'>{body}</ul><p class='small muted'>Facts from Taiwan "
            "monthly sales and the Asian companies you linked on your map. Prices for Asian markets aren't in the free "
            "data yet.</p></details>")


def catalysts_week_html(pod: Path, g: dict, as_of: dt.date) -> str:
    """Compact 7-day catalyst strip for Morning."""
    import calendar_page
    evs = calendar_page.events(pod, g, as_of, days=7)
    if not evs:
        return ""
    items = "".join(
        f"<li><b>{x['date']:%a %d %b}</b> · "
        + (f"<a href='#name-{e(x['ticker'])}'><b>{e(x['ticker'])}</b></a> " if x["ticker"] else "")
        + f"{e(x['event'])}</li>" for x in evs[:6]
    )
    return (f"<div class='card' style='margin-bottom:12px'><div class='lbl small muted'>NEXT 7 DAYS</div>"
            f"<ul class='small' style='margin:6px 0'>{items}</ul>"
            f"<a class='small' href='#calendar'>Full quarter calendar →</a></div>")


CSS = """
.morning{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}.morning>.a{flex:999 1 560px;min-width:0}
.morning>.b{flex:1 1 320px}.morning h3{font:500 18px/1.3 var(--serif);margin:12px 0 6px}
details.move{border-top:1px solid var(--line);padding:8px 0}details.move summary{cursor:pointer;list-style:none}
details.move .why{background:var(--card2);border-radius:8px;padding:10px 12px;margin-top:6px}
"""
