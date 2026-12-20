"""Fetch the raw inputs for the earnings judgement lab. Read-only, free data only.

What it gets, for every ticker in lab/universe.txt:
  1. SEC: the company's filing list, then every 8-K with Item 2.02 ("Results of Operations") filed
     in the case window (default 1 Oct - 30 Nov 2026) and the one before it (last quarter, for context).
     For each, the press-release exhibits (EX-99.x) as plain text.
  2. Prices: daily closes from Yahoo Finance's public chart endpoint, for the ticker and SPY.

Everything is cached in lab/cache/ (gitignored), so a re-run only fetches what is missing.
No AI, no keys. The SEC asks every script to say who it is: set LAB_SEC_UA="name email" to use your
own contact; otherwise a generic research contact is sent.

Usage:
    python3 lab/tools/fetch.py sec            # filing lists + press releases
    python3 lab/tools/fetch.py prices         # daily closes
    python3 lab/tools/fetch.py all
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB.parent / "tools"))
from collector import exhibits  # noqa: E402  (same EX-99 parser the pod uses)
from rawtext import strip_html  # noqa: E402

CACHE = LAB / "cache"
WINDOW = ("2026-10-01", "2026-11-30")
SEC_UA = os.environ.get("LAB_SEC_UA") or "TelestoLab earnings research script admin@example.org"
YAHOO_UA = "TelestoLab-research/0.1"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{dashed}-index.htm"
DOC = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}&interval=1d"


def universe(path: Path = LAB / "universe.txt") -> list[str]:
    out = []
    for line in path.read_text().splitlines():
        if line.strip().startswith("#"):
            continue
        for t in line.split():
            if t not in out:
                out.append(t)
    return out


def get(url: str, ua: str, tries: int = 4, pause: float = 0.12) -> bytes:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
            time.sleep(pause)
            return body
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                raise
            time.sleep(2 * (i + 1))
        except Exception as e:  # network blip
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"failed {url}: {last}")


def cached(path: Path, fetch) -> bytes:
    if path.exists():
        return path.read_bytes()
    body = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return body


def results_filings(sub: dict) -> list[dict]:
    """Every 8-K with Item 2.02 in a company's filing list, oldest first."""
    r = sub.get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(r.get("form", [])):
        if form not in ("8-K", "8-K/A"):
            continue
        items = r["items"][i] or ""
        if "2.02" not in items.split(","):
            continue
        out.append({"form": form, "filed": r["filingDate"][i], "accepted": r["acceptanceDateTime"][i],
                    "accession": r["accessionNumber"][i], "items": items,
                    "primary": r["primaryDocument"][i]})
    out.sort(key=lambda f: f["accepted"])
    return out


def pick(filings: list[dict], window=WINDOW) -> tuple[dict | None, dict | None]:
    """First original 8-K results filing inside the window, and the results filing before it."""
    lo, hi = window
    for i, f in enumerate(filings):
        if f["form"] == "8-K" and lo <= f["filed"] <= hi:
            prev = next((p for p in reversed(filings[:i]) if p["form"] == "8-K"
                         and p["filed"] < f["filed"]), None)
            return f, prev
    return None, None


def fetch_exhibits(cik: int, f: dict, tdir: Path) -> list[dict]:
    acc = f["accession"].replace("-", "")
    idx = cached(tdir / f"{acc}_index.htm",
                 lambda: get(INDEX.format(cik=cik, acc=acc, dashed=f["accession"]), SEC_UA)).decode("utf-8", "replace")
    out = []
    for typ, doc in exhibits(idx):
        raw = cached(tdir / f"{acc}_{doc}", lambda: get(DOC.format(cik=cik, acc=acc, doc=doc), SEC_UA))
        text = raw.decode("utf-8", "replace")
        if doc.lower().endswith((".htm", ".html")):
            text = strip_html(text)
        out.append({"type": typ, "doc": doc, "chars": len(text)})
        (tdir / f"{acc}_{doc}.txt").write_text(text)
    return out


def sec(tickers: list[str]) -> dict:
    ciks = json.loads(cached(CACHE / "company_tickers.json", lambda: get(TICKERS_URL, SEC_UA)))
    by_t = {v["ticker"].upper(): int(v["cik_str"]) for v in ciks.values()}
    found = {}
    for t in tickers:
        cik = by_t.get(t.replace(".", "-")) or by_t.get(t)
        if not cik:
            print(f"{t}: no SEC CIK, skipped")
            continue
        tdir = CACHE / "sec" / t
        try:
            sub = json.loads(cached(tdir / "submissions.json", lambda: get(SUBMISSIONS.format(cik=cik), SEC_UA)))
        except Exception as e:
            print(f"{t}: submissions failed {e}")
            continue
        cur, prev = pick(results_filings(sub))
        if not cur:
            print(f"{t}: no results 8-K in window")
            continue
        rec = {"ticker": t, "cik": cik, "name": sub.get("name"), "sic": sub.get("sic"),
               "sic_desc": sub.get("sicDescription"), "current": cur, "previous": prev}
        try:
            rec["current"]["exhibits"] = fetch_exhibits(cik, cur, tdir)
            if prev:
                rec["previous"]["exhibits"] = fetch_exhibits(cik, prev, tdir)
        except Exception as e:
            print(f"{t}: exhibits failed {e}")
            continue
        found[t] = rec
        print(f"{t}: results filed {cur['accepted']} ({len(rec['current']['exhibits'])} exhibits)")
    (CACHE / "sec_index.json").write_text(json.dumps(found, indent=1))
    return found


def ts(day: str) -> int:
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())


def parse_chart(body: bytes) -> list[tuple[str, float]]:
    """(date, adjusted close) rows from a Yahoo chart reply; rows with no close are dropped."""
    res = json.loads(body)["chart"]["result"][0]
    tz = dt.timezone(dt.timedelta(seconds=res["meta"].get("gmtoffset", -18000)))
    closes = res["indicators"].get("adjclose", [{}])[0].get("adjclose") or res["indicators"]["quote"][0]["close"]
    out = []
    for t, c in zip(res.get("timestamp", []), closes):
        if c is None:
            continue
        out.append((dt.datetime.fromtimestamp(t, tz).date().isoformat(), round(float(c), 6)))
    return out


def prices(tickers: list[str], start="2026-05-01", end="2026-12-16") -> None:
    pdir = CACHE / "prices"
    pdir.mkdir(parents=True, exist_ok=True)
    for t in ["SPY", "QQQ"] + tickers:
        path = pdir / f"{t}.csv"
        if path.exists():
            continue
        sym = t.replace(".", "-")
        try:
            rows = parse_chart(get(CHART.format(sym=sym, p1=ts(start), p2=ts(end)), YAHOO_UA, pause=0.4))
        except Exception as e:
            print(f"{t}: prices failed {e}")
            continue
        path.write_text("date,close\n" + "".join(f"{d},{c}\n" for d, c in rows))
        print(f"{t}: {len(rows)} closes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("job", choices=["sec", "prices", "all"])
    a = ap.parse_args(argv)
    tick = universe()
    if a.job in ("sec", "all"):
        sec(tick)
    if a.job in ("prices", "all"):
        idx = CACHE / "sec_index.json"
        names = list(json.loads(idx.read_text())) if idx.exists() else tick
        prices(names)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
