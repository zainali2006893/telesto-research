"""Capex-to-compute ledger: what the big buyers spend vs what their suppliers sell. Plain Python, no AI.

The idea: the money AI suppliers book as revenue mostly comes out of a few buyers' capital spending (capex). If
supplier revenue grows much faster than buyers' capex for several quarters, suppliers may be shipping ahead of
real demand (customers double-ordering, or stock building up). If it grows much slower, buyers may be spending on
other things (buildings, power) or digesting what they already bought.

Which companies count as buyers and suppliers is sector-specific, so it lives in the sector pack:
    "capex_ledger": {"spenders": ["MSFT", "GOOGL", "META", "AMZN"], "suppliers": ["NVDA", "AVGO", ...]}

    python3 tools/capex_ledger.py fetch     SEC XBRL facts for those companies -> data/ledger/xbrl/T.json (trimmed)
    python3 tools/capex_ledger.py show      the ledger by calendar quarter, with the reading

Sources: capex = PaymentsToAcquirePropertyPlantAndEquipment (cash paid for property and equipment), revenue =
Revenues / RevenueFromContractWithCustomerExcludingAssessedTax, both from 10-Q/10-K filings. Fiscal quarters are
matched to the calendar quarter their middle day falls in.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector  # noqa: E402
import sector_pack  # noqa: E402
import xbrl  # noqa: E402

POD = Path(__file__).resolve().parent.parent
e = html.escape
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]
REVENUE = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"]
KEEP = set(CAPEX + REVENUE + ["PropertyPlantAndEquipmentUsefulLife", "InventoryNet", "CostOfRevenue",
                              "CostOfGoodsAndServicesSold", "ShareBasedCompensation", "AllocatedShareBasedCompensationExpense",
                              "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "PurchaseObligation",
                              "WeightedAverageNumberOfDilutedSharesOutstanding", "EntityCommonStockSharesOutstanding"])


def config(pod: Path) -> dict:
    out = {"spenders": [], "suppliers": []}
    for name in sector_pack.available(pod):
        c = sector_pack.read_pack(name, pod).get("capex_ledger") or {}
        for k in out:
            out[k] += [t.upper() for t in c.get(k, []) if t.upper() not in out[k]]
    return out


def trim(facts: dict) -> dict:
    """Only the lines the pod uses, so the saved file stays small."""
    keep = {"entityName": facts.get("entityName", ""), "facts": {}}
    for ns, concepts in (facts.get("facts") or {}).items():
        mine = {k: v for k, v in concepts.items() if k in KEEP}
        if mine:
            keep["facts"][ns] = mine
    return keep


def fetch(pod: Path = POD, get=collector.http_get, pause: float = 0.15) -> dict[str, str]:
    cfg = collector.load_config(pod)
    headers = collector.sec_headers(cfg)
    want = config(pod)
    tick = collector.ticker_ciks(get, headers)
    out = {}
    folder = pod / "data" / "ledger" / "xbrl"
    folder.mkdir(parents=True, exist_ok=True)
    for t in want["spenders"] + want["suppliers"]:
        cik = tick.get(t)
        if cik is None:
            out[t] = "not on EDGAR"
            continue
        time.sleep(pause)
        try:
            body = json.loads(get(collector.SEC_FACTS.format(cik=cik), headers))
        except (urllib.error.HTTPError, ValueError) as ex:
            out[t] = f"skipped ({ex})"
            continue
        (folder / f"{t}.json").write_text(json.dumps(trim(body)), encoding="utf-8")
        out[t] = "saved"
    return out


def by_quarter(pod: Path, t: str, concepts: list[str]) -> dict[str, float]:
    facts = xbrl.load(pod, t)
    out = {}
    for s, e_, v, _, _ in xbrl.quarterly(facts, concepts):
        out[xbrl.cal_quarter(s, e_)] = abs(v)
    return out


def capex_events(pod: Path, tickers: set[str], start: dt.date, as_of: dt.date) -> list[tuple[dt.date, str, str, list[str]]]:
    """(filed date, ticker, headline, facts) for each new quarter of capex reported by a company on your map, dated
    the day it was filed (point in time)."""
    out = []
    for t in sorted(tickers):
        q = xbrl.quarterly(xbrl.load(pod, t), CAPEX)
        by = {xbrl.cal_quarter(s, e_): (abs(v), filed) for s, e_, v, _, filed in q}
        for s, e_, v, concept, filed in q:
            try:
                fd = dt.date.fromisoformat(filed[:10])
            except ValueError:
                continue
            if not (start <= fd <= as_of):
                continue
            cq = xbrl.cal_quarter(s, e_)
            prev = by.get(_prev_year(cq))
            yoy = f", {(abs(v) / prev[0] - 1) * 100:+.0f}% on a year earlier" if prev and prev[0] else ""
            out.append((fd, t, f"capex {cq}: ${abs(v) / 1e9:,.1f}bn{yoy}",
                        [f"Cash paid for property and equipment, quarter to {e_.isoformat()}: ${abs(v) / 1e9:,.2f}bn{yoy} "
                         f"[src: SEC XBRL {t} {concept}, filed {filed[:10]}]"]))
    return out


def _prev_year(q: str) -> str:
    return f"{int(q[:4]) - 1}{q[4:]}"


def ledger(pod: Path = POD) -> dict:
    """Rows per calendar quarter where every company has reported: buyers' capex, suppliers' revenue, y/y growth."""
    cfg = config(pod)
    cap = {t: by_quarter(pod, t, CAPEX) for t in cfg["spenders"]}
    rev = {t: by_quarter(pod, t, REVENUE) for t in cfg["suppliers"]}
    missing = [t for t, d in {**cap, **rev}.items() if not d]
    cap = {t: d for t, d in cap.items() if d}
    rev = {t: d for t, d in rev.items() if d}
    quarters = sorted(set.intersection(*[set(d) for d in list(cap.values()) + list(rev.values())])) if cap and rev else []
    rows = []
    for q in quarters:
        c, r = sum(d[q] for d in cap.values()), sum(d[q] for d in rev.values())
        rows.append({"quarter": q, "capex": c, "supplier_revenue": r})
    by = {x["quarter"]: x for x in rows}
    for x in rows:
        p = by.get(_prev_year(x["quarter"]))
        x["capex_yoy"] = (x["capex"] / p["capex"] - 1) * 100 if p and p["capex"] else None
        x["revenue_yoy"] = (x["supplier_revenue"] / p["supplier_revenue"] - 1) * 100 if p and p["supplier_revenue"] else None
        x["ratio"] = x["supplier_revenue"] / x["capex"] if x["capex"] else None
    return {"rows": rows, "spenders": list(cap), "suppliers": list(rev), "missing": missing}


def save_csv(pod: Path, led: dict) -> Path:
    p = pod / "data" / "ledger" / "capex_ledger.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["quarter", "capex", "supplier_revenue", "capex_yoy", "revenue_yoy", "ratio"])
        w.writeheader()
        w.writerows(led["rows"])
    return p


def reading(led: dict) -> list[str]:
    """Numbered reasoning on the latest quarters, ending with the weakest link."""
    rows = [x for x in led["rows"] if x["capex_yoy"] is not None and x["revenue_yoy"] is not None]
    if not rows:
        return []
    last = rows[-1]
    gap = last["revenue_yoy"] - last["capex_yoy"]
    run = 0
    for x in reversed(rows):
        if (x["revenue_yoy"] - x["capex_yoy"]) * gap > 0 and abs(x["revenue_yoy"] - x["capex_yoy"]) >= 10:
            run += 1
        else:
            break
    b = lambda v: f"${v / 1e9:,.1f}bn"  # noqa: E731
    steps = [f"In {last['quarter']} the buyers ({', '.join(led['spenders'])}) paid {b(last['capex'])} for property and "
             f"equipment, {last['capex_yoy']:+.0f}% on a year earlier.",
             f"The suppliers ({', '.join(led['suppliers'])}) booked {b(last['supplier_revenue'])} of revenue, "
             f"{last['revenue_yoy']:+.0f}% on a year earlier.",
             f"So supplier revenue grew {abs(gap):.0f} points {'faster' if gap > 0 else 'slower'} than buyers' capex."]
    if run >= 2 and gap > 0:
        steps.append(f"That has held for {run} quarters in a row. Suppliers selling faster than their customers spend "
                     "can mean stock building up somewhere in the chain, or customers ordering ahead (double-ordering).")
    elif run >= 2:
        steps.append(f"That has held for {run} quarters in a row. Buyers spending faster than these suppliers sell can "
                     "mean money going to buildings, power and other vendors, or a digestion phase for chips.")
    else:
        steps.append("The gap isn't persistent (under 10 points, or not two quarters running), so it says little yet.")
    steps.append("Weakest link: capex includes land, buildings and non-AI servers; supplier revenue includes "
                 "customers outside these buyers and non-data-centre products; and cash paid for equipment can lag or "
                 "lead deliveries by a quarter.")
    return steps


def chart_svg(led: dict, w: int = 760, h: int = 240) -> str:
    rows = [x for x in led["rows"] if x["capex_yoy"] is not None and x["revenue_yoy"] is not None]
    if len(rows) < 2:
        return ""
    vals = [v for x in rows for v in (x["capex_yoy"], x["revenue_yoy"])]
    lo, hi = min(min(vals), 0), max(max(vals), 0)
    hi = hi if hi > lo else lo + 1
    pad = 40
    X = lambda i: pad + i * (w - 2 * pad) / (len(rows) - 1)  # noqa: E731
    Y = lambda v: h - 30 - (v - lo) / (hi - lo) * (h - 60)  # noqa: E731
    line = lambda k: " ".join(f"{X(i):.1f},{Y(x[k]):.1f}" for i, x in enumerate(rows))  # noqa: E731
    labels = "".join(f"<text class='axis' x='{X(i):.1f}' y='{h - 8}' text-anchor='middle'>{e(x['quarter'])}</text>"
                     for i, x in enumerate(rows) if i % max(1, len(rows) // 8) == 0 or i == len(rows) - 1)
    return (f"<svg class='chart' viewBox='0 0 {w} {h}' role='img' aria-label='Supplier revenue growth vs buyer capex "
            f"growth'><line class='grid' x1='{pad}' x2='{w - pad}' y1='{Y(0):.1f}' y2='{Y(0):.1f}'/>"
            f"<polyline class='series' points='{line('revenue_yoy')}'/><polyline class='series bench1' "
            f"points='{line('capex_yoy')}'/>{labels}<text class='label strong' x='{pad}' y='14'>Suppliers' revenue, % "
            f"vs a year ago (solid)</text><text class='label' x='{pad}' y='28'>Buyers' capex, % vs a year ago (dashed)"
            "</text></svg>")


def render(pod: Path = POD) -> str:
    cfg = config(pod)
    if not (cfg["spenders"] and cfg["suppliers"]):
        return "<p class='small muted'>No capex ledger set up: add \"capex_ledger\" to a sector pack.</p>"
    led = ledger(pod)
    if not led["rows"]:
        return ("<p class='small muted'>No numbers yet. The ledger fills after the SEC data is fetched "
                "(daily.sh does it, or <code>python3 tools/capex_ledger.py fetch</code>)."
                + (f" Missing: {e(', '.join(led['missing']))}." if led["missing"] else "") + "</p>")
    steps = reading(led)
    trs = "".join(f"<tr><td>{e(x['quarter'])}</td><td>${x['capex'] / 1e9:,.1f}bn</td><td>"
                  f"{'' if x['capex_yoy'] is None else format(x['capex_yoy'], '+.0f') + '%'}</td><td>"
                  f"${x['supplier_revenue'] / 1e9:,.1f}bn</td><td>"
                  f"{'' if x['revenue_yoy'] is None else format(x['revenue_yoy'], '+.0f') + '%'}</td></tr>"
                  for x in led["rows"][-8:])
    why = ("<ol>" + "".join(f"<li>{e(s)}</li>" for s in steps[:-1]) + f"</ol><p class='small muted'>{e(steps[-1])}</p>"
           if steps else "")
    return (f"{chart_svg(led)}{why}<details><summary class='small'>The numbers</summary><table><tr><th>Quarter</th>"
            f"<th>Buyers' capex</th><th>vs year ago</th><th>Suppliers' revenue</th><th>vs year ago</th></tr>{trs}</table>"
            f"<p class='small muted'>From SEC filings (XBRL). Fiscal quarters counted in the calendar quarter their middle "
            f"falls in.{' Not included (no data): ' + e(', '.join(led['missing'])) + '.' if led['missing'] else ''}</p></details>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "show"])
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        for t, s in fetch().items():
            print(f"{t}: {s}")
    led = ledger()
    save_csv(POD, led)
    for x in led["rows"][-8:]:
        print(x["quarter"], f"capex {x['capex'] / 1e9:.1f}bn", f"supplier revenue {x['supplier_revenue'] / 1e9:.1f}bn")
    for i, s in enumerate(reading(led), 1):
        print(f"{i}. {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
