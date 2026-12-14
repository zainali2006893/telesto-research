#!/usr/bin/env python3
"""The Portfolio page: how the book is doing, what's in it, and its shape. Information only.

Reads only files the Alpaca refresh writes (tools/market.py, read-only):
    data/positions/account.json   account value, cash, yesterday's value
    data/positions/history.csv    daily account value since the account opened
    data/positions/DATE.csv       your positions
    data/prices/SPY.csv, QQQ.csv  benchmarks

Return since start is time-weighted: each day's profit or loss divided by the day before's value, chained.
That way money you add or take out doesn't count as performance.

    python3 tools/portfolio.py           prints the numbers
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import book_stats  # noqa: E402
import positions as pos  # noqa: E402

POD = Path(__file__).resolve().parent.parent
BENCHMARKS = ("SPY", "QQQ", "SMH")   # SMH: semis, so readers see return above sector beta
e = html.escape


def account(pod: Path) -> dict:
    try:
        return json.loads((pod / "data" / "positions" / "account.json").read_text())
    except (OSError, ValueError):
        return {}


def history(pod: Path) -> list[tuple[dt.date, float, float]]:
    p = pod / "data" / "positions" / "history.csv"
    out = []
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    out.append((dt.date.fromisoformat(r["date"]), float(r["equity"]), float(r.get("profit_loss") or 0)))
                except (KeyError, ValueError):
                    continue
    rows = [h for h in sorted(out) if h[1] > 0]
    return book_stats.align_dates(rows, set(book_risk.load_prices(pod, "SPY", dt.date.max)))


def growth(hist: list[tuple[dt.date, float, float]]) -> list[tuple[dt.date, float]]:
    """Time-weighted return since the first day, in %."""
    out, level = [], 1.0
    for i, (d, eq, pl) in enumerate(hist):
        if i:
            prev = hist[i - 1][1]
            if prev > 0:
                level *= 1 + pl / prev
        out.append((d, (level - 1) * 100))
    return out


def bench(pod: Path, t: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, float]]:
    px = sorted(book_risk.load_prices(pod, t, end).items())
    px = [(d, c) for d, c in px if d >= start]
    if not px:
        return []
    base = px[0][1]
    return [(d, (c / base - 1) * 100) for d, c in px]


def holdings_table(pod: Path, as_of: dt.date) -> tuple[dt.date | None, list[dict]]:
    day, held = pos.load_latest(pod, as_of)
    rows = []
    for t, p in sorted(held.items()):
        qty, avg, last = pos._f(p.get("qty")), pos._f(p.get("avg_entry_price")), pos._f(p.get("current_price"))
        mv = pos._f(p.get("market_value"))
        short = (p.get("side") or "").lower() == "short"
        pl = (last - avg) * abs(qty) * (-1 if short else 1) if None not in (qty, avg, last) else None
        rows.append({"ticker": t, "side": p.get("side", ""), "qty": qty, "avg": avg, "last": last, "value": mv,
                     "pct": pos._f(p.get("pct_of_book")), "pl": pl,
                     "pl_pct": (pl / (avg * abs(qty)) * 100) if pl is not None and avg and qty else None})
    rows.sort(key=lambda r: -(abs(r["value"]) if r["value"] else 0))
    return day, rows


def summary(pod: Path, as_of: dt.date) -> dict:
    acct, hist = account(pod), history(pod)
    day, rows = holdings_table(pod, as_of)
    eq, last_eq = acct.get("equity"), acct.get("last_equity")
    g = growth(hist)
    return {"account": acct, "equity": eq, "cash": acct.get("cash"),
            "day_change": (eq - last_eq) if eq and last_eq else None,
            "day_pct": ((eq / last_eq - 1) * 100) if eq and last_eq else None,
            "since_start": g[-1][1] if g else None, "start": g[0][0] if g else None,
            "unrealised": sum(r["pl"] for r in rows if r["pl"] is not None) if rows else None,
            "invested_pct": sum(abs(r["pct"] or 0) for r in rows) if rows else None,
            "positions_day": day, "rows": rows, "growth": g}


# ---------- drawing ----------

def growth_chart(series: dict[str, list[tuple[dt.date, float]]], w: int = 960, h: int = 280) -> str:
    series = {k: v for k, v in series.items() if len(v) >= 2}
    if "Your book" not in series:
        return ""
    pad_l, pad_r, pad_t, pad_b = 46, 124, 12, 26
    vals = [v for s in series.values() for _, v in s] + [0.0]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi += 1
    lo, hi = lo - (hi - lo) * 0.08, hi + (hi - lo) * 0.08
    d0 = min(s[0][0] for s in series.values())
    d1 = max(s[-1][0] for s in series.values())
    span = max((d1 - d0).days, 1)
    x = lambda d: pad_l + (d - d0).days / span * (w - pad_l - pad_r)  # noqa: E731
    y = lambda v: pad_t + (hi - v) / (hi - lo) * (h - pad_t - pad_b)  # noqa: E731
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" class="chart wide" aria-label="Return since {d0.isoformat()}: your book against SPY, QQQ and SMH">']
    for frac in (0, 0.5, 1):
        v = lo + (hi - lo) * frac
        parts.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                     f'<text x="{pad_l - 6}" y="{y(v) + 4:.1f}" class="axis" text-anchor="end">{v:+.0f}%</text>')
    parts.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="ref-entry"/>')
    cls = {"Your book": "series", "SPY": "series bench1", "QQQ": "series bench2", "SMH": "series bench3"}
    placed = []
    for name in ("SPY", "QQQ", "SMH", "Your book"):   # yours drawn last, on top
        s = series.get(name)
        if not s:
            continue
        pts = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in s)
        parts.append(f'<polyline points="{pts}" class="{cls[name]}"/>')
        dl, vl = s[-1]
        ly = y(vl) + 4
        while any(abs(ly - p) < 13 for p in placed):
            ly += 13
        placed.append(ly)
        parts.append(f'<text x="{w - pad_r + 6}" y="{ly:.1f}" class="label{" strong" if name == "Your book" else ""}">'
                     f'{e(name)} {vl:+.1f}%</text>')
    for d, v in series["Your book"]:
        parts.append(f'<circle cx="{x(d):.1f}" cy="{y(v):.1f}" r="6" class="hit"><title>{d.isoformat()}: {v:+.2f}%</title></circle>')
    parts.append(f'<text x="{pad_l}" y="{h - 6}" class="axis">{d0.isoformat()}</text>'
                 f'<text x="{w - pad_r}" y="{h - 6}" class="axis" text-anchor="end">{d1.isoformat()}</text></svg>')
    return "".join(parts)


RANGES = (("m1", "1 month", 31), ("m3", "3 months", 92), ("all", "Since start", None))
RANGE_WORDS = {"m1": "over the last month", "m3": "over the last 3 months", "all": "since start"}


def _on_or_before(series: list[tuple[dt.date, float]], d: dt.date) -> float | None:
    v = None
    for day, x in series:
        if day > d:
            break
        v = x
    return v


def vs_series(book: list[tuple[dt.date, float]], other: list[tuple[dt.date, float]], days: int | None
              ) -> list[tuple[dt.date, float, float]]:
    """[(date, book %, benchmark %)] on the book's dates, both restarted at 0 at the start of the window."""
    if not book:
        return []
    end = book[-1][0]
    start = end - dt.timedelta(days=days) if days else book[0][0]
    pts = []
    for d, g in book:
        if d < start:
            continue
        b = _on_or_before(other, d)
        if b is None:
            continue
        pts.append((d, g, b))
    if len(pts) < 2:
        return []
    k0, b0 = 1 + pts[0][1] / 100, 1 + pts[0][2] / 100
    return [(d, ((1 + g / 100) / k0 - 1) * 100, ((1 + b / 100) / b0 - 1) * 100) for d, g, b in pts]


def headline(pts: list[tuple[dt.date, float, float]], bench_name: str, rng: str) -> tuple[str, str]:
    gap = pts[-1][1] - pts[-1][2]
    word = "ahead of" if gap >= 0 else "behind"
    return f"You're {abs(gap):.1f}% {word} {bench_name} {RANGE_WORDS[rng]}", ("good" if gap >= 0 else "crit")


def vs_svg(pts: list[tuple[dt.date, float, float]], bench_name: str, w: int = 1000, h: int = 300) -> str:
    """One bold line for the book, one thin line for the benchmark, the gap shaded green (ahead) or red (behind).
    Dates along the bottom; no labels on the lines (the legend sits under the chart)."""
    pad_l, pad_r, pad_t, pad_b = 52, 16, 14, 30
    vals = [v for _, a, b in pts for v in (a, b)] + [0.0]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi += 1
    lo, hi = lo - (hi - lo) * 0.08, hi + (hi - lo) * 0.08
    n = len(pts)
    x = lambda i: pad_l + i / (n - 1) * (w - pad_l - pad_r)  # noqa: E731
    y = lambda v: pad_t + (hi - v) / (hi - lo) * (h - pad_t - pad_b)  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" class="vs" role="img" aria-label="Your book against {e(bench_name)}">']
    step = next(st for st in (0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 500) if (hi - lo) / st <= 6)
    v = math.ceil(lo / step) * step
    while v <= hi:
        out.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="g"/>'
                   f'<text x="{pad_l - 8}" y="{y(v) + 4:.1f}" class="ax" text-anchor="end">{v:+g}%</text>')
        v += step
    out.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="zero"/>')
    up, down = [], []
    for i in range(n - 1):
        a0, b0, a1, b1 = pts[i][1], pts[i][2], pts[i + 1][1], pts[i + 1][2]
        q = (f"M{x(i):.1f} {y(a0):.1f}L{x(i + 1):.1f} {y(a1):.1f}L{x(i + 1):.1f} {y(b1):.1f}"
             f"L{x(i):.1f} {y(b0):.1f}Z")
        (up if (a0 - b0) + (a1 - b1) >= 0 else down).append(q)
    out.append(f'<path d="{"".join(up)}" class="ahead"/><path d="{"".join(down)}" class="behind"/>')
    line = lambda k: "M" + "L".join(f"{x(i):.1f} {y(p[k]):.1f}" for i, p in enumerate(pts))  # noqa: E731
    out.append(f'<path d="{line(2)}" class="bench"/><path d="{line(1)}" class="book"/>')
    ticks = sorted({round(i * (n - 1) / 4) for i in range(5)})
    for j, i in enumerate(ticks):
        anchor = "start" if j == 0 else "end" if i == n - 1 else "middle"
        out.append(f'<text x="{x(i):.1f}" y="{h - 8}" class="ax" text-anchor="{anchor}">'
                   f'{pts[i][0].day} {pts[i][0]:%b}{" " + str(pts[i][0].year) if j == 0 else ""}</text>')
    out.append(f'<line class="cur" x1="0" x2="0" y1="{pad_t}" y2="{h - pad_b}" style="display:none"/>')
    out.append("</svg>")
    return "".join(out)


VS_CSS = """
.lbar{position:relative;display:inline-block;width:110px;height:8px;border-radius:6px;background:linear-gradient(90deg,#F8E6E8 0 14%,#F8EEDC 14% 43%,#E3F1E9 43%)}
.lbar .lb10,.lbar .lb20{position:absolute;top:-3px;bottom:-3px;width:1px;background:#B9B1C8}.lbar .lb10{left:43%}.lbar .lb20{left:14%}
.lbar i{position:absolute;top:-3px;width:4px;height:14px;border-radius:2px;margin-left:-2px}
.vsbox{position:relative}.vsbox .ctl{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;margin-bottom:8px}
.vsbox .ctl button{font:600 12px/1 Inter,system-ui,sans-serif;padding:7px 11px;border-radius:8px;border:1px solid var(--line);
background:transparent;color:var(--ink2);cursor:pointer;margin-left:4px}.vsbox .ctl button.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.vsbox h2.head{font:400 34px/1.2 var(--serif);margin:4px 0 12px;letter-spacing:-.01em}
svg.vs{width:100%;height:auto;display:block}svg.vs .g{stroke:var(--line);stroke-width:1}svg.vs .zero{stroke:var(--muted);stroke-dasharray:4 4}
svg.vs .ax{fill:var(--muted);font-size:12px}svg.vs .book{fill:none;stroke:var(--ink);stroke-width:3;stroke-linejoin:round}
svg.vs .bench{fill:none;stroke:var(--muted);stroke-width:1.6}svg.vs .ahead{fill:rgba(47,125,87,.16)}svg.vs .behind{fill:rgba(184,58,72,.16)}
svg.vs .cur{stroke:var(--ink2);stroke-width:1}
.vsbox .legend{display:flex;flex-wrap:wrap;gap:16px;font-size:12px;color:var(--muted);margin-top:6px}
.vsbox .legend i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:6px}
.vstip{position:absolute;pointer-events:none;background:var(--card);box-shadow:0 6px 18px rgba(28,21,48,.12);border:1px solid var(--line);border-radius:8px;padding:6px 9px;
font-size:12px;display:none;white-space:nowrap;z-index:2}
.vspane{display:none}.vspane.on{display:block}
"""

VS_JS = r"""
function vsPick(k,v){var b=document.querySelector('.vsbox'); if(!b) return; b.dataset[k]=v; try{localStorage.setItem('vs_'+k,v);}catch(x){}
  vsShow(b);}
function vsShow(b){ var id=b.dataset.bench+'_'+b.dataset.rng;
  b.querySelectorAll('.vspane').forEach(function(p){p.classList.toggle('on',p.dataset.id===id)});
  b.querySelectorAll('.ctl button').forEach(function(x){x.classList.toggle('on',b.dataset[x.dataset.k]===x.dataset.v)}); }
function vsInit(){ var b=document.querySelector('.vsbox'); if(!b||b.dataset.ready) return; b.dataset.ready=1;
  try{['bench','rng'].forEach(function(k){var v=localStorage.getItem('vs_'+k); if(v&&b.querySelector('.vspane[data-id*="'+v+'"]')) b.dataset[k]=v;});}catch(x){}
  vsShow(b);
  b.addEventListener('mousemove',function(ev){ var p=b.querySelector('.vspane.on'); if(!p) return; var s=p.querySelector('svg'), t=b.querySelector('.vstip');
    var pts=JSON.parse(p.dataset.pts), r=s.getBoundingClientRect(), vb=s.viewBox.baseVal, sx=(ev.clientX-r.left)*vb.width/r.width;
    var x0=52, x1=vb.width-16; if(sx<x0-10||sx>x1+10||ev.clientY<r.top||ev.clientY>r.bottom){t.style.display='none'; s.querySelector('.cur').style.display='none'; return;}
    var i=Math.max(0,Math.min(pts.length-1,Math.round((sx-x0)/(x1-x0)*(pts.length-1)))), q=pts[i], cx=x0+i/(pts.length-1)*(x1-x0);
    var c=s.querySelector('.cur'); c.setAttribute('x1',cx); c.setAttribute('x2',cx); c.style.display='';
    var g=q[1]-q[2]; t.innerHTML='<b>'+q[0]+'</b><br>Your book '+(q[1]>=0?'+':'')+q[1].toFixed(1)+'%<br>'+p.dataset.bn+' '+(q[2]>=0?'+':'')+q[2].toFixed(1)+'%<br>'+
      '<span style="color:var(--'+(g>=0?'good':'crit')+')">'+(g>=0?'Ahead by ':'Behind by ')+Math.abs(g).toFixed(1)+'%</span>';
    var br=b.getBoundingClientRect(); t.style.display='block'; t.style.left=Math.min(ev.clientX-br.left+14,br.width-170)+'px'; t.style.top=(ev.clientY-br.top+10)+'px'; });
  b.addEventListener('mouseleave',function(){var t=b.querySelector('.vstip'); if(t) t.style.display='none';}); }
document.addEventListener('DOMContentLoaded',vsInit);
"""


def vs_chart_html(pod: Path, book: list[tuple[dt.date, float]]) -> str:
    """The app's 'am I beating the market?' chart: pick one benchmark and a window; the headline says the gap."""
    if len(book) < 2:
        return ""
    start, end = book[0][0], book[-1][0]
    panes, have = [], []
    for b in BENCHMARKS:
        other = bench(pod, b, start - dt.timedelta(days=7), end)
        if len(other) < 2:
            continue
        for key, _, days in RANGES:
            pts = vs_series(book, other, days)
            if not pts:
                continue
            have.append((b, key))
            words, tone = headline(pts, b, key)
            data = json.dumps([[f"{d.day} {d:%b %Y}", round(a, 2), round(c, 2)] for d, a, c in pts])
            panes.append(f"<div class='vspane' data-id='{b}_{key}' data-bn='{b}' data-pts='{e(data)}'>"
                         f"<h2 class='head {tone}'>{e(words)}</h2>{vs_svg(pts, b)}</div>")
    if not panes:
        return ""
    b0, r0 = ("SPY", "all") if ("SPY", "all") in have else have[0]
    bb = "".join(f"<button data-k='bench' data-v='{b}' onclick=\"vsPick('bench','{b}')\">{b}</button>"
                 for b in BENCHMARKS if any(h[0] == b for h in have))
    rb = "".join(f"<button data-k='rng' data-v='{k}' onclick=\"vsPick('rng','{k}')\">{e(lbl)}</button>"
                 for k, lbl, _ in RANGES if any(h[1] == k for h in have))
    return (f"<div class='card vsbox' data-bench='{b0}' data-rng='{r0}'><div class='kick'>Am I beating the market?"
            f"</div><div class='ctl'><div><span class='small muted'>Compare with</span>{bb}</div><div>{rb}</div></div>"
            + "".join(panes)
            + "<div class='legend'><span><i style='background:var(--ink);height:4px'></i>Your book (bold line)</span>"
            "<span><i style='background:var(--muted)'></i>The benchmark you picked</span>"
            "<span><i style='background:rgba(47,125,87,.4);height:10px'></i>Green: you're ahead</span>"
            "<span><i style='background:rgba(184,58,72,.4);height:10px'></i>Red: you're behind</span>"
            "<span>Hover the chart for the date and both numbers. Money you add or take out doesn't count.</span></div>"
            "<div class='vstip'></div></div>")


def money(v, sign: bool = False) -> str:
    if v is None:
        return "-"
    return (f"{'+' if v > 0 else '-' if v < 0 else ''}${abs(v):,.0f}" if sign else f"${v:,.0f}")


def _corr_matrix_html(r: dict) -> str:
    tk = r.get("matrix_tickers") or []
    mat = r.get("matrix") or {}
    if len(tk) < 2:
        return ""
    hdr = "<th></th>" + "".join(f"<th>{e(t)}</th>" for t in tk)
    rows = []
    for a in tk:
        cells = [f"<th>{e(a)}</th>"]
        for b in tk:
            if a == b:
                cells.append("<td class='mono muted'>1.00</td>")
                continue
            c = (mat.get(a) or {}).get(b)
            if c is None:
                cells.append("<td class='mono muted'>-</td>")
                continue
            cls = "crit" if c >= book_risk.CORR_HIGH else "warn" if c >= 0.65 else "good" if c <= -0.25 else ""
            cells.append(f"<td class='mono {cls}'>{c:+.2f}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f"<details style='margin-top:8px'><summary class='small'><b>60-day correlation matrix</b> "
            f"({len(tk)} held names)</summary><div class='scroll'><table><thead><tr>{hdr}</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div></details>")


def _event_risk_html(pod: Path, hs: list[dict], as_of: dt.date) -> str:
    evs = book_risk.event_risk(pod, hs, as_of)
    if not evs:
        return ""
    tot = sum(x["book_bps"] for x in evs)
    rows = "".join(
        f"<tr><td>{e(x['date'])}</td><td><a href='#name-{e(x['ticker'])}'><b>{e(x['ticker'])}</b></a></td>"
        f"<td>{e(x['event'])}</td><td class='mono'>{x['weight_pct']:.1f}%</td>"
        f"<td class='mono'>±{x['implied_pct']:.1f}%</td><td class='mono warn'>{x['book_bps']:.0f} bps</td></tr>"
        for x in evs
    )
    return (f"<details open style='margin-top:8px'><summary class='small'><b>14-day catalyst exposure</b> "
            f"({len(evs)} event(s) · gross {tot:.0f} bps implied swing)</summary><div class='scroll'>"
            f"<table><thead><tr><th>Date</th><th>Ticker</th><th>Event</th><th>Size</th><th>Implied</th>"
            f"<th>Book swing</th></tr></thead><tbody>{rows}</tbody></table></div></details>")


def risk_html(pod: Path, as_of: dt.date) -> str:
    """Book shape: exposure, themes, beta to SPY, correlation matrix, catalyst risk, pairs that move together."""
    try:
        r = book_risk.analyse(pod, as_of)
    except Exception as ex:  # a bad positions file shouldn't take the page down
        return f"<p class='warn small'>Couldn't read the book: {e(str(ex))}</p>"
    if not r["holdings"]:
        return ""
    beta, beta_note = "", ""
    if r["book_beta"] is not None:
        bn = r["book_beta"] * 100
        beta = f" · beta-adjusted net <b>{bn:+.0f}%</b>"
        steps = [f"Each position's weight times its beta to SPY (how much it has tended to move when SPY moves 1%), "
                 f"added up: {bn:+.0f}%. Roughly, a 1% move in SPY has moved the book about {r['book_beta']:+.2f}%."]
        if abs(bn - r["net"]) >= 10:
            steps.append(f"It differs from your plain net of {r['net']:+.0f}% because your "
                         + ("longs move more with the market than your shorts." if bn > r["net"]
                            else "shorts move more with the market than your longs."))
        if r["missing_prices"]:
            miss = [h for h in r["holdings"] if h["ticker"] in r["missing_prices"]]
            left = sum(h["weight"] for h in miss)
            steps.append(f"Left out for lack of {book_risk.MIN_OBS}+ days of prices: {', '.join(h['ticker'] for h in miss)} "
                         f"({left:+.0f}% of the book). Weakest link: these positions are missing from the number, so it "
                         + ("overstates" if left < 0 else "understates") + " how much the book moves with the market.")
        else:
            steps.append("Weakest link: betas come from past daily moves and change when a stock's story changes.")
        beta_note = ("<details class='why'><summary>How is beta-adjusted net worked out?</summary><ol>"
                     + "".join(f"<li>{e(x)}</li>" for x in steps) + "</ol></details>")
    out = ["<h2>Book shape</h2><div class='card'>",
           f"<p class='small'>Gross <b>{r['gross']:.0f}%</b> · net <b>{r['net']:+.0f}%</b> · long {r['long']:.0f}% · "
           f"short {r['short']:.0f}%{beta}</p>{beta_note}"]
    for t in r["themes"]:
        hot = " hot" if t["gross"] > book_risk.THEME_MAX and t["theme"] != "unthemed" else ""
        out.append(f"<div class='riskbar{hot}'><span class='lab'>{e(t['theme'])} <span class='muted'>"
                   f"({e(', '.join(t['tickers']))})</span></span><span class='bar'><i style='width:{min(100.0, t['gross']):.0f}%'></i></span>"
                   f"<span class='num'>{t['gross']:.0f}%</span></div>")
    if r["flags"]:
        out.append("<ul class='small'>" + "".join(f"<li class='warn'>{e(f)}</li>" for f in r["flags"]) + "</ul>")
    top = [p for p in r["pairs"] if abs(p["corr"]) >= 0.5][:3]
    if top:
        out.append("<p class='small muted'>Move most alike (60 days): " + ", ".join(
            f"{e(p['a'])}/{e(p['b'])} {p['corr']:.2f}" for p in top) + "</p>")
    out.append(_corr_matrix_html(r))
    out.append(_event_risk_html(pod, r["holdings"], as_of))
    if r["missing_prices"]:
        out.append(f"<p class='small muted'>No price history yet for {e(', '.join(r['missing_prices']))}.</p>")
    out.append(f"<p class='small muted'>Themes come from the theme column of watchlist.csv. Theme flag above "
               f"{book_risk.THEME_MAX:.0f}% of gross; pair flag at correlation {book_risk.CORR_HIGH} on the same side.</p></div>")
    return "".join(out)


def _risk_to_line_bps(r: dict, ln: dict, which: str = "exit") -> float | None:
    """Book loss, in basis points (1 bp = 0.01% of the book), if this position fell from today's price to your
    review (-10%) or exit (-20%) line. Lines are from entry (sheet entry, else Alpaca's average cost).
    Information only: a size of the damage, never a suggestion to do anything."""
    pct, last, avg = r.get("pct"), r.get("last"), r.get("avg")
    if pct is None or not last or last <= 0:
        return None
    short = (r.get("side") or "").lower() == "short"
    line = ln.get(f"{which}_price")
    if not line and avg:
        cut = 0.10 if which == "review" else 0.20
        line = avg * ((1 + cut) if short else (1 - cut))
    if not line or line <= 0:
        return None
    dist = ((line - last) / last) if short else ((last - line) / last)
    return max(0.0, abs(pct) * 100.0 * dist)


def loser_bar(r: dict, ln: dict) -> str:
    """A small bar: how far the position has fallen from entry, against the -10% review and -20% exit lines.
    Uses the rules-sheet lines when there are some, else Alpaca's P/L %. Information only."""
    pct = None
    last, rev, ex = r.get("last"), ln.get("review_price"), ln.get("exit_price")
    if isinstance(last, (int, float)) and rev and ex:
        short = (r.get("side") or "").lower() == "short"
        entry_ = rev / (1 + (1 if short else -1) * float(ln.get("review_pct") or 10) / 100)
        pct = ((entry_ - last) if short else (last - entry_)) / entry_ * 100
    elif isinstance(r.get("pl_pct"), (int, float)):
        pct = r["pl_pct"]
    if pct is None:
        return "-"
    x = max(0.0, min(100.0, (pct + 25) / 35 * 100))     # -25% .. +10% across the bar
    tone = "var(--crit)" if pct <= -20 else "var(--warn)" if pct <= -10 else "var(--good)"
    words = ("past the exit line" if pct <= -20 else "past the review line" if pct <= -10
             else f"{pct + 10:.1f} pts above the review line")
    return (f"<span class='lbar' title='{pct:+.1f}% from entry: {words}'><span class='lb10'></span><span class='lb20'></span>"
            f"<i style='left:{x:.0f}%;background:{tone}'></i></span>")


def render(pod: Path, as_of: dt.date, findings=None, sheet_rows=None, app: bool = False) -> str:
    """app=True (the local app only) adds the pre-system toggle and the scorecard button; the static page has none."""
    s = summary(pod, as_of)
    if not s["rows"] and not s["equity"]:
        return ("<p class='muted'>Nothing from Alpaca yet. Link it once with <code>./pod setup alpaca</code>, then "
                "<code>./pod refresh</code> (or just open the app).</p>")

    def tile(k, v, tone=""):
        return f"<div class='tile'><div class='k'>{e(k)}</div><div class='v {tone}'>{v}</div></div>"
    tone = lambda v: "good" if v and v > 0 else "crit" if v and v < 0 else ""  # noqa: E731
    acct = s["account"]
    hist = history(pod)
    pstats = book_risk.perf_stats(hist)
    lead = []
    if app and s["growth"]:
        vs0 = vs_chart_html(pod, s["growth"])
        if vs0:
            lead.append(vs0)
    out = lead + [f"<p class='small muted' style='margin-top:18px'>Read-only copy of your {e(acct.get('account', ''))} Alpaca account, "
           f"{e(acct.get('date', '') or str(s['positions_day'] or ''))}. Information only: every decision is yours.</p>",
           "<div class='tiles'>",
           tile("Account value", money(s["equity"])),
           tile("Today", f"{money(s['day_change'], True)} ({s['day_pct']:+.2f}%)" if s["day_pct"] is not None else "-",
                tone(s["day_change"])),
           tile("Since start" + (f" ({s['start'].strftime('%d %b %Y')})" if s["start"] else ""),
                f"{s['since_start']:+.1f}%" if s["since_start"] is not None else "-", tone(s["since_start"])),
           tile("Open P/L", money(s["unrealised"], True), tone(s["unrealised"])),
           tile("Cash", money(s["cash"])),
           tile("Invested (of the book)", f"{s['invested_pct']:.0f}%" if s["invested_pct"] is not None else "-")]
    if pstats:
        if pstats.get("win_day_pct") is not None:
            slug = (f" · avg up day {pstats['slugging']:.2f}x avg down day" if pstats.get("slugging") is not None else "")
            out.append(tile("Up days", f"{pstats['win_day_pct']:.0f}%<span class='small muted'>{slug}</span>"))
        if pstats.get("ann_vol_pct") is not None:
            out.append(tile("Volatility (a year)", f"{pstats['ann_vol_pct']:.1f}%"))
    out.append("</div>")
    if s["growth"]:
        start, end = s["growth"][0][0], s["growth"][-1][0]
        series = {"Your book": s["growth"], **{b: bench(pod, b, start, end) for b in BENCHMARKS}}
        if lead:
            pass
        else:
            out.append("<h2>How the book is doing</h2><div class='card'>" + growth_chart(series) +
                       "<p class='small muted'>Return since the account opened, against SPY, QQQ and SMH (semis) over the "
                       "same days. Money you add or take out doesn't count as return.</p></div>")
    else:
        out.append("<p class='small muted'>The performance chart appears after the next Alpaca refresh "
                   "(it reads your account's daily value history).</p>")
    out.append(book_stats.html_section(pod, as_of))
    if s["rows"]:
        f2 = lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else "-"  # noqa: E731
        lines = {r["ticker"]: (r.get("lines") or {}) for r in (sheet_rows or [])}
        status = {r["ticker"]: r.get("status") or "" for r in (sheet_rows or [])}
        eq = s.get("equity") or 0
        out.append("<h2>Positions</h2><div class='scroll'><table><thead><tr><th>Ticker</th><th>Side</th><th>Qty</th>"
                   "<th>Avg cost</th><th>Last</th><th>Value</th><th>% of book</th><th>P/L</th><th>P/L %</th>"
                   "<th title='Profit or loss as a share of the whole book, in basis points (100 bps = 1%)'>Share of P/L</th>"
                   "<th title='Book loss if it fell to your review line / exit line from here, in bps of the book'>Loss to review / exit</th><th>Review at</th><th>Exit at</th><th title='Where the price sits between your entry and the -10% review and -20% exit lines'>Loser lines</th><th>Sheet</th>"
                   + ("<th>Opened before Telesto?</th>" if app else "") + "</tr></thead><tbody>")
        old_book = pos.legacy(pod)
        tot_risk_bps = tot_review_bps = 0.0
        for r in s["rows"]:
            ln = lines.get(r["ticker"], {})
            t = r["ticker"]
            contrib = (r["pl"] / eq * 10_000) if eq and r.get("pl") is not None else None
            rbps = _risk_to_line_bps(r, ln, "exit")
            vbps = _risk_to_line_bps(r, ln, "review")
            if rbps is not None:
                tot_risk_bps += rbps
            if vbps is not None:
                tot_review_bps += vbps
            tag = " <span class='pill warn'>pre-system</span>" if t in old_book else ""
            toggle = (f"<td><button class='run ghost' onclick=\"setLegacy('{e(t)}',{'false' if t in old_book else 'true'})\">"
                      f"{'Unmark' if t in old_book else 'Mark'}</button></td>") if app else ""
            out.append(f"<tr><td><a href='#name-{e(t)}'><b>{e(t)}</b></a>{tag}</td><td>{e(r['side'])}</td>"
                       f"<td class='mono'>{f2(r['qty'])}</td><td class='mono'>{f2(r['avg'])}</td><td class='mono'>{f2(r['last'])}</td>"
                       f"<td class='mono'>{money(r['value'])}</td><td class='mono'>{f2(r['pct'])}</td>"
                       f"<td class='mono {tone(r['pl'])}'>{money(r['pl'], True)}</td>"
                       f"<td class='mono {tone(r['pl_pct'])}'>{(format(r['pl_pct'], '+.1f') + '%') if r['pl_pct'] is not None else '-'}</td>"
                       f"<td class='mono {tone(contrib)}'>{(f'{contrib:+.0f} bps') if contrib is not None else '-'}</td>"
                       f"<td class='mono muted'>{(f'{vbps:.0f} / {rbps:.0f} bps') if rbps is not None and vbps is not None else '-'}</td>"
                       f"<td class='mono warn'>{f2(ln.get('review_price'))}</td><td class='mono crit'>{f2(ln.get('exit_price'))}</td>"
                       f"<td>{loser_bar(r, ln)}</td>"
                       f"<td>{e(status.get(r['ticker']) or 'none')}</td>{toggle}</tr>")
        long_pl = sum(r["pl"] for r in s["rows"] if r.get("pl") is not None and (r.get("side") or "").lower() != "short")
        short_pl = sum(r["pl"] for r in s["rows"] if r.get("pl") is not None and (r.get("side") or "").lower() == "short")
        out.append("</tbody></table></div><p class='small muted'>"
                   f"If every position fell to its review line the book would lose <b>{tot_review_bps:.0f} bps</b> "
                   f"({tot_review_bps / 100:.2f}%); to its exit line, <b>{tot_risk_bps:.0f} bps</b> ({tot_risk_bps / 100:.2f}%). "
                   "A position already past a line counts as 0. "
                   f"Long P/L {money(long_pl, True)} · Short P/L {money(short_pl, True)}. "
                   "Review and exit prices are your loser lines from entry "
                   "(the sheet's entry, or Alpaca's average cost until you write one: Alpaca is the source of truth for "
                   "what you hold, and your sheet is never written for you)."
                   + (" Pre-system marks positions opened before the pod: their first read becomes a retro write-up."
                      if app else "") + "</p>")
    if findings:
        out.append("<ul class='small'>" + "".join(f"<li><b>{e(t)}</b> {e(k)}: {e(m)}</li>" for t, k, m in findings) + "</ul>")
    out.append(risk_html(pod, as_of))
    return "".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    s = summary(Path(a.pod), dt.date.today())
    print(f"Account value {money(s['equity'])} · today {money(s['day_change'], True)} · "
          f"since start {s['since_start'] if s['since_start'] is None else format(s['since_start'], '+.1f') + '%'} · "
          f"open P/L {money(s['unrealised'], True)} · cash {money(s['cash'])}")
    for r in s["rows"]:
        print(f"  {r['ticker']:6} {r['side']:5} value {money(r['value'])}  P/L {money(r['pl'], True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
