#!/usr/bin/env python3
"""Alpaca as the pod's market data source (READ ONLY). One command refreshes everything the app shows:

    python3 tools/market.py refresh       (also: ./pod refresh; the app runs it when it opens and every 15 minutes)

What it fetches, all with plain GET requests and your keys from .env (see tools/alpaca_keys.py):
  1. Daily closes for every name on the watchlist, everything you hold, SPY and QQQ (and any sector benchmark)
     -> data/prices/TICKER.csv. Only the days you're missing are fetched.
  2. The latest price for each of those -> data/prices/latest.json, and today's row in the CSVs, so the
     Monitor's loser lines, the charts and the book risk card use today's price, not yesterday's.
  3. Your positions and account value, read-only (GET /v2/account, /v2/positions and
     /v2/account/portfolio/history) -> data/positions/ (the Portfolio page and its chart).
  4. For names with an earnings card whose print is in the next 21 days: the options-implied move
     (at-the-money straddle / share price, first expiry after the print) -> data/options/implied_moves.csv.
     The earnings playbook uses it when you haven't typed one in. Your own number always wins.

The free plan, honestly:
  - Stock prices: real-time only from the IEX exchange (a few % of US volume), so an intraday price can lag
    the true last trade a little. Daily closes are asked for from the full consolidated feed (SIP), which the
    free plan allows except for the latest 15 minutes; if that is refused it falls back to IEX.
  - Options: the free "indicative" feed, whose quotes are delayed and adjusted. The implied move from it is a
    rough guide (good to about a point), labelled as such.
  - 200 requests a minute. A refresh uses a handful.
  - Alpaca has no filings, transcripts, estimates or fundamentals. Those still come from SEC (collector.py)
    and your Bloomberg / Capital IQ exports.

This module has no order code and can't reach an order endpoint: every request goes through get_json(),
which only allows the read paths listed in READ_PATHS (tests enforce it).
"""
from __future__ import annotations

import argparse
import csv
import os
import io
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpaca_keys  # noqa: E402
import collector  # noqa: E402
import earnings  # noqa: E402
import filer  # noqa: E402
import positions as pos  # noqa: E402
import sector_pack  # noqa: E402

POD = Path(__file__).resolve().parent.parent
DATA = "https://data.alpaca.markets"
READ_PATHS = ("/v2/stocks/bars", "/v2/stocks/snapshots", "/v1beta1/options/snapshots/")
HISTORY_DAYS = 730          # first fetch for a new ticker
OVERLAP_DAYS = 7            # re-fetch a few days so a provisional intraday close gets replaced by the real one
PRINT_WINDOW_DAYS = 21      # implied moves for prints this close
STRIKE_BAND = 0.15          # only fetch strikes within 15% of the share price
REFRESH_MINUTES = 15        # the app's refresh interval

Getter = Callable[[str, dict], bytes]


def http_get(url: str, headers: dict) -> bytes:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def get_json(path: str, params: dict, keys: dict, get: Getter = http_get) -> dict:
    """The only door to Alpaca market data: GET, data host, read paths only."""
    if not path.startswith(READ_PATHS) or ".." in path:
        raise ValueError(f"market.py only reads {READ_PATHS}; refused {path}")
    url = DATA + path + ("?" + urllib.parse.urlencode(params) if params else "")
    return json.loads(get(url, alpaca_keys.headers(keys)))


# ---------- which tickers ----------

def symbols(pod: Path, as_of: dt.date) -> list[str]:
    cfg = collector.load_config(pod)
    out = set(cfg.get("benchmarks") or []) | {"SPY", "QQQ", "SMH"}   # the return chart compares against all three
    if (pod / "watchlist.csv").exists():
        out |= set(filer.load_watchlist(pod / "watchlist.csv"))
    if (pod / "sectors" / "core" / "pack.json").exists():
        out |= set(sector_pack.all_benchmarks(pod))
    _, held = pos.load_latest(pod, as_of)
    out |= set(held)
    return sorted(t.upper() for t in out if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", t.upper()))


# ---------- daily closes ----------

def _read_csv(p: Path) -> dict[str, str]:
    if not p.exists():
        return {}
    with open(p, newline="") as f:
        return {r["date"]: r["close"] for r in csv.DictReader(f) if r.get("date")}


def _atomic(p: Path, text: str) -> None:
    """Write to a temp file, then swap it in, so the app never reads a half-written file during a refresh."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def _write_csv(p: Path, rows: dict[str, str]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "close"])
    w.writerows(sorted(rows.items()))
    _atomic(p, buf.getvalue())


def fetch_bars(pod: Path, syms: list[str], keys: dict, get: Getter, now: dt.datetime,
               folder: Path | None = None) -> dict[str, int]:
    folder = folder or pod / "data" / "prices"
    have = {s: _read_csv(folder / f"{s}.csv") for s in syms}
    starts = [max(rows) if rows else None for rows in have.values()]
    if any(s is None for s in starts):
        start = (now.date() - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    else:
        start = (dt.date.fromisoformat(min(starts)) - dt.timedelta(days=OVERLAP_DAYS)).isoformat()
    end = (now - dt.timedelta(minutes=16)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    got: dict[str, dict[str, str]] = {s: {} for s in syms}
    for feed in ("sip", "iex"):
        try:
            token = None
            while True:
                q = {"symbols": ",".join(syms), "timeframe": "1Day", "start": start, "adjustment": "all",
                     "feed": feed, "limit": 10000}
                if feed == "sip":
                    q["end"] = end
                if token:
                    q["page_token"] = token
                data = get_json("/v2/stocks/bars", q, keys, get)
                for sym, rows in (data.get("bars") or {}).items():
                    for b in rows or []:
                        got.setdefault(sym, {})[b["t"][:10]] = f"{b['c']}"
                token = data.get("next_page_token")
                if not token:
                    break
            break
        except urllib.error.HTTPError as ex:
            if feed == "sip" and ex.code in (401, 403, 422):
                continue  # the free plan refused SIP: use IEX
            raise
    counts = {}
    for s in syms:
        if got.get(s):
            merged = {**have[s], **got[s]}
            _write_csv(folder / f"{s}.csv", merged)
        counts[s] = len(got.get(s, {}))
    return counts


# ---------- latest prices ----------

def fetch_latest(pod: Path, syms: list[str], keys: dict, get: Getter, now: dt.datetime) -> dict[str, dict]:
    data = get_json("/v2/stocks/snapshots", {"symbols": ",".join(syms), "feed": "iex"}, keys, get)
    snaps = data.get("snapshots", data) if isinstance(data, dict) else {}
    out = {}
    for sym, sn in (snaps or {}).items():
        if not isinstance(sn, dict):
            continue
        trade, bar, prev = sn.get("latestTrade") or {}, sn.get("dailyBar") or {}, sn.get("prevDailyBar") or {}
        price = trade.get("p") or bar.get("c")
        if not price:
            continue
        out[sym.upper()] = {"price": price, "time": trade.get("t") or bar.get("t", ""),
                            "prev_close": prev.get("c"), "day": (bar.get("t") or "")[:10], "feed": "iex"}
        # today's provisional close, so the Monitor and charts see today's price; the next bars fetch replaces it
        if bar.get("c") and out[sym.upper()]["day"]:
            p = pod / "data" / "prices" / f"{sym.upper()}.csv"
            rows = _read_csv(p)
            if rows:
                rows[out[sym.upper()]["day"]] = f"{price}"
                _write_csv(p, rows)
    p = pod / "data" / "prices" / "latest.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic(p, json.dumps({"fetched": now.isoformat(timespec="seconds"), "prices": out}, indent=1))
    return out


def latest(pod: Path) -> dict:
    p = pod / "data" / "prices" / "latest.json"
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


# ---------- implied move ----------

OCC = re.compile(r"^([A-Z.]+?)(\d{6})([CP])(\d{8})$")


def parse_occ(sym: str) -> tuple[str, dt.date, str, float] | None:
    m = OCC.match(sym)
    if not m:
        return None
    root, ymd, cp, k = m.groups()
    return root, dt.datetime.strptime(ymd, "%y%m%d").date(), cp, int(k) / 1000


def _mid(q: dict) -> float | None:
    bid, ask = q.get("bp"), q.get("ap")
    if bid and ask and ask >= bid > 0:
        return (bid + ask) / 2
    return None


def implied_move(ticker: str, print_date: dt.date, spot: float, keys: dict, get: Getter = http_get) -> dict | None:
    """At-the-money straddle on the first expiry after the print, as a % of the share price."""
    q = {"feed": "indicative", "expiration_date_gte": (print_date + dt.timedelta(days=1)).isoformat(),
         "expiration_date_lte": (print_date + dt.timedelta(days=14)).isoformat(),
         "strike_price_gte": f"{spot * (1 - STRIKE_BAND):.2f}", "strike_price_lte": f"{spot * (1 + STRIKE_BAND):.2f}",
         "limit": 1000}
    contracts: dict[tuple[dt.date, float], dict[str, float]] = {}
    token = None
    for _ in range(5):
        if token:
            q["page_token"] = token
        data = get_json(f"/v1beta1/options/snapshots/{ticker}", q, keys, get)
        for sym, sn in (data.get("snapshots") or {}).items():
            occ = parse_occ(sym)
            mid = _mid((sn or {}).get("latestQuote") or {})
            if occ and mid:
                contracts.setdefault((occ[1], occ[3]), {})[occ[2]] = mid
        token = data.get("next_page_token")
        if not token:
            break
    pairs = [(exp, k, v) for (exp, k), v in contracts.items() if "C" in v and "P" in v]
    if not pairs:
        return None
    first = min(exp for exp, _, _ in pairs)
    exp, k, v = min((p for p in pairs if p[0] == first), key=lambda p: abs(p[1] - spot))
    straddle = v["C"] + v["P"]
    return {"ticker": ticker, "print_date": print_date.isoformat(), "expiry": exp.isoformat(), "strike": k,
            "spot": spot, "straddle": round(straddle, 4), "implied_move_pct": round(straddle / spot * 100, 2),
            "feed": "indicative"}


MOVE_FIELDS = ["fetched", "ticker", "print_date", "expiry", "strike", "spot", "straddle", "implied_move_pct", "feed"]


def save_move(pod: Path, row: dict, when: dt.datetime) -> None:
    p = pod / "data" / "options" / "implied_moves.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MOVE_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"fetched": when.isoformat(timespec="minutes"), **row})


def upcoming_prints(pod: Path, as_of: dt.date, days: int = PRINT_WINDOW_DAYS) -> list[tuple[str, dt.date]]:
    out = []
    for card in sorted((pod / "names").glob("*/earnings_cards/*.md")):
        if card.stem.endswith("_score"):
            continue
        try:
            meta, _, _ = earnings.parse_card(card)
            d = dt.date.fromisoformat((meta.get("print date") or "")[:10])
        except (ValueError, OSError):
            continue
        if as_of <= d <= as_of + dt.timedelta(days=days):
            out.append(((meta.get("ticker") or card.parent.parent.name).upper(), d))
    return sorted(set(out))


# ---------- one refresh ----------

def status_path(pod: Path) -> Path:
    return pod / "data" / "prices" / "refresh.json"


def last_refresh(pod: Path) -> dict:
    try:
        return json.loads(status_path(pod).read_text())
    except (OSError, ValueError):
        return {}


def refresh(pod: Path = POD, keys: dict | None = None, get: Getter = http_get, now: dt.datetime | None = None,
            account_get: Getter | None = None) -> dict:
    keys = alpaca_keys.load(pod) if keys is None else keys
    now = now or dt.datetime.now().astimezone()
    res = {"when": now.isoformat(timespec="seconds"), "linked": alpaca_keys.have(keys), "steps": [], "problems": []}
    if not res["linked"]:
        res["problems"].append("Alpaca isn't linked yet: run ./pod setup alpaca")
        return _save_status(pod, res)

    def step(name, fn):
        try:
            res["steps"].append(f"{name}: {fn()}")
        except urllib.error.HTTPError as ex:
            hint = " (check your keys: ./pod setup alpaca)" if ex.code in (401, 403) else ""
            res["problems"].append(f"{name}: Alpaca said {ex.code}{hint}")
        except Exception as ex:  # one failed step must not stop the others
            res["problems"].append(f"{name}: {ex.__class__.__name__}: {ex}")

    step("positions", lambda: pos.import_positions(pod, keys["ALPACA_ACCOUNT"], get=account_get or pos.http_get,
                                                   env=keys, today=now.date()).name)
    step("account value history", lambda: pos.import_history(pod, keys["ALPACA_ACCOUNT"], get=account_get or pos.http_get,
                                                            env=keys).name)
    syms = symbols(pod, now.date())
    step("daily closes", lambda: f"{sum(fetch_bars(pod, syms, keys, get, now).values())} new bars for {len(syms)} tickers")
    snap: dict = {}

    def do_latest():
        snap.update(fetch_latest(pod, syms, keys, get, now))
        return f"{len(snap)} tickers"
    step("latest prices", do_latest)
    for t, d in upcoming_prints(pod, now.date()):
        spot = (snap.get(t) or {}).get("price")
        if not spot:
            continue

        def one(t=t, d=d, spot=spot):
            row = implied_move(t, d, float(spot), keys, get)
            if not row:
                return "no option quotes"
            save_move(pod, row, now)
            return f"±{row['implied_move_pct']:g}% (expiry {row['expiry']})"
        step(f"implied move {t} {d.isoformat()}", one)
    return _save_status(pod, res)


def _save_status(pod: Path, res: dict) -> dict:
    p = status_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic(p, json.dumps(res, indent=1))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("refresh")
    im = sub.add_parser("implied", help="implied move for one print: TICKER YYYY-MM-DD")
    im.add_argument("ticker")
    im.add_argument("print_date")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "refresh":
        r = refresh(pod)
        for s in r["steps"]:
            print("ok   " + s)
        for s in r["problems"]:
            print("note " + s)
        return 0 if r["linked"] else 1
    keys = alpaca_keys.load(pod)
    if not alpaca_keys.have(keys):
        print("Alpaca isn't linked yet: run ./pod setup alpaca")
        return 1
    t = a.ticker.upper()
    snap = fetch_latest(pod, [t], keys, http_get, dt.datetime.now().astimezone())
    if t not in snap:
        print(f"No price for {t}.")
        return 1
    row = implied_move(t, dt.date.fromisoformat(a.print_date), float(snap[t]["price"]), keys)
    print(json.dumps(row, indent=1) if row else "No option quotes found for that print.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
