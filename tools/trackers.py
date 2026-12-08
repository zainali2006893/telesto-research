"""Trackers: free alternative data, saved as dated CSVs the Monitor, the digest and the agents can read. No AI.

Every tracker is free. None uses a paid API. Two need a FREE account key (set as an environment
variable, never in a file): OpenRouter usage (OPENROUTER_API_KEY) and Vast.ai GPU prices (VAST_API_KEY).
What to track is set in trackers.json in the pod folder (copy templates/trackers.json to start).

Automatic trackers (python tools/trackers.py run [--only NAME ...]):
    wikipedia          daily page views per Wikipedia article (attention; a free stand-in for Google Trends)
    jobs               open job postings per company from its public job board (Greenhouse, Lever, Ashby),
                       in total and for title keywords (e.g. "GPU", "sales")
    huggingface        30-day downloads of open models, per lab (author) and per model
    openrouter_prices  price per million tokens for chosen models, and the median price per lab (no key)
    openrouter_usage   daily token totals of the top 50 models; each lab's share of tokens (free key)
    gpu_prices         Vast.ai marketplace: median and cheapest $ per GPU-hour and offer count (free key)
    polymarket         probability (price of YES) on chosen Polymarket markets
    kalshi             probability (last price of YES) on chosen Kalshi markets
    form_d             Form D filings (private raises) for chosen private companies, from SEC EDGAR;
                       uses "sec_user_agent" from pod_config.json, like the Collector
    tw_revenue         Taiwan monthly revenue (TWSE/TPEx open data, no key)
    korea_trade        Korea's exports by HS code, e.g. chips (Korea Customs Service, free data.go.kr key
                       in DATA_GO_KR_KEY)
    dram_spot          DRAM spot prices from TrendForce's public price page (no key)

By hand:
    import-trends FILE   a CSV downloaded from trends.google.com (Google has no free API: the official
                         one is a closed alpha and pytrends was archived in 2025)
    add                  one number from anywhere free (a GPU price index page, TSMC monthly revenue,
                         Korea's chip exports): needs --source, because cite or drop applies here too
    add-mark             a private company valuation mark into desk/private_marks.csv (needs --source)

Reports:
    digest [--save]      latest value, 1-week and 4-week change of every series, big moves, stale
                         series, series by ticker, and private company marks. A1, A0 and A9 read the
                         latest digest. Saved to data/trackers/digest_<date>.md.
    marks                the private company marks report on its own

Files:
    data/trackers/<tracker>.csv       date,series,value,unit,tickers,source (one row per day per series)
    data/trackers/raw/<tracker>/<date>.json   what the source sent, kept as evidence (point in time)
    desk/private_marks.csv            date,company,mark_type,valuation_usd_bn,amount_usd_bn,price_per_share,source,note

The Monitor can check rules on any series: write the metric as "tracker:<series>" in the Rules
table, e.g. | kill | tracker:pm:fake-ipo-by-june | < | 0.3 | 2027-03-31 |.

This only reads public data. It never places, times or suggests a trade.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_pack  # noqa: E402

POD = Path(__file__).resolve().parent.parent
FIELDS = ["date", "series", "value", "unit", "tickers", "source"]
MARK_FIELDS = ["date", "company", "mark_type", "valuation_usd_bn", "amount_usd_bn", "price_per_share", "source", "note"]
MARK_TYPES = ["primary_round", "secondary", "tender", "fund_mark", "form_d", "prediction_market", "press_report", "ipo"]
UA = "pod-research-trackers/1.0 (personal research; contact via pod_config sec_user_agent)"

# fetch(url, headers, body_or_None) -> bytes.  Tests pass a fake one that reads fixtures.
Fetch = Callable[[str, dict, "bytes | None"], bytes]


def http_fetch(url: str, headers: dict, body: bytes | None = None) -> bytes:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _json(fetch: Fetch, url: str, headers: dict | None = None, body: dict | None = None):
    h = {"User-Agent": UA, "Accept": "application/json", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    return json.loads(fetch(url, h, data).decode("utf-8"))


def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None


def _tick(entry: dict) -> str:
    t = entry.get("tickers", [])
    return ";".join(t) if isinstance(t, list) else str(t or "")


def _live(entries, key: str) -> list[dict]:
    """Entries that are filled in: skips notes ({"_example": ...}) and placeholders ("replace-with-...")."""
    if isinstance(entries, dict):
        entries = [entries]
    return [e for e in entries or [] if isinstance(e, dict) and str(e.get(key, "")).strip()
            and not str(e[key]).lower().startswith("replace")]


def _row(date, series, value, unit, tickers, source) -> dict:
    return {"date": date if isinstance(date, str) else date.isoformat(), "series": series.strip().lower(),
            "value": f"{value:.6g}" if isinstance(value, float) else str(value), "unit": unit,
            "tickers": tickers, "source": source}


# ---------------------------------------------------------------- automatic trackers

def t_wikipedia(cfg, fetch: Fetch, today: dt.date, env: dict):
    days = int(cfg.get("days", 60))
    start, end = (today - dt.timedelta(days=days)).strftime("%Y%m%d"), (today - dt.timedelta(days=1)).strftime("%Y%m%d")
    rows, raw = [], {}
    for e in _live(cfg.get("articles", []), "article"):
        art = e["article"].replace(" ", "_")
        proj = e.get("project", "en.wikipedia.org")
        url = (f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/{proj}/all-access/user/"
               f"{urllib.parse.quote(art, safe='')}/daily/{start}/{end}")
        data = _json(fetch, url)
        raw[art] = data
        for it in data.get("items", []):
            ts = str(it.get("timestamp", ""))
            if len(ts) >= 8 and _num(it.get("views")) is not None:
                rows.append(_row(f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", f"wiki:{art}", int(it["views"]), "views",
                                 _tick(e), "wikimedia pageviews API"))
    return rows, raw


JOB_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}",
}


def _job_titles(ats: str, data) -> list[str]:
    if ats == "lever":
        return [j.get("text", "") for j in (data if isinstance(data, list) else [])]
    return [j.get("title", "") for j in data.get("jobs", [])]


def t_jobs(cfg, fetch: Fetch, today: dt.date, env: dict):
    rows, raw = [], {}
    for e in _live(cfg if isinstance(cfg, list) else cfg.get("companies", []), "board"):
        ats = e["ats"].lower()
        if ats not in JOB_URLS:
            raise ValueError(f"jobs: unknown ats '{ats}' for {e.get('company')} (use greenhouse, lever or ashby)")
        data = _json(fetch, JOB_URLS[ats].format(board=urllib.parse.quote(e["board"])))
        raw[e["company"]] = data
        titles = _job_titles(ats, data)
        name = e["company"].lower().replace(" ", "_")
        src = f"{ats} job board '{e['board']}'"
        rows.append(_row(today, f"jobs:{name}:total", len(titles), "postings", _tick(e), src))
        for kw in e.get("keywords", []):
            n = sum(1 for t in titles if re.search(r"(?i)(?<![a-z])" + re.escape(kw) + r"(?![a-z])", t))
            rows.append(_row(today, f"jobs:{name}:kw:{kw.lower()}", n, "postings", _tick(e), src))
    return rows, raw


def t_huggingface(cfg, fetch: Fetch, today: dt.date, env: dict):
    rows, raw = [], {}
    top = int(cfg.get("top_n", 100))
    for e in _live(cfg.get("authors", []), "author"):
        a = e["author"]
        data = _json(fetch, f"https://huggingface.co/api/models?author={urllib.parse.quote(a)}&sort=downloads"
                            f"&direction=-1&limit={top}")
        raw[f"author:{a}"] = data
        dl = sum(int(m.get("downloads") or 0) for m in data)
        rows.append(_row(today, f"hf:{a}:downloads_30d_top{top}", dl, "downloads", _tick(e),
                         "huggingface.co/api/models (downloads = last 30 days)"))
        rows.append(_row(today, f"hf:{a}:models_listed", len(data), "models", _tick(e), "huggingface.co/api/models"))
    for e in _live(cfg.get("models", []), "model"):
        mid = e["model"]
        data = _json(fetch, f"https://huggingface.co/api/models/{mid}")
        raw[f"model:{mid}"] = data
        for k, unit in (("downloads", "downloads"), ("likes", "likes")):
            if data.get(k) is not None:
                rows.append(_row(today, f"hf:model:{mid}:{k}" + ("_30d" if k == "downloads" else ""),
                                 int(data[k]), unit, _tick(e), "huggingface.co/api/models"))
    return rows, raw


def t_openrouter_prices(cfg, fetch: Fetch, today: dt.date, env: dict):
    data = _json(fetch, "https://openrouter.ai/api/v1/models")
    models = data.get("data", [])
    rows, src = [], "openrouter.ai/api/v1/models (public)"
    by_id = {m.get("id"): m for m in models}
    for e in _live(cfg.get("models", []), "model"):
        m = by_id.get(e["model"])
        if not m:
            rows.append(_row(today, f"or_price:{e['model']}:missing", 1, "flag", _tick(e), src + ": model not listed"))
            continue
        p = m.get("pricing", {})
        for k, label in (("prompt", "input"), ("completion", "output")):
            v = _num(p.get(k))
            if v is not None:
                rows.append(_row(today, f"or_price:{e['model']}:{label}_per_m", v * 1e6, "usd_per_m_tokens", _tick(e), src))
    for e in _live(cfg.get("authors", []), "author"):
        a = e["author"]
        mine = [m for m in models if str(m.get("id", "")).startswith(a + "/")]
        outs = [v * 1e6 for v in (_num(m.get("pricing", {}).get("completion")) for m in mine) if v and v > 0]
        rows.append(_row(today, f"or_price:{a}:models_listed", len(mine), "models", _tick(e), src))
        if outs:
            rows.append(_row(today, f"or_price:{a}:median_output_per_m", float(statistics.median(outs)),
                             "usd_per_m_tokens", _tick(e), src))
    return rows, {"models": data}


def t_openrouter_usage(cfg, fetch: Fetch, today: dt.date, env: dict):
    key = env.get("OPENROUTER_API_KEY", "")
    if not key:
        raise RuntimeError("needs a FREE OpenRouter key: make an account at openrouter.ai, create a key, then "
                           "`export OPENROUTER_API_KEY=...` in Terminal (no credit needed to read rankings)")
    days = int(cfg.get("days", 30))
    start, end = (today - dt.timedelta(days=days)).isoformat(), (today - dt.timedelta(days=1)).isoformat()
    data = _json(fetch, f"https://openrouter.ai/api/v1/datasets/rankings-daily?start_date={start}&end_date={end}",
                 {"Authorization": f"Bearer {key}"})
    asof = (data.get("meta") or {}).get("as_of", "")
    src = f"Source: OpenRouter (openrouter.ai/rankings), as of {asof}. CC BY 4.0"
    per_day: dict[str, dict[str, float]] = {}
    for r in data.get("data", []):
        d, slug, tok = str(r.get("date", ""))[:10], str(r.get("model_permaslug", "")), _num(r.get("total_tokens"))
        if not d or tok is None:
            continue
        per_day.setdefault(d, {})
        per_day[d][slug] = per_day[d].get(slug, 0) + tok
    rows = []
    watch = {e["author"]: _tick(e) for e in _live(cfg.get("authors", []), "author")}
    for d, models in sorted(per_day.items()):
        total = sum(models.values())
        rows.append(_row(d, "or_tokens:total_top50_plus_other", total, "tokens", "", src))
        authors: dict[str, float] = {}
        for slug, tok in models.items():
            a = slug.split("/")[0] if "/" in slug else slug
            authors[a] = authors.get(a, 0) + tok
        for a, tick in watch.items():
            tok = authors.get(a, 0.0)
            rows.append(_row(d, f"or_tokens:{a}", tok, "tokens", tick, src))
            if total:
                rows.append(_row(d, f"or_share:{a}", tok / total * 100, "pct", tick, src))
    return rows, {"rankings": data}


def t_gpu_prices(cfg, fetch: Fetch, today: dt.date, env: dict):
    key = env.get("VAST_API_KEY", "")
    if not key:
        raise RuntimeError("needs a FREE Vast.ai key: make an account at vast.ai, copy the API key from "
                           "Account settings, then `export VAST_API_KEY=...` (reading prices costs nothing)")
    rows, raw = [], {}
    for e in _live([x if isinstance(x, dict) else {"gpu": x} for x in cfg.get("gpus", [])], "gpu"):
        g, tick = e["gpu"], _tick(e)
        body = {"limit": int(cfg.get("limit", 200)), "gpu_name": {"eq": g}, "rentable": {"eq": True},
                "verified": {"eq": True}, "type": "ondemand"}
        data = _json(fetch, "https://console.vast.ai/api/v0/bundles/", {"Authorization": f"Bearer {key}"}, body)
        raw[g] = data
        offers = data.get("offers", [])
        offers = offers if isinstance(offers, list) else [offers]
        per_gpu = []
        for o in offers:
            dph, n = _num(o.get("dph_total")), _num(o.get("num_gpus")) or 1
            if dph and dph > 0:
                per_gpu.append(dph / n)
        src = "vast.ai marketplace, verified on-demand offers"
        name = g.lower()
        rows.append(_row(today, f"gpu:vast:{name}:offers", len(per_gpu), "offers", tick, src))
        if per_gpu:
            rows.append(_row(today, f"gpu:vast:{name}:median_usd_hr", float(statistics.median(per_gpu)), "usd_per_gpu_hr", tick, src))
            rows.append(_row(today, f"gpu:vast:{name}:min_usd_hr", float(min(per_gpu)), "usd_per_gpu_hr", tick, src))
    return rows, raw


def t_polymarket(cfg, fetch: Fetch, today: dt.date, env: dict):
    rows, raw = [], {}
    for e in _live(cfg if isinstance(cfg, list) else cfg.get("markets", []), "slug"):
        slug = e["slug"]
        data = _json(fetch, f"https://gamma-api.polymarket.com/markets?slug={urllib.parse.quote(slug)}")
        raw[slug] = data
        m = data[0] if isinstance(data, list) and data else (data if isinstance(data, dict) and data.get("slug") else None)
        if not m:
            raise ValueError(f"polymarket: no market with slug '{slug}'")
        outcomes = m.get("outcomes")
        prices = m.get("outcomePrices")
        outcomes = json.loads(outcomes) if isinstance(outcomes, str) else (outcomes or [])
        prices = json.loads(prices) if isinstance(prices, str) else (prices or [])
        yes = None
        for o, p in zip(outcomes, prices):
            if str(o).strip().lower() == "yes":
                yes = _num(p)
        if yes is None:
            yes = _num(m.get("lastTradePrice"))
        src = f"polymarket.com/market/{slug}: {m.get('question', '')}".strip()
        if yes is not None:
            rows.append(_row(today, f"pm:{slug}", yes, "prob", _tick(e), src))
        vol = _num(m.get("volume"))
        if vol is not None:
            rows.append(_row(today, f"pm:{slug}:volume_usd", vol, "usd", _tick(e), src))
    return rows, raw


def t_kalshi(cfg, fetch: Fetch, today: dt.date, env: dict):
    rows, raw = [], {}
    base = (cfg.get("base_url") if isinstance(cfg, dict) else None) or "https://api.elections.kalshi.com/trade-api/v2"
    for e in _live(cfg if isinstance(cfg, list) else cfg.get("markets", []), "ticker"):
        tk = e["ticker"]
        data = _json(fetch, f"{base}/markets/{urllib.parse.quote(tk)}")
        raw[tk] = data
        m = data.get("market", data)
        p = _num(m.get("last_price_dollars"))
        if p is None:
            bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
            p = (bid + ask) / 2 if bid is not None and ask is not None else None
        if p is None and _num(m.get("last_price")) is not None:
            p = _num(m.get("last_price")) / 100  # older responses gave cents
        src = f"kalshi.com market {tk}: {m.get('title', '')}".strip()
        if p is not None:
            rows.append(_row(today, f"kalshi:{tk}", p, "prob", _tick(e), src))
        vol = _num(m.get("volume_fp") or m.get("volume"))
        if vol is not None:
            rows.append(_row(today, f"kalshi:{tk}:volume_contracts", vol, "contracts", _tick(e), src))
    return rows, raw


def _xml_value(xml: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>\s*(?:<value>)?\s*([^<]+?)\s*(?:</value>)?\s*</{tag}>", xml)
    return m.group(1) if m else None


def t_form_d(cfg, fetch: Fetch, today: dt.date, env: dict):
    ua = env.get("SEC_USER_AGENT", "")
    if not re.search(r"\S+@\S+", ua):
        raise RuntimeError('needs "sec_user_agent" ("Your Name your@email") in pod_config.json, as for the Collector')
    h = {"User-Agent": ua, "Accept-Encoding": "identity"}
    rows, raw = [], {}
    days = int(cfg.get("days", 730)) if isinstance(cfg, dict) else 730
    since = (today - dt.timedelta(days=days)).isoformat()
    for e in _live(cfg if isinstance(cfg, list) else cfg.get("companies", []), "cik"):
        cik = int(e["cik"])
        subs = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", h, None).decode())
        rec = subs.get("filings", {}).get("recent", {})
        name = e["company"].lower().replace(" ", "_")
        raw[e["company"]] = {"submissions_name": subs.get("name"), "filings": []}
        for form, acc, fdate, doc in zip(rec.get("form", []), rec.get("accessionNumber", []),
                                         rec.get("filingDate", []), rec.get("primaryDocument", [])):
            if form not in ("D", "D/A") or fdate < since:
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml"
            xml = fetch(url, h, None).decode("utf-8", errors="replace")
            offered, sold = _num(_xml_value(xml, "totalOfferingAmount")), _num(_xml_value(xml, "totalAmountSold"))
            raw[e["company"]]["filings"].append({"form": form, "accession": acc, "filed": fdate,
                                                 "offered": offered, "sold": sold})
            src = f"SEC Form {form} {acc} filed {fdate}"
            if sold is not None:
                rows.append(_row(fdate, f"formd:{name}:amount_sold_usd", sold, "usd", _tick(e), src))
            if offered is not None:
                rows.append(_row(fdate, f"formd:{name}:offering_usd", offered, "usd", _tick(e), src))
    return rows, raw


TW_LISTED = "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"        # TWSE-listed companies (checked 2026-12-06)
TW_OTC = "https://www.tpex.org.tw/openapi/v1/mopsfe_t187ap05_O"          # TPEx (OTC) companies: same summary, untested


def _roc_date(x) -> dt.date | None:
    """Taiwan's ROC calendar: '1151117' -> 2026-11-17 (year 115 + 1911)."""
    s = re.sub(r"\D", "", str(x or ""))
    if len(s) < 7:
        return None
    try:
        return dt.date(int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:]))
    except ValueError:
        return None


def _roc_month(x) -> tuple[int, int] | None:
    """'11510' -> (2026, 10)."""
    s = re.sub(r"\D", "", str(x or ""))
    if len(s) < 4:
        return None
    y, m = int(s[:-2]) + 1911, int(s[-2:])
    return (y, m) if 1 <= m <= 12 else None


def t_tw_revenue(cfg, fetch: Fetch, today: dt.date, env: dict):
    """Taiwan monthly revenue (TSMC, Quanta, Wiwynn, Wistron...): every listed Taiwanese company must publish
    last month's revenue by the 10th, so it's the earliest hard number on AI hardware demand. Free, no key.
    Dated the day it was public: the summary's own date, or the 10th of the next month if that is earlier."""
    want = _live(cfg if isinstance(cfg, list) else cfg.get("companies", []), "code")
    if not want:
        return [], {}
    raw, recs = {}, {}
    for label, url in (("twse", TW_LISTED), ("tpex", TW_OTC)):
        if all(str(e["code"]) in recs for e in want):
            break
        try:
            data = _json(fetch, url)
        except Exception as ex:   # the OTC feed is optional; say so in the digest's raw snapshot
            raw[label] = f"FAILED: {type(ex).__name__}: {ex}"
            continue
        raw[label] = [r for r in data if str(r.get("公司代號", "")).strip() in {str(e["code"]) for e in want}] \
            if isinstance(data, list) else data
        for r in data if isinstance(data, list) else []:
            code = str(r.get("公司代號", "")).strip()
            if code and code not in recs:
                recs[code] = (label, r)
    rows, missing = [], []
    for e in want:
        code = str(e["code"])
        if code not in recs:
            missing.append(code)
            continue
        label, r = recs[code]
        ym = _roc_month(r.get("資料年月"))
        if not ym:
            continue
        deadline = dt.date(ym[0] + (ym[1] == 12), ym[1] % 12 + 1, 10)
        made = _roc_date(r.get("出表日期")) or today
        day = min(made, deadline, today)
        name = e.get("name") or str(r.get("公司名稱", "")).strip()
        src = (f"{'TWSE' if label == 'twse' else 'TPEx'} monthly revenue summary ({'t187ap05_L' if label == 'twse' else 't187ap05_O'}), "
               f"{code} {name}, {ym[0]}-{ym[1]:02d}")
        for key, suffix, unit in (("營業收入-當月營收", "", "twd_thousand"),
                                  ("營業收入-去年同月增減(%)", ":yoy_pct", "pct"),
                                  ("營業收入-上月比較增減(%)", ":mom_pct", "pct"),
                                  ("累計營業收入-前期比較增減(%)", ":ytd_yoy_pct", "pct")):
            v = _num(r.get(key))
            if v is not None:
                rows.append(_row(day, f"twrev:{code}{suffix}", v, unit, _tick(e), src))
    if missing and not rows:
        raise ValueError(f"tw_revenue: no revenue rows for {', '.join(missing)} (check the company codes)")
    if missing:
        raw["missing"] = missing
    return rows, raw


# Korea Customs Service open API (data.go.kr, free key; checked 2026-12-08 on the portal's page, not yet live-tested):
# exports and imports by HS code for one country per call, monthly, out around the 15th for last month.
KR_TRADE = ("https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList?serviceKey={key}"
            "&strtYymm={start}&endYymm={end}&cntyCd={country}&hsSgn={hs}")
KR_COUNTRIES = ["CN", "HK", "TW", "VN", "US", "JP", "SG", "PH", "MY"]


def _xml_items(xml: str) -> list[dict]:
    return [{m.group(1): m.group(2).strip() for m in re.finditer(r"<(\w+)>([^<]*)</\1>", it)}
            for it in re.findall(r"<item>(.*?)</item>", xml, re.S)]


def _ym_back(y: int, m: int, n: int) -> tuple[int, int]:
    k = y * 12 + (m - 1) - n
    return k // 12, k % 12 + 1


def t_korea_trade(cfg, fetch: Fetch, today: dt.date, env: dict):
    """Korea's chip exports by HS code (8542 = integrated circuits, memory included): Korea ships most of the
    world's memory, and its customs numbers come out weeks before Samsung, SK hynix or Micron report.
    Needs a FREE key from data.go.kr in DATA_GO_KR_KEY. The API wants one country per call, so the value is the
    sum over the countries you list (default: the nine biggest chip buyers). Dated the 15th of the next month,
    the day the portal says it updates (or today if that's earlier)."""
    key = env.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        raise ValueError("needs a free data.go.kr key in DATA_GO_KR_KEY (Korea Customs Service trade API)")
    items = _live(cfg if isinstance(cfg, list) else cfg.get("items", []), "hs")
    last = _ym_back(today.year, today.month, 1)
    rows, raw = [], {}
    for e in items:
        hs, name = str(e["hs"]), e.get("name") or f"hs{e['hs']}"
        totals: dict[tuple[int, int], float] = {}
        for country in e.get("countries") or KR_COUNTRIES:
            for back in (12, 0):      # two calls: the API allows at most 12 months per call, a year ago is needed
                end = _ym_back(*last, back)
                start = _ym_back(*end, 11)
                url = KR_TRADE.format(key=urllib.parse.quote(key, safe="%"), start=f"{start[0]}{start[1]:02d}",
                                      end=f"{end[0]}{end[1]:02d}", country=country, hs=hs)
                xml = fetch(url, {"User-Agent": UA, "Accept": "application/xml"}, None).decode("utf-8", "replace")
                its = _xml_items(xml)
                raw.setdefault(f"{name}:{country}", []).extend(its)
                for it in its:
                    ym = re.findall(r"\d+", it.get("year", ""))
                    v = _num(it.get("expDlr"))
                    if len(ym) >= 2 and v is not None and str(it.get("hsCd", hs)).startswith(hs):
                        k = (int(ym[0]), int(ym[1]))
                        totals[k] = totals.get(k, 0.0) + v
        src = (f"Korea Customs Service trade API (data.go.kr nitemtrade), HS {hs}, exports to "
               f"{', '.join(e.get('countries') or KR_COUNTRIES)}")
        for (y, m), v in sorted(totals.items()):
            out = dt.date(y + (m == 12), m % 12 + 1, 15)
            day = min(out, today)
            rows.append(_row(day, f"kr_exports:{name}", v, "usd", _tick(e), src + f", {y}-{m:02d}"))
            prev = totals.get((y - 1, m))
            if prev:
                rows.append(_row(day, f"kr_exports:{name}:yoy_pct", round((v / prev - 1) * 100, 2), "pct", _tick(e),
                                 src + f", {y}-{m:02d} vs {y - 1}-{m:02d} [calc]"))
    return rows, raw


# TrendForce's public DRAM spot price page (no login; checked 2026-12-08). Read once a day for personal research.
# Check trendforce.com/about/terms before turning it on: the pod only keeps the numbers, never republishes them.
DRAM_SPOT = "https://www.trendforce.com/price/dram/dram_spot"


def _cells(row_html: str) -> list[str]:
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.S)]


def t_dram_spot(cfg, fetch: Fetch, today: dt.date, env: dict):
    """Memory spot prices (DDR5 16Gb, DDR4...): the earliest daily read on memory supply and demand. Spot leads
    the contract prices that Micron, SK hynix and Samsung are paid by a month or two. Series dram:<key> =
    the session average in US dollars; key is what you name it in trackers.json."""
    want = _live(cfg if isinstance(cfg, list) else cfg.get("items", []), "match")
    if not want:
        return [], {}
    page = fetch(cfg.get("url", DRAM_SPOT) if isinstance(cfg, dict) else DRAM_SPOT,
                 {"User-Agent": "Mozilla/5.0 (telesto-research pod; personal research)", "Accept": "text/html"},
                 None).decode("utf-8", "replace")
    upd = re.search(r"Last Update\s*(\d{4}-\d{2}-\d{2})", page)
    day = min(dt.date.fromisoformat(upd.group(1)), today) if upd else today
    table = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        c = _cells(r)
        if len(c) >= 6:
            table.append(c)
    rows, raw = [], {"last_update": upd.group(1) if upd else None, "rows": table}
    for e in want:
        hit = next((c for c in table if e["match"].lower() in c[0].lower()), None)
        if not hit:
            raw.setdefault("missing", []).append(e["match"])
            continue
        v = _num(hit[5])      # columns: item, daily high, daily low, session high, session low, session average, change
        if v is not None:
            rows.append(_row(day, f"dram:{e.get('key') or e['match']}", v, "usd", _tick(e),
                             f"TrendForce DRAM spot price page, {hit[0]}, session average, last update {day.isoformat()}"))
    if want and not rows:
        raise ValueError("dram_spot: none of the items were on the page (check 'match' against the item names)")
    return rows, raw


TRACKERS = {
    "wikipedia": t_wikipedia, "jobs": t_jobs, "huggingface": t_huggingface,
    "openrouter_prices": t_openrouter_prices, "openrouter_usage": t_openrouter_usage,
    "gpu_prices": t_gpu_prices, "polymarket": t_polymarket, "kalshi": t_kalshi, "form_d": t_form_d,
    "tw_revenue": t_tw_revenue, "korea_trade": t_korea_trade, "dram_spot": t_dram_spot,
}


# ---------------------------------------------------------------- storage

def tracker_dir(pod: Path) -> Path:
    return pod / "data" / "trackers"


def upsert(path: Path, rows: list[dict]) -> int:
    """Add rows; a later fetch of the same (date, series) replaces the earlier one. Returns rows written."""
    existing: dict[tuple[str, str], dict] = {}
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                existing[(r["date"], r["series"])] = r
    for r in rows:
        existing[(r["date"], r["series"])] = r
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for k in sorted(existing):
            w.writerow({c: existing[k].get(c, "") for c in FIELDS})
    return len(rows)


def load_config(pod: Path) -> dict:
    p = pod / "trackers.json"
    if not p.exists():
        return {}
    return {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def run(pod: Path, only: list[str] | None = None, fetch: Fetch = http_fetch, today: dt.date | None = None,
        env: dict | None = None) -> list[str]:
    today = today or dt.date.today()
    env = dict(os.environ if env is None else env)
    pc = pod / "pod_config.json"
    if "SEC_USER_AGENT" not in env and pc.exists():
        env["SEC_USER_AGENT"] = json.loads(pc.read_text()).get("sec_user_agent", "")
    cfg = load_config(pod)
    report = []
    if "tw_revenue" not in cfg:   # Taiwan monthly revenue comes from the sector packs unless you set your own
        try:
            tw = sector_pack.tw_revenue_companies(pod)
        except Exception:
            tw = []
        if tw:
            cfg["tw_revenue"] = {"companies": tw}
    if not cfg:
        return ["No trackers.json yet: copy templates/trackers.json to the pod folder and edit it."]
    for name, fn in TRACKERS.items():
        if only and name not in only:
            continue
        if name not in cfg:
            continue
        try:
            rows, raw = fn(cfg[name], fetch, today, env)
        except Exception as e:  # one broken source never stops the others
            report.append(f"{name}: FAILED ({type(e).__name__}: {e})")
            continue
        n = upsert(tracker_dir(pod) / f"{name}.csv", rows)
        snap = tracker_dir(pod) / "raw" / name / f"{today.isoformat()}.json"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_text(json.dumps(raw, indent=1, default=str)[:5_000_000], encoding="utf-8")
        report.append(f"{name}: {n} row(s)")
    return report


# ---------------------------------------------------------------- by hand

def parse_trends_csv(text: str) -> tuple[list[str], list[tuple[str, list[float | None]]]]:
    """Google Trends 'Download CSV' file: some lines of preamble, then 'Week|Day|Month|Time,term1,...'."""
    lines = text.lstrip("﻿").splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(r"(?i)^(week|day|month|time|date)\s*,", l)), None)
    if start is None:
        raise ValueError("no header line starting with Week, Day, Month, Time or Date: is this a Google Trends CSV?")
    rows = list(csv.reader(io.StringIO("\n".join(lines[start:]))))
    terms = [re.sub(r":\s*\(.*\)\s*$", "", h).strip() for h in rows[0][1:]]
    out = []
    for r in rows[1:]:
        if not r or not r[0].strip():
            continue
        d = r[0].strip()[:10]
        try:
            dt.date.fromisoformat(d)
        except ValueError:
            continue
        vals = [0.5 if c.strip() == "<1" else _num(c) for c in r[1:]]
        out.append((d, vals))
    return terms, out


def import_trends(pod: Path, file: Path, tickers: str = "", geo: str = "") -> int:
    terms, data = parse_trends_csv(file.read_text(encoding="utf-8-sig", errors="replace"))
    src = f"Google Trends download {file.name} (0-100 scale, relative within this download only)"
    tag = f"@{geo}" if geo else ""
    rows = [_row(d, f"gtrends:{t.lower()}{tag}", v, "index_0_100", tickers, src)
            for d, vals in data for t, v in zip(terms, vals) if v is not None]
    # Trends rescales every download, so the newest download replaces older numbers for the same terms.
    path = tracker_dir(pod) / "google_trends.csv"
    keep = []
    if path.exists():
        names = {r["series"] for r in rows}
        with open(path, newline="", encoding="utf-8") as f:
            keep = [r for r in csv.DictReader(f) if r["series"] not in names]
    if path.exists():
        path.unlink()
    upsert(path, keep + rows)
    return len(rows)


def add_manual(pod: Path, series: str, value: float, unit: str, source: str, date: str | None = None,
               tickers: str = "") -> dict:
    if not source.strip():
        raise SystemExit("Cite or drop: --source is required (a URL or a file in inbox/).")
    d = date or dt.date.today().isoformat()
    dt.date.fromisoformat(d)
    row = _row(d, series.strip().lower(), float(value), unit, tickers, source.strip())
    upsert(tracker_dir(pod) / "manual.csv", [row])
    return row


def add_mark(pod: Path, company: str, mark_type: str, source: str, date: str | None = None,
             valuation_usd_bn: str = "", amount_usd_bn: str = "", price_per_share: str = "", note: str = "") -> dict:
    if not source.strip():
        raise SystemExit("Cite or drop: --source is required (a URL or a file in inbox/).")
    if mark_type not in MARK_TYPES:
        raise SystemExit(f"mark type must be one of: {', '.join(MARK_TYPES)}")
    if not (valuation_usd_bn or amount_usd_bn or price_per_share):
        raise SystemExit("give at least one of --valuation-bn, --amount-bn, --price-per-share")
    d = date or dt.date.today().isoformat()
    dt.date.fromisoformat(d)
    row = {"date": d, "company": company.strip(), "mark_type": mark_type, "valuation_usd_bn": valuation_usd_bn,
           "amount_usd_bn": amount_usd_bn, "price_per_share": price_per_share, "source": source.strip(), "note": note}
    path = pod / "desk" / "private_marks.csv"
    new = not path.exists() or not path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MARK_FIELDS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(row)
    return row


# ---------------------------------------------------------------- reports

def load_all(pod: Path, as_of: dt.date) -> dict[str, list[tuple[dt.date, float, str, str, str]]]:
    """series -> sorted [(date, value, unit, tickers, source)] using only rows dated on or before as_of."""
    out: dict[str, list] = {}
    for p in sorted(tracker_dir(pod).glob("*.csv")):
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    d = dt.date.fromisoformat(r["date"][:10])
                except (KeyError, ValueError):
                    continue
                v = _num(r.get("value"))
                if v is None or d > as_of:
                    continue
                out.setdefault(r["series"].lower(), []).append((d, v, r.get("unit", ""), r.get("tickers", ""), r.get("source", "")))
    for s in out:
        out[s].sort(key=lambda x: x[0])
    return out


def latest_values(pod: Path, as_of: dt.date) -> dict[str, tuple[dt.date, float, str]]:
    """For the Monitor: 'tracker:<series>' -> (date, value, source)."""
    return {f"tracker:{s}": (pts[-1][0], pts[-1][1], pts[-1][4]) for s, pts in load_all(pod, as_of).items() if pts}


def _before(pts, day: dt.date):
    old = [p for p in pts if p[0] <= day]
    return old[-1] if old else None


def change(pts, days: int):
    """(earlier point, change): the latest point at least `days` before the newest one.
    Change is in points for probabilities, percentages and 0-100 indexes, in % otherwise."""
    last = pts[-1]
    old = _before(pts, last[0] - dt.timedelta(days=days))
    if not old:
        return None, None
    if last[2] in ("prob", "pct", "index_0_100"):
        mult = 100 if last[2] == "prob" else 1
        return old, (last[1] - old[1]) * mult
    if old[1] == 0:
        return old, None
    return old, (last[1] / old[1] - 1) * 100


def _fmt(v: float) -> str:
    return f"{v:,.4g}" if abs(v) < 1000 else f"{v:,.0f}"


def flags(series: str, pts, as_of: dt.date) -> list[str]:
    """A big move: 20%+ (10+ points for probabilities) over a week, or 40%+ (20+ points) over 4 weeks."""
    last = pts[-1]
    pts_unit = last[2] in ("prob", "pct", "index_0_100")
    unit = " pts" if pts_unit else "%"
    for days, small, big in ((7, 10, 20), (28, 20, 40)):
        old, c = change(pts, days)
        if c is not None and abs(c) >= (small if pts_unit else big):
            return [f"{series}: {c:+.1f}{unit} since {old[0].isoformat()} (now {_fmt(last[1])} {last[2]} on {last[0].isoformat()})"]
    return []


def marks_report(pod: Path, as_of: dt.date) -> list[str]:
    path = pod / "desk" / "private_marks.csv"
    L = ["## Private company marks (desk/private_marks.csv)", ""]
    if not path.exists():
        return L + ["No marks yet. Add one: `python3 tools/trackers.py add-mark ...`", ""]
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("date", "")[:10] <= as_of.isoformat()]
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["company"], []).append(r)
    L += ["| Company | Latest valuation ($bn) | Type | Date | Previous ($bn, date) | Change | Days since | Flags |",
          "|---|---|---|---|---|---|---|---|"]
    for co, rs_ in sorted(by.items()):
        vals = sorted([r for r in rs_ if _num(r.get("valuation_usd_bn")) is not None], key=lambda r: r["date"])
        flg = []
        if not vals:
            last_any = max(rs_, key=lambda r: r["date"])
            L.append(f"| {co} | - | {last_any['mark_type']} | {last_any['date']} | - | - | - | no valuation mark yet |")
            continue
        last = vals[-1]
        prev = vals[-2] if len(vals) > 1 else None
        age = (as_of - dt.date.fromisoformat(last["date"][:10])).days
        if age > 180:
            flg.append("STALE (over 180 days)")
        chg = ""
        if prev:
            pv, lv = _num(prev["valuation_usd_bn"]), _num(last["valuation_usd_bn"])
            chg = f"{(lv / pv - 1) * 100:+.0f}%" if pv else ""
        # Do the latest primary-round and latest secondary/fund marks disagree?
        prim = [r for r in vals if r["mark_type"] in ("primary_round", "tender", "ipo")]
        sec = [r for r in vals if r["mark_type"] in ("secondary", "fund_mark", "prediction_market")]
        if prim and sec:
            pv, sv = _num(prim[-1]["valuation_usd_bn"]), _num(sec[-1]["valuation_usd_bn"])
            if pv and abs(sv / pv - 1) >= 0.25:
                flg.append(f"GAP: latest {sec[-1]['mark_type']} is {(sv / pv - 1) * 100:+.0f}% vs latest round")
        p_txt = f"{prev['valuation_usd_bn']} ({prev['date']})" if prev else "-"
        L.append(f"| {co} | {last['valuation_usd_bn']} | {last['mark_type']} | {last['date']} | {p_txt} | {chg} | {age} | {'; '.join(flg)} |")
    return L + ["", "Marks are only as good as their source: a fund mark lags, a press report may be one side's leak.", ""]


def digest(pod: Path, as_of: dt.date) -> str:
    data = load_all(pod, as_of)
    L = [f"# Tracker digest: {as_of.isoformat()}", "",
         "Free alternative data, latest value and change. Information only: never a buy or sell list.", ""]
    moves, stale = [], []
    for s, pts in sorted(data.items()):
        moves += flags(s, pts, as_of)
        if (as_of - pts[-1][0]).days > 14:
            stale.append(f"{s}: last value {pts[-1][0].isoformat()}")
    L += ["## Big moves", ""] + ([f"- {m}" for m in moves] or ["- none"]) + [""]
    by_ticker: dict[str, list[str]] = {}
    for s, pts in data.items():
        for t in [x for x in pts[-1][3].split(";") if x.strip()]:
            by_ticker.setdefault(t.strip().upper(), []).append(s)
    if by_ticker:
        L += ["## By ticker", ""]
        for t in sorted(by_ticker):
            L.append(f"- **{t}**: " + ", ".join(sorted(by_ticker[t])))
        L.append("")
    L += ["## Every series", "", "| Series | Latest | Unit | Date | 1 week | 4 weeks | Source |", "|---|---|---|---|---|---|---|"]
    for s, pts in sorted(data.items()):
        last = pts[-1]
        cells = []
        for days in (7, 28):
            _, c = change(pts, days)
            unit = " pts" if last[2] in ("prob", "pct", "index_0_100") else "%"
            cells.append("" if c is None else f"{c:+.1f}{unit}")
        L.append(f"| {s} | {_fmt(last[1])} | {last[2]} | {last[0].isoformat()} | {cells[0]} | {cells[1]} | {last[4][:80]} |")
    if not data:
        L.append("| (no tracker data yet: run `python3 tools/trackers.py run`) | | | | | | |")
    L += [""]
    if stale:
        L += ["## Stale series (nothing new for 14+ days)", ""] + [f"- {x}" for x in stale] + [""]
    L += marks_report(pod, as_of)
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch every tracker set up in trackers.json")
    r.add_argument("--only", nargs="*", choices=list(TRACKERS))
    sub.add_parser("list", help="the trackers and whether trackers.json sets them up")
    t = sub.add_parser("import-trends", help="import a Google Trends CSV download")
    t.add_argument("file")
    t.add_argument("--tickers", default="")
    t.add_argument("--geo", default="", help="e.g. US, if the download was for one country")
    a_ = sub.add_parser("add", help="add one number by hand (needs --source)")
    a_.add_argument("--series", required=True)
    a_.add_argument("--value", required=True, type=float)
    a_.add_argument("--unit", required=True)
    a_.add_argument("--source", required=True)
    a_.add_argument("--date")
    a_.add_argument("--tickers", default="")
    m = sub.add_parser("add-mark", help="add a private company valuation mark (needs --source)")
    m.add_argument("--company", required=True)
    m.add_argument("--type", required=True, choices=MARK_TYPES)
    m.add_argument("--source", required=True)
    m.add_argument("--date")
    m.add_argument("--valuation-bn", default="")
    m.add_argument("--amount-bn", default="")
    m.add_argument("--price-per-share", default="")
    m.add_argument("--note", default="")
    for name in ("digest", "marks"):
        d = sub.add_parser(name)
        d.add_argument("--as-of")
        d.add_argument("--save", action="store_true")
    a = ap.parse_args(argv)
    pod = POD
    if a.cmd == "run":
        for line in run(pod, a.only):
            print(line)
        print("Saved under data/trackers/. Anything FAILED: see the reason; the other trackers still ran.")
        return 0
    if a.cmd == "list":
        cfg = load_config(pod)
        for name in TRACKERS:
            print(f"{name:18} {'set up' if name in cfg else 'not in trackers.json'}")
        return 0
    if a.cmd == "import-trends":
        n = import_trends(pod, Path(a.file), a.tickers, a.geo)
        print(f"Imported {n} values into data/trackers/google_trends.csv")
        return 0
    if a.cmd == "add":
        print("Added:", add_manual(pod, a.series, a.value, a.unit, a.source, a.date, a.tickers))
        return 0
    if a.cmd == "add-mark":
        print("Added:", add_mark(pod, a.company, a.type, a.source, a.date, a.valuation_bn, a.amount_bn,
                                 a.price_per_share, a.note))
        return 0
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    text = digest(pod, as_of) if a.cmd == "digest" else "\n".join(marks_report(pod, as_of)) + "\n"
    print(text)
    if a.save:
        out = tracker_dir(pod) / f"{a.cmd}_{as_of.isoformat()}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
