"""Collector: fetches new filings, macro data and prices for every watchlist name. Read-only.

Three jobs, each free:
    sec     New SEC filings for each watchlist ticker, from EDGAR: 10-K, 10-Q, 8-K, 6-K, 20-F, S-1,
            prospectuses (424B), Form 4 (insider trades), Form 144 (an insider's notice of a planned
            sale), S-8, NT 10-Q/10-K (late filing), proxies and 13D/13G ownership filings. Amendments
            (".../A") come too. For 8-K and 6-K it also saves the press-release exhibits (EX-99.x),
            because that is where the earnings numbers and guidance are: the 8-K itself is a cover page.
            Form 4 and Form 144 are saved as the SEC's raw XML so the short-side panel can read them.
            Saved into inbox/ with a clear name, so the Filer dates, labels and locks them.
            The SEC asks every script to say who is calling: put your name and email in
            pod_config.json as "sec_user_agent" (it is only sent to sec.gov).
    xbrl    The SEC's XBRL "company facts" (every number each company tagged in its 10-Q/10-K) into
            data/sec/xbrl/TICKER/DATE.json, kept only when it changed. tools/guidance.py reads it for
            reported actuals. Companies that file 6-K/20-F (e.g. foreign issuers) have little here.
    short   FINRA short interest and SEC fails-to-deliver (see tools/short_panel.py).
    macro   FRED series (rates, credit spreads, liquidity) into data/macro/SERIES.csv. Fails fast: one try
            per source with a 15s limit, and if FRED doesn't answer the first series the rest are skipped.
            With a free FRED key (export FRED_API_KEY=...) it uses FRED's official API, which works where
            the plain CSV link is blocked. Without one, the Treasury yields (DGS3MO, DGS2, DGS10, T10Y2Y)
            still come from the US Treasury's own daily yield-curve file (no key).
    prices  Same as `./pod refresh` (tools/market.py): daily closes, latest prices, positions and implied
            moves from Alpaca, read-only. Needs your keys once: ./pod setup alpaca.
            It contains no trading or order code of any kind.

Usage:
    python tools/collector.py all
    python tools/collector.py sec --days 120     # first run: only filings from the last 120 days
    python tools/collector.py sec --days 800 --forms 8-K,6-K,10-Q,10-K,20-F   # once: ~8 quarters of results
    python tools/collector.py setup-sec          # once: your name and email for the SEC (./pod setup sec)
    python tools/collector.py xbrl
    python tools/collector.py short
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
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filer  # noqa: E402
import earnings_dates  # noqa: E402
import alpaca_keys  # noqa: E402
import sector_pack  # noqa: E402

POD = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "sec_user_agent": "",
    "sec_forms": ["10-K", "10-Q", "8-K", "S-1", "4", "20-F", "6-K", "SC 13D", "SC 13G",
                  "144", "S-8", "424B", "NT 10-Q", "NT 10-K", "DEF 14A"],
    "fred_series": ["DGS10", "DGS2", "DGS3MO", "T10Y2Y", "BAMLH0A0HYM2", "BAMLC0A0CM", "NFCI", "WALCL", "RRPONTSYD"],
    "benchmarks": ["SPY", "QQQ"],
    "alpaca_feed": "iex",
    # Names you already hold skip the step reminders on Today and the NO RULES SHEET alert (Zain, 2026-12-05).
    # Loss alerts (review / exit lines) still show. Set to false in pod_config.json to bring the reminders back.
    "held_exception": True,
}
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_DOC = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"
SEC_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{dashed}-index.htm"
SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
EXHIBIT_FORMS = {"8-K", "6-K"}      # forms whose press-release exhibits (EX-99.x) are saved too
XML_FORMS = {"3", "4", "5", "144"}  # forms saved as the SEC's raw XML (machine-readable), not the web view
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
FRED_API = "https://api.stlouisfed.org/fred/series/observations?series_id={series}&api_key={key}&file_type=json"
TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
                "&field_tdr_date_value={year}&page&_format=csv")
FAST_TIMEOUT = 15   # seconds: macro data is nice to have, so never let it stall daily.sh
ALPACA_BARS = "https://data.alpaca.markets/v2/stocks/bars"

Getter = Callable[[str, dict], bytes]


def http_get(url: str, headers: dict, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_config(pod: Path) -> dict:
    cfg = dict(DEFAULTS)
    p = pod / "pod_config.json"
    if p.exists():
        cfg.update({k: v for k, v in json.loads(p.read_text()).items() if not k.startswith("_")})
    return cfg


# ---------- SEC ----------

def form_family(form: str) -> str:
    """One name per kind of form, so old and new SEC spellings match: 'SCHEDULE 13G/A' -> 'SC 13G',
    '10-K/A' -> '10-K', '424B4' -> '424B'. Used on both your config list and the SEC's form names."""
    f = re.sub(r"\s+", " ", form.strip().upper())
    f = re.sub(r"/A$", "", f)
    f = re.sub(r"^SCHEDULE ", "SC ", f)
    if re.fullmatch(r"424B\d*", f):
        return "424B"
    return f


def wanted_forms(cfg: dict) -> set[str]:
    """Your pod_config.json list plus the built-in list (an old config can't switch new forms off)."""
    if cfg.get("_only"):   # a one-off --forms run: exactly these
        return {form_family(f) for f in cfg["sec_forms"]}
    return {form_family(f) for f in list(cfg.get("sec_forms") or []) + DEFAULTS["sec_forms"]}


def safe_label(form: str) -> str:
    """A form name that is safe in a file name ('SCHEDULE 13G/A' -> 'SCHEDULE 13G-A')."""
    if form == "4":
        return "FORM 4"
    if form == "144" or form == "144/A":
        return "FORM " + form.replace("/", "-")
    return re.sub(r"[^A-Za-z0-9 .\-]", "-", form)


def raw_xml_doc(doc: str) -> str:
    """EDGAR lists Form 4/144 as a styled web view ('xslF345X05/form4.xml'); the raw XML is the same
    file name without the style folder."""
    return doc.split("/", 1)[1] if doc.lower().startswith("xsl") and "/" in doc else doc


EXHIBIT_ROW = re.compile(r'(?is)<tr[^>]*>(.*?)</tr>')
CELL = re.compile(r'(?is)<td[^>]*>(.*?)</td>')
HREF = re.compile(r'(?i)href="([^"]+)"')


def exhibits(index_html: str) -> list[tuple[str, str]]:
    """(exhibit type, file name) for every EX-99.x document in a filing's index page."""
    out = []
    for row in EXHIBIT_ROW.findall(index_html):
        cells = CELL.findall(row)
        if len(cells) < 4:
            continue
        typ = re.sub(r"<[^>]+>", "", cells[3]).strip().upper()
        link = HREF.search(cells[2])
        if link and re.fullmatch(r"EX-99(\.\d+)?[A-Z]?", typ):
            out.append((typ, link.group(1).rsplit("/", 1)[-1]))
    return out


PLACEHOLDER = re.compile(r"(?i)your@email|example\.com|your name")
SEC_SETUP_HINT = "The SEC needs your name and email on every request. Set it once with: ./pod setup sec"


def sec_contact(cfg: dict) -> str | None:
    """Your 'Name email' for the SEC, or None if missing or still the template's placeholder."""
    ua = (cfg.get("sec_user_agent") or "").strip()
    if not re.search(r"\S+@\S+\.\S+", ua) or PLACEHOLDER.search(ua):
        return None
    return ua


def sec_headers(cfg: dict) -> dict:
    ua = sec_contact(cfg)
    if not ua:
        raise SystemExit(SEC_SETUP_HINT)
    return {"User-Agent": ua, "Accept-Encoding": "identity"}


def setup_sec(pod: Path = POD, ask=input, out=print) -> int:
    """One-time: save your name and email for the SEC in pod_config.json (git ignores that file)."""
    out("The SEC asks every script that reads EDGAR to say who is calling. Your name and email are sent\n"
        "only to sec.gov, and are saved in pod_config.json, which git ignores.")
    name = ask("Your name: ").strip()
    email = ask("Your email: ").strip()
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or PLACEHOLDER.search(f"{name} {email}"):
        out("Not saved: give a real name and an email like you@domain.com.")
        return 1
    path = pod / "pod_config.json"
    if path.exists():
        cfg = json.loads(path.read_text())
    elif (pod / "templates" / "pod_config.json").exists():
        cfg = json.loads((pod / "templates" / "pod_config.json").read_text())
    else:
        cfg = {}
    cfg["sec_user_agent"] = f"{name} {email}"
    path.write_text(json.dumps(cfg, indent=2) + "\n")
    out(f"Saved to pod_config.json. Next: bash daily.sh (or ./pod daily).")
    return 0


def ticker_ciks(get: Getter, headers: dict) -> dict[str, int]:
    return {row["ticker"].upper(): int(row["cik_str"]) for row in json.loads(get(SEC_TICKERS, headers)).values()}


def sec_filings(pod: Path, cfg: dict, get: Getter = http_get, days: int = 120,
                today: dt.date | None = None, pause: float = 0.15, tickers: set | None = None) -> list[str]:
    headers = sec_headers(cfg)
    today = today or dt.date.today()
    watch = filer.load_watchlist(pod / "watchlist.csv")
    state_path = pod / "data" / "sec" / "seen.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    seen = set(json.loads(state_path.read_text())) if state_path.exists() else set()
    tick_map = ticker_ciks(get, headers)
    wanted = wanted_forms(cfg)
    cutoff = today - dt.timedelta(days=days)
    (pod / "inbox").mkdir(exist_ok=True)
    saved = []
    for ticker in watch:
        if tickers and ticker not in tickers:   # e.g. only the company you just added
            continue
        cik = tick_map.get(ticker)
        if cik is None:
            print(f"  {ticker}: not on EDGAR (private, foreign without a CIK, or ticker differs); skipped")
            continue
        time.sleep(pause)  # stay well under the SEC's 10 requests per second
        recent = json.loads(get(SEC_SUBMISSIONS.format(cik=cik), headers))["filings"]["recent"]
        try:   # past results dates (8-K Item 2.02) feed the Calendar's earnings estimates
            earnings_dates.record(pod, ticker, earnings_dates.from_submissions(recent))
        except Exception as e:
            print(f"  {ticker}: couldn't save past results dates ({e.__class__.__name__})")
        for i, acc in enumerate(recent["accessionNumber"]):
            form = recent["form"][i].upper()
            filed = dt.date.fromisoformat(recent["filingDate"][i])
            if form_family(form) not in wanted or acc in seen or filed < cutoff:
                continue
            doc = recent["primaryDocument"][i]
            if form_family(form) in XML_FORMS:
                doc = raw_xml_doc(doc)
            acc_dir = acc.replace("-", "")
            time.sleep(pause)
            body = get(SEC_DOC.format(cik=cik, acc=acc_dir, doc=doc), headers)
            label = safe_label(form)
            period = recent.get("reportDate", [""] * len(recent["form"]))[i] or filed.isoformat()
            ext = Path(doc).suffix or ".htm"
            stem = f"{ticker} SEC {label} period {period} filed {filed.isoformat()} {acc}"
            (pod / "inbox" / f"{stem}{ext}").write_bytes(body)
            saved.append(f"{stem}{ext}")
            if form_family(form) in EXHIBIT_FORMS:
                time.sleep(pause)
                try:
                    index = get(SEC_INDEX.format(cik=cik, acc=acc_dir, dashed=acc), headers).decode("utf-8", "replace")
                except Exception as e:  # the filing itself is saved; say what's missing and carry on
                    print(f"  {ticker} {acc}: couldn't read the exhibit list ({e.__class__.__name__}); exhibits not saved")
                    index = ""
                for typ, fname in exhibits(index):
                    time.sleep(pause)
                    ex_body = get(SEC_DOC.format(cik=cik, acc=acc_dir, doc=fname), headers)
                    ex_name = f"{stem} {typ}{Path(fname).suffix or '.htm'}"
                    (pod / "inbox" / ex_name).write_bytes(ex_body)
                    saved.append(ex_name)
            seen.add(acc)
    state_path.write_text(json.dumps(sorted(seen), indent=0))
    return saved


# ---------- SEC XBRL company facts ----------

def sec_xbrl(pod: Path, cfg: dict, get: Getter = http_get, today: dt.date | None = None,
             pause: float = 0.15) -> dict[str, str]:
    """Save each name's XBRL company facts to data/sec/xbrl/TICKER/DATE.json when it changed.
    Returns ticker -> 'saved', 'unchanged' or the reason it was skipped."""
    headers = sec_headers(cfg)
    today = today or dt.date.today()
    tick_map = ticker_ciks(get, headers)
    out = {}
    for ticker in filer.load_watchlist(pod / "watchlist.csv"):
        cik = tick_map.get(ticker)
        if cik is None:
            out[ticker] = "not on EDGAR"
            continue
        time.sleep(pause)
        try:
            body = get(SEC_FACTS.format(cik=cik), headers)
        except urllib.error.HTTPError as e:
            out[ticker] = f"no XBRL facts (SEC said {e.code})"
            continue
        folder = pod / "data" / "sec" / "xbrl" / ticker
        folder.mkdir(parents=True, exist_ok=True)
        prev = sorted(folder.glob("*.json"))
        if prev and prev[-1].read_bytes() == body:
            out[ticker] = "unchanged"
            continue
        (folder / f"{today.isoformat()}.json").write_bytes(body)
        out[ticker] = "saved"
    return out


# ---------- FRED ----------

FRED_HEADERS = {"User-Agent": "Mozilla/5.0 (telesto-research pod; personal research)", "Accept": "text/csv,*/*"}


def fast_get(url: str, headers: dict) -> bytes:
    return http_get(url, headers, timeout=FAST_TIMEOUT)


def _parse_fredgraph(body: bytes) -> list[tuple[str, str]] | None:
    rows = list(csv.reader(body.decode("utf-8", "replace").splitlines()))
    if not rows or len(rows[0]) < 2:
        return None
    return [(r[0], r[1]) for r in rows[1:] if len(r) >= 2 and r[1] not in (".", "")]


def _parse_fred_api(body: bytes) -> list[tuple[str, str]] | None:
    try:
        obs = json.loads(body)["observations"]
    except (ValueError, KeyError, TypeError):
        return None
    return [(o["date"], o["value"]) for o in obs if o.get("value") not in (".", "", None)]


# Treasury yield-curve column -> FRED series it stands in for (FRED copies these from the Treasury).
TREASURY_COLUMNS = {"DGS3MO": "3 Mo", "DGS2": "2 Yr", "DGS10": "10 Yr"}


def treasury_yields(get: Getter, years: list[int]) -> dict[str, list[tuple[str, str]]]:
    """DGS3MO, DGS2, DGS10 and T10Y2Y (10y minus 2y) from the Treasury's daily yield-curve CSV.
    One file per calendar year; dates come as MM/DD/YYYY and are turned into YYYY-MM-DD."""
    out: dict[str, dict[str, str]] = {k: {} for k in [*TREASURY_COLUMNS, "T10Y2Y"]}
    for year in years:
        body = get(TREASURY_CSV.format(year=year), FRED_HEADERS)
        for r in csv.DictReader(body.decode("utf-8-sig", "replace").splitlines()):
            try:
                day = dt.datetime.strptime(r["Date"].strip(), "%m/%d/%Y").date().isoformat()
            except (KeyError, ValueError):
                continue
            for series, col in TREASURY_COLUMNS.items():
                if (r.get(col) or "").strip():
                    out[series][day] = r[col].strip()
            ten, two = (r.get("10 Yr") or "").strip(), (r.get("2 Yr") or "").strip()
            if ten and two:
                out["T10Y2Y"][day] = f"{float(ten) - float(two):.2f}"
    return {k: sorted(v.items()) for k, v in out.items() if v}


def _write_series(path: Path, rows: list[tuple[str, str]], merge: bool = False) -> int:
    """Save date,value rows. merge=True keeps older saved rows (the Treasury file only covers recent years)."""
    data = {}
    if merge and path.exists():
        data = {r["date"]: r["value"] for r in csv.DictReader(path.read_text().splitlines()) if r.get("date")}
    data.update(dict(rows))
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        w.writerows(sorted(data.items()))
    return len(rows)


def fred_series(pod: Path, cfg: dict, get: Getter = fast_get, key: str | None = None,
                today: dt.date | None = None) -> dict[str, int]:
    """One CSV per series in data/macro/. Built never to stall daily.sh:
    1. FRED, one try per series (15s limit). With a FRED_API_KEY it uses the official API; without one,
       the plain CSV link. If the FIRST series gets no answer, FRED is treated as down/blocked for this
       run and the rest are skipped at once (no 9 x 3 timeouts).
    2. Anything still missing among DGS3MO, DGS2, DGS10, T10Y2Y comes from the US Treasury (no key).
    Failures keep their last saved copy and show as -1 in the counts."""
    out_dir = pod / "data" / "macro"
    out_dir.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("FRED_API_KEY", "").strip() if key is None else key
    wanted = list(cfg["fred_series"])
    counts: dict[str, int] = {}
    fred_down = False
    for series in wanted:
        if fred_down:
            counts[series] = -1
            continue
        q = urllib.parse.quote(series)
        try:
            if key:
                rows = _parse_fred_api(get(FRED_API.format(series=q, key=urllib.parse.quote(key)), FRED_HEADERS))
            else:
                rows = _parse_fredgraph(get(FRED_CSV.format(series=q), FRED_HEADERS))
        except urllib.error.HTTPError as e:
            if key and e.code in (400, 401, 403) and not counts:
                print(f"  FRED refused the key (HTTP {e.code}). Check FRED_API_KEY; skipping FRED this run.")
                fred_down = True
            else:
                print(f"  {series}: FRED said HTTP {e.code}; kept the last saved copy")
            counts[series] = -1
            continue
        except Exception as e:   # timeout, blocked network, dropped connection
            counts[series] = -1
            if not any(v >= 0 for v in counts.values()):
                fred_down = True
                print(f"  FRED didn't answer ({e.__class__.__name__}) on {series}, so the other FRED series "
                      "are skipped this run. Some networks (e.g. eduroam) block it."
                      + ("" if key else " A free key usually fixes it: see README section 1b."))
            else:
                print(f"  {series}: FRED didn't answer ({e.__class__.__name__}); kept the last saved copy")
            continue
        if rows is None:
            print(f"  {series}: unexpected reply; kept the last saved copy")
            counts[series] = -1
            continue
        counts[series] = _write_series(out_dir / f"{series}.csv", rows)

    missing = [s for s in wanted if counts.get(s, -1) < 0 and s in [*TREASURY_COLUMNS, "T10Y2Y"]]
    if missing:
        year = (today or dt.date.today()).year
        try:
            ty = treasury_yields(get, [year - 1, year])
        except Exception as e:
            print(f"  Treasury yield file didn't answer either ({e.__class__.__name__}); kept the last saved copies")
            ty = {}
        got = [s for s in missing if ty.get(s)]
        for s in got:
            counts[s] = _write_series(out_dir / f"{s}.csv", ty[s], merge=True)
        if got:
            print(f"  {', '.join(got)}: taken from the US Treasury's daily yield file instead (same numbers FRED uses)")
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
    ap.add_argument("job", choices=["sec", "xbrl", "short", "macro", "prices", "all", "setup-sec", "sec-ready"])
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--days", type=int, default=120, help="SEC: ignore filings older than this many days")
    ap.add_argument("--start", default="2024-01-01", help="prices: first date to fetch")
    ap.add_argument("--forms", help="SEC: only these forms this time, e.g. 8-K,6-K,10-Q,10-K (for a history backfill)")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.job == "setup-sec":
        return setup_sec(pod)
    cfg = load_config(pod)
    if a.job == "sec-ready":
        print("SEC contact: set" if sec_contact(cfg) else SEC_SETUP_HINT)
        return 0 if sec_contact(cfg) else 1
    if a.job in ("sec", "xbrl", "all") and not sec_contact(cfg):
        print(SEC_SETUP_HINT)
        if a.job != "all":
            return 1
    if a.job in ("sec", "all") and sec_contact(cfg):
        run_cfg = {**cfg, "sec_forms": a.forms.split(","), "_only": True} if a.forms else cfg
        saved = sec_filings(pod, run_cfg, days=a.days)
        print(f"SEC: {len(saved)} new filing(s) saved to inbox/. Run tools/filer.py to file them.")
    if a.job in ("xbrl", "all") and sec_contact(cfg):
        res = sec_xbrl(pod, cfg)
        print("SEC XBRL: " + ", ".join(f"{k} {v}" for k, v in res.items()))
    if a.job in ("short", "all"):
        import short_panel
        print("Short data: " + "; ".join(short_panel.fetch(pod, cfg)))
    if a.job in ("macro", "all"):
        counts = fred_series(pod, cfg)
        print("Macro: " + ", ".join(f"{k} {v} rows" if v >= 0 else f"{k} skipped" for k, v in counts.items()))
        failed = any(v < 0 for v in counts.values())
    else:
        failed = False
    if a.job in ("prices", "all"):
        import market  # here, not at the top: market imports this module
        r = market.refresh(pod)
        print("Alpaca: " + "; ".join(r["steps"] + r["problems"]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
