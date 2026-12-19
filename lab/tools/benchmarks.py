"""Add other benchmarks to the sealed outcomes, so the scoring can switch cheaply. No AI.

For every case it adds, next to the original "stock minus SPY" (excess):
  excess_sector  stock minus its sector ETF over the same session (SMH for semis, IGV for software, ...)
  excess_beta    stock minus beta x SPY, with beta fitted on up to 120 daily returns before the release
  beta, sector_etf
The case set itself (and its 50/50 balance on the SPY label) is unchanged. lab.py score --benchmark
spy|sector|beta picks which one counts; for sector and beta, moves under 1 point are dropped again and
the score reports how balanced the remaining cases are.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from seal import seal, unseal  # noqa: E402
from build_cases import load_prices  # noqa: E402

SECTOR_ETF = {
    "Semiconductors and equipment": "SMH",
    "Software and internet services": "IGV",
    "Computers, storage and networking hardware": "XLK",
    "Telecom and media": "XLC",
    "Retail, travel and consumer internet": "XLY",
    "Financial technology and data": "XLF",
    "Power, energy and electrical equipment": "XLU",
    "Industrials, autos, aerospace and defence": "XLI",
}
BETA_DAYS = 120


def beta(stock: dict, spy: dict, days: list[str], base: str, n: int = BETA_DAYS) -> float | None:
    i = days.index(base)
    window = days[max(0, i - n):i + 1]
    xs, ys = [], []
    for a, b in zip(window, window[1:]):
        if a in stock and b in stock and a in spy and b in spy:
            xs.append(spy[b] / spy[a] - 1)
            ys.append(stock[b] / stock[a] - 1)
    if len(xs) < 40:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    vx = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx if vx else None


def add(lab: Path = LAB, cache: Path | None = None) -> dict:
    cache = cache or lab / "cache"
    oc = unseal(lab / "sealed" / "outcomes.sealed")
    groups = {r["id"]: r["group"] for r in csv.DictReader((lab / "cases" / "index.csv").open())}
    spy_rows = load_prices(cache / "prices" / "SPY.csv")
    days = [d for d, _ in spy_rows]
    spy = dict(spy_rows)
    etfs = {}
    for cid, o in oc.items():
        etf = SECTOR_ETF.get(groups.get(cid, ""), "SPY")
        if etf not in etfs:
            etfs[etf] = dict(load_prices(cache / "prices" / f"{etf}.csv"))
        stock = dict(load_prices(cache / "prices" / f"{o['ticker']}.csv"))
        e = etfs[etf]
        b0, b1 = o["base"], o["react"]
        o["sector_etf"] = etf
        o["sector_ret"] = round((e[b1] / e[b0] - 1) * 100, 3)
        o["excess_sector"] = round(o["stock_ret"] - o["sector_ret"], 3)
        bt = beta(stock, spy, days, b0)
        o["beta"] = round(bt, 3) if bt is not None else None
        o["excess_beta"] = round(o["stock_ret"] - (bt if bt is not None else 1.0) * o["spy_ret"], 3)
    seal(oc, lab / "sealed" / "outcomes.sealed")
    return {"cases": len(oc)}


if __name__ == "__main__":
    print(add())
