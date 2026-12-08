"""Short-side panel: the free data a short seller checks first, per name. Information only, no AI, no trading.

    short interest     FINRA, twice a month: shares sold short, days to cover, change since last time.
    fails to deliver   SEC, twice a month: trades where shares weren't delivered on time.
    insider selling    Form 4 (trades done) and Form 144 (an insider's notice of a planned sale, filed BEFORE
                       the sale) from the name's raw/ folder, as saved by the Collector.
    lock-ups           lock-up dates from desk/calendar.csv, and the lock-up sentences in any prospectus
                       (424B, S-1) in raw/, word for word.
    implied borrow     a rough cost to borrow the shares, worked out from Alpaca option prices
                       (put-call parity: when puts look too dear against calls at the same strike, the gap is
                       the cost of shorting). Includes any dividend yield. Rough on thin option chains.
    red flags          raw/ filings that are late-filing notices (NT 10-Q / NT 10-K), or 8-Ks that report an
                       auditor change (Item 4.01) or that past results can't be relied on (Item 4.02).

`fetch` saves the FINRA and SEC files it downloads in data/short/ (evidence, dated the day they arrived) and
writes one row per number to data/trackers/short.csv, so:
    - the Monitor can alert on them: a rule metric like  tracker:short:CBRS:days_to_cover
    - agents can cite them:  [tracker: short:cbrs:days_to_cover 2026-12-24]
Each number is dated the day the pod downloaded it (point in time: the day it reached you).

`show` builds the panel for one name; --save writes names/TICKER/packet/short_panel.md (the bear panel reads it).

Usage:
    python tools/short_panel.py fetch                 # all watchlist names (also: collector.py short)
    python tools/short_panel.py show names/CBRS --save
    python tools/short_panel.py all --save            # every name in names/
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import math
import re
import statistics
import sys
import time
import urllib.error
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector  # noqa: E402
import filer  # noqa: E402
import trackers  # noqa: E402
from rawtext import UnreadableFile, normalise, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent
FINRA_SI = "https://cdn.finra.org/equity/otcmarket/biweekly/shrt{ymd}.csv"
SEC_FTD = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails{ym}{half}.zip"
TRACKER_FILE = "short.csv"
INSIDER_DAYS = 120
Getter = Callable[[str, dict], bytes]


# ---------------------------------------------------------------- dates

def _weekday_back(d: dt.date) -> dt.date:
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def settlement_candidates(today: dt.date, months: int = 2) -> list[dt.date]:
    """FINRA settlement dates are mid-month and month-end (moved back off weekends; a holiday moves
    them a day or two more). Newest first, and only dates old enough to be published (~7 business days)."""
    out = set()
    y, m = today.year, today.month
    for _ in range(months + 1):
        mid = _weekday_back(dt.date(y, m, 15))
        end = _weekday_back((dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)))
        for d in (mid, end):
            for back in range(3):
                out.add(_weekday_back(d - dt.timedelta(days=back)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return sorted((d for d in out if d <= today - dt.timedelta(days=9)), reverse=True)


# ---------------------------------------------------------------- FINRA short interest

FIELDS = {  # our name -> the column names FINRA has used
    "symbol": ["symbolCode", "issueSymbolIdentifier", "Symbol"],
    "short": ["currentShortPositionQuantity", "currentShortShareNumber", "Current Short"],
    "previous": ["previousShortPositionQuantity", "previousShortShareNumber", "Previous Short"],
    "days": ["daysToCoverQuantity", "daysToCoverNumber", "Days to Cover"],
    "change_pct": ["changePercent", "percentageChangefromPreviousShort", "% Change"],
    "settlement": ["settlementDate", "Settlement Date"],
}


def parse_finra(text: str) -> dict[str, dict]:
    """symbol -> {short, previous, days, change_pct, settlement}. Pipe or comma separated."""
    first = text.splitlines()[0] if text else ""
    delim = "|" if first.count("|") > first.count(",") else ","
    out = {}
    for r in csv.DictReader(io.StringIO(text), delimiter=delim):
        row = {}
        for key, names in FIELDS.items():
            row[key] = next((r[n].strip() for n in names if n in r and r[n] is not None), "")
        if row["symbol"]:
            out[row["symbol"].upper()] = row
    return out


def _f(x: str) -> float | None:
    try:
        return float((x or "").replace(",", ""))
    except ValueError:
        return None


def fetch_finra(pod: Path, tickers: list[str], get: Getter, today: dt.date, pause: float = 0.2) -> tuple[list[dict], str]:
    folder = pod / "data" / "short" / "finra"
    folder.mkdir(parents=True, exist_ok=True)
    for d in settlement_candidates(today):
        path = folder / f"shrt{d:%Y%m%d}.csv"
        if path.exists():
            return [], f"FINRA short interest: latest file (settlement {d}) already saved"
        try:
            body = get(FINRA_SI.format(ymd=f"{d:%Y%m%d}"), {"User-Agent": "telesto-research-pod"})
        except urllib.error.HTTPError:
            time.sleep(pause)
            continue
        path.write_bytes(body)
        data = parse_finra(body.decode("utf-8", "replace"))
        src = path.relative_to(pod).as_posix()
        rows = []
        for t in tickers:
            r = data.get(t)
            if not r:
                continue
            for key, unit in (("short", "shares"), ("days", "days"), ("change_pct", "pct")):
                v = _f(r[key])
                if v is not None:
                    rows.append({"date": today.isoformat(), "series": f"short:{t.lower()}:{ {'short': 'short_interest', 'days': 'days_to_cover', 'change_pct': 'si_change_pct'}[key]}",
                                 "value": f"{v:g}", "unit": unit, "tickers": t,
                                 "source": f"{src} (FINRA, settlement {d})"})
        found = len({r["tickers"] for r in rows})
        return rows, f"FINRA short interest: settlement {d}, {found} of {len(tickers)} names in the file"
    return [], "FINRA short interest: no new file found (published about 7 business days after each settlement date)"


# ---------------------------------------------------------------- SEC fails to deliver

def ftd_candidates(today: dt.date) -> list[tuple[str, str]]:
    """(YYYYMM, 'a'|'b') for the last three months, newest first. 'a' = 1st-15th, 'b' = 16th-end."""
    out = []
    y, m = today.year, today.month
    for _ in range(3):
        out += [(f"{y}{m:02d}", "b"), (f"{y}{m:02d}", "a")]
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def parse_ftd(text: str) -> dict[str, list[tuple[str, float, float]]]:
    """symbol -> [(settlement date, fails, price)]."""
    out: dict[str, list] = {}
    for line in text.splitlines()[1:]:
        parts = line.split("|")
        if len(parts) < 6:
            continue
        sym, qty, price = parts[2].strip().upper(), _f(parts[3]), _f(parts[5])
        d = parts[0].strip()
        if sym and qty is not None and re.fullmatch(r"\d{8}", d):
            out.setdefault(sym, []).append((f"{d[:4]}-{d[4:6]}-{d[6:]}", qty, price or 0.0))
    return out


def fetch_ftd(pod: Path, tickers: list[str], get: Getter, headers: dict, today: dt.date,
              pause: float = 0.2) -> tuple[list[dict], str]:
    folder = pod / "data" / "short" / "ftd"
    folder.mkdir(parents=True, exist_ok=True)
    rows, got = [], []
    for ym, half in ftd_candidates(today):
        path = folder / f"cnsfails{ym}{half}.zip"
        if path.exists():
            break  # everything older is already saved
        try:
            body = get(SEC_FTD.format(ym=ym, half=half), headers)
        except urllib.error.HTTPError:
            time.sleep(pause)
            continue
        path.write_bytes(body)
        got.append(path.name)
        data = parse_ftd(_unzip(body))
        for t in tickers:
            pts = data.get(t)
            if pts:
                rows.append({"date": today.isoformat(), "series": f"short:{t.lower()}:ftd_max_shares",
                             "value": f"{max(p[1] for p in pts):g}", "unit": "shares", "tickers": t,
                             "source": f"{path.relative_to(pod).as_posix()} (SEC fails to deliver, {pts[0][0]} to {pts[-1][0]})"})
    return rows, (f"SEC fails to deliver: saved {', '.join(got)}" if got else "SEC fails to deliver: nothing new")


def _unzip(body: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            return "\n".join(z.read(n).decode("latin-1") for n in z.namelist())
    except zipfile.BadZipFile:
        return body.decode("latin-1")


# ---------------------------------------------------------------- implied borrow (Alpaca options)

def implied_borrow(spot: float, pairs: list[tuple[float, float, float]], years: float, rate: float) -> float | None:
    """Median borrow rate (% a year) implied by (strike, call mid, put mid) at one expiry.
    Put-call parity with a borrow cost b:  C - P = S*exp(-b*T) - K*exp(-r*T)."""
    vals = []
    for k, c, p in pairs:
        inside = (c - p + k * math.exp(-rate * years)) / spot
        if inside > 0 and years > 0:
            vals.append(-math.log(inside) / years * 100)
    return round(statistics.median(vals), 2) if vals else None


def borrow_meaning(b: float) -> str:
    """Plain reading of an implied borrow rate, sign included (the test drive found -15% read as 'costly')."""
    if abs(b) > 50:
        return (f"{b:g}% a year is outside any sensible range, so treat it as noise: option quotes on this name are "
                "probably too wide or too few to read a borrow cost from. Do not use it either way.")
    if b < 0:
        return (f"Negative ({b:g}%) means the options show NO cost to borrow: calls are priced a little richer than puts. "
                "Read it as easy to borrow, not costly. You would not earn this as a rebate; small negative values are "
                "usually noise from quotes and the interest rate used.")
    if b < 3:
        return f"{b:g}% a year is a normal, cheap borrow (most large stocks cost under about 1%)."
    if b < 10:
        return f"{b:g}% a year is a noticeable borrow cost: some demand to short, but not a squeeze sign on its own."
    return (f"{b:g}% a year is expensive to borrow: shorts pay a lot to hold, which often means a crowded short and "
            "a squeeze risk if good news lands.")


def risk_free(pod: Path) -> tuple[float, str]:
    for series in ("DGS3MO", "DGS2"):
        p = pod / "data" / "macro" / f"{series}.csv"
        if p.exists():
            with open(p, newline="") as f:
                rows = [r for r in csv.DictReader(f) if _f(r.get("value", "")) is not None]
            if rows:
                return float(rows[-1]["value"]) / 100, f"{series} {rows[-1]['date']}"
    return 0.04, "4% assumed (no FRED rate in data/macro/)"


def fetch_borrow(pod: Path, tickers: list[str], keys: dict, get: Getter, today: dt.date) -> tuple[list[dict], str]:
    import market  # here: market imports collector, which imports this module lazily
    spots = market.latest(pod).get("prices") or {}
    rate, rate_src = risk_free(pod)
    rows, done = [], []
    for t in tickers:
        spot = (spots.get(t) or {}).get("price")
        if not spot:
            continue
        q = {"feed": "indicative", "expiration_date_gte": (today + dt.timedelta(days=25)).isoformat(),
             "expiration_date_lte": (today + dt.timedelta(days=60)).isoformat(),
             "strike_price_gte": f"{spot * 0.9:.2f}", "strike_price_lte": f"{spot * 1.1:.2f}", "limit": 1000}
        try:
            data = market.get_json(f"/v1beta1/options/snapshots/{t}", q, keys, get)
        except Exception:
            continue
        by: dict[tuple[dt.date, float], dict] = {}
        for sym, sn in (data.get("snapshots") or {}).items():
            occ = market.parse_occ(sym)
            mid = market._mid((sn or {}).get("latestQuote") or {})
            if occ and mid:
                by.setdefault((occ[1], occ[3]), {})[occ[2]] = mid
        full = [(e, k, v) for (e, k), v in by.items() if "C" in v and "P" in v]
        if not full:
            continue
        exp = min(e for e, _, _ in full)
        near = sorted((x for x in full if x[0] == exp), key=lambda x: abs(x[1] - spot))[:5]
        b = implied_borrow(float(spot), [(k, v["C"], v["P"]) for _, k, v in near], (exp - today).days / 365, rate)
        if b is None:
            continue
        rows.append({"date": today.isoformat(), "series": f"short:{t.lower()}:borrow_implied_pct", "value": f"{b:g}",
                     "unit": "pct", "tickers": t,
                     "source": f"Alpaca indicative options, expiry {exp}, {len(near)} strikes near {spot:g}; rate {rate_src}; rough"})
        done.append(t)
    return rows, f"implied borrow: {len(done)} name(s)" + (f" ({', '.join(done)})" if done else "")


# ---------------------------------------------------------------- one fetch

def fetch(pod: Path = POD, cfg: dict | None = None, get: Getter = collector.http_get, today: dt.date | None = None,
          keys: dict | None = None, alpaca_get: Getter | None = None, pause: float = 0.2) -> list[str]:
    cfg = cfg if cfg is not None else collector.load_config(pod)
    today = today or dt.date.today()
    tickers = sorted(filer.load_watchlist(pod / "watchlist.csv"))
    msgs, rows = [], []
    for name, fn in (("FINRA", lambda: fetch_finra(pod, tickers, get, today, pause)),
                     ("SEC FTD", lambda: fetch_ftd(pod, tickers, get, collector.sec_headers(cfg), today, pause))):
        try:
            r, m = fn()
            rows += r
            msgs.append(m)
        except SystemExit as e:
            msgs.append(f"{name}: {e}")
        except Exception as e:  # one source failing never stops the other
            msgs.append(f"{name}: {e.__class__.__name__}: {e}")
    try:
        import alpaca_keys
        k = keys if keys is not None else alpaca_keys.load(pod)
        if alpaca_keys.have(k):
            import market
            r, m = fetch_borrow(pod, tickers, k, alpaca_get or market.http_get, today)
            rows += r
            msgs.append(m)
        else:
            msgs.append("implied borrow: Alpaca not linked (./pod setup alpaca)")
    except Exception as e:
        msgs.append(f"implied borrow: {e.__class__.__name__}: {e}")
    if rows:
        trackers.upsert(trackers.tracker_dir(pod) / TRACKER_FILE, rows)
    return msgs


# ---------------------------------------------------------------- reading raw/: insiders, lock-ups, red flags

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first(root: ET.Element, *names: str) -> str:
    for el in root.iter():
        if _local(el.tag) in names:
            val = next((c for c in el if _local(c.tag) == "value"), None)
            text = (val.text if val is not None else el.text) or ""
            if text.strip():
                return text.strip()
    return ""


def form4_trades(path: Path) -> list[dict]:
    """Open-market buys (P) and sales (S) in one Form 4 XML."""
    try:
        root = ET.fromstring(path.read_bytes())
    except ET.ParseError:
        return []
    who = _first(root, "rptOwnerName")
    role = _first(root, "officerTitle") or ("Director" if _first(root, "isDirector") in ("1", "true") else "")
    plan = _first(root, "aff10b5One") in ("1", "true")
    out = []
    for tx in root.iter():
        if _local(tx.tag) != "nonDerivativeTransaction":
            continue
        code = _first(tx, "transactionCode")
        if code not in ("S", "P"):
            continue
        shares, price = _f(_first(tx, "transactionShares")), _f(_first(tx, "transactionPricePerShare"))
        out.append({"date": _first(tx, "transactionDate")[:10], "who": who, "role": role, "code": code,
                    "shares": shares or 0.0, "price": price, "plan": plan})
    return out


def form144_notice(path: Path) -> dict | None:
    try:
        root = ET.fromstring(path.read_bytes())
    except ET.ParseError:
        return None
    units = _f(_first(root, "noOfUnitsSold"))
    value = _f(_first(root, "aggregateMarketValue"))
    return {"who": _first(root, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold"),
            "role": _first(root, "relationshipsToIssuer"), "shares": units, "value": value,
            "sale_date": _first(root, "approxSaleDate"), "plan_date": _first(root, "planAdoptionDate")}


def _filed(p: Path) -> str:
    m = re.search(r"filed[ _](20\d\d-\d\d-\d\d)", p.name) or re.search(r"(20\d\d-\d\d-\d\d)", p.parent.name)
    return m.group(1) if m else ""


def _raw(name_dir: Path, code: str) -> list[Path]:
    raw = name_dir / "raw"
    return sorted(p for p in raw.rglob(f"*_SEC_{code}*") if p.is_file()) if raw.exists() else []


def red_flags(name_dir: Path) -> list[str]:
    out = [f"Late-filing notice ({c}) filed {_filed(p)}: {p.relative_to(name_dir).as_posix()}"
           for c in ("NT10Q", "NT10K") for p in _raw(name_dir, c)]
    for p in _raw(name_dir, "8K"):
        try:
            text = read_text(p)
        except (UnreadableFile, OSError):
            continue
        if re.search(r"(?i)item\s+4\.01", text):
            out.append(f"Auditor change (8-K Item 4.01) filed {_filed(p)}: {p.relative_to(name_dir).as_posix()}")
        if re.search(r"(?i)item\s+4\.02", text):
            out.append(f"Past results can't be relied on (8-K Item 4.02) filed {_filed(p)}: {p.relative_to(name_dir).as_posix()}")
    return out


def lockup_lines(name_dir: Path, pod: Path) -> tuple[list[str], list[str]]:
    dates = []
    cal = pod / "desk" / "calendar.csv"
    if cal.exists():
        with open(cal, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if (r.get("ticker") or "").upper() == name_dir.name.upper() and re.search(r"(?i)lock", r.get("event", "")):
                    dates.append(f"{r.get('date')}: {r.get('event')} (source: {r.get('source', '')})")
    quotes = []
    for p in _raw(name_dir, "424B") + _raw(name_dir, "S1"):
        try:
            text = normalise(read_text(p))
        except (UnreadableFile, OSError):
            continue
        for s in re.split(r"(?<=[.;])\s+", text):
            if re.search(r"(?i)lock-?up", s) and re.search(r"\b\d{2,3}\s+days\b", s) and len(s) < 600:
                quotes.append(f"\"{s}\" ({p.relative_to(name_dir).as_posix()})")
            if len(quotes) >= 5:
                break
    return sorted(dates), quotes


# ---------------------------------------------------------------- the panel

def render(name_dir: Path, pod: Path = POD, as_of: dt.date | None = None) -> str:
    as_of = as_of or dt.date.today()
    t = name_dir.name.upper()
    series = trackers.load_all(pod, as_of)
    L = [f"# Short-side panel: {t}", "",
         f"Built {as_of.isoformat()} by tools/short_panel.py (no AI). Information only: what a short seller would check.",
         "Numbers carry tracker tags so agents can cite them; each is dated the day it reached the pod.", "",
         "## Positioning", ""]
    labels = [("short_interest", "Short interest", "shares"), ("si_change_pct", "Change since last report", "%"),
              ("days_to_cover", "Days to cover", "days"), ("borrow_implied_pct", "Implied borrow cost (rough, % a year)", ""),
              ("ftd_max_shares", "Largest daily fails to deliver (latest file)", "shares")]
    any_pos = False
    for key, label, unit in labels:
        s = f"short:{t.lower()}:{key}"
        pts = series.get(s)
        if not pts:
            continue
        any_pos = True
        d, v = pts[-1][0], pts[-1][1]
        prev = f" (before: {pts[-2][1]:g} on {pts[-2][0]})" if len(pts) > 1 else ""
        L.append(f"- {label}: {v:g} {unit} [tracker: {s} {d.isoformat()}]{prev}. Source: {pts[-1][4]}")
        if key == "borrow_implied_pct":
            L.append(f"  - What this number means: {borrow_meaning(v)}")
    if not any_pos:
        L.append("- No short data yet: run `python3 tools/collector.py short` (needs the internet; FINRA publishes twice a month).")

    L += ["", f"## Insider selling (last {INSIDER_DAYS} days)", ""]
    since = (as_of - dt.timedelta(days=INSIDER_DAYS)).isoformat()
    trades = []
    for p in _raw(name_dir, "FORM4"):
        for tx in form4_trades(p):
            if tx["date"] >= since:
                trades.append((tx, p))
    notices = []
    for p in _raw(name_dir, "FORM144"):
        n = form144_notice(p)
        if n is not None and _filed(p) >= since:
            notices.append((n, p))
    sold = sum(tx["shares"] for tx, _ in trades if tx["code"] == "S")
    bought = sum(tx["shares"] for tx, _ in trades if tx["code"] == "P")
    planned = sum(n["shares"] or 0 for n, _ in notices)
    L.append(f"- Form 4 open-market sales: {sold:,.0f} shares in {sum(1 for tx, _ in trades if tx['code'] == 'S')} trade(s); "
             f"purchases: {bought:,.0f} shares [calc]")
    L.append(f"- Form 144 planned sales (filed before selling): {len(notices)} notice(s), {planned:,.0f} shares [calc]")
    if trades or notices:
        L += ["", "| Filed or traded | Who | Role | What | Shares | Price or value | 10b5-1 plan | File |", "|---|---|---|---|---|---|---|---|"]
        for tx, p in sorted(trades, key=lambda x: x[0]["date"], reverse=True)[:15]:
            price = "" if tx["price"] is None else f"${tx['price']:,.2f}"
            L.append(f"| {tx['date']} | {tx['who']} | {tx['role']} | {'sale' if tx['code'] == 'S' else 'purchase'} (Form 4) | "
                     f"{tx['shares']:,.0f} | {price} | "
                     f"{'yes' if tx['plan'] else ''} | {p.relative_to(name_dir).as_posix()} |")
        for n, p in sorted(notices, key=lambda x: _filed(x[1]), reverse=True)[:15]:
            shares = "" if n["shares"] is None else f"{n['shares']:,.0f}"
            value = "" if n["value"] is None else f"${n['value']:,.0f}"
            L.append(f"| {_filed(p)} | {n['who'] or '(not readable)'} | {n['role']} | planned sale ~{n['sale_date']} (Form 144) | "
                     f"{shares} | {value} | {'adopted ' + n['plan_date'] if n['plan_date'] else ''} | {p.relative_to(name_dir).as_posix()} |")

    dates, quotes = lockup_lines(name_dir, pod)
    L += ["", "## Lock-ups", ""]
    L += [f"- {d}" for d in dates] or ["- No lock-up dates in desk/calendar.csv for this name."]
    L += [f"- {q}" for q in quotes]

    flags = red_flags(name_dir)
    L += ["", "## Filing red flags", ""]
    L += [f"- {f}" for f in flags] or ["- None found in raw/ (late-filing notices, auditor changes, restatements)."]
    L += ["", "Reading notes: high days to cover plus a coming catalyst means a squeeze can hurt a short; Form 144s "
          "show insider supply before it hits; an implied borrow above ~10% a year makes a short expensive to hold, and a NEGATIVE implied borrow means easy to "
          "borrow (no cost showing), never costly."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "show", "all"])
    ap.add_argument("name_dir", nargs="?")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else None
    if a.cmd == "fetch":
        for m in fetch(pod):
            print(m)
        return 0
    dirs = sorted(d for d in (pod / "names").iterdir() if d.is_dir()) if a.cmd == "all" else [Path(a.name_dir or "")]
    for d in dirs:
        text = render(d, pod, as_of)
        if a.save:
            (d / "packet").mkdir(parents=True, exist_ok=True)
            (d / "packet" / "short_panel.md").write_text(text, encoding="utf-8")
            print(f"Saved {d / 'packet' / 'short_panel.md'}")
        else:
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
