#!/usr/bin/env python3
"""Book stats: beta, exposure, Sharpe, worst fall and alpha vs SMH, against your goals. No AI, information only.

Reads the same read-only files as the Portfolio page:
    data/positions/DATE.csv, account.json   what you hold now and the account value (Alpaca, read-only copy)
    data/positions/history.csv              daily account value (for Sharpe, worst fall and alpha)
    data/prices/*.csv                       daily closes (free Alpaca data) for betas
    data/macro/DGS3MO.csv                   3-month Treasury yield (FRED, free) as the risk-free rate

What each number means, in plain English:
    beta            how much a stock has tended to move when the benchmark moves 1% (last 60 trading days).
                    Worked out against SPY (the whole market) and SMH (semiconductors).
    net / gross     net = longs minus shorts; gross = longs plus shorts. In dollars and as % of the account.
    beta-weighted   each position's dollars times its beta, added up: the dollars of SPY (or SMH) the book
                    behaves like. Net beta of +0.17 means a 1% market fall costs the book about 0.17%.
    Sharpe          average daily return above the risk-free rate, divided by how much daily returns jump
                    around, scaled to a year. Above 1.5 is very good; with few days it is mostly noise.
    worst fall      the largest drop from a high point in the account value (max drawdown).
    alpha vs SMH    the return left over after taking out what SMH explains. Found by fitting
                    book return = alpha + beta x SMH return on each day, then alpha x 252 trading days.

Goals (pod_config.json "book_goals", Zain 2026-12-14): alpha vs SMH +20 pts a year, worst fall no deeper than
-10%, Sharpe above 1.5.

    python3 tools/book_stats.py          prints the numbers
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
import positions as pos  # noqa: E402

POD = Path(__file__).resolve().parent.parent
BENCHES = ("SPY", "SMH")
DEFAULT_GOALS = {"alpha_vs_smh_pts": 20.0, "max_drawdown_pct": -10.0, "sharpe": 1.5}
DEFAULT_RF = 4.0          # % a year, when there is no FRED file
MIN_DAYS = 10             # fewer daily returns than this: no Sharpe or alpha at all
JUDGE_DAYS = 60           # fewer than this: shown, but marked "too early to judge"
e = html.escape


# ---------- inputs ----------

def goals(pod: Path) -> dict:
    try:
        cfg = json.loads((pod / "pod_config.json").read_text())
    except (OSError, ValueError):
        cfg = {}
    g = dict(DEFAULT_GOALS)
    for k, v in (cfg.get("book_goals") or {}).items():
        try:
            g[k] = float(v)
        except (TypeError, ValueError):
            continue
    return g


def risk_free(pod: Path, as_of: dt.date) -> tuple[float, str]:
    """Latest 3-month Treasury yield on or before as_of, % a year."""
    p = pod / "data" / "macro" / "DGS3MO.csv"
    best = None
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    d, v = dt.date.fromisoformat(r["date"][:10]), float(r["value"])
                except (KeyError, ValueError, TypeError):
                    continue
                if d <= as_of and (best is None or d > best[0]):
                    best = (d, v)
    if best:
        return best[1], f"3-month Treasury {best[1]:.2f}% (FRED DGS3MO {best[0].isoformat()})"
    return DEFAULT_RF, f"{DEFAULT_RF:.1f}% (no FRED file yet, so a default)"


def align_dates(rows: list[tuple[dt.date, float, float]], trading: set[dt.date]) -> list[tuple[dt.date, float, float]]:
    """Alpaca's daily history can come back stamped one day late (Saturdays in the file, Mondays missing).
    Pick the shift (0 or -1 day) that lands more rows on real trading days. With no price calendar,
    weekdays stand in for trading days. Ties keep the dates as they are."""
    if not rows:
        return rows
    ok = (lambda d: d in trading) if trading else (lambda d: d.weekday() < 5)
    hits0 = sum(ok(d) for d, _, _ in rows)
    hits1 = sum(ok(d - dt.timedelta(days=1)) for d, _, _ in rows)
    if hits1 > hits0:
        return [(d - dt.timedelta(days=1), eq, pl) for d, eq, pl in rows]
    return rows


def daily_returns(hist: list[tuple[dt.date, float, float]]) -> list[tuple[dt.date, float]]:
    """Time-weighted: each day's P/L over the day before's value, so deposits don't count."""
    out = []
    for i in range(1, len(hist)):
        prev = hist[i - 1][1]
        if prev > 0:
            out.append((hist[i][0], hist[i][2] / prev))
    return out


# ---------- maths ----------

def _mean(x):
    return sum(x) / len(x)


def _sd(x):
    if len(x) < 2:
        return 0.0
    m = _mean(x)
    return math.sqrt(sum((v - m) ** 2 for v in x) / (len(x) - 1))


def sharpe(rets: list[float], rf_pct: float) -> float | None:
    if len(rets) < MIN_DAYS:
        return None
    ex = [r - rf_pct / 100 / 252 for r in rets]
    sd = _sd(ex)
    return _mean(ex) / sd * math.sqrt(252) if sd else None


def sharpe_range(sr: float, n: int) -> float:
    """Rough 1-standard-error band on an annualised Sharpe from n daily returns (Lo, 2002)."""
    return math.sqrt((1 + 0.5 * (sr / math.sqrt(252)) ** 2) / n) * math.sqrt(252)


def max_drawdown(rets: list[float]) -> float:
    level = peak = 1.0
    worst = 0.0
    for r in rets:
        level *= 1 + r
        peak = max(peak, level)
        worst = min(worst, level / peak - 1)
    return worst * 100


def fit(y: list[float], x: list[float]) -> tuple[float, float] | None:
    """Least squares y = a + b x. Returns (a, b)."""
    if len(y) < MIN_DAYS:
        return None
    mx, my = _mean(x), _mean(y)
    vx = sum((v - mx) ** 2 for v in x)
    if not vx:
        return None
    b = sum((a - mx) * (c - my) for c, a in zip(y, x)) / vx
    return my - b * mx, b


def compound(rets: list[float]) -> float:
    level = 1.0
    for r in rets:
        level *= 1 + r
    return (level - 1) * 100


# ---------- the two halves ----------

def exposure(pod: Path, as_of: dt.date) -> dict:
    """Per-name beta to SPY and SMH, dollar and beta-weighted net/gross."""
    day, held = pos.load_latest(pod, as_of)
    acct = {}
    try:
        acct = json.loads((pod / "data" / "positions" / "account.json").read_text())
    except (OSError, ValueError):
        pass
    equity = acct.get("equity") or 0.0
    bench_px = {b: book_risk.load_prices(pod, b, as_of) for b in BENCHES}
    rows = []
    for t, p in sorted(held.items()):
        mv = pos._f(p.get("market_value"))
        if mv is None:
            continue
        short = (p.get("side") or "").lower() == "short"
        mv = -abs(mv) if short else abs(mv)
        px = book_risk.load_prices(pod, t, as_of)
        row = {"ticker": t, "value": mv, "weight": (mv / equity * 100) if equity else None, "days": max(0, len(px) - 1)}
        for b in BENCHES:
            if t == b:
                row[b] = 1.0
            elif bench_px[b] and len(px) > book_risk.MIN_OBS:
                row[b] = book_risk.beta(*book_risk.returns(px, bench_px[b]))
            else:
                row[b] = None
        rows.append(row)
    out = {"day": day, "equity": equity, "rows": rows,
           "long": sum(r["value"] for r in rows if r["value"] > 0),
           "short": -sum(r["value"] for r in rows if r["value"] < 0)}
    out["gross"], out["net"] = out["long"] + out["short"], out["long"] - out["short"]
    for b in BENCHES:
        known = [r for r in rows if r[b] is not None]
        out[f"missing_{b}"] = [r["ticker"] for r in rows if r[b] is None]
        out[f"net_{b}"] = sum(r["value"] * r[b] for r in known)
        out[f"gross_{b}"] = sum(abs(r["value"] * r[b]) for r in known)
        out[f"beta_{b}"] = out[f"net_{b}"] / equity if equity else None
    return out


def performance(pod: Path, as_of: dt.date) -> dict:
    """Sharpe (with a running line), worst fall, alpha and beta vs SMH from the account's daily value."""
    import portfolio
    hist = [h for h in portfolio.history(pod) if h[0] <= as_of]
    rets = daily_returns(hist)
    rf, rf_note = risk_free(pod, as_of)
    out = {"days": len(rets), "rf": rf, "rf_note": rf_note, "start": hist[0][0] if hist else None,
           "end": hist[-1][0] if hist else None}
    if not rets:
        return out
    r = [x for _, x in rets]
    out["total_pct"] = compound(r)
    out["max_dd_pct"] = max_drawdown(r)
    out["vol_pct"] = _sd(r) * math.sqrt(252) * 100 if len(r) > 1 else None
    out["sharpe"] = sharpe(r, rf)
    out["sharpe_pm"] = sharpe_range(out["sharpe"], len(r)) if out["sharpe"] is not None else None
    out["running"] = [(rets[i][0], sharpe(r[: i + 1], rf)) for i in range(MIN_DAYS - 1, len(r))]
    smh = book_risk.load_prices(pod, "SMH", as_of)
    days = sorted(smh)
    prev = {d1: d0 for d0, d1 in zip(days, days[1:])}
    pairs = [(x, smh[d] / smh[prev[d]] - 1) for d, x in rets if d in prev and smh[prev[d]]]
    out["smh_days"] = len(pairs)
    f = fit([a for a, _ in pairs], [b for _, b in pairs]) if pairs else None
    if f:
        a, b = f
        out["beta_smh_hist"] = b
        out["alpha_pts"] = a * 252 * 100
        out["smh_total_pct"] = compound([b_ for _, b_ in pairs])
        out["book_total_matched"] = compound([a_ for a_, _ in pairs])
        out["alpha_so_far_pts"] = out["book_total_matched"] - b * out["smh_total_pct"]
    return out


# ---------- page ----------

def _num(v, fmt="+.2f", suffix=""):
    return "-" if v is None else f"{format(v, fmt)}{suffix}"


def _money(v, sign=False):
    if v is None:
        return "-"
    return (f"{'+' if v > 0 else '-' if v < 0 else ''}${abs(v):,.0f}" if sign else f"${v:,.0f}")


def spark(pts: list[tuple[dt.date, float | None]], goal: float, w: int = 260, h: int = 56) -> str:
    pts = [(d, v) for d, v in pts if v is not None]
    if len(pts) < 2:
        return ""
    vals = [v for _, v in pts] + [goal, 0.0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    y = lambda v: h - 4 - (v - lo) / span * (h - 8)  # noqa: E731
    x = lambda i: 4 + i * (w - 8) / (len(pts) - 1)  # noqa: E731
    line = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, (_, v) in enumerate(pts))
    return (f"<svg class='spark' viewBox='0 0 {w} {h}' width='{w}' height='{h}' role='img' "
            f"aria-label='Running Sharpe from {pts[0][0]} to {pts[-1][0]}'>"
            f"<line x1='0' x2='{w}' y1='{y(goal):.1f}' y2='{y(goal):.1f}' stroke='var(--good)' stroke-dasharray='3 3'/>"
            f"<line x1='0' x2='{w}' y1='{y(0):.1f}' y2='{y(0):.1f}' stroke='var(--muted)' stroke-width='.5'/>"
            f"<polyline fill='none' stroke='var(--accent, #4A47A3)' stroke-width='1.6' points='{line}'/></svg>")


def _goal_tile(name: str, now: str, goal: str, met: bool | None, early: bool, note: str = "") -> str:
    if met is None:
        state, tone = "not enough data", "muted"
    else:
        state, tone = ("on track" if met else "behind"), ("good" if met else "crit")
        if early:
            state += ", too early to judge"
    return (f"<div class='tile'><div class='k'>{e(name)}</div><div class='v {tone}'>{now}</div>"
            f"<div class='small muted'>Goal {goal} · {e(state)}{note}</div></div>")


def html_section(pod: Path, as_of: dt.date) -> str:
    try:
        ex, pf, g = exposure(pod, as_of), performance(pod, as_of), goals(pod)
    except Exception as err:  # a bad file shouldn't take the Book page down
        return f"<p class='warn small'>Couldn't work out the book stats: {e(str(err))}</p>"
    if not ex["rows"] and not pf.get("days"):
        return ""
    n = pf.get("days", 0)
    early = n < JUDGE_DAYS
    out = ["<h2>Risk and goals</h2><div class='card'>"]
    if pf.get("days"):
        sr, al, dd = pf.get("sharpe"), pf.get("alpha_pts"), pf.get("max_dd_pct")
        out.append("<div class='tiles'>")
        out.append(_goal_tile("Alpha vs SMH (a year)", _num(al, "+.0f", " pts"), f"+{g['alpha_vs_smh_pts']:.0f} pts",
                              None if al is None else al >= g["alpha_vs_smh_pts"], early,
                              f" · so far {_num(pf.get('alpha_so_far_pts'), '+.1f', ' pts')}" if al is not None else ""))
        out.append(_goal_tile("Worst fall from a high", _num(dd, ".1f", "%"), f"no deeper than {g['max_drawdown_pct']:.0f}%",
                              None if dd is None else dd >= g["max_drawdown_pct"], early))
        out.append(_goal_tile("Sharpe (a year)", _num(sr, "+.2f"), f"above {g['sharpe']:.1f}",
                              None if sr is None else sr >= g["sharpe"], early,
                              f" · ±{pf['sharpe_pm']:.1f} likely range" if pf.get("sharpe_pm") else ""))
        out.append("</div>")
        sp = spark(pf.get("running") or [], g["sharpe"])
        if sp:
            out.append(f"<p class='small muted' style='margin:6px 0 2px'>Running Sharpe since {e(str(pf['start']))} "
                       f"(dashed line = your {g['sharpe']:.1f} goal)</p>{sp}")
        steps = [f"These use {n} daily returns of the account value ({pf['start']} to {pf['end']}), time-weighted so "
                 f"money in or out doesn't count. Return so far {_num(pf.get('total_pct'), '+.1f', '%')}, "
                 f"swings of {_num(pf.get('vol_pct'), '.0f', '%')} a year."]
        if pf.get("beta_smh_hist") is not None:
            steps.append(f"Fitting each day's book return against SMH's on {pf['smh_days']} matched days gives a beta of "
                         f"{pf['beta_smh_hist']:+.2f} (the book moved about {pf['beta_smh_hist']:+.2f}% per 1% SMH move) and a "
                         f"daily leftover that scales to {al:+.0f} pts a year. Since the start: book "
                         f"{pf['book_total_matched']:+.1f}% minus {pf['beta_smh_hist']:+.2f} x SMH {pf['smh_total_pct']:+.1f}% "
                         f"= {pf['alpha_so_far_pts']:+.1f} pts of return SMH doesn't explain.")
        steps.append(f"Sharpe takes off the risk-free rate, {pf['rf_note']}, then divides by the daily swings.")
        steps.append("Weakest link: " + (f"{n} days is short. A Sharpe range of ±{pf['sharpe_pm']:.1f} means the true "
                                         "number could be far from this one, and the book changed a lot along the way, "
                                         "so past days describe an older book." if early and pf.get("sharpe_pm") else
                                         "these describe the book you held over the period, which is not the book you hold today."))
        out.append("<details class='why'><summary>How are these worked out?</summary><ol>"
                   + "".join(f"<li>{e(s)}</li>" for s in steps) + "</ol></details>")
    if ex["rows"]:
        eq = ex["equity"] or 0
        pct = lambda v: f" ({v / eq * 100:+.0f}%)" if eq else ""  # noqa: E731
        out.append("<p class='small' style='margin-top:12px'>"
                   f"Long <b>{_money(ex['long'])}</b> · short <b>{_money(ex['short'])}</b> · "
                   f"gross <b>{_money(ex['gross'])}</b>{pct(ex['gross'])} · net <b>{_money(ex['net'], True)}</b>{pct(ex['net'])}"
                   "</p><p class='small'>"
                   f"Beta-weighted net: <b>{_money(ex['net_SPY'], True)}</b> of SPY (beta {_num(ex['beta_SPY'])}) · "
                   f"<b>{_money(ex['net_SMH'], True)}</b> of SMH (beta {_num(ex['beta_SMH'])}) · "
                   f"beta-weighted gross {_money(ex['gross_SPY'])} SPY / {_money(ex['gross_SMH'])} SMH</p>")
        body = "".join(
            f"<tr><td><a href='#name-{e(r['ticker'])}'><b>{e(r['ticker'])}</b></a></td>"
            f"<td class='mono'>{_money(r['value'], True)}</td><td class='mono'>{_num(r['weight'], '+.1f', '%')}</td>"
            f"<td class='mono'>{_num(r['SPY'])}</td><td class='mono'>{_num(r['SMH'])}</td>"
            f"<td class='mono'>{_money(r['value'] * r['SPY'], True) if r['SPY'] is not None else '-'}</td>"
            f"<td class='mono'>{_money(r['value'] * r['SMH'], True) if r['SMH'] is not None else '-'}</td>"
            f"<td class='mono muted'>{r['days']}</td></tr>"
            for r in sorted(ex["rows"], key=lambda r: -abs(r["value"])))
        out.append("<div class='scroll'><table><thead><tr><th>Ticker</th><th>Value</th><th>% of account</th>"
                   "<th title='How much it has moved per 1% SPY move, last 60 trading days'>Beta SPY</th>"
                   "<th title='How much it has moved per 1% SMH move, last 60 trading days'>Beta SMH</th>"
                   "<th>SPY-equivalent $</th><th>SMH-equivalent $</th><th>Price days</th></tr></thead>"
                   f"<tbody>{body}</tbody></table></div>")
        miss = sorted(set(ex["missing_SPY"]) | set(ex["missing_SMH"]))
        tail = (f" No beta yet for {', '.join(miss)} (needs {book_risk.MIN_OBS}+ days of prices): left out of the "
                "beta-weighted numbers." if miss else "")
        out.append(f"<p class='small muted'>Positions from the Alpaca copy of {e(str(ex['day']))}. Betas use up to the "
                   f"last {book_risk.WINDOW} trading days; a name with only a few weeks of prices has a shaky beta."
                   f"{e(tail)}</p>")
    out.append("</div>")
    return "".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    ex, pf, g = exposure(pod, as_of), performance(pod, as_of), goals(pod)
    print(f"Account {_money(ex['equity'])} · long {_money(ex['long'])} · short {_money(ex['short'])} · "
          f"gross {_money(ex['gross'])} · net {_money(ex['net'], True)}")
    print(f"Beta-weighted net: {_money(ex['net_SPY'], True)} SPY (beta {_num(ex['beta_SPY'])}) · "
          f"{_money(ex['net_SMH'], True)} SMH (beta {_num(ex['beta_SMH'])})")
    for r in ex["rows"]:
        print(f"  {r['ticker']:6} {_money(r['value'], True):>10}  beta SPY {_num(r['SPY']):>6}  SMH {_num(r['SMH']):>6}  "
              f"({r['days']} price days)")
    if pf.get("days"):
        print(f"{pf['days']} days: return {_num(pf.get('total_pct'), '+.1f', '%')} · Sharpe {_num(pf.get('sharpe'))} "
              f"(±{_num(pf.get('sharpe_pm'), '.1f')}; goal {g['sharpe']}) · worst fall {_num(pf.get('max_dd_pct'), '.1f', '%')} "
              f"(goal {g['max_drawdown_pct']}%) · alpha vs SMH {_num(pf.get('alpha_pts'), '+.0f', ' pts/yr')} "
              f"(goal +{g['alpha_vs_smh_pts']:.0f}) · beta to SMH from history {_num(pf.get('beta_smh_hist'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
