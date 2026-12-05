"""Base-rate checker: how often has growth like the one in your estimates actually happened? No AI.

Takes the revenue (or sales) path in your estimates.csv, works out the growth a year it implies, and looks it
up in the base-rate table in the sector packs (core: The Base Rate Book, Mauboussin & Callahan, 2016). The
answer is "X% of companies grew sales this fast or faster over 3 years". It is the outside view to set
beside your inside view, never a cited fact in a memo and never a reason on its own.

Where the starting point comes from, in order:
    1. two or more years of revenue in your estimates (FY2027 -> FY2028 ...)
    2. a reported annual revenue in metrics.csv for the year before your first estimate (a row with a
       `period` column of FY2026, or a metric name like "FY2026 revenue $m")

Bigger companies grow more slowly: when the revenue is above $25bn (or $50bn) the matching size table is used.
Revenue is read as $ millions unless the metric name says bn.

Usage:
    python3 tools/base_rates.py names/CBRS
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_pack  # noqa: E402
import variant_table as vt  # noqa: E402

POD = Path(__file__).resolve().parent.parent
REVENUE_WORDS = ("revenue", "sales")


def _is_revenue(metric: str) -> bool:
    m = vt.norm_metric(metric)
    return any(w in m.split() for w in REVENUE_WORDS) and "growth" not in m and "pct" not in m


def _to_m(value: float, label: str) -> float:
    return value * 1000 if "bn" in label.lower() else value


def share_at_least(growth_pct: float, table: list[float], buckets_from: list) -> float:
    """% of companies whose sales grew at least about this fast (the bucket holding it, and every faster one)."""
    idx = 0
    for i, lo in enumerate(buckets_from):
        if lo is None or growth_pct >= lo:
            idx = i
    return round(sum(table[idx:]), 1)


def verdict(share: float) -> str:
    return "common" if share >= 25 else "unusual" if share >= 5 else "rare"


def check(name_dir: str | Path, pod: Path = POD) -> dict:
    d = Path(name_dir)
    pack = sector_pack.for_ticker(d.name, pod) if (pod / "sectors" / "core" / "pack.json").exists() else {}
    br = (pack.get("base_rates") or {}).get("sales_growth")
    out = {"rows": [], "source": br.get("source", "") if br else "", "problems": []}
    if not br:
        out["problems"].append("no sales-growth base rates in the sector packs")
        return out
    est = sorted(((p, v, lbl) for (m, p), (v, lbl) in vt.load_estimates(d).items()
                  if _is_revenue(lbl) and p.startswith("FY")), key=lambda x: x[0])
    if not est:
        out["problems"].append("no yearly revenue (FYxxxx) in estimates.csv to check")
        return out
    path = [(int(p[2:]), _to_m(v, lbl), lbl) for p, v, lbl in est]
    first_year = path[0][0]
    for (m, per), (v, _) in vt.load_actuals(d, dt.date.today()).items():
        if per == f"FY{first_year - 1}" and any(w in m.split() for w in REVENUE_WORDS):
            path.insert(0, (first_year - 1, v, "reported"))
            break
    if len(path) < 2:
        out["problems"].append(f"need a starting point: two years of revenue in estimates.csv, or FY{first_year - 1} "
                               "revenue in metrics.csv")
        return out
    (y0, v0, _), (y1, v1, _) = path[0], path[-1]
    years = y1 - y0
    if v0 <= 0 or years <= 0:
        out["problems"].append("starting revenue must be above zero")
        return out
    g = ((v1 / v0) ** (1 / years) - 1) * 100
    size = max(v0, v1)
    key = "3y_sales_over_50bn" if size >= 50_000 else "3y_sales_over_25bn" if size >= 25_000 else "3y_all"
    share = share_at_least(g, br["tables"][key], br["buckets_from"])
    out["rows"].append({"from": f"FY{y0}", "to": f"FY{y1}", "start": v0, "end": v1, "growth_pct": g,
                        "share_pct": share, "verdict": verdict(share),
                        "table": {"3y_all": "all companies", "3y_sales_over_25bn": "companies with sales over $25bn",
                                  "3y_sales_over_50bn": "companies with sales over $50bn"}[key]})
    return out


def render(res: dict) -> str:
    if not res["rows"]:
        return "Base rates: " + "; ".join(res["problems"]) + "\n"
    lines = []
    for r in res["rows"]:
        lines.append(f"Your revenue goes from {r['start']:,.0f} ({r['from']}) to {r['end']:,.0f} ({r['to']}): "
                     f"{r['growth_pct']:.0f}% a year. Of {r['table']}, {r['share_pct']:g}% grew sales at least about "
                     f"that fast over 3 years ({r['verdict']}).")
    lines.append(f"Source: {res['source']}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    print(render(check(a.name_dir, Path(a.pod))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
