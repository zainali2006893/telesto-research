"""Book risk: what the whole book is exposed to, in one place. No AI, information only, never trade advice.

Which positions: the latest read-only Alpaca copy (data/positions/, from tools/positions.py). If there is
none, the rules sheets with status Long or Short and a "Position size (% of book)" are used instead.

It works out:
    exposure        gross (longs + shorts), net (longs - shorts), as % of the book
    concentration   % of the book in each theme (watchlist.csv "theme", else the sector pack, else "unthemed").
                    A theme above THEME_MAX % gross is flagged: one idea in several tickers.
    beta            each name's beta to SPY from daily returns (data/prices/), and the book's net beta
                    (sum of weight x beta: +0.6 means the book moves about 0.6% when SPY moves 1%)
    correlation     between every pair of positions over the last WINDOW returns. Two longs (or two shorts)
                    above CORR_HIGH are flagged as "probably the same bet twice"; a long and a short
                    above CORR_HIGH are noted as a working hedge.

Usage:
    python3 tools/book_risk.py [--as-of YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import positions as pos  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
THEME_MAX = 30.0     # % of book (gross) in one theme before it is flagged
CORR_HIGH = 0.8
WINDOW = 60          # most recent daily returns used for beta and correlation
MIN_OBS = 15
MARKET = "SPY"


def load_prices(pod: Path, t: str, as_of: dt.date) -> dict[dt.date, float]:
    p = pod / "data" / "prices" / f"{t}.csv"
    out = {}
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    d = dt.date.fromisoformat(r["date"][:10])
                    if d <= as_of:
                        out[d] = float(r["close"])
                except (KeyError, ValueError, TypeError):
                    continue
    return out


def returns(a: dict, b: dict, window: int = WINDOW) -> tuple[list[float], list[float]]:
    """Paired daily returns on the dates both series have."""
    days = sorted(set(a) & set(b))[-(window + 1):]
    ra, rb = [], []
    for d0, d1 in zip(days, days[1:]):
        if a[d0] and b[d0]:
            ra.append(a[d1] / a[d0] - 1)
            rb.append(b[d1] / b[d0] - 1)
    return ra, rb


def corr(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < MIN_OBS:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if not sx or not sy:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


def beta(x: list[float], m: list[float]) -> float | None:
    n = len(x)
    if n < MIN_OBS:
        return None
    mx, mm = sum(x) / n, sum(m) / n
    var = sum((v - mm) ** 2 for v in m)
    return sum((a - mx) * (b - mm) for a, b in zip(x, m)) / var if var else None


def themes(pod: Path) -> dict[str, str]:
    p = pod / "watchlist.csv"
    out = {}
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                t = (r.get("ticker") or "").strip().upper()
                if t:
                    out[t] = (r.get("theme") or "").strip() or (r.get("sector") or "").strip() or "unthemed"
    return out


def holdings(pod: Path, as_of: dt.date) -> tuple[list[dict], str]:
    day, held = pos.load_latest(pod, as_of)
    out = []
    if held:
        for t, p in held.items():
            w = pos._f(p.get("pct_of_book"))
            if w is None:
                continue
            short = (p.get("side") or "").lower() == "short"
            out.append({"ticker": t, "side": "short" if short else "long", "weight": -w if short else w})
        return out, f"Alpaca copy of {day.isoformat()}"
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")):
        sheet = rs.parse(sp)
        status = sheet.get("status").lower()
        size = sheet.number("position size (% of book)")
        if status in ("long", "short") and size:
            out.append({"ticker": sheet.ticker.upper(), "side": status, "weight": -size if status == "short" else size})
    return out, "rules sheets (no Alpaca copy yet)"


def analyse(pod: Path = POD, as_of: dt.date | None = None) -> dict:
    as_of = as_of or dt.date.today()
    hs, src = holdings(pod, as_of)
    th = themes(pod)
    res = {"as_of": as_of.isoformat(), "source": src, "holdings": hs, "flags": [], "themes": [], "pairs": [],
           "gross": sum(abs(h["weight"]) for h in hs), "net": sum(h["weight"] for h in hs),
           "long": sum(h["weight"] for h in hs if h["weight"] > 0), "short": -sum(h["weight"] for h in hs if h["weight"] < 0),
           "book_beta": None, "missing_prices": []}
    if not hs:
        return res
    by: dict[str, list[dict]] = {}
    for h in hs:
        h["theme"] = th.get(h["ticker"], "unthemed")
        by.setdefault(h["theme"], []).append(h)
    for name, xs in sorted(by.items(), key=lambda kv: -sum(abs(h["weight"]) for h in kv[1])):
        g = sum(abs(h["weight"]) for h in xs)
        res["themes"].append({"theme": name, "gross": g, "net": sum(h["weight"] for h in xs),
                              "tickers": [h["ticker"] for h in xs]})
        if g > THEME_MAX and name != "unthemed":
            res["flags"].append(f"{g:.0f}% of the book (gross) is in one theme: {name} ({', '.join(h['ticker'] for h in xs)})")
    px = {h["ticker"]: load_prices(pod, h["ticker"], as_of) for h in hs}
    mkt = load_prices(pod, MARKET, as_of)
    total, known = 0.0, 0
    for h in hs:
        if len(px[h["ticker"]]) < MIN_OBS + 1:
            res["missing_prices"].append(h["ticker"])
            h["beta"] = None
            continue
        b = beta(*returns(px[h["ticker"]], mkt)) if mkt else None
        h["beta"] = b
        if b is not None:
            total += h["weight"] / 100 * b
            known += 1
    res["book_beta"] = total if known else None
    names = [h for h in hs if h["ticker"] not in res["missing_prices"]]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            c = corr(*returns(px[a["ticker"]], px[b["ticker"]]))
            if c is None:
                continue
            same = (a["weight"] > 0) == (b["weight"] > 0)
            res["pairs"].append({"a": a["ticker"], "b": b["ticker"], "corr": c, "same_side": same})
            if c >= CORR_HIGH and same:
                res["flags"].append(f"{a['ticker']} and {b['ticker']} move together (correlation {c:.2f}) on the same side: "
                                    "probably the same bet twice")
    res["pairs"].sort(key=lambda p: -abs(p["corr"]))
    matrix: dict[str, dict[str, float]] = {a["ticker"]: {a["ticker"]: 1.0} for a in names}
    for p in res["pairs"]:
        matrix[p["a"]][p["b"]] = p["corr"]
        matrix[p["b"]][p["a"]] = p["corr"]
    res["matrix"] = matrix
    res["matrix_tickers"] = [a["ticker"] for a in names]
    return res


def perf_stats(hist: list[tuple[dt.date, float, float]]) -> dict:
    """Risk/quality stats from time-weighted daily history: max drawdown, win-day %, slugging, ann vol."""
    if len(hist) < 2:
        return {}
    rets = []
    level, peak, max_dd = 1.0, 1.0, 0.0
    for i in range(1, len(hist)):
        prev_eq, pl = hist[i - 1][1], hist[i][2]
        if prev_eq <= 0:
            continue
        r = pl / prev_eq
        rets.append(r)
        level *= 1 + r
        peak = max(peak, level)
        max_dd = min(max_dd, level / peak - 1)
    nz = [r for r in rets if abs(r) > 1e-12]
    ups = [r for r in nz if r > 0]
    downs = [r for r in nz if r < 0]
    win_pct = (len(ups) / len(nz) * 100) if nz else None
    slug = (sum(ups) / len(ups)) / abs(sum(downs) / len(downs)) if ups and downs else None
    vol = None
    if len(rets) >= 10:
        mu = sum(rets) / len(rets)
        var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
        vol = math.sqrt(var * 252) * 100
    return {"max_dd_pct": max_dd * 100, "win_day_pct": win_pct, "slugging": slug, "ann_vol_pct": vol, "days": len(rets)}


def event_risk(pod: Path, hs: list[dict], as_of: dt.date, days: int = 14) -> list[dict]:
    """Held positions with an options-implied event in the next `days` days -> weight * implied move in bps."""
    p = pod / "data" / "options" / "implied_moves.csv"
    if not p.exists() or not hs:
        return []
    weights = {h["ticker"].upper(): abs(h["weight"]) for h in hs}
    end = as_of + dt.timedelta(days=days)
    latest: dict[tuple[str, str], dict] = {}
    with open(p, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            t = (r.get("ticker") or "").upper()
            if t not in weights:
                continue
            ev_s = (r.get("print_date") or r.get("event_date") or "")[:10]
            try:
                ev_d = dt.date.fromisoformat(ev_s)
                imp = float(str(r.get("implied_move_pct", "")).replace("±", "").strip())
            except ValueError:
                continue
            if as_of <= ev_d <= end:
                latest[(t, ev_s)] = {"ticker": t, "date": ev_s, "event": r.get("event") or "Earnings",
                                     "weight_pct": weights[t], "implied_pct": imp,
                                     "book_bps": weights[t] * imp}
    return sorted(latest.values(), key=lambda x: x["date"])


def render(r: dict) -> str:
    if not r["holdings"]:
        return "No open positions found (no Alpaca copy, and no Long/Short rules sheet with a position size).\n"
    out = [f"# Book risk ({r['as_of']}, from {r['source']})", "",
           f"Gross {r['gross']:.0f}% · net {r['net']:+.0f}% · long {r['long']:.0f}% · short {r['short']:.0f}%"
           + (f" · book beta to SPY {r['book_beta']:+.2f}" if r["book_beta"] is not None else ""), ""]
    out += ["| Theme | Gross % | Net % | Names |", "|---|---|---|---|"]
    out += [f"| {t['theme']} | {t['gross']:.1f} | {t['net']:+.1f} | {', '.join(t['tickers'])} |" for t in r["themes"]]
    if r["pairs"]:
        out += ["", "| Pair | Correlation | Sides |", "|---|---|---|"]
        out += [f"| {p['a']} / {p['b']} | {p['corr']:.2f} | {'same' if p['same_side'] else 'opposite'} |" for p in r["pairs"][:10]]
    if r["flags"]:
        out += ["", "Flags (information only):"] + [f"- {f}" for f in r["flags"]]
    if r["missing_prices"]:
        out += ["", f"Not enough price history for: {', '.join(r['missing_prices'])} (run the collector)."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    print(render(analyse(Path(a.pod), dt.date.fromisoformat(a.as_of) if a.as_of else None)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
