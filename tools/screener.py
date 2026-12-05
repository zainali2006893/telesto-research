"""Screener: ranks the radar list on five signals and flags the extremes in a weekly digest. No AI.

Signals (each turned into a 0-100 rank across the list, so different units can be compared):
    revisions   change in consensus EPS (or revenue) over 3 months, %     higher ranks higher
    valuation   a valuation multiple today vs its own 5-year history      cheaper ranks higher
                (EV/sales by default; map P/E, P/B or any multiple that fits the sector in screen_columns)
    insiders    net insider buying over 3 months, $                       more buying ranks higher
    momentum    12-month return minus the last month, %                  higher ranks higher
    crowding    short interest % of float and days to cover               shown, not ranked
The composite is the average of the ranks that are available.

Two extra sections, if the files exist (read only, never ranked):
    desk/bottleneck_map.md   screened tickers you mention in YOUR bottleneck map, with the heading
    data/trackers/*.csv      big moves in free alternative data linked to a screened ticker It's a list of what stands out,
for A1 and for you to read. It is not a buy or sell list.

Input: your weekly export as a CSV in data/screen/, one row per ticker. Expected columns
(rename yours in pod_config.json "screen_columns" if they differ):
    ticker, eps_rev_3m, ev_sales, ev_sales_5y_avg, ev_sales_5y_std, insider_net_3m,
    short_pct_float, days_to_cover, ret_12m, ret_1m
Missing return columns are worked out from data/prices/ when possible. Blank cells are fine.

Usage:
    python tools/screener.py data/screen/2026-12-06_export.csv
    python tools/screener.py data/screen/2026-12-06_export.csv --save   # writes data/screen/digest_<date>.md
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitor  # noqa: E402
import rules_sheet as rs  # noqa: E402
import trackers  # noqa: E402

POD = Path(__file__).resolve().parent.parent
FIELDS = ["ticker", "eps_rev_3m", "ev_sales", "ev_sales_5y_avg", "ev_sales_5y_std", "insider_net_3m",
          "short_pct_float", "days_to_cover", "ret_12m", "ret_1m"]
SIGNALS = ["revisions", "valuation", "insiders", "momentum"]


def pct_rank(values: dict[str, float | None], higher_is_better: bool = True) -> dict[str, float | None]:
    """0-100 rank among the tickers that have a value (ties share the average rank)."""
    have = {k: v for k, v in values.items() if v is not None}
    out: dict[str, float | None] = {k: None for k in values}
    if len(have) < 2:
        for k in have:
            out[k] = 50.0
        return out
    ordered = sorted(have.values())
    for k, v in have.items():
        below = sum(1 for x in ordered if x < v)
        equal = sum(1 for x in ordered if x == v)
        r = (below + (equal - 1) / 2) / (len(ordered) - 1) * 100
        out[k] = r if higher_is_better else 100 - r
    return out


def load(path: Path, mapping: dict[str, str]) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            raw = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
            row = {}
            for field in FIELDS:
                col = mapping.get(field, field)
                row[field] = raw.get(col, "")
            if row["ticker"]:
                row["ticker"] = row["ticker"].upper().split()[0]  # "CBRS US Equity" -> "CBRS"
                rows.append(row)
    return rows


def momentum_from_prices(ticker: str, pod: Path, as_of: dt.date) -> float | None:
    pr = monitor.load_prices(pod / "data" / "prices" / f"{ticker}.csv", as_of)
    if not pr:
        return None
    end_d = pr[-1][0]
    p_1m = [p for d, p in pr if d <= end_d - dt.timedelta(days=30)]
    p_12m = [p for d, p in pr if d <= end_d - dt.timedelta(days=365)]
    if not p_1m or not p_12m:
        return None
    return (p_1m[-1] / p_12m[-1] - 1) * 100


def screen(rows: list[dict], pod: Path = POD, as_of: dt.date | None = None) -> list[dict]:
    as_of = as_of or dt.date.today()
    num = rs.to_number
    raw = {s: {} for s in SIGNALS}
    for r in rows:
        t = r["ticker"]
        raw["revisions"][t] = num(r["eps_rev_3m"])
        ev, avg, std = num(r["ev_sales"]), num(r["ev_sales_5y_avg"]), num(r["ev_sales_5y_std"])
        if ev is not None and avg:
            r["val_z"] = (ev - avg) / std if std else None
            r["val_vs_avg"] = (ev / avg - 1) * 100
            raw["valuation"][t] = r["val_z"] if r["val_z"] is not None else r["val_vs_avg"]
        else:
            r["val_z"] = r["val_vs_avg"] = None
            raw["valuation"][t] = None
        raw["insiders"][t] = num(r["insider_net_3m"])
        r12, r1 = num(r["ret_12m"]), num(r["ret_1m"])
        if r12 is not None and r1 is not None:
            mom = ((1 + r12 / 100) / (1 + r1 / 100) - 1) * 100
        else:
            mom = momentum_from_prices(t, pod, as_of)
        r["momentum_12_1"] = mom
        raw["momentum"][t] = mom
    ranks = {s: pct_rank(raw[s], higher_is_better=(s != "valuation")) for s in SIGNALS}
    for r in rows:
        t = r["ticker"]
        for s in SIGNALS:
            r[f"rank_{s}"] = ranks[s][t]
        got = [r[f"rank_{s}"] for s in SIGNALS if r[f"rank_{s}"] is not None]
        r["composite"] = sum(got) / len(got) if got else None
        r["n_signals"] = len(got)
        r["short_pct"] = num(r["short_pct_float"])
        r["dtc"] = num(r["days_to_cover"])
    return sorted(rows, key=lambda r: -1 if r["composite"] is None else r["composite"], reverse=True)


def extremes(rows: list[dict]) -> list[str]:
    out = []
    for r in rows:
        t = r["ticker"]
        if r.get("val_z") is not None and abs(r["val_z"]) >= 2:
            out.append(f"{t}: valuation multiple is {r['val_z']:+.1f} standard deviations from its 5-year average")
        rev = rs.to_number(r["eps_rev_3m"])
        if rev is not None and abs(rev) >= 15:
            out.append(f"{t}: consensus EPS moved {rev:+.0f}% in 3 months")
        if r["short_pct"] is not None and r["short_pct"] >= 15:
            out.append(f"{t}: short interest {r['short_pct']:g}% of float"
                       + (f", {r['dtc']:g} days to cover" if r["dtc"] is not None else "") + " (crowded)")
        elif r["dtc"] is not None and r["dtc"] >= 7:
            out.append(f"{t}: {r['dtc']:g} days to cover (crowded)")
        ins = rs.to_number(r["insider_net_3m"])
        if ins is not None and ins > 0:
            out.append(f"{t}: net insider BUYING of ${ins:,.0f} in 3 months")
    return out


def bottleneck_mentions(pod: Path, tickers: list[str]) -> dict[str, list[str]]:
    """ticker -> headings of desk/bottleneck_map.md it appears under (Zain's map; comments ignored)."""
    p = pod / "desk" / "bottleneck_map.md"
    if not p.exists():
        return {}
    text = re.sub(r"(?s)<!--.*?-->", "", p.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    heading = "(top of the map)"
    for line in text.splitlines():
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            continue
        for t in tickers:
            if re.search(r"(?<![A-Za-z0-9])\$?" + re.escape(t) + r"(?![A-Za-z0-9])", line):
                if heading not in out.setdefault(t, []):
                    out[t].append(heading)
    return out


def tracker_moves(pod: Path, tickers: list[str], as_of: dt.date) -> dict[str, list[str]]:
    """ticker -> big moves in tracker series linked to it (from tools/trackers.py)."""
    out: dict[str, list[str]] = {}
    wanted = {t.upper() for t in tickers}
    for series, pts in trackers.load_all(pod, as_of).items():
        linked = {x.strip().upper() for x in pts[-1][3].split(";") if x.strip()} & wanted
        for f in trackers.flags(series, pts, as_of) if linked else []:
            for t in linked:
                out.setdefault(t, []).append(f)
    return out


def render(rows: list[dict], source: str, as_of: dt.date, pod: Path | None = None) -> str:
    f = lambda x, fmt="{:.0f}": "" if x is None else fmt.format(x)  # noqa: E731
    L = [f"# Weekly screen digest: {as_of.isoformat()}", f"From {source}. Ranks are 0-100 within this list.", "",
         "| # | Ticker | Composite | Revisions | Valuation (cheap=high) | Insiders | Momentum 12-1 | Short % float | Days to cover |",
         "|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, start=1):
        L.append(f"| {i} | {r['ticker']} | {f(r['composite'])} ({r['n_signals']}/4) | {f(r['rank_revisions'])} | "
                 f"{f(r['rank_valuation'])} | {f(r['rank_insiders'])} | {f(r['momentum_12_1'], '{:+.0f}%')} | "
                 f"{f(r['short_pct'], '{:g}')} | {f(r['dtc'], '{:g}')} |")
    ex = extremes(rows)
    L += ["", "## Extremes worth a look", ""] + ([f"- {x}" for x in ex] or ["- none this week"])
    if pod is not None:
        tickers = [r["ticker"] for r in rows]
        bn = bottleneck_mentions(pod, tickers)
        if (pod / "desk" / "bottleneck_map.md").exists():
            L += ["", "## On your bottleneck map", ""]
            L += [f"- {t}: {'; '.join(h)}" for t, h in bn.items()] or ["- none of these names appear in desk/bottleneck_map.md yet"]
        mv = tracker_moves(pod, tickers, as_of)
        if mv:
            L += ["", "## Alternative data moves (tools/trackers.py)", ""]
            L += [f"- {t}: {m}" for t in sorted(mv) for m in mv[t]]
    L += ["", "This ranks what stands out. It is not a buy or sell list."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    cfg_path = pod / "pod_config.json"
    mapping = json.loads(cfg_path.read_text()).get("screen_columns", {}) if cfg_path.exists() else {}
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    rows = screen(load(Path(a.export), mapping), pod, as_of)
    text = render(rows, Path(a.export).name, as_of, pod)
    print(text)
    if a.save:
        out = pod / "data" / "screen" / f"digest_{as_of.isoformat()}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
