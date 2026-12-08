"""Industry comps, read through what each price assumes. Plain Python, no AI, no trading.

A normal comps table lines up multiples (EV/sales, P/E) and calls the low one cheap. That misses why multiples
differ: a company growing twice as fast should trade higher. So this table does three things:

    1. The usual numbers, from SEC XBRL (last four quarters) and today's prices: sales growth, gross and operating
       margin, EV/sales, EV/gross profit, free cash flow yield, P/E. Where you dropped a Bloomberg or Capital IQ
       consensus export into a peer's folder, EV / next year's consensus sales too (licensed: stays on your Mac).
    2. The peer line: across the peers, how much more EV/sales the market pays for each extra point of growth
       (a straight line through the peers, on the log of EV/sales). It gives the multiple a company "should" have at
       its own growth, the price that multiple means, and how well the line fits (R², 0 to 1). With fewer than 4
       peers there is no line: the table says so.
    3. What each price assumes (tools/pie.py): the years of advantage the price needs at the company's own growth
       and margin, and the sales growth it needs over 10 years. Two companies on the same multiple can need very
       different futures; that is where a comps table hides the real bet.

Peers: the `Peers:` line in your valuation file (names/T/valuation.md). Without one, the table suggests peers from
your supply-chain map's Peers lines and your theme files, and says so. Peers you don't follow are fetched by the
idea finder's universe (prices daily, SEC numbers weekly).

Usage:
    python3 tools/comps.py names/CBRS
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
MIN_PEERS = 4


# ---------- who the peers are ----------

def peers(pod: Path, ticker: str) -> tuple[list[str], str]:
    """(peers, where they came from). Yours first; otherwise suggested from your map and themes."""
    import valuation
    t = ticker.upper()
    p = valuation.load(pod / "names" / t)
    if p and p["peers"]:
        return [x for x in p["peers"] if x != t], "your valuation file"
    out: list[str] = []
    try:
        import supply_map
        m = supply_map.load(pod)
        out += [lk.other for lk in supply_map.links(m, t) if lk.relation == "peer" and lk.other not in out]
    except Exception:
        pass
    try:
        import themes
        for _, th in themes.load(pod):
            if t in th["tickers"]:
                out += [x for x in th["tickers"] if x != t and x not in out]
    except Exception:
        pass
    return out, "suggested from your supply-chain map and themes (write a Peers: line to choose)"


def all_peer_tickers(pod: Path) -> list[str]:
    """Every ticker named on a Peers: line, for the idea finder's universe fetch."""
    import valuation
    out: list[str] = []
    for f in sorted((pod / "names").glob("*/" + valuation.FILE)) if (pod / "names").exists() else []:
        p = valuation.load(f.parent)
        out += [x for x in (p or {}).get("peers", []) if x not in out]
    return out


# ---------- one row per company ----------

def _forward_sales(pod: Path, t: str, as_of: dt.date) -> tuple[float | None, str]:
    nd = pod / "names" / t
    if not nd.is_dir():
        return None, ""
    try:
        import models
        import variant_table as vt
        files = models.consensus_files(nd, as_of)
        if not files:
            return None, ""
        cons = models.parse(files[-1][1])
        best = None
        for (metric, per), (v, _) in cons.items():
            if metric in (vt.norm_metric("revenue"), vt.norm_metric("sales"), vt.norm_metric("revenue $m")) \
                    and per.startswith("FY") and per[2:].isdigit() and int(per[2:]) > as_of.year:
                if best is None or int(per[2:]) < best[0]:
                    best = (int(per[2:]), v)
        if best is None:
            return None, ""
        return best[1], f"{files[-1][1].name} FY{best[0]} (licensed: private)"
    except Exception:
        return None, ""


def row(pod: Path, t: str, as_of: dt.date) -> dict:
    import idea_screens
    import pie
    import valuation
    nd = pod / "names" / t
    price, psrc, _ = valuation._price(pod, t, as_of)
    facts, fsrc = valuation.facts_for(pod, t)
    r = {"ticker": t, "price": price, "src": fsrc or "no SEC numbers yet", "price_src": psrc}
    if not facts or not price:
        r["why"] = "no SEC numbers yet" if not facts else "no price yet"
        return r
    f = idea_screens.fundamentals(facts, price) or {}
    if not f.get("mcap") or not f.get("rev_ttm"):
        r["why"] = "needs four quarters of sales and a share count"
        return r
    import themes
    nd_raw = themes.net_debt(facts)
    ev = f["mcap"] + (nd_raw or 0.0)
    gp = None
    if f.get("gm") is not None:
        gp = f["rev_ttm"] * f["gm"] / 100
    r.update({"mcap": f["mcap"] / 1e6, "ev": ev / 1e6, "net_debt_known": nd_raw is not None,
              "sales": f["rev_ttm"] / 1e6, "growth": f.get("rev_yoy"), "gm": f.get("gm"), "om": f.get("om"),
              "ev_sales": ev / f["rev_ttm"], "ev_gp": (ev / gp) if gp and gp > 0 else None,
              "fcf_yield": f.get("fcf_yield"), "pe": f.get("pe")})
    fwd, fwd_src = _forward_sales(pod, t, as_of)
    if fwd and fwd > 0:
        # consensus exports are usually in $m; SEC numbers are in $
        fwd_m = fwd if fwd < r["sales"] * 50 else fwd / 1e6
        r["ev_fwd_sales"], r["fwd_src"] = r["ev"] / fwd_m, fwd_src
    # what the price assumes, on the company's own SEC numbers
    sv = {"price": price, "shares": f["shares"] / 1e6, "net_debt": (nd_raw or 0.0) / 1e6, "sales": f["rev_ttm"] / 1e6,
          "src": {}, "missing": [], "drivers": {}, "hist": pie.history(facts)}
    if f.get("rev_yoy") is not None:
        sv["drivers"]["growth"] = (f["rev_yoy"] / 100, fsrc)
    if f.get("om") is not None:
        rev = idea_screens._q(facts, idea_screens.REVENUE)
        op = idea_screens._q(facts, ["OperatingIncomeLoss"])
        if len(op) >= 4 and len(rev) >= 4:
            sv["drivers"]["margin"] = (sum(v for _, v, _ in op[-4:]) / sum(v for _, v, _ in rev[-4:]), fsrc)
    d, _ = pie.drivers(sv)
    if d["growth"] is not None and d["margin"] is not None:
        c = pie.solve(sv, d, "cap")
        g = pie.solve(sv, {**d, "cap": 10}, "growth")
        r["cap"], r["cap_why"] = c.get("value"), c.get("why", "")
        r["g10"] = g.get("value")
    r["in_book"] = nd.is_dir()
    s = _credit(facts)
    r["leverage"] = s.get("leverage")
    return r


def _credit(facts: dict) -> dict:
    try:
        import credit
        return credit.stack(facts)
    except Exception:
        return {}


# ---------- the peer line ----------

def fit(rows: list[dict]) -> dict | None:
    """Least squares of log(EV/sales) on sales growth (in points). None if too few usable peers."""
    pts = [(x["growth"], math.log(x["ev_sales"])) for x in rows
           if x.get("growth") is not None and x.get("ev_sales") and x["ev_sales"] > 0]
    if len(pts) < MIN_PEERS:
        return None
    n = len(pts)
    mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    if sxx == 0:
        return None
    b = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
    a = my - b * mx
    ss_tot = sum((p[1] - my) ** 2 for p in pts)
    ss_res = sum((p[1] - (a + b * p[0])) ** 2 for p in pts)
    return {"a": a, "b": b, "n": n, "r2": 1 - ss_res / ss_tot if ss_tot else 0.0}


def line_multiple(f: dict, growth: float) -> float:
    return math.exp(f["a"] + f["b"] * growth)


def build(pod: Path, ticker: str, as_of: dt.date | None = None) -> dict:
    as_of = as_of or dt.date.today()
    t = ticker.upper()
    ps, where = peers(pod, t)
    me = row(pod, t, as_of)
    rows = [row(pod, p, as_of) for p in ps]
    usable = [x for x in rows if "why" not in x]
    f = fit(usable)
    out = {"ticker": t, "me": me, "rows": rows, "where": where, "fit": f, "as_of": as_of}
    if f and "why" not in me and me.get("growth") is not None:
        m = line_multiple(f, me["growth"])
        ev_line = m * me["sales"]
        per_share = (ev_line - (me["ev"] - me["mcap"])) / (me["mcap"] / me["price"])
        out["line"] = {"multiple": m, "price": per_share, "vs": per_share / me["price"] - 1}
    return out


def _fmt(v, kind="x"):
    if v is None:
        return "–"
    if kind == "x":
        return f"{v:.1f}x"
    if kind == "pct":
        return f"{v:+.0f}%"
    if kind == "pctu":
        return f"{v:.0f}%"
    if kind == "yrs":
        return f"{v:.1f}"
    if kind == "g":
        return f"{v * 100:.0f}%"
    return str(v)


def reasoning(c: dict) -> list[str]:
    me, f = c["me"], c["fit"]
    if "why" in me:
        return []
    usable = [x for x in c["rows"] if "why" not in x]
    steps = [f"{me['ticker']} trades at {_fmt(me['ev_sales'])} the last 12 months' sales, with sales growing "
             f"{_fmt(me['growth'], 'pct')} on a year ago [calc]."]
    if usable:
        med = sorted(x["ev_sales"] for x in usable)[len(usable) // 2]
        steps.append(f"The {len(usable)} peers with numbers trade at a median {_fmt(med)} [calc].")
    if f and c.get("line"):
        steps.append(f"Across those peers the market pays about {(math.exp(f['b'] * 10) - 1) * 100:.0f}% more EV/sales "
                     f"for each 10 extra points of growth (R² {f['r2']:.2f}); at {me['ticker']}'s growth the line gives "
                     f"{_fmt(c['line']['multiple'])}, or ${c['line']['price']:,.2f} a share against ${me['price']:,.2f} "
                     f"today [calc].")
    else:
        steps.append(f"With fewer than {MIN_PEERS} peers that have SEC numbers there is no peer line; add peers or wait "
                     "for the weekly SEC fetch.")
    if me.get("cap") is not None:
        steps.append(f"The price itself needs about {me['cap']:.1f} years of advantage at today's growth and margin "
                     f"(see the peers' column for theirs) [calc].")
    weak = ("Weakest link: the line uses last year's growth; a peer whose growth is about to turn sits in the wrong "
            "place, and a low R² means growth explains little of the gap in multiples")
    steps.append(weak + (f" (here {f['r2']:.2f})." if f else "."))
    return steps


def html_block(pod: Path, ticker: str, as_of: dt.date | None = None) -> str:
    import dashboard
    c = build(pod, ticker, as_of)
    head = (f"<div class='subpanel comps'><div class='small'><b>Against peers</b> <span class='muted'>"
            f"(peers: {e(c['where'])})</span></div>")
    if not c["rows"]:
        return head + ("<p class='small muted'>No peers yet. Write a <b>Peers:</b> line in your valuation file "
                       "(for example Peers: AAA, BBB, CCC, DDD) and the table fills in.</p></div>")
    have_fwd = any(x.get("ev_fwd_sales") for x in [c["me"]] + c["rows"])

    def tr(x, mine=False):
        if "why" in x:
            return (f"<tr><td>{e(x['ticker'])}</td><td colspan='11' class='small muted'>{e(x['why'])}</td></tr>")
        line = ""
        if c["fit"] and x.get("growth") is not None:
            lm = line_multiple(c["fit"], x["growth"])
            line = f"{(x['ev_sales'] / lm - 1) * 100:+.0f}%"
        cap = _fmt(x.get("cap"), "yrs") if x.get("cap") is not None else "–"
        return (f"<tr{' class=mine' if mine else ''}><td>{'<b>' if mine else ''}{e(x['ticker'])}"
                f"{'</b>' if mine else ''}</td><td class='num'>{_fmt(x['growth'], 'pct')}</td>"
                f"<td class='num'>{_fmt(x['gm'], 'pctu')}</td><td class='num'>{_fmt(x['om'], 'pctu')}</td>"
                f"<td class='num'>{_fmt(x['ev_sales'])}</td><td class='num'>{_fmt(x['ev_gp'])}</td>"
                + (f"<td class='num'>{_fmt(x.get('ev_fwd_sales'))}</td>" if have_fwd else "") +
                f"<td class='num'>{_fmt(x['fcf_yield'], 'pctu') if x.get('fcf_yield') is not None else '–'}</td>"
                f"<td class='num'>{_fmt(x.get('leverage'))}</td>"
                f"<td class='num'>{line or '–'}</td><td class='num'>{cap}</td>"
                f"<td class='num'>{_fmt(x.get('g10'), 'g')}</td></tr>")
    th = ("<tr><th>Company</th><th>Sales growth</th><th>Gross margin</th><th>Op. margin</th><th>EV/sales</th>"
          "<th>EV/gross profit</th>" + ("<th>EV/next year's consensus sales</th>" if have_fwd else "") +
          "<th>FCF yield</th><th title='Net debt / EBITDA: years of cash profit the debt equals'>Net debt/EBITDA</th>"
          "<th title='EV/sales against what the peer line gives at its growth'>vs peer line</th>"
          "<th title='Years of advantage the price needs at its own growth and margin'>Years priced in</th>"
          "<th title='Sales growth a year the price needs over 10 years at its own margin'>Growth priced in</th></tr>")
    rows = tr(c["me"], True) + "".join(tr(x) for x in c["rows"])
    steps = "".join(f"<li>{dashboard.inline(s, True)}</li>" for s in reasoning(c))
    note = ("<div class='small muted'>From SEC filings (last four quarters) and today's closes; EV = market value plus "
            "net debt. 'vs peer line' above 0 = dearer than its growth explains. Years and growth priced in come from "
            "the same model as the box above." + (" Consensus columns are licensed data and stay on your Mac." if have_fwd
                                                  else "") + "</div>")
    return head + f"<table class='tbl small'>{th}{rows}</table><ol class='small reasoning'>{steps}</ol>{note}</div>"


def markdown(c: dict) -> str:
    lines = [f"# Comps for {c['ticker']} (mechanical, tools/comps.py; peers: {c['where']})", "",
             "| Company | Growth | Op margin | EV/sales | Years priced in | Growth priced in (10y) |", "|---|---|---|---|---|---|"]
    for x in [c["me"]] + c["rows"]:
        if "why" in x:
            lines.append(f"| {x['ticker']} | {x['why']} | | | | |")
        else:
            lines.append(f"| {x['ticker']} | {_fmt(x['growth'], 'pct')} | {_fmt(x['om'], 'pctu')} | {_fmt(x['ev_sales'])} "
                         f"| {_fmt(x.get('cap'), 'yrs')} | {_fmt(x.get('g10'), 'g')} |")
    lines += [""] + [f"{i}. {s}" for i, s in enumerate(reasoning(c), 1)]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    print(markdown(build(Path(a.pod), Path(a.name_dir).name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
