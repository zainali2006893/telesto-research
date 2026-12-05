"""Collector: fetches new filings, macro data and prices for every watchlist name. Read-only.

Three jobs, each free:
    sec     New SEC filings (10-K, 10-Q, 8-K, S-1, Form 4 ...) for each watchlist ticker, from EDGAR.
            Saved into inbox/ with a clear name, so the Filer dates, labels and locks them.
            The SEC asks every script to say who is calling: put your name and email in
            pod_config.json as "sec_user_agent" (it is only sent to sec.gov).
    macro   FRED series (rates, credit spreads, liquidity) into data/macro/SERIES.csv. No key needed.
    prices  Same as `./pod refresh` (tools/market.py): daily closes, latest prices, positions and implied
            moves from Alpaca, read-only. Needs your keys once: ./pod setup alpaca.
            It contains no trading or order code of any kind.

Usage:
    python tools/collector.py all
    python tools/collector.py sec --days 120     # first run: only filings from the last 120 days
    python tools/collector.py macro
    python tools/collector.py prices --start 2024-01-01

Settings live in pod_config.json (see templates/pod_config.json).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filer  # noqa: E402
import alpaca_keys  # noqa: E402
import sector_pack  # noqa: E402

POD = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "sec_user_agent": "",
    "sec_forms": ["10-K", "10-Q", "8-K", "S-1", "4", "20-F", "6-K", "SC 13D", "SC 13G"],
    "fred_series": ["DGS10", "DGS2", "T10Y2Y", "BAMLH0A0HYM2", "BAMLC0A0CM", "NFCI", "WALCL", "RRPONTSYD"],
    "benchmarks": ["SPY", "QQQ"],
    "alpaca_feed": "iex",
    # Names you already hold skip the step reminders on Today and the NO RULES SHEET alert (Zain, 2026-12-05).
    # Loss alerts (review / exit lines) still show. Set to false in pod_config.json to bring the reminders back.
    "held_exception": True,
}
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_DOC = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
ALPACA_BARS = "https://data.alpaca.markets/v2/stocks/bars"

Getter = Callable[[str, dict], bytes]


def http_get(url: str, headers: dict) -> bytes:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def load_config(pod: Path) -> dict:
    cfg = dict(DEFAULTS)
    p = pod / "pod_config.json"
    if p.exists():
        cfg.update({k: v for k, v in json.loads(p.read_text()).items() if not k.startswith("_")})
    return cfg


# ---------- SEC ----------

def sec_filings(pod: Path, cfg: dict, get: Getter = http_get, days: int = 120,
                today: dt.date | None = None, pause: float = 0.15) -> list[str]:
    ua = cfg.get("sec_user_agent", "").strip()
    if not re.search(r"\S+@\S+", ua):
        raise SystemExit('Set "sec_user_agent" in pod_config.json to "Your Name your@email" (the SEC requires it).')
    headers = {"User-Agent": ua, "Accept-Encoding": "identity"}
    today = today or dt.date.today()
    watch = filer.load_watchlist(pod / "watchlist.csv")
    state_path = pod / "data" / "sec" / "seen.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    seen = set(json.loads(state_path.read_text())) if state_path.exists() else set()
    tick_map = {row["ticker"].upper(): int(row["cik_str"])
                for row in json.loads(get(SEC_TICKERS, headers)).values()}
    wanted = {f.upper() for f in cfg["sec_forms"]}
    cutoff = today - dt.timedelta(days=days)
    (pod / "inbox").mkdir(exist_ok=True)
    saved = []
    for ticker in watch:
        cik = tick_map.get(ticker)
        if cik is None:
            print(f"  {ticker}: not on EDGAR (private, foreign without a CIK, or ticker differs); skipped")
            continue
        time.sleep(pause)  # stay well under the SEC's 10 requests per second
        recent = json.loads(get(SEC_SUBMISSIONS.format(cik=cik), headers))["filings"]["recent"]
        for i, acc in enumerate(recent["accessionNumber"]):
            form = recent["form"][i].upper()
            filed = dt.date.fromisoformat(recent["filingDate"][i])
            if form not in wanted or acc in seen or filed < cutoff:
                continue
            doc = recent["primaryDocument"][i]
            url = SEC_DOC.format(cik=cik, acc=acc.replace("-", ""), doc=doc)
            time.sleep(pause)
            body = get(url, headers)
            label = "FORM 4" if form == "4" else form
            period = recent.get("reportDate", [""] * len(recent["form"]))[i] or filed.isoformat()
            ext = Path(doc).suffix or ".htm"
            name = f"{ticker} SEC {label} period {period} filed {filed.isoformat()} {acc}{ext}"
            (pod / "inbox" / name).write_bytes(body)
            seen.add(acc)
            saved.append(name)
    state_path.write_text(json.dumps(sorted(seen), indent=0))
    return saved


# ---------- FRED ----------

def fred_series(pod: Path, cfg: dict, get: Getter = http_get) -> dict[str, int]:
    out_dir = pod / "data" / "macro"
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for series in cfg["fred_series"]:
        text = get(FRED_CSV.format(series=urllib.parse.quote(series)), {"User-Agent": "pod-toolkit"}).decode("utf-8")
        rows = list(csv.reader(text.splitlines()))
        if not rows or len(rows[0]) < 2:
            print(f"  {series}: unexpected reply; skipped")
            continue
        clean = [(r[0], r[1]) for r in rows[1:] if len(r) >= 2 and r[1] not in (".", "")]
        with open(out_dir / f"{series}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "value"])
            w.writerows(clean)
        counts[series] = len(clean)
    return counts


# ---------- Alpaca prices (read-only market data) ----------

def alpaca_prices(pod: Path, cfg: dict, get: Getter = http_get, start: str = "2024-01-01",
                  env: dict | None = None) -> dict[str, int]:
    env = env if env is not None else alpaca_keys.load(pod)
    key, secret = env.get("ALPACA_API_KEY_ID"), env.get("ALPACA_API_SECRET_KEY")
    if not key or not secret:
        raise SystemExit("Alpaca isn't linked yet: run ./pod setup alpaca (or set ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY).")
    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
    bench = set(cfg["benchmarks"])
    if (pod / "sectors" / "core" / "pack.json").exists():
        bench |= set(sector_pack.all_benchmarks(pod))   # e.g. SMH only if a semis name is on the watchlist
    symbols = sorted(set(filer.load_watchlist(pod / "watchlist.csv")) | bench)
    bars: dict[str, dict[str, float]] = {s: {} for s in symbols}
    token = None
    while True:
        q = {"symbols": ",".join(symbols), "timeframe": "1Day", "start": start, "adjustment": "all",
             "feed": cfg["alpaca_feed"], "limit": 10000}
        if token:
            q["page_token"] = token
        data = json.loads(get(ALPACA_BARS + "?" + urllib.parse.urlencode(q), headers))
        for sym, rows in (data.get("bars") or {}).items():
            for b in rows:
                bars.setdefault(sym, {})[b["t"][:10]] = b["c"]
        token = data.get("next_page_token")
        if not token:
            break
    out_dir = pod / "data" / "prices"
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for sym, by_day in bars.items():
        path = out_dir / f"{sym}.csv"
        merged = {}
        if path.exists():
            with open(path, newline="") as f:
                merged = {r["date"]: r["close"] for r in csv.DictReader(f)}
        merged.update({d: f"{c}" for d, c in by_day.items()})
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "close"])
            w.writerows(sorted(merged.items()))
        counts[sym] = len(by_day)
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", choices=["sec", "macro", "prices", "all"])
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--days", type=int, default=120, help="SEC: ignore filings older than this many days")
    ap.add_argument("--start", default="2024-01-01", help="prices: first date to fetch")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    cfg = load_config(pod)
    if a.job in ("sec", "all"):
        saved = sec_filings(pod, cfg, days=a.days)
        print(f"SEC: {len(saved)} new filing(s) saved to inbox/. Run tools/filer.py to file them.")
    if a.job in ("macro", "all"):
        counts = fred_series(pod, cfg)
        print("FRED: " + ", ".join(f"{k} {v} rows" for k, v in counts.items()))
    if a.job in ("prices", "all"):
        import market  # here, not at the top: market imports this module
        r = market.refresh(pod)
        print("Alpaca: " + "; ".join(r["steps"] + r["problems"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
