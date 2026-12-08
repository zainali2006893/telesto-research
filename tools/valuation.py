"""Live valuation: your assumptions in one file, a value Python works out from them, and a dated log of why it moved.
Plain Python, no AI, no trading.

Why (Zain, 2026-12-08): a valuation should move when the evidence moves, and every move should come with its
mechanism. Research found AI-made forecast numbers are mostly noise, so the AI never picks a number here. You do.
A helper may PROPOSE a change (tools/valuation_proposals.py) citing a checked fact; you approve, edit or reject it.

Your file: names/TICKER/valuation.md (yours alone: agents can't write it; you edit it in the app's side panel)

    # CBRS valuation
    Peers: NVDA, AMD, AVGO

    | Assumption | Value | Why |
    |---|---|---|
    | Sales growth a year | 35% | Backlog covers ~2 years; yield gains widen the market |
    | Years | 5 | |
    | Cash margin now | auto | |
    | Cash margin at the end | 25% | Where mature chip designers sit |
    | Discount rate | 11% | Young company, one big customer |
    | Growth after that | 3% | |
    | Exit EV/sales | | Leave blank to use "growth after that" instead |

    "Cash margin" = free cash flow (cash from operations minus capital spending) as a share of sales.
    "auto" = worked out from the company's SEC filings. A blank keeps the standard default and says so.

What Python does with it, every time (the same answer every time):
    1. Starting numbers: today's price (data/prices), diluted shares, net debt, last-12-months sales and cash margin.
       Your reverse_dcf.json wins if you filled it in; otherwise SEC XBRL facts. Each one says where it came from.
    2. Your value per share: sales grow at your rate, cash margin moves in a straight line to your end margin, then
       either grows forever at "growth after that" or is sold at your exit EV/sales; all discounted at your rate.
    3. The gap view: the same model run backwards from today's price (the reverse DCF) gives the growth the price
       already assumes. Your growth minus that = how far you are from the market, in plain growth points.
    4. The biggest lever: which one assumption moves your value most for a normal-sized change.
    5. The log (names/TICKER/models/valuation_log.csv): each time an assumption changes, one dated row with old,
       new, the value before and after, the reason and where the change came from (your edit or a proposal).

Usage:
    python3 tools/valuation.py names/CBRS            # value, gap and biggest lever
    python3 tools/valuation.py names/CBRS --record   # also log any change since last time
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reverse_dcf  # noqa: E402

POD = Path(__file__).resolve().parent.parent
FILE = "valuation.md"
LOG = "models/valuation_log.csv"
STATE = "models/valuation_state.json"
LOG_FIELDS = ["date", "assumption", "old", "new", "value_before", "value_after", "price", "price_assumes", "why",
              "source"]
e = html.escape

# key: (label shown, words that identify the row, kind, default, normal-sized change for the "biggest lever")
ASSUMPTIONS = {
    "growth": ("Sales growth a year", ("sales growth", "revenue growth", "growth a year"), "pct", None, 0.05),
    "years": ("Years", ("years",), "int", 5, None),
    "margin_now": ("Cash margin now", ("margin now", "cash margin now", "fcf margin now"), "pct", "auto", None),
    "margin_target": ("Cash margin at the end", ("margin at the end", "end margin", "margin target", "final year margin",
                                                  "margin in the final", "target margin"), "pct", None, 0.05),
    "discount": ("Discount rate", ("discount",), "pct", 0.10, 0.01),
    "terminal": ("Growth after that", ("growth after", "terminal"), "pct", 0.03, 0.01),
    "exit_multiple": ("Exit EV/sales", ("exit", "ev/sales", "ev / sales"), "x", None, 1.0),
}
ORDER = list(ASSUMPTIONS)
PLAIN = {"growth": "sales growth", "margin_target": "end cash margin", "discount": "discount rate",
         "terminal": "growth after the forecast", "exit_multiple": "exit EV/sales"}

STARTER = """# {t} valuation
Peers:

| Assumption | Value | Why |
|---|---|---|
| Sales growth a year | | |
| Years | 5 | |
| Cash margin now | auto | |
| Cash margin at the end | | |
| Discount rate | 10% | |
| Growth after that | 3% | |
| Exit EV/sales | | |

Cash margin = free cash flow (cash from operations minus capital spending) as a share of sales. "auto" = from SEC
filings. Leave Exit EV/sales blank to value the years after the forecast with "Growth after that" instead.
"""


# ---------- reading your file ----------

def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _key(label: str) -> str | None:
    low = label.lower().strip("* ")
    if not low or set(low) <= set("-: "):
        return None
    for k in ("margin_now", "margin_target", "exit_multiple", "terminal", "growth", "discount", "years"):
        if any(w in low for w in ASSUMPTIONS[k][1]):
            return k
    return None


def parse_value(raw: str, kind: str):
    """'35%' -> 0.35, '0.35' -> 0.35, '8x' -> 8.0, 'auto' -> 'auto', '' -> None. Anything unreadable -> None."""
    s = (raw or "").strip().lower().replace(",", "")
    if not s or s in ("-", "–"):
        return None
    if s == "auto":
        return "auto"
    m = re.match(r"^(-?\d+(?:\.\d+)?)\s*(%|x)?$", s)
    if not m:
        return None
    v = float(m.group(1))
    if kind == "pct":
        return v / 100 if (m.group(2) == "%" or abs(v) > 1.5) else v
    if kind == "int":
        return int(v)
    return v


def fmt(k: str, v) -> str:
    if v is None:
        return ""
    if v == "auto":
        return "auto"
    kind = ASSUMPTIONS[k][2]
    if kind == "pct":
        return f"{v * 100:.1f}%".replace(".0%", "%")
    if kind == "x":
        return f"{v:g}x"
    return str(v)


def parse(text: str) -> dict:
    """{'rows': {key: {'value', 'raw', 'why', 'label'}}, 'peers': [...], 'problems': [...]}"""
    rows, problems = {}, []
    for line in (text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        c = _cells(line)
        if len(c) < 2:
            continue
        k = _key(c[0])
        if not k or c[0].lower() == "assumption":
            continue
        kind = ASSUMPTIONS[k][2]
        v = parse_value(c[1], kind)
        if c[1].strip() and v is None:
            problems.append(f"{ASSUMPTIONS[k][0]}: can't read '{c[1].strip()}' (write it like 35%, 8x or auto)")
        if v == "auto" and k != "margin_now":
            problems.append(f"{ASSUMPTIONS[k][0]}: 'auto' only works for the cash margin now")
            v = None
        rows[k] = {"value": v, "raw": c[1].strip(), "why": c[2].strip() if len(c) > 2 else "", "label": c[0].strip()}
    m = re.search(r"(?im)^\s*peers\s*:\s*(.*)$", text or "")
    peers = [p.strip().upper() for p in re.split(r"[,\s]+", m.group(1)) if p.strip()] if m else []
    return {"rows": rows, "peers": [p for p in peers if re.match(r"^[A-Z][A-Z0-9.\-]{0,9}$", p)],
            "problems": problems}


def load(name_dir: Path) -> dict | None:
    p = name_dir / FILE
    if not p.exists():
        return None
    return parse(p.read_text(encoding="utf-8", errors="replace"))


def set_value(text: str, key: str, new: str) -> str | None:
    """Your file with one assumption's Value cell changed and everything else exactly as it was (the Why too).
    Used only when you approve or edit a proposal. None if the row isn't there."""
    out, done = [], False
    for line in text.splitlines(keepends=True):
        if not done and line.strip().startswith("|"):
            c = _cells(line)
            if len(c) >= 2 and _key(c[0]) == key and c[0].lower() != "assumption":
                parts = line.rstrip("\n").split("|")
                # parts[0] is before the first pipe; parts[1] the label; parts[2] the value
                parts[2] = f" {new} "
                line = "|".join(parts) + ("\n" if line.endswith("\n") else "")
                done = True
        out.append(line)
    return "".join(out) if done else None


# ---------- starting numbers ----------

def _price(pod: Path, t: str, as_of: dt.date) -> tuple[float | None, str, dt.date | None]:
    import themes
    px, src = themes._prices(pod, t, as_of)
    return (px[-1][1], src, px[-1][0]) if px else (None, "", None)


def facts_for(pod: Path, t: str) -> tuple[dict, str]:
    import xbrl
    f = xbrl.load(pod, t)
    if f:
        return f, f"data/sec/xbrl/{t}"
    p = pod / "data" / "universe" / "xbrl" / f"{t}.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8")), f"data/universe/xbrl/{t}.json"
        except ValueError:
            pass
    return {}, ""


def base(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> dict:
    """Today's price, shares (m), net debt ($m), sales ($m, last 12 months), cash margin now; each with its source.
    Missing pieces are None with a reason in 'missing'."""
    as_of = as_of or dt.date.today()
    t = name_dir.name.upper()
    out: dict = {"src": {}, "missing": []}
    price, psrc, pday = _price(pod, t, as_of)
    out["price"], out["src"]["price"] = price, (f"{psrc} {pday}" if price else "")
    rd = {}
    rp = name_dir / "reverse_dcf.json"
    if rp.exists():
        try:
            rd = json.loads(rp.read_text(encoding="utf-8"))
        except ValueError:
            rd = {}
    facts, fsrc = facts_for(pod, t)
    fund = {}
    if facts:
        import idea_screens
        fund = idea_screens.fundamentals(facts, price) or {}
    for k, from_rd, from_sec in (("shares", rd.get("shares"), (fund.get("shares") or 0) / 1e6 or None),
                                 ("revenue", rd.get("revenue"), (fund.get("rev_ttm") or 0) / 1e6 or None),
                                 ("margin_now", rd.get("margin_now"),
                                  (fund["fcf_ttm"] / fund["rev_ttm"]) if fund.get("fcf_ttm") is not None
                                  and fund.get("rev_ttm") else None)):
        if from_rd not in (None, ""):
            out[k], out["src"][k] = float(from_rd), f"names/{t}/reverse_dcf.json"
        elif from_sec is not None:
            out[k], out["src"][k] = float(from_sec), f"{fsrc} (SEC, last 4 quarters)" if k != "shares" else f"{fsrc} (SEC)"
        else:
            out[k] = None
    nd = None
    if rd.get("net_debt") not in (None, ""):
        nd, out["src"]["net_debt"] = float(rd["net_debt"]), f"names/{t}/reverse_dcf.json"
    elif facts:
        import themes
        raw = themes.net_debt(facts)
        if raw is not None:
            nd, out["src"]["net_debt"] = raw / 1e6, f"{fsrc} (SEC cash and debt)"
    out["net_debt"] = nd if nd is not None else 0.0
    if nd is None:
        out["src"]["net_debt"] = "not found; taken as 0"
    for k, why in (("price", "no price file in data/prices"), ("shares", "no share count (SEC or reverse DCF inputs)"),
                   ("revenue", "no sales figure (SEC or reverse DCF inputs)")):
        if not out.get(k):
            out["missing"].append(why)
    return out


# ---------- the arithmetic ----------

def _inputs(b: dict, a: dict) -> reverse_dcf.Inputs:
    return reverse_dcf.Inputs(price=b["price"] or 1.0, shares=b["shares"], net_debt=b["net_debt"], revenue=b["revenue"],
                              margin_now=a["margin_now"], margin_target=a["margin_target"], years=int(a["years"]),
                              discount=a["discount"], terminal_growth=a["terminal"])


def value_per_share(b: dict, a: dict) -> float:
    """Your value per share. With an exit EV/sales the years after the forecast are 'sold' at that multiple of
    final-year sales; otherwise they grow forever at 'growth after that'."""
    inp = _inputs(b, a)
    if a.get("exit_multiple"):
        v = reverse_dcf.dcf_value(inp, a["growth"])
        ev = v["pv_fcf"] + v["final_revenue"] * a["exit_multiple"] / (1 + inp.discount) ** inp.years
    else:
        ev = reverse_dcf.dcf_value(inp, a["growth"])["ev"]
    return reverse_dcf.per_share(inp, ev)


def effective(parsed: dict, b: dict) -> tuple[dict, list[str]]:
    """The numbers the model uses, and plain notes on every default or 'auto' it filled in."""
    a, notes = {}, []
    rows = parsed["rows"]
    for k in ORDER:
        label, _, kind, default, _ = ASSUMPTIONS[k]
        v = rows.get(k, {}).get("value")
        if v == "auto" or (k == "margin_now" and v is None):
            v = b.get("margin_now")
            if v is not None:
                notes.append(f"{label}: {fmt(k, v)} from {b['src'].get('margin_now', 'SEC')}")
        elif v is None and default not in (None, "auto"):
            v = default
            notes.append(f"{label}: blank, so the standard {fmt(k, v)} is used")
        a[k] = v
    return a, notes


def compute(pod: Path, name_dir: Path, as_of: dt.date | None = None, parsed: dict | None = None) -> dict:
    """Everything the Valuation section shows. {'ok': False, 'why': ...} when a piece is missing."""
    parsed = parsed if parsed is not None else load(name_dir)
    if parsed is None:
        return {"ok": False, "why": "no valuation file yet", "start": True}
    b = base(pod, name_dir, as_of)
    a, notes = effective(parsed, b)
    need = [ASSUMPTIONS[k][0] for k in ("growth", "margin_target") if a.get(k) is None]
    if a.get("margin_now") is None:
        need.append("Cash margin now (no SEC cash flow found; type a number)")
    out = {"ok": False, "base": b, "a": a, "notes": notes, "parsed": parsed, "problems": parsed["problems"]}
    if need or b["missing"]:
        out["why"] = "; ".join((["fill in: " + ", ".join(need)] if need else []) + b["missing"])
        return out
    if a["discount"] <= a["terminal"]:
        out["why"] = "the discount rate must be above growth after the forecast"
        return out
    vps = value_per_share(b, a)
    inp = _inputs(b, a)
    try:
        implied = reverse_dcf.implied_growth(reverse_dcf.Inputs(**{**inp.__dict__, "price": b["price"]}))
    except ValueError as ex:
        implied, out["implied_why"] = None, str(ex)
    v = reverse_dcf.dcf_value(inp, a["growth"])
    levers = []
    for k in ("growth", "margin_target", "discount", "terminal", "exit_multiple"):
        step = ASSUMPTIONS[k][4]
        if a.get(k) is None or (k == "terminal" and a.get("exit_multiple")):
            continue
        try:
            up = value_per_share(b, {**a, k: a[k] + step})
            dn = value_per_share(b, {**a, k: a[k] - step})
        except ValueError:
            continue
        levers.append({"key": k, "step": step, "up": up, "down": dn, "swing": abs(up - dn)})
    levers.sort(key=lambda x: -x["swing"])
    out.update({"ok": True, "value": vps, "price": b["price"], "upside": vps / b["price"] - 1 if b["price"] else None,
                "implied": implied, "gap": (a["growth"] - implied) if implied is not None else None,
                "final_revenue": v["final_revenue"], "terminal_share": v["terminal_share"], "levers": levers})
    return out


def step_text(k: str, step: float) -> str:
    return f"{step:g}x" if ASSUMPTIONS[k][2] == "x" else f"{step * 100:g} points"


def reasoning(r: dict) -> list[str]:
    """Numbered steps from your inputs to the gap, ending with the weakest link."""
    if not r.get("ok"):
        return []
    a, b = r["a"], r["base"]
    yrs = int(a["years"])
    lines = [f"Sales of ${b['revenue']:,.0f}m over the last 12 months growing {fmt('growth', a['growth'])} a year "
             f"reach ${r['final_revenue']:,.0f}m in {yrs} years ({r['final_revenue'] / b['revenue']:.1f}x) [calc]."]
    lines.append(f"The cash margin moves from {fmt('margin_now', a['margin_now'])} to "
                 f"{fmt('margin_target', a['margin_target'])}, and each year's cash is discounted at "
                 f"{fmt('discount', a['discount'])}; " + (
                     f"the company is then valued at {fmt('exit_multiple', a['exit_multiple'])} its final sales"
                     if a.get("exit_multiple") else
                     f"after year {yrs} cash grows {fmt('terminal', a['terminal'])} a year forever") +
                 f", giving ${r['value']:,.2f} a share against ${r['price']:,.2f} today [calc].")
    if r.get("implied") is not None:
        word = "faster than" if r["gap"] > 0.005 else "slower than" if r["gap"] < -0.005 else "about the same as"
        lines.append(f"Run backwards with the same margin and discount rate, today's price assumes "
                     f"{r['implied'] * 100:.1f}% growth a year, so your {a['growth'] * 100:.1f}% is {word} the market "
                     f"by {abs(r['gap']) * 100:.1f} points [calc].")
    if r["levers"]:
        top = r["levers"][0]
        lines.append(f"Weakest link: the {PLAIN[top['key']]}. Moving it {step_text(top['key'], top['step'])} either way "
                     f"swings the value between ${min(top['up'], top['down']):,.2f} and "
                     f"${max(top['up'], top['down']):,.2f}, more than any other input [calc].")
    return lines


# ---------- the dated log ----------

def _state(name_dir: Path) -> dict:
    p = name_dir / STATE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def log_rows(name_dir: Path) -> list[dict]:
    p = name_dir / LOG
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def record(pod: Path, name_dir: Path, source: str = "your edit", why: dict | None = None,
           now: dt.datetime | None = None, as_of: dt.date | None = None) -> list[dict]:
    """Log every assumption that changed since the last record, with the value before and after.
    'why' overrides the reason per key (a proposal's fact); otherwise the Why from your file is copied."""
    now = now or dt.datetime.now()
    parsed = load(name_dir)
    if parsed is None:
        return []
    cur = {k: parsed["rows"].get(k, {}).get("value") for k in ORDER}
    st = _state(name_dir)
    prev = st.get("values")
    r = compute(pod, name_dir, as_of or now.date(), parsed)
    value_after = r.get("value")
    if prev == cur:
        return []
    rows = []
    if prev is None:
        rows.append({"assumption": "start", "old": "", "new": "",
                     "why": "first valuation saved", "value_before": ""})
    else:
        # value before = the model with the old numbers on today's starting figures, so the change shows only
        # what your assumptions did (not what the share count or sales did)
        old_parsed = {"rows": {k: {"value": v} for k, v in prev.items()}, "peers": [], "problems": []}
        rb = compute(pod, name_dir, as_of or now.date(), old_parsed)
        for k in ORDER:
            if prev.get(k) != cur.get(k):
                rows.append({"assumption": ASSUMPTIONS[k][0], "old": fmt(k, prev.get(k)) or "blank",
                             "new": fmt(k, cur.get(k)) or "blank",
                             "why": (why or {}).get(k) or parsed["rows"].get(k, {}).get("why", ""),
                             "value_before": f"{rb['value']:.2f}" if rb.get("ok") else ""})
    p = name_dir / LOG
    p.parent.mkdir(parents=True, exist_ok=True)
    new_file = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new_file:
            w.writeheader()
        for row in rows:
            row.update({"date": now.date().isoformat(),
                        "value_after": f"{value_after:.2f}" if value_after is not None else "",
                        "price": f"{r['price']:.2f}" if r.get("price") else "",
                        "price_assumes": f"{r['implied'] * 100:.1f}%" if r.get("implied") is not None else "",
                        "source": source})
            w.writerow({k: row.get(k, "") for k in LOG_FIELDS})
    (name_dir / STATE).write_text(json.dumps({"values": cur, "when": now.isoformat(timespec="seconds")}),
                                  encoding="utf-8")
    return rows


# ---------- the Valuation section on the company page ----------

def _money(v) -> str:
    return "–" if v is None else f"${v:,.2f}"


def html_block(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> str:
    import dashboard
    rel = f"names/{name_dir.name}/{FILE}"
    r = compute(pod, name_dir, as_of)
    if r.get("start"):
        return (f"<div class='subpanel valn'><div class='small'><b>Your valuation</b></div><p class='small muted'>"
                f"Write your assumptions once (growth, end cash margin, discount rate), each with your reason. The pod "
                f"works out a value per share, shows how far you are from what today's price assumes, and logs every "
                f"change with its reason. Helpers may propose changes that cite a checked fact; nothing changes "
                f"until you approve it.</p><button class='run' onclick=\"editFile('{e(rel)}')\">"
                f"Start my valuation</button></div>")
    edit = f"<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit my assumptions</button>"
    probs = "".join(f"<div class='small' style='color:var(--bad,#b42318)'>{e(p)}</div>" for p in r.get("problems") or [])
    if not r.get("ok"):
        return (f"<div class='subpanel valn'><div class='small'><b>Your valuation</b></div>{probs}"
                f"<p class='small muted'>Can't work out a value yet: {e(r.get('why', ''))}.</p>{edit}</div>")
    gap = r.get("gap")
    up = "" if r["upside"] is None else f"{r['upside'] * 100:+.0f}% vs today"
    imp = "–" if r.get("implied") is None else f"{r['implied'] * 100:.1f}% a year"
    gaps = "" if gap is None else f"{gap * 100:+.1f} points vs the price"
    tiles = (f"<div class='vtiles'>"
             f"<div class='vtile yours'><div class='kicker'>Your value</div><div class='v'>{_money(r['value'])}</div>"
             f"<div class='s'>{up}</div></div>"
             f"<div class='vtile'><div class='kicker'>Today's price</div><div class='v'>{_money(r['price'])}</div>"
             f"<div class='s'>{e(r['base']['src'].get('price', ''))}</div></div>"
             f"<div class='vtile'><div class='kicker'>Price assumes</div><div class='v'>{imp}</div>"
             f"<div class='s'>sales growth, with your margin and discount rate</div></div>"
             f"<div class='vtile yours'><div class='kicker'>You assume</div><div class='v'>"
             f"{r['a']['growth'] * 100:.1f}% a year</div><div class='s'>{gaps}</div></div></div>")
    steps = "".join(f"<li>{dashboard.inline(s, True)}</li>" for s in reasoning(r))
    rows = r["parsed"]["rows"]
    trs = []
    for k in ORDER:
        if k == "terminal" and r["a"].get("exit_multiple"):
            continue
        row = rows.get(k, {})
        shown = fmt(k, r["a"].get(k))
        trs.append(f"<tr><td>{e(ASSUMPTIONS[k][0])}</td><td class='num'>{e(shown or '–')}</td>"
                   f"<td class='small'>{e(row.get('why', '')) or '<span class=muted>no reason written</span>'}</td></tr>")
    table = (f"<table class='tbl small'><tr><th>Assumption</th><th>Value</th><th>Your reason</th></tr>{''.join(trs)}"
             f"</table>")
    notes = "".join(f"<div class='small muted'>{e(n)}</div>" for n in r["notes"])
    srcs = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in r["base"]["src"].items() if v)
    log = log_rows(name_dir)[-8:]
    log_html = ""
    if log:
        lis = "".join(f"<tr><td>{e(x['date'])}</td><td>{e(x['assumption'])}</td><td>{e(x['old'])} → {e(x['new'])}</td>"
                      f"<td class='num'>{e(('$' + x['value_before']) if x['value_before'] else '')} → "
                      f"${e(x['value_after'])}</td><td class='small'>{e(x['why'])}</td><td class='small muted'>"
                      f"{e(x['source'])}</td></tr>" for x in reversed(log))
        log_html = (f"<details class='small' open><summary><b>How the value moved and why</b></summary>"
                    f"<table class='tbl small'><tr><th>Date</th><th>What</th><th>Change</th><th>Value</th><th>Why</th>"
                    f"<th>From</th></tr>{lis}</table></details>")
    return (f"<div class='subpanel valn'><div class='small'><b>Your valuation</b> "
            f"<span class='muted'>(Python works it out from your assumptions; nothing here is a forecast by AI)</span>"
            f"</div>{probs}{tiles}<ol class='small reasoning'>{steps}</ol>{table}{notes}"
            f"<div class='small muted'>Starting numbers: {e(srcs)}</div>{log_html}"
            f"<div style='margin-top:6px'>{edit}</div></div>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir", help="names/TICKER, or all")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.name_dir == "all":
        for nd in sorted((pod / "names").glob("*/" + FILE)):
            for row in record(pod, nd.parent) if a.record else []:
                print(f"{nd.parent.name}: logged {row['assumption']} {row['old']} -> {row['new']}")
        return 0
    nd = Path(a.name_dir)
    if not nd.is_absolute():
        nd = pod / nd
    if a.record:
        for row in record(pod, nd):
            print(f"Logged: {row['assumption']} {row['old']} -> {row['new']}")
    r = compute(pod, nd)
    if not r.get("ok"):
        print(f"No value yet: {r.get('why')}")
        return 1
    print(f"Your value ${r['value']:,.2f} a share; today ${r['price']:,.2f}.")
    for i, s in enumerate(reasoning(r), 1):
        print(f"{i}. {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
