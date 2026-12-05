"""Reverse DCF: works back from today's share price to the growth it already assumes.

A normal DCF guesses growth and gets a price. This does the opposite: it takes
the price as given and finds the yearly revenue growth that makes a simple DCF
equal today's value. Then you can ask: "Do I believe that growth?"

The simple model (no AI, all arithmetic):
    * Revenue grows at one steady rate g for N years.
    * Free cash flow margin moves in a straight line from today's margin to a target margin.
    * After year N, cash flow grows forever at the terminal growth rate.
    * Everything is discounted at the discount rate.
    * Enterprise value = share price x diluted shares + net debt (negative net debt = net cash).

Units: money in $ millions, shares in millions, price in $. Rates as decimals (0.10 = 10%).

Usage:
    python tools/reverse_dcf.py --price 50 --shares 300 --net-debt -2000 \\
        --revenue 1500 --margin-now 0.05 --margin-target 0.25 --years 5 \\
        --discount 0.10 --terminal-growth 0.03 --base-year 2026
    python tools/reverse_dcf.py --config names/CBRS/reverse_dcf.json
    Add --your-growth 0.30 to also see the value per share at YOUR growth rate.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass


@dataclass
class Inputs:
    price: float
    shares: float            # millions, diluted
    net_debt: float          # $m; negative = net cash
    revenue: float           # $m, latest full year (or last 12 months)
    margin_now: float        # FCF margin today
    margin_target: float     # FCF margin in the final forecast year
    years: int = 5
    discount: float = 0.10
    terminal_growth: float = 0.03
    base_year: int | None = None

    @property
    def enterprise_value(self) -> float:
        return self.price * self.shares + self.net_debt


def dcf_value(inp: Inputs, growth: float) -> dict:
    """Enterprise value for a given revenue growth rate, with the pieces."""
    if inp.discount <= inp.terminal_growth:
        raise ValueError("discount rate must be above terminal growth")
    pv_fcf, rev, fcf = 0.0, inp.revenue, 0.0
    rows = []
    for t in range(1, inp.years + 1):
        rev *= 1 + growth
        margin = inp.margin_now + (inp.margin_target - inp.margin_now) * t / inp.years
        fcf = rev * margin
        pv = fcf / (1 + inp.discount) ** t
        pv_fcf += pv
        rows.append({"year": t, "revenue": rev, "margin": margin, "fcf": fcf, "pv": pv})
    tv = fcf * (1 + inp.terminal_growth) / (inp.discount - inp.terminal_growth)
    pv_tv = tv / (1 + inp.discount) ** inp.years
    ev = pv_fcf + pv_tv
    return {"ev": ev, "pv_fcf": pv_fcf, "pv_tv": pv_tv, "rows": rows,
            "final_revenue": rev, "final_fcf": fcf,
            "terminal_share": pv_tv / ev if ev else float("nan")}


def implied_growth(inp: Inputs, lo: float = -0.9, hi: float = 10.0, tol: float = 1e-9) -> float:
    """Find the growth rate whose DCF value equals today's enterprise value (bisection)."""
    target = inp.enterprise_value
    if inp.margin_target <= 0:
        raise ValueError("target margin must be above 0, or no growth rate can justify a positive value")
    f_lo, f_hi = dcf_value(inp, lo)["ev"] - target, dcf_value(inp, hi)["ev"] - target
    if f_lo > 0:
        raise ValueError("today's price is below what even shrinking revenue would justify; the model can't solve")
    if f_hi < 0:
        raise ValueError("today's price needs more than 1,000% a year growth; check the units")
    for _ in range(300):
        mid = (lo + hi) / 2
        f_mid = dcf_value(inp, mid)["ev"] - target
        if abs(f_mid) < tol * max(1.0, abs(target)) or hi - lo < tol:
            return mid
        if f_mid < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def per_share(inp: Inputs, ev: float) -> float:
    return (ev - inp.net_debt) / inp.shares


def sensitivity(inp: Inputs) -> tuple[list[float], list[float], list[list[str]]]:
    """Implied growth across discount rates (rows) and target margins (columns)."""
    rates = [inp.discount + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
    margins = [inp.margin_target + d for d in (-0.10, -0.05, 0, 0.05, 0.10)]
    grid = []
    for r in rates:
        row = []
        for m in margins:
            alt = Inputs(**{**inp.__dict__, "discount": r, "margin_target": m})
            try:
                row.append(f"{implied_growth(alt):.1%}")
            except ValueError:
                row.append("n/a")
        grid.append(row)
    return rates, margins, grid


def render(inp: Inputs, your_growth: float | None = None) -> str:
    g = implied_growth(inp)
    v = dcf_value(inp, g)
    yr = (inp.base_year + inp.years) if inp.base_year else f"year {inp.years}"
    lines = [
        "# Reverse DCF",
        "",
        f"Price ${inp.price:,.2f} x {inp.shares:,.0f}m shares = market cap ${inp.price * inp.shares:,.0f}m;"
        + (f" plus net debt ${inp.net_debt:,.0f}m" if inp.net_debt >= 0 else f" less net cash ${-inp.net_debt:,.0f}m")
        + f" = enterprise value ${inp.enterprise_value:,.0f}m",
        f"Assumptions: discount rate {inp.discount:.1%}, terminal growth {inp.terminal_growth:.1%},"
        f" FCF margin {inp.margin_now:.1%} now moving to {inp.margin_target:.1%} by {yr}",
        "",
        f"**Today's price assumes revenue grows {g:.1%} a year for {inp.years} years,"
        f" reaching ${v['final_revenue']:,.0f}m in {yr}"
        f" ({v['final_revenue'] / inp.revenue:.1f}x today's ${inp.revenue:,.0f}m).**",
        "",
        f"{v['terminal_share']:.0%} of the value sits after {yr} (the terminal value)."
        " The higher this is, the more the price rests on the distant future.",
        "",
        "| Year | Revenue $m | FCF margin | FCF $m |",
        "|---|---|---|---|",
    ]
    for r in v["rows"]:
        label = inp.base_year + r["year"] if inp.base_year else r["year"]
        lines.append(f"| {label} | {r['revenue']:,.0f} | {r['margin']:.1%} | {r['fcf']:,.0f} |")
    rates, margins, grid = sensitivity(inp)
    lines += ["", "Implied yearly growth if you change the discount rate (rows) or target margin (columns):", "",
              "| Discount \\ Margin | " + " | ".join(f"{m:.0%}" for m in margins) + " |",
              "|---" * (len(margins) + 1) + "|"]
    for r, row in zip(rates, grid):
        lines.append(f"| {r:.0%} | " + " | ".join(row) + " |")
    if your_growth is not None:
        mine = dcf_value(inp, your_growth)
        ps = per_share(inp, mine["ev"])
        lines += ["", f"At YOUR growth of {your_growth:.1%} a year, the same model gives"
                      f" ${ps:,.2f} per share ({ps / inp.price - 1:+.0%} vs today's price)."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="JSON file with the same names as the options below")
    for name, typ in [("price", float), ("shares", float), ("net-debt", float), ("revenue", float),
                      ("margin-now", float), ("margin-target", float), ("years", int), ("discount", float),
                      ("terminal-growth", float), ("base-year", int), ("your-growth", float)]:
        ap.add_argument(f"--{name}", type=typ)
    ap.add_argument("--out", help="save the report to this file")
    a = vars(ap.parse_args(argv))
    cfg = {}
    if a.pop("config"):
        with open(ap.parse_args(argv).config) as f:
            cfg = {k.replace("-", "_"): v for k, v in json.load(f).items()}
    out = a.pop("out")
    cfg.update({k: v for k, v in a.items() if v is not None})
    your_growth = cfg.pop("your_growth", None)
    cfg = {k: v for k, v in cfg.items() if not k.startswith("_")}  # allow "_note" fields in JSON
    missing = [k for k in ("price", "shares", "net_debt", "revenue", "margin_now", "margin_target") if k not in cfg]
    if missing:
        ap.error("missing: " + ", ".join("--" + m.replace("_", "-") for m in missing))
    try:
        text = render(Inputs(**cfg), your_growth)
    except ValueError as e:
        print("Can't solve:", e)
        return 1
    print(text)
    if out:
        with open(out, "w") as f:
            f.write(text)
        print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
