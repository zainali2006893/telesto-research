"""Idea screens by style, on stocks you don't own or follow yet. Plain Python, no AI, free SEC data.

The method follows a standard idea-generation playbook: run quantitative screens by style, sweep your themes
for second-order names, show every candidate against its peers, and rank intersections (a stock that passes
two different screens) first. The pitch writer then picks the best 1 to 3; you decide.

Styles (each candidate gets numbered reasoning ending with the weakest link):
    growth     sales growth over 15% a year and speeding up, with margins not shrinking
    value      free cash flow yield over 5%, or a price-to-sales in the cheapest quarter of the universe while
               sales grow faster than the universe median (a "quality at a value price" intersection)
    quality    operating margin over 15% and not shrinking, positive free cash flow, share count growth under 2%
    short      growth slowing by 10+ points, margins shrinking 3+ points, receivables or inventory growing 15+
               points faster than sales, share count up 5%+ a year, or a top-quartile price-to-sales while growth slows
    special    listed in the last ~400 days (a lock-up end, usually 180 days after listing, may be close)
    thematic   a company named on your supply-chain or bottleneck map that you don't follow yet

Data: SEC XBRL company facts for the sector packs' universe lists (data/universe/xbrl/, refreshed weekly by
`python3 tools/idea_screens.py fetch`, read-only) and the universe's daily closes (data/universe/prices/).
Every name you hold, follow (a company folder), have as a pair leg or chose "Look closer" on is left out.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import statistics
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xbrl  # noqa: E402

POD = Path(__file__).resolve().parent.parent
REVENUE = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"]
COST = ["CostOfRevenue", "CostOfGoodsAndServicesSold"]
KEEP = set(REVENUE + COST + ["GrossProfit", "OperatingIncomeLoss", "NetIncomeLoss",
                             "NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
                             "AccountsReceivableNetCurrent", "InventoryNet", "EntityCommonStockSharesOutstanding",
                             "WeightedAverageNumberOfDilutedSharesOutstanding",
                             # for price-implied expectations (tools/pie.py) and net debt
                             "DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "Depreciation",
                             "IncomeTaxExpenseBenefit",
                             "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                             "CashAndCashEquivalentsAtCarryingValue",
                             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
                             "LongTermDebt", "LongTermDebtNoncurrent", "DebtCurrent", "LongTermDebtCurrent"])
REFRESH_DAYS = 7
STYLES = ("growth", "value", "quality", "short", "special", "thematic")
LABEL = {"growth": "growth", "value": "value", "quality": "quality", "short": "short", "special": "special situation",
         "thematic": "on your map, not on your board"}


def xbrl_dir(pod: Path) -> Path:
    return pod / "data" / "universe" / "xbrl"


# ---------- what to leave out ----------

def excluded(pod: Path, as_of: dt.date | None = None) -> set[str]:
    """Every ticker you already hold, follow or decided to look at: never screened, never pitched."""
    import ideas
    import positions as pos
    import rules_sheet as rs
    out = {p.name.upper() for p in (pod / "names").glob("*") if p.is_dir()} if (pod / "names").exists() else set()
    wl = pod / "watchlist.csv"
    if wl.exists():
        import filer
        out |= {t.upper() for t in filer.load_watchlist(wl)}
    try:
        _, held = pos.load_latest(pod, as_of or dt.date.today())
        out |= {t.upper() for t in held}
    except Exception:
        pass
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")) if (pod / "names").exists() else []:
        leg = (rs.parse(sp).get("pair other leg") or "").strip().upper()
        if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", leg):
            out.add(leg)
    out |= {r["ticker"].upper() for r in ideas.load_log(pod) if r.get("status") == "look"}
    try:   # names you are already researching in a theme
        import themes
        out |= set(themes.tickers(pod))
    except Exception:
        pass
    return out


# ---------- fetch (weekly, read-only) ----------

def trim(facts: dict) -> dict:
    keep = {"entityName": facts.get("entityName", ""), "facts": {}}
    for ns, concepts in (facts.get("facts") or {}).items():
        mine = {k: v for k, v in concepts.items() if k in KEEP}
        if mine:
            keep["facts"][ns] = mine
    return keep


def fetch(pod: Path = POD, get=None, pause: float = 0.15, today: dt.date | None = None) -> dict[str, str]:
    import collector
    import ideas
    get = get or collector.http_get
    today = today or dt.date.today()
    headers = collector.sec_headers(collector.load_config(pod))
    tick = None
    out = {}
    folder = xbrl_dir(pod)
    folder.mkdir(parents=True, exist_ok=True)
    for t in ideas.universe(pod):
        p = folder / f"{t}.json"
        if p.exists() and (today - dt.date.fromtimestamp(p.stat().st_mtime)).days < REFRESH_DAYS:
            out[t] = "fresh"
            continue
        if tick is None:
            tick = collector.ticker_ciks(get, headers)
        cik = tick.get(t)
        if cik is None:
            out[t] = "not on EDGAR (foreign filers report on 20-F/6-K without these tags)"
            continue
        time.sleep(pause)
        try:
            body = json.loads(get(collector.SEC_FACTS.format(cik=cik), headers))
        except (urllib.error.HTTPError, ValueError) as ex:
            out[t] = f"skipped ({ex})"
            continue
        p.write_text(json.dumps(trim(body)), encoding="utf-8")
        out[t] = "saved"
    return out


# ---------- numbers ----------

def _q(facts: dict, concepts: list[str]) -> list[tuple[dt.date, float, str]]:
    return [(e, v, f) for s, e, v, _, f in xbrl.quarterly(facts, concepts)]


def _yoy(q: list, i: int = -1) -> float | None:
    """Year-on-year growth of quarter i against the quarter four places earlier (needs consecutive quarters)."""
    try:
        a, b = q[i - 4], q[i]
    except IndexError:
        return None
    if not a[1] or not 330 <= (b[0] - a[0]).days <= 400:
        return None
    return (b[1] / a[1] - 1) * 100


def _inst_yoy(pts: list) -> float | None:
    if len(pts) < 2:
        return None
    d1, v1 = pts[-1][0], pts[-1][1]
    old = [p for p in pts if 320 <= (d1 - p[0]).days <= 410]
    return (v1 / old[-1][1] - 1) * 100 if old and old[-1][1] else None


def fundamentals(facts: dict, price: float | None) -> dict:
    """The handful of numbers the screens need, all from tagged SEC filings. Missing pieces stay None."""
    rev = _q(facts, REVENUE)
    if len(rev) < 5:
        return {}
    by_end = lambda q: {e: v for e, v, _ in q}  # noqa: E731
    gp = by_end(_q(facts, ["GrossProfit"]))
    cost = by_end(_q(facts, COST))
    op = by_end(_q(facts, ["OperatingIncomeLoss"]))
    ni = _q(facts, ["NetIncomeLoss"])
    cfo, capex = _q(facts, ["NetCashProvidedByUsedInOperatingActivities"]), _q(facts, ["PaymentsToAcquirePropertyPlantAndEquipment"])

    def margin(src, e, v, gross=False):
        if e in src:
            return src[e] / v * 100 if v else None
        if gross and e in cost:
            return (v - cost[e]) / v * 100 if v else None
        return None
    m = {"rev_q": rev[-1][1], "rev_end": rev[-1][0], "filed": rev[-1][2], "rev_ttm": sum(v for _, v, _ in rev[-4:]),
         "rev_yoy": _yoy(rev), "rev_yoy_prev": _yoy(rev, -2)}
    e1, v1 = rev[-1][0], rev[-1][1]
    e0, v0 = rev[-5][0], rev[-5][1]
    m["gm"], m["gm_prev"] = margin(gp, e1, v1, True), margin(gp, e0, v0, True)
    m["om"], m["om_prev"] = margin(op, e1, v1), margin(op, e0, v0)
    m["ni_ttm"] = sum(v for _, v, _ in ni[-4:]) if len(ni) >= 4 else None
    m["fcf_ttm"] = (sum(v for _, v, _ in cfo[-4:]) - sum(abs(v) for _, v, _ in capex[-4:])) \
        if len(cfo) >= 4 and len(capex) >= 4 else None
    m["recv_yoy"] = _inst_yoy(xbrl.instants(facts, ["AccountsReceivableNetCurrent"]))
    m["inv_yoy"] = _inst_yoy(xbrl.instants(facts, ["InventoryNet"]))
    dil = _q(facts, ["WeightedAverageNumberOfDilutedSharesOutstanding"])
    m["dilution"] = _yoy(dil)
    sh = xbrl.instants(facts, ["EntityCommonStockSharesOutstanding"])
    m["shares"] = sh[-1][1] if sh else (dil[-1][1] if dil else None)
    m["price"] = price
    m["mcap"] = price * m["shares"] if price and m["shares"] else None
    if m["mcap"]:
        m["ps"] = m["mcap"] / m["rev_ttm"] if m["rev_ttm"] > 0 else None
        m["fcf_yield"] = m["fcf_ttm"] / m["mcap"] * 100 if m["fcf_ttm"] is not None else None
        m["pe"] = m["mcap"] / m["ni_ttm"] if m["ni_ttm"] and m["ni_ttm"] > 0 else None
    try:
        m["next_report"] = dt.date.fromisoformat(m["filed"][:10]) + dt.timedelta(days=91)
    except ValueError:
        m["next_report"] = None
    return m


def _pct(vals: list[float], q: float) -> float | None:
    vals = sorted(v for v in vals if v is not None)
    if len(vals) < 4:
        return None
    return vals[min(len(vals) - 1, int(q * len(vals)))]


def peers(all_m: dict[str, dict]) -> dict:
    """Universe medians and quartiles: what each candidate is compared with."""
    col = lambda k: [m.get(k) for m in all_m.values() if m.get(k) is not None]  # noqa: E731
    out = {}
    for k in ("rev_yoy", "gm", "om", "ps", "fcf_yield", "pe"):
        v = col(k)
        out[k] = statistics.median(v) if len(v) >= 3 else None
    out["ps_q1"], out["ps_q3"] = _pct(col("ps"), 0.25), _pct(col("ps"), 0.75)
    return out


# ---------- screens ----------

def _f(v, fmt="{:.1f}", unit="%") -> str:
    return "n/a" if v is None else fmt.format(v) + unit


def screen_one(t: str, m: dict, pr: dict, src: str) -> list[dict]:
    """[{style, why, steps, score}] for one company. Steps are plain English, numbered later, weakest link last."""
    hits = []
    g, gp_ = m.get("rev_yoy"), m.get("rev_yoy_prev")
    tag = f"[calc: {src}]"
    if g is not None and gp_ is not None and g > 15 and g - gp_ >= 5 and (m.get("gm") or 0) >= (m.get("gm_prev") or 0) - 1:
        hits.append({"style": "growth", "score": 1 + (g - gp_) / 20,
                     "why": f"sales growth {g:.0f}% a year, up from {gp_:.0f}% a quarter earlier {tag}",
                     "steps": [f"Sales grew {g:.0f}% on a year earlier in the quarter to {m['rev_end']}, against {gp_:.0f}% "
                               f"the quarter before {tag}.",
                               f"Gross margin {_f(m.get('gm'))} against {_f(m.get('gm_prev'))} a year ago, so the extra "
                               "sales are not being bought with lower prices.",
                               "Speeding-up growth is what tends to move estimates, and estimates tend to move prices.",
                               "Weakest link: one quarter of acceleration can be a lumpy order; check whether it repeats."]})
    fy = m.get("fcf_yield")
    if fy is not None and fy > 5:
        hits.append({"style": "value", "score": 1 + (fy - 5) / 5,
                     "why": f"free cash flow yield {fy:.1f}% (cash left after investment, against the market value) {tag}",
                     "steps": [f"Free cash flow over the last four quarters was {fy:.1f}% of the market value {tag}; "
                               f"the universe median is {_f(pr.get('fcf_yield'))}.",
                               "A high yield means the price assumes that cash flow will shrink.",
                               "Weakest link: a yield is only cheap if the cash flow is not about to fall; find out why "
                               "the market expects it to."]})
    elif m.get("ps") and pr.get("ps_q1") and m["ps"] <= pr["ps_q1"] and g is not None and pr.get("rev_yoy") is not None \
            and g > pr["rev_yoy"]:
        hits.append({"style": "value", "score": 1.5,
                     "why": f"price-to-sales {m['ps']:.1f} (cheapest quarter of the universe) while sales grow {g:.0f}%, "
                            f"faster than the median {pr['rev_yoy']:.0f}% {tag}",
                     "steps": [f"The market value is {m['ps']:.1f} times the last four quarters' sales, in the cheapest "
                               f"quarter of the universe (cut-off {pr['ps_q1']:.1f}) {tag}.",
                               f"Yet sales grow {g:.0f}% against a median of {pr['rev_yoy']:.0f}%.",
                               "Cheap and growing faster than peers is the classic 'quality at a value price' gap.",
                               "Weakest link: low-margin businesses deserve low price-to-sales; check the margin before "
                               "calling it cheap."]})
    om, omp = m.get("om"), m.get("om_prev")
    if om is not None and omp is not None and om > 15 and om >= omp - 1 and (m.get("fcf_ttm") or 0) > 0 \
            and m.get("dilution") is not None and m["dilution"] < 2:
        hits.append({"style": "quality", "score": 0.8,
                     "why": f"operating margin {om:.0f}% (was {omp:.0f}%), positive free cash flow, share count "
                            f"{m['dilution']:+.1f}% a year {tag}",
                     "steps": [f"Operating margin is {om:.0f}% against {omp:.0f}% a year ago {tag}.",
                               "It turns profit into cash and is not paying staff with large amounts of new shares.",
                               "Quality on its own is usually priced in: it matters when the price is not.",
                               "Weakest link: one year of margins says little about the cycle; semis margins swing."]})
    reasons = []
    if g is not None and gp_ is not None and gp_ - g >= 10:
        reasons.append(f"growth slowed from {gp_:.0f}% to {g:.0f}%")
    if m.get("gm") is not None and m.get("gm_prev") is not None and m["gm_prev"] - m["gm"] >= 3:
        reasons.append(f"gross margin down from {m['gm_prev']:.0f}% to {m['gm']:.0f}%")
    for k, name in (("recv_yoy", "receivables (money customers still owe)"), ("inv_yoy", "inventory")):
        if m.get(k) is not None and g is not None and m[k] - g >= 15:
            reasons.append(f"{name} up {m[k]:.0f}% against sales up {g:.0f}%")
    if m.get("dilution") is not None and m["dilution"] >= 5:
        reasons.append(f"share count up {m['dilution']:.0f}% a year")
    if m.get("ps") and pr.get("ps_q3") and m["ps"] >= pr["ps_q3"] and g is not None and gp_ is not None and g < gp_:
        reasons.append(f"price-to-sales {m['ps']:.1f}, in the most expensive quarter, while growth slows")
    if len(reasons) >= 2:
        hits.append({"style": "short", "score": 0.7 * len(reasons),
                     "why": "; ".join(reasons) + f" {tag}",
                     "steps": [f"{len(reasons)} warning signs at once: " + "; ".join(reasons) + f" {tag}.",
                               "Each one alone has innocent explanations; together they often come before an "
                               "estimate cut.",
                               "Shorts need more proof than longs: losses on a short have no ceiling and timing is "
                               "harder.",
                               "Weakest link: accounting lines move for one-off reasons (a big customer paying late, "
                               "stock built for a launch); the filing's own explanation comes first."]})
    return hits


def special(t: str, px: list[tuple[dt.date, float]], as_of: dt.date, src: str) -> dict | None:
    if not px or len(px) < 5:
        return None
    first = px[0][0]
    days = (as_of - first).days
    if days > 400:
        return None
    lock = first + dt.timedelta(days=180)
    soon = 0 <= (lock - as_of).days <= 45
    return {"style": "special", "score": 1.5 if soon else 0.6,
            "why": f"first daily close in the data on {first} ({days} days ago)"
                   + (f"; a standard 180-day lock-up would end around {lock}" if soon else "") + f" [calc: {src}]",
            "steps": [f"The price history starts on {first}, so it probably listed then [calc: {src}].",
                      "New listings have few analysts and a shareholder base still settling, so prices can be off.",
                      f"If insiders signed the usual 180-day lock-up, selling could start around {lock}." if soon else
                      "The lock-up has most likely ended, so early holders can already sell.",
                      "Weakest link: the data may simply start late; check the prospectus (424B) for the real "
                      "listing and lock-up dates."]}


def thematic(pod: Path, universe: list[str]) -> list[str]:
    """Universe names that appear on your supply-chain or bottleneck map."""
    text = ""
    for f in ("supply_chain_map.md", "bottleneck_map.md"):
        p = pod / "desk" / f
        if p.exists():
            text += p.read_text(encoding="utf-8", errors="replace") + "\n"
    return [t for t in universe if re.search(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])", text)]


def run(pod: Path, as_of: dt.date) -> tuple[list[dict], dict, dict]:
    """(candidates, peer medians, numbers per ticker). Only names you don't hold or follow."""
    import ideas
    skip = excluded(pod, as_of)
    uni = [t for t in ideas.universe(pod) if t not in skip]
    all_m = {}
    for t in uni:
        p = xbrl_dir(pod) / f"{t}.json"
        if not p.exists():
            continue
        try:
            facts = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        pxf = ideas.universe_dir(pod) / f"{t}.csv"
        px = ideas._prices(pxf, as_of) if pxf.exists() else []
        m = fundamentals(facts, px[-1][1] if px else None)
        if m:
            all_m[t] = m
    pr = peers(all_m)
    cands = []
    for t in uni:
        hits = screen_one(t, all_m[t], pr, f"data/universe/xbrl/{t}.json") if t in all_m else []
        pxf = ideas.universe_dir(pod) / f"{t}.csv"
        sp = special(t, ideas._prices(pxf, as_of) if pxf.exists() else [], as_of, f"data/universe/prices/{t}.csv")
        if sp:
            hits.append(sp)
        if hits:
            cands.append({"ticker": t, "hits": hits})
    on_map = set(thematic(pod, uni))
    for t in on_map:
        c = next((c for c in cands if c["ticker"] == t), None)
        hit = {"style": "thematic", "score": 0.8, "why": "named on your supply-chain or bottleneck map, not on your board "
               "[src: desk/supply_chain_map.md]",
               "steps": ["You put this company on your own map, so it sits in a chain you already think matters.",
                         "You don't follow it yet, so it may be a second-order winner or loser of a theme you hold.",
                         "Weakest link: being on the map says nothing about price; it needs one of the other screens too."]}
        if c:
            c["hits"].append(hit)
        else:
            cands.append({"ticker": t, "hits": [hit]})
    for c in cands:
        styles = {h["style"] for h in c["hits"]}
        c["styles"] = sorted(styles, key=STYLES.index)
        c["score"] = sum(h["score"] for h in c["hits"]) + (1.5 if len(styles - {"thematic"}) >= 2 else 0)
        c["side"] = "short" if "short" in styles and not styles & {"growth", "value", "quality"} else "long" \
            if styles & {"growth", "value", "quality"} and "short" not in styles else "either"
    cands.sort(key=lambda c: (-c["score"], c["ticker"]))
    return cands, pr, all_m


def table_md(cands: list[dict], pr: dict, all_m: dict) -> list[str]:
    """One comparison table: each shortlisted name against the universe median."""
    rows = ["| Ticker | Screens | Mkt value ($bn) | Sales growth | Gross margin | Op. margin | Price/sales | FCF yield | P/E | "
            "Next report (est.) |", "|---" * 10 + "|"]
    for c in cands:
        m = all_m.get(c["ticker"], {})
        names = c.get("screens") or [LABEL[s] for s in c.get("styles", [])]
        rows.append(f"| {c['ticker']} | {', '.join(names)} | "
                    f"{_f(m['mcap'] / 1e9 if m.get('mcap') else None, '{:,.1f}', '')} | {_f(m.get('rev_yoy'), '{:.0f}')} | "
                    f"{_f(m.get('gm'), '{:.0f}')} | {_f(m.get('om'), '{:.0f}')} | {_f(m.get('ps'), '{:.1f}', 'x')} | "
                    f"{_f(m.get('fcf_yield'))} | {_f(m.get('pe'), '{:.0f}', 'x')} | {m.get('next_report') or 'n/a'} |")
    rows.append(f"| Universe median | | | {_f(pr.get('rev_yoy'), '{:.0f}')} | {_f(pr.get('gm'), '{:.0f}')} | "
                f"{_f(pr.get('om'), '{:.0f}')} | {_f(pr.get('ps'), '{:.1f}', 'x')} | {_f(pr.get('fcf_yield'))} | "
                f"{_f(pr.get('pe'), '{:.0f}', 'x')} | |")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["fetch", "show"])
    a = ap.parse_args(argv)
    if a.what == "fetch":
        res = fetch(POD)
        print(f"{sum(v == 'saved' for v in res.values())} saved, {sum(v == 'fresh' for v in res.values())} fresh, "
              f"{len(res)} in the universe")
        return 0
    cands, pr, all_m = run(POD, dt.date.today())
    print("\n".join(table_md(cands[:10], pr, all_m)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
