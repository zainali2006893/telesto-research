"""Price-implied expectations (PIE): what today's share price already assumes. Plain Python, no AI, no trading.

The method comes from Rappaport and Mauboussin's "Expectations Investing". A normal valuation guesses the future and
gets a price. This does the opposite: it takes the price as given and asks what the company must do to be worth it.
Then the research question becomes "will the company beat or miss what's priced in?", which is easier to answer
than "what is it worth?".

The model (the standard one in the book):
    * Sales grow at one steady rate each year.
    * Operating profit = sales x operating margin; minus cash taxes = NOPAT (profit after tax, before interest).
    * To grow, a company spends on plant and working capital. "Investment per $ of extra sales" = how many cents
      of that spending each extra dollar of sales needs.
    * Free cash flow = NOPAT minus that investment.
    * Years of advantage (the competitive advantage period, "CAP"): how long the company keeps earning more than its
      cost of capital on new investment. After that, growth adds no value, so the company is worth its last NOPAT
      divided by the cost of capital (the "perpetuity" in the book).
    * Everything is discounted at the cost of capital. Equity = that value minus net debt; per share = / shares.

What it solves for, one at a time, holding the rest at their starting values:
    years of advantage     at the company's own sales growth and margin today
    sales growth           for 5, 10 and 15 years of advantage
    operating margin       for 5, 10 and 15 years of advantage
and the value triggers: sales, costs and investment. Each is moved by a realistic surprise (the company's own
past swing: how much its sales growth and margin moved over the last two years) and the one that moves the value
most is the trigger to research first.

Starting values come from SEC XBRL (last four quarters); every one says where it came from. A new listing with
fewer than 8 quarters gets growth from the quarters that have a year-earlier match; one with no SEC numbers at all
takes shares, sales (one quarter x 4) and net cash from its metrics.csv (marked checked or not by
tools/metrics_check.py), your operating margin from valuation.md, and shows the growth the price needs. Your own valuation
assumptions (tools/valuation.py) are set against these: "where you differ from what's priced in".

Usage:
    python3 tools/pie.py names/CBRS
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import math
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape

DEFAULTS = {"tax": 0.21, "invest": 0.20, "discount": 0.09, "cap": 10}
CAPS = (5, 10, 15)
MAX_CAP = 40
REALISTIC_MIN = {"growth": 0.05, "margin": 0.02, "invest": 0.10}   # smallest "realistic surprise" if history is calm
LABEL = {"growth": "Sales growth a year", "margin": "Operating margin", "tax": "Cash tax rate",
         "invest": "Investment per $ of extra sales", "discount": "Cost of capital", "cap": "Years of advantage"}
TRIGGER = {"growth": "Sales", "margin": "Costs (operating margin)", "invest": "Investment needs"}

DA = ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet",
      "Depreciation"]
TAX = ["IncomeTaxExpenseBenefit"]
PRETAX = ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
          "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]


# ---------- the arithmetic ----------

def _ev_whole(sales0: float, d: dict, cap: int) -> float:
    r = d["discount"]
    s, pv = sales0, 0.0
    for t in range(1, cap + 1):
        s1 = s * (1 + d["growth"])
        fcf = s1 * d["margin"] * (1 - d["tax"]) - d["invest"] * (s1 - s)
        pv += fcf / (1 + r) ** t
        s = s1
    # after the advantage period new growth earns only the cost of capital, so it adds nothing
    nopat_next = s * d["margin"] * (1 - d["tax"])
    return pv + nopat_next / r / (1 + r) ** cap


def ev(sales0: float, d: dict) -> float:
    """Enterprise value ($m) for these drivers. A part year of advantage is a straight line between whole years."""
    if d["discount"] <= 0:
        raise ValueError("cost of capital must be above 0")
    cap = max(0.0, float(d["cap"]))
    lo = int(math.floor(cap))
    a = _ev_whole(sales0, d, lo)
    if cap == lo:
        return a
    return a + (cap - lo) * (_ev_whole(sales0, d, lo + 1) - a)


def per_share(start: dict, d: dict) -> float:
    return (ev(start["sales"], d) - start["net_debt"]) / start["shares"]


def solve(start: dict, d: dict, key: str, price: float | None = None) -> dict:
    """The value of one driver that makes the value per share equal the price, holding the others.
    {'value': x} or {'why': plain reason}."""
    price = price if price is not None else start["price"]
    ranges = {"growth": (-0.5, 3.0), "margin": (-0.5, 0.9), "cap": (0.0, float(MAX_CAP)), "invest": (0.0, 3.0)}
    lo, hi = ranges[key]
    n = 120
    xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
    f = [per_share(start, {**d, key: x}) - price for x in xs]
    for i in range(n):
        if f[i] == 0:
            return {"value": xs[i]}
        if (f[i] < 0) != (f[i + 1] < 0):
            a, b, fa = xs[i], xs[i + 1], f[i]
            for _ in range(80):
                m = (a + b) / 2
                fm = per_share(start, {**d, key: m}) - price
                if (fm < 0) == (fa < 0):
                    a, fa = m, fm
                else:
                    b = m
            return {"value": (a + b) / 2}
    top = max(f)
    if key == "cap":
        spread = d["margin"] * (1 - d["tax"]) / d["invest"] if d["invest"] > 0 else float("inf")
        if d["growth"] > 0 and spread < d["discount"]:
            return {"why": "at these numbers growth destroys value (each new dollar invested earns less than the cost "
                           "of capital), so more years of advantage can't lift the value to the price"}
        return {"why": f"even {MAX_CAP} years of advantage don't reach today's price" if top < 0 else
                "the price is below the value with no advantage period at all"}
    word = {"growth": "sales growth", "margin": "operating margin", "invest": "investment rate"}[key]
    return {"why": f"no {word} in a sensible range gets to today's price"}


# ---------- starting values from SEC ----------

def _ttm(q: list, end_i: int = -1) -> float | None:
    try:
        xs = q[end_i - 3: end_i + 1 if end_i != -1 else None]
    except IndexError:
        return None
    return sum(v for _, v, _ in xs) if len(xs) == 4 else None


def history(facts: dict) -> dict:
    """Quarterly sales growth (year on year) and operating margin, last two years, for the realistic surprise."""
    import idea_screens
    rev = idea_screens._q(facts, idea_screens.REVENUE)
    op = {e_: v for e_, v, _ in idea_screens._q(facts, ["OperatingIncomeLoss"])}
    g = [idea_screens._yoy(rev, i) for i in range(-1, -9, -1) if len(rev) + i - 4 >= 0]
    g = [x / 100 for x in g if x is not None]
    m = [op[e_] / v for e_, v, _ in rev[-8:] if e_ in op and v]
    return {"growth": g, "margin": m}


def start_values(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> dict:
    """Price, shares, net debt, sales (valuation.base) plus the driver starting values, each with its source."""
    import idea_screens
    import valuation
    b = valuation.base(pod, name_dir, as_of)
    t = name_dir.name.upper()
    facts, fsrc = valuation.facts_for(pod, t)
    out = {"price": b.get("price"), "shares": b.get("shares"), "net_debt": b.get("net_debt") or 0.0,
           "sales": b.get("revenue"), "src": dict(b["src"]), "missing": list(b["missing"]), "drivers": {},
           "hist": {"growth": [], "margin": []}}
    if out["src"].get("revenue"):
        out["src"]["sales"] = out["src"].pop("revenue")
    _fill_from_metrics(name_dir, out)
    if not facts:
        out["missing"].append("no SEC numbers for the drivers (run the collector's XBRL step)")
        return out
    rev = idea_screens._q(facts, idea_screens.REVENUE)
    out["hist"] = history(facts)
    dsrc = f"{fsrc} (SEC, last 4 quarters)"
    if len(rev) >= 8:
        now, before = _ttm(rev), sum(v for _, v, _ in rev[-8:-4])
        if before:
            out["drivers"]["growth"] = (now / before - 1, dsrc)
    else:
        g = matched_growth(rev)
        if g:
            out["drivers"]["growth"] = (g[0], f"{fsrc} (SEC, {g[1]} quarters each set against the same quarter a "
                                              f"year earlier; fewer than 8 quarters on file)")
    op = idea_screens._q(facts, ["OperatingIncomeLoss"])
    rttm = _ttm(rev) if len(rev) >= 4 else None
    if len(op) >= 4 and rttm:
        out["drivers"]["margin"] = (sum(v for _, v, _ in op[-4:]) / rttm, dsrc)
    tax, pre = idea_screens._q(facts, TAX), idea_screens._q(facts, PRETAX)
    if len(tax) >= 4 and len(pre) >= 4:
        pt = sum(v for _, v, _ in pre[-4:])
        if pt > 0:
            rate = sum(v for _, v, _ in tax[-4:]) / pt
            if 0 <= rate <= 0.4:
                out["drivers"]["tax"] = (rate, dsrc + ", tax paid / profit before tax")
    capex = idea_screens._q(facts, ["PaymentsToAcquirePropertyPlantAndEquipment"])
    da = idea_screens._q(facts, DA)
    if len(rev) >= 8 and len(capex) >= 4 and len(da) >= 4:
        dsales = _ttm(rev) - sum(v for _, v, _ in rev[-8:-4])
        net_inv = sum(abs(v) for _, v, _ in capex[-4:]) - sum(v for _, v, _ in da[-4:])
        if dsales > 0:
            rate = net_inv / dsales
            if 0 <= rate <= 3:
                out["drivers"]["invest"] = (rate, dsrc + ", capex minus depreciation / extra sales")
    return out


# ---------- new listings: fewer than 8 quarters, or no SEC numbers at all ----------

def matched_growth(rev: list, need: int = 2) -> tuple[float, int] | None:
    """Sales growth from the newest quarters that have the same quarter a year earlier on file (a new listing's
    SEC history has gaps). (growth, how many quarters matched) or None."""
    by_end = {e_: v for e_, v, _ in rev}
    now = before = 0.0
    n = 0
    for e_, v, _ in reversed(rev[-4:]):
        prev = [w for d_, w in by_end.items() if 350 <= (e_ - d_).days <= 380]
        if prev and prev[0]:
            now, before, n = now + v, before + prev[0], n + 1
    return (now / before - 1, n) if n >= need and before > 0 else None


MILLIONS = re.compile(r"\bm\b|million", re.I)
BILLIONS = re.compile(r"\bbn\b|billion", re.I)
QUARTER = re.compile(r"\bQ([1-4])-?(\d{2})\b", re.I)
NOT_TOTAL = re.compile(r"guide|segment|cloud|hardware|services|product|core|non-gaap|backlog|rpo|run.?rate|low|high",
                       re.I)


def _num(v: str) -> float | None:
    try:
        return float((v or "").replace(",", "").replace("$", "").strip())
    except ValueError:
        return None


def _in_millions(metric: str, v: float) -> float | None:
    if BILLIONS.search(metric):
        return v * 1000
    if MILLIONS.search(metric) or "$m" in metric.lower():
        return v
    return None


def metric_rows(name_dir: Path) -> list[dict]:
    """names/T/metrics.csv rows, each with 'checked' True when metrics_check found it in the filing."""
    import csv
    p = name_dir / "metrics.csv"
    if not p.exists():
        return []
    try:
        import metrics_check
        found = metrics_check.lookup(name_dir.parent.parent, name_dir.name)
    except Exception:
        found = {}
    with open(p, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        hit = found.get(((r.get("date") or "").strip(), (r.get("metric") or "").strip(), (r.get("value") or "").strip()))
        r["checked"] = bool(hit and str(hit.get("status", "")).startswith("checked"))
    return rows


def _label(r: dict) -> str:
    return (f"metrics.csv {r.get('date', '')} '{r.get('metric', '')}'"
            + (", checked against the filing" if r["checked"] else ", not yet checked against the filing"))


def _pick(rows: list[dict], want, avoid=None) -> dict | None:
    hits = [r for r in rows if want.search(r.get("metric") or "") and not (avoid and avoid.search(r.get("metric") or ""))
            and _num(r.get("value")) is not None]
    hits.sort(key=lambda r: (r.get("date") or "", r["checked"]))
    return hits[-1] if hits else None


SHARES_TOTAL = re.compile(r"total shares outstanding|shares outstanding", re.I)
SHARES_ANY = re.compile(r"diluted shares|shares outstanding", re.I)
REVENUE_Q = re.compile(r"\brevenue", re.I)
CASH = re.compile(r"^cash and (cash )?equivalents|short-term investments", re.I)
DEBT = re.compile(r"\b(loan|debt|notes|borrowings)\b", re.I)


def _fill_from_metrics(name_dir: Path, out: dict) -> None:
    """For a new listing with no (or too few) SEC XBRL numbers: share count, sales and net debt from the company's
    own metrics.csv (numbers taken from the prospectus or results release). Each says where it came from and
    whether metrics_check found it in the filing. Never used when SEC numbers exist."""
    rows = metric_rows(name_dir)
    if not rows:
        return
    if not out.get("shares"):
        r = _pick(rows, SHARES_TOTAL, re.compile(r"sold|option|class", re.I)) or _pick(rows, SHARES_ANY)
        v = r and _in_millions(r["metric"], _num(r["value"]))
        if v:
            out["shares"], out["src"]["shares"] = v, _label(r)
            out["missing"] = [m for m in out["missing"] if "share count" not in m]
    if not out.get("sales"):
        qs = [r for r in rows if REVENUE_Q.search(r.get("metric") or "") and QUARTER.search(r.get("metric") or "")
              and not NOT_TOTAL.search(re.sub(r"\bGAAP\b", "", r.get("metric") or ""))
              and _num(r.get("value")) is not None]
        qs.sort(key=lambda r: (r.get("date") or "", r["checked"]))
        if qs:
            r = qs[-1]
            v = _in_millions(r["metric"], _num(r["value"]))
            if v:
                out["sales"] = v * 4
                out["src"]["sales"] = _label(r).replace(", ", " x 4 (one quarter as a yearly run rate), ", 1)
                out["missing"] = [m for m in out["missing"] if "sales figure" not in m]
    if "not found" in out["src"].get("net_debt", "") or not out["src"].get("net_debt"):
        newest = max((r.get("date") or "" for r in rows if CASH.search(r.get("metric") or "")), default="")
        cash = [r for r in rows if r.get("date") == newest and CASH.search(r.get("metric") or "")]
        debt = [r for r in rows if r.get("date") == newest and DEBT.search(r.get("metric") or "")
                and not re.search(r"guide|capex|cash flow", r.get("metric") or "", re.I)]
        c = sum(_in_millions(r["metric"], _num(r["value"])) or 0 for r in cash)
        d_ = sum(_in_millions(r["metric"], _num(r["value"])) or 0 for r in debt)
        if cash:
            out["net_debt"] = d_ - c
            out["src"]["net_debt"] = (f"metrics.csv {newest}: debt ${d_:,.0f}m less cash and short-term investments "
                                      f"${c:,.0f}m" + ("" if all(r["checked"] for r in cash + debt) else
                                                       " (some rows not yet checked against the filing)"))


def drivers(sv: dict, overrides: dict | None = None) -> tuple[dict, dict]:
    """The full driver set and where each came from: your number > SEC > the standard default."""
    d, src = {}, {}
    for k in ("growth", "margin", "tax", "invest", "discount", "cap"):
        if overrides and overrides.get(k) is not None:
            d[k], src[k] = overrides[k], "yours"
        elif k in sv["drivers"]:
            d[k], src[k] = sv["drivers"][k]
        elif k in DEFAULTS:
            d[k], src[k] = DEFAULTS[k], "standard default"
        else:
            d[k], src[k] = None, "not found"
    return d, src


# ---------- the analysis ----------

def realistic(sv: dict, key: str) -> float:
    xs = sv["hist"].get(key) or []
    sd = statistics.pstdev(xs) if len(xs) >= 3 else 0.0
    return max(REALISTIC_MIN[key], round(sd, 3))


def analyse(pod: Path, name_dir: Path, as_of: dt.date | None = None, yours: dict | None = None) -> dict:
    sv = start_values(pod, name_dir, as_of)
    blocking = [m for m in sv["missing"] if "drivers" not in m]
    if blocking or not sv.get("price"):
        return {"ok": False, "why": "; ".join(blocking) or "no price", "sv": sv}
    d, src = drivers(sv)
    for k in ("growth", "margin"):   # a new listing: your own number from valuation.md stands in
        if d[k] is None and yours and yours.get(k) is not None:
            d[k], src[k] = yours[k], "yours (valuation.md), no SEC history"
    if d["margin"] is None:
        return {"ok": False, "sv": sv, "why": "no operating margin yet: the SEC numbers on file have no operating "
                "profit for this company. Write an Operating margin in your valuation file and this section fills in"}
    out = {"ok": True, "sv": sv, "d": d, "src": src, "price": sv["price"]}
    if d["growth"] is None:          # no growth history: start from what the price needs at 10 years of advantage
        g = solve(sv, {**d, "growth": 0.0, "cap": DEFAULTS["cap"]}, "growth")
        if "value" not in g:
            return {"ok": False, "sv": sv, "why": "no sales growth history, and " + g["why"]}
        d["growth"], src["growth"] = g["value"], "priced in at 10 years of advantage (no growth history yet)"
        out["growth_from_price"] = True
    out["cap"] = solve(sv, d, "cap")
    out["growth"] = {c: solve(sv, {**d, "cap": c}, "growth") for c in CAPS}
    out["margin"] = {c: solve(sv, {**d, "cap": c}, "margin") for c in CAPS}
    if out.get("growth_from_price"):   # these would only hand back the numbers they started from
        nogrowth = "no sales growth history on file yet, so this can't be solved separately"
        out["cap"] = {"why": nogrowth}
        out["margin"] = {c: {"why": nogrowth} for c in CAPS}
    # value triggers, at the advantage period the price implies (or 10 years if it can't be solved)
    base_cap = out["cap"].get("value", DEFAULTS["cap"])
    bd = {**d, "cap": base_cap}
    v0 = per_share(sv, bd)
    trig = []
    for k in ("growth", "margin", "invest"):
        step = realistic(sv, k)
        up, dn = per_share(sv, {**bd, k: bd[k] + step}), per_share(sv, {**bd, k: max(0.0, bd[k] - step)})
        trig.append({"key": k, "step": step, "up": up, "down": dn, "swing": abs(up - dn),
                     "from_history": len(sv["hist"].get(k) or []) >= 3})
    trig.sort(key=lambda x: -x["swing"])
    out.update({"base_cap": base_cap, "v0": v0, "triggers": trig})
    if yours:
        out["yours"] = differ(sv, d, yours)
    return out


def differ(sv: dict, market: dict, yours: dict) -> list[dict]:
    """Each of your drivers against what's priced in: the same driver solved from the price with the rest yours."""
    mine, _ = drivers(sv, yours)
    rows = []
    for k in ("growth", "margin", "cap"):
        if yours.get(k) is None or any(mine[x] is None for x in mine):
            continue
        r = solve(sv, mine, k)
        rows.append({"key": k, "yours": mine[k], "priced": r.get("value"), "why": r.get("why", "")})
    return rows


def pct(v) -> str:
    return "–" if v is None else f"{v * 100:.1f}%"


def show(k: str, v) -> str:
    if v is None:
        return "–"
    return f"{v:.1f} years" if k == "cap" else pct(v)


def reasoning(r: dict) -> list[str]:
    """Numbered steps from the price to the main conclusion, ending with the weakest link."""
    if not r.get("ok"):
        return []
    sv, d = r["sv"], r["d"]
    steps = [f"Today's price ${r['price']:,.2f} x {sv['shares']:,.0f}m shares, "
             + ("with net debt not found in the filings (taken as 0)" if "not found" in sv["src"].get("net_debt", "")
                else f"plus net debt ${sv['net_debt']:,.0f}m" if sv["net_debt"] >= 0 else f"less net cash ${-sv['net_debt']:,.0f}m")
             + f", is what the business must be worth [calc]."]
    if r.get("growth_from_price"):
        steps.append(f"Sales of ${sv['sales']:,.0f}m a year ({sv['src'].get('sales', '')}); there is no year-earlier "
                     f"figure on file, so growth is unknown. With your operating margin of {pct(d['margin'])}, "
                     f"{pct(d['tax'])} tax, {d['invest'] * 100:.0f} cents of investment per extra dollar of sales and "
                     f"money costing {pct(d['discount'])} a year, the price needs sales to grow {pct(d['growth'])} a year "
                     f"for 10 years [calc].")
    else:
        steps.append(f"Starting from the last 12 months: sales ${sv['sales']:,.0f}m growing {pct(d['growth'])}, an operating "
                     f"margin of {pct(d['margin'])}, {pct(d['tax'])} tax, and {d['invest'] * 100:.0f} cents of investment "
                     f"for each extra dollar of sales; money costs {pct(d['discount'])} a year [calc].")
    c = r["cap"]
    if "value" in c:
        steps.append(f"At those numbers the price needs about {c['value']:.1f} years in which new investment earns more "
                     f"than it costs (the years of advantage) [calc].")
    else:
        steps.append(f"Years of advantage can't be solved: {c['why']}.")
    g10 = r["growth"].get(10, {})
    if "value" in g10 and not r.get("growth_from_price"):
        steps.append(f"Put the other way: with 10 years of advantage and today's margin, the price needs sales to grow "
                     f"{pct(g10['value'])} a year [calc].")
    top = r["triggers"][0]
    steps.append(f"Weakest link: the {TRIGGER[top['key']].lower()} trigger. A realistic surprise of "
                 f"{top['step'] * 100:.0f} points ({'its own past swing' if top['from_history'] else 'a standard size, little history'}) "
                 f"moves the value between ${min(top['up'], top['down']):,.2f} and ${max(top['up'], top['down']):,.2f} a "
                 f"share, more than the other triggers; the starting values that are defaults, not SEC numbers, are "
                 f"{', '.join(LABEL[k].lower() for k, s in r['src'].items() if s == 'standard default') or 'none'} [calc].")
    return steps


def html_block(pod: Path, name_dir: Path, as_of: dt.date | None = None, yours: dict | None = None) -> str:
    import dashboard
    r = analyse(pod, name_dir, as_of, yours)
    head = (f"<div class='subpanel pie'><div class='small'><b>What today's price assumes</b> <span class='muted'>"
            f"(price-implied expectations: the model run backwards from the price; Python only)</span></div>")
    if not r.get("ok"):
        return head + f"<p class='small muted'>Can't work this out yet: {e(r['why'])}.</p></div>"
    c = r["cap"]
    capv = f"{c['value']:.1f} years" if "value" in c else "–"
    g10, m10 = r["growth"][10], r["margin"][10]
    tiles = (f"<div class='vtiles'>"
             f"<div class='vtile'><div class='kicker'>Years of advantage priced in</div><div class='v'>{capv}</div>"
             f"<div class='s'>{e('at today’s growth and margin' if 'value' in c else c['why'])}</div></div>"
             f"<div class='vtile'><div class='kicker'>Sales growth priced in</div><div class='v'>"
             f"{show('growth', g10.get('value'))}</div><div class='s'>a year, for 10 years, at today's margin</div></div>"
             f"<div class='vtile'><div class='kicker'>Margin priced in</div><div class='v'>{show('margin', m10.get('value'))}"
             f"</div><div class='s'>for 10 years, at today's growth</div></div>"
             f"<div class='vtile'><div class='kicker'>Trigger to research first</div><div class='v'>"
             f"{e(TRIGGER[r['triggers'][0]['key']])}</div><div class='s'>moves the value most for a realistic surprise"
             f"</div></div></div>")
    steps = "".join(f"<li>{dashboard.inline(s, True)}</li>" for s in reasoning(r))
    grid = ("<table class='tbl small'><tr><th>Years of advantage</th>" + "".join(f"<th>{c_}</th>" for c_ in CAPS) +
            "</tr><tr><td>Sales growth the price needs (today's margin)</td>" +
            "".join(f"<td class='num'>{show('growth', r['growth'][c_].get('value'))}</td>" for c_ in CAPS) +
            "</tr><tr><td>Margin the price needs (today's growth)</td>" +
            "".join(f"<td class='num'>{show('margin', r['margin'][c_].get('value'))}</td>" for c_ in CAPS) + "</tr></table>")
    trs = "".join(f"<tr><td>{e(TRIGGER[t['key']])}</td><td class='num'>±{t['step'] * 100:.0f} pts</td>"
                  f"<td class='num'>${min(t['up'], t['down']):,.2f} to ${max(t['up'], t['down']):,.2f}</td>"
                  f"<td class='small muted'>{'its own past swing' if t['from_history'] else 'standard size'}</td></tr>"
                  for t in r["triggers"])
    trig = (f"<table class='tbl small'><tr><th>Value trigger</th><th>Realistic surprise</th><th>Value a share</th>"
            f"<th>Size from</th></tr>{trs}</table>")
    diff = ""
    if r.get("yours"):
        rows = "".join(f"<tr><td>{e(LABEL[x['key']])}</td><td class='num'>{show(x['key'], x['priced'])}</td>"
                       f"<td class='num'><b>{show(x['key'], x['yours'])}</b></td><td class='small'>"
                       f"{e(x['why']) if x['priced'] is None else e(_gap_words(x))}</td></tr>" for x in r["yours"])
        diff = (f"<div class='small' style='margin-top:8px'><b>Where you differ from what's priced in</b> "
                f"<span class='muted'>(each line: that driver solved from the price, with your other numbers)</span>"
                f"</div><table class='tbl small'><tr><th>Driver</th><th>Priced in</th><th>Yours</th><th></th></tr>"
                f"{rows}</table>")
    srcs = "; ".join(f"{LABEL[k].lower()}: {v}" for k, v in r["src"].items())
    cr = ""
    try:
        import credit
        cs = credit.summary(pod, name_dir.name.upper(), as_of)
        if cs.get("flags"):
            cr = (f"<div class='small' style='margin-top:6px'><b>Credit:</b> {cs['flags']} stress flag"
                  f"{'s' if cs['flags'] > 1 else ''} (see Credit below). This box takes the debt off at face value; "
                  f"if lenders must be refinanced on worse terms, the price needs more than it shows here.</div>")
    except Exception:
        cr = ""
    return (head + cr + tiles + f"<ol class='small reasoning'>{steps}</ol>{diff}{grid}{trig}"
            f"<div class='small muted'>Starting values: {e(srcs)}. Price: {e(r['sv']['src'].get('price', ''))}."
            + "".join(f" {lab}: {e(r['sv']['src'][k])}." for k, lab in (("shares", "Shares"), ("sales", "Sales"),
                                                                       ("net_debt", "Net debt"))
                      if r['sv']['src'].get(k, "").startswith("metrics.csv"))
            + "</div></div>")


def _gap_words(x: dict) -> str:
    g = x["yours"] - x["priced"]
    unit = " years" if x["key"] == "cap" else " points"
    size = abs(g) if x["key"] == "cap" else abs(g) * 100
    if size < (0.5 if x["key"] == "cap" else 0.5):
        return "about what's priced in"
    return f"you expect {'more' if g > 0 else 'less'} than the price needs, by {size:.1f}{unit}"


def markdown(r: dict, ticker: str) -> str:
    """For agent bundles: the mechanical PIE result, plainly."""
    if not r.get("ok"):
        return f"# What the price assumes: {ticker}\n\nNot worked out: {r['why']}.\n"
    lines = [f"# What the price assumes: {ticker} (mechanical, tools/pie.py)", ""]
    lines += [f"{i}. {s}" for i, s in enumerate(reasoning(r), 1)]
    lines += ["", "| Years of advantage | " + " | ".join(str(c) for c in CAPS) + " |", "|---" * 4 + "|",
              "| Sales growth needed | " + " | ".join(show("growth", r["growth"][c].get("value")) for c in CAPS) + " |",
              "| Margin needed | " + " | ".join(show("margin", r["margin"][c].get("value")) for c in CAPS) + " |", ""]
    lines += [f"- Trigger {TRIGGER[t['key']]}: ±{t['step'] * 100:.0f} pts moves value ${min(t['up'], t['down']):,.2f} to "
              f"${max(t['up'], t['down']):,.2f}" for t in r["triggers"]]
    for x in r.get("yours") or []:
        lines.append(f"- {LABEL[x['key']]}: priced in {show(x['key'], x['priced'])}, Zain's {show(x['key'], x['yours'])}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    nd = Path(a.name_dir) if Path(a.name_dir).is_absolute() else pod / a.name_dir
    import valuation
    r = analyse(pod, nd, yours=valuation.yours(nd))
    print(markdown(r, nd.name.upper()))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
