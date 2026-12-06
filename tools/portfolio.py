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
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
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
    return [h for h in sorted(out) if h[1] > 0]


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


def money(v, sign: bool = False) -> str:
    if v is None:
        return "-"
    return (f"{'+' if v > 0 else '-' if v < 0 else ''}${abs(v):,.0f}" if sign else f"${v:,.0f}")


def risk_html(pod: Path, as_of: dt.date) -> str:
    """Book shape: exposure, themes, beta to SPY, pairs that move together."""
    try:
        r = book_risk.analyse(pod, as_of)
    except Exception as ex:  # a bad positions file shouldn't take the page down
        return f"<p class='warn small'>Couldn't read the book: {e(str(ex))}</p>"
    if not r["holdings"]:
        return ""
    beta = f" · beta to SPY <b>{r['book_beta']:+.2f}</b>" if r["book_beta"] is not None else ""
    out = ["<h2>Book shape</h2><div class='card'>",
           f"<p class='small'>Gross <b>{r['gross']:.0f}%</b> · net <b>{r['net']:+.0f}%</b> · long {r['long']:.0f}% · "
           f"short {r['short']:.0f}%{beta}</p>"]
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
    if r["missing_prices"]:
        out.append(f"<p class='small muted'>No price history yet for {e(', '.join(r['missing_prices']))}.</p>")
    out.append(f"<p class='small muted'>Themes come from the theme column of watchlist.csv. Theme flag above "
               f"{book_risk.THEME_MAX:.0f}% of gross; pair flag at correlation {book_risk.CORR_HIGH} on the same side.</p></div>")
    return "".join(out)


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
    out = [f"<p class='small muted'>Read-only copy of your {e(acct.get('account', ''))} Alpaca account, "
           f"{e(acct.get('date', '') or str(s['positions_day'] or ''))}. Information only: every decision is yours.</p>",
           "<div class='tiles'>",
           tile("Account value", money(s["equity"])),
           tile("Today", f"{money(s['day_change'], True)} ({s['day_pct']:+.2f}%)" if s["day_pct"] is not None else "-",
                tone(s["day_change"])),
           tile("Since start" + (f" ({s['start'].strftime('%d %b %Y')})" if s["start"] else ""),
                f"{s['since_start']:+.1f}%" if s["since_start"] is not None else "-", tone(s["since_start"])),
           tile("Open P/L", money(s["unrealised"], True), tone(s["unrealised"])),
           tile("Cash", money(s["cash"])),
           tile("Invested (of the book)", f"{s['invested_pct']:.0f}%" if s["invested_pct"] is not None else "-"),
           "</div>"]
    if s["growth"]:
        start, end = s["growth"][0][0], s["growth"][-1][0]
        series = {"Your book": s["growth"], **{b: bench(pod, b, start, end) for b in BENCHMARKS}}
        out.append("<h2>How the book is doing</h2><div class='card'>" + growth_chart(series) +
                   "<p class='small muted'>Return since the account opened, against SPY, QQQ and SMH (semis) over the same days. "
                   "Money you add or take out doesn't count as return.</p></div>")
    else:
        out.append("<p class='small muted'>The performance chart appears after the next Alpaca refresh "
                   "(it reads your account's daily value history).</p>")
    if s["rows"]:
        f2 = lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else "-"  # noqa: E731
        lines = {r["ticker"]: (r.get("lines") or {}) for r in (sheet_rows or [])}
        status = {r["ticker"]: r.get("status") or "" for r in (sheet_rows or [])}
        out.append("<h2>Positions</h2><div class='scroll'><table><thead><tr><th>Ticker</th><th>Side</th><th>Qty</th>"
                   "<th>Avg cost</th><th>Last</th><th>Value</th><th>% of book</th><th>P/L</th><th>P/L %</th>"
                   "<th>Review at</th><th>Exit at</th><th>Sheet</th>" + ("<th>Pre-system?</th>" if app else "")
                   + "</tr></thead><tbody>")
        old_book = pos.legacy(pod)
        for r in s["rows"]:
            ln = lines.get(r["ticker"], {})
            t = r["ticker"]
            tag = " <span class='pill warn'>pre-system</span>" if t in old_book else ""
            toggle = (f"<td><button class='run ghost' onclick=\"setLegacy('{e(t)}',{'false' if t in old_book else 'true'})\">"
                      f"{'Unmark' if t in old_book else 'Mark'}</button></td>") if app else ""
            out.append(f"<tr><td><a href='#name-{e(t)}'><b>{e(t)}</b></a>{tag}</td><td>{e(r['side'])}</td>"
                       f"<td class='mono'>{f2(r['qty'])}</td><td class='mono'>{f2(r['avg'])}</td><td class='mono'>{f2(r['last'])}</td>"
                       f"<td class='mono'>{money(r['value'])}</td><td class='mono'>{f2(r['pct'])}</td>"
                       f"<td class='mono {tone(r['pl'])}'>{money(r['pl'], True)}</td>"
                       f"<td class='mono {tone(r['pl_pct'])}'>{(format(r['pl_pct'], '+.1f') + '%') if r['pl_pct'] is not None else '-'}</td>"
                       f"<td class='mono warn'>{f2(ln.get('review_price'))}</td><td class='mono crit'>{f2(ln.get('exit_price'))}</td>"
                       f"<td>{e(status.get(r['ticker']) or 'none')}</td>{toggle}</tr>")
        out.append("</tbody></table></div><p class='small muted'>Review and exit prices are your loser lines from entry "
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
