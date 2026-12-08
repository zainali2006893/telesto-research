"""Competition inside each of your themes: who is taking share, who has pricing power, who is adding capacity (and
with whose money), and whether the prices of all the competitors together add up. Plain Python, no AI, no trading.

Zain (2026-12-08): modelling industry competition is immensely important. A theme file (desk/themes/*.md) already
names the companies that compete for the same money; this reads them as one industry.

For each theme, from SEC XBRL (by calendar quarter, so different fiscal years line up) and today's prices:
    1. Share of the group's sales: each company's slice now and a year earlier, and the change in points.
       Taiwan-listed names report in another currency, so they show growth only, not share.
    2. Pricing power: gross margin now against a year earlier, next to sales growth.
           sales up, margin up      pricing power (customers pay more and buy more)
           sales up, margin down    buying share with price
           sales down, margin up    holding price, losing volume
           sales down, margin down  losing on both
    3. Capacity: capital spending over the last 12 months against the 12 before, for the group and per company, set
       against sales growth. Spending growing much faster than sales across a group is how gluts start. A company
       building with borrowed money (net debt over 3 years of cash profit and capex over 20% of sales) is flagged.
    4. Do the implied numbers add up? Each company's price implies a level of sales (tools/pie.py: the growth the
       price needs at today's margin over N years). Add them up and set the total against the market size you
       write in the theme (a line like `Market size: $400bn by 2030`). If the prices together need more than the
       whole market, some of them must be wrong.
    5. Winners and losers: the two companies doing best and worst on share, margin and growth together, each with
       numbered reasoning ending with the weakest link. Losers are short candidates to research (house rule 11),
       never a trade.

Usage:
    python3 tools/competition.py build      # every theme -> data/competition/digest.md (also in daily.sh)
    python3 tools/competition.py show       # print it
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
GLUT_GAP = 20.0          # capex growth this many points above sales growth across the group = capacity flag
BORROWED = (3.0, 0.20)   # net debt / EBITDA above, capex / sales above


def _filed_ok(filed: str, as_of: dt.date) -> bool:
    try:
        return dt.date.fromisoformat(filed[:10]) <= as_of
    except ValueError:
        return True


def by_cal_quarter(facts: dict, concepts: list[str], as_of: dt.date) -> dict[str, float]:
    import xbrl
    return {xbrl.cal_quarter(s, en): v for s, en, v, _, f in xbrl.quarterly(facts, concepts) if _filed_ok(f, as_of)}


def _sum(q: dict[str, float], keys: list[str]) -> float | None:
    return sum(q[k] for k in keys) if all(k in q for k in keys) else None


def _prev_year(qk: str) -> str:
    return f"{int(qk[:4]) - 1}{qk[4:]}"


def company(pod: Path, t: str, as_of: dt.date) -> dict:
    import idea_screens
    import valuation
    out = {"ticker": t}
    if t.startswith("TW:"):
        out["tw"] = True
        return out
    facts, src = valuation.facts_for(pod, t)
    if not facts:
        out["why"] = "no SEC numbers yet"
        return out
    out["src"] = src
    out["sales_q"] = by_cal_quarter(facts, idea_screens.REVENUE, as_of)
    gp = by_cal_quarter(facts, ["GrossProfit"], as_of)
    cost = by_cal_quarter(facts, idea_screens.COST, as_of)
    for k, v in out["sales_q"].items():
        if k not in gp and k in cost:
            gp[k] = v - cost[k]
    out["gp_q"] = gp
    out["capex_q"] = {k: abs(v) for k, v in by_cal_quarter(facts, ["PaymentsToAcquirePropertyPlantAndEquipment"],
                                                           as_of).items()}
    try:
        import credit
        out["leverage"] = credit.stack(facts).get("leverage")
    except Exception:
        out["leverage"] = None
    price, _, _ = valuation._price(pod, t, as_of)
    out["price"] = price
    out["facts"] = facts
    return out


def _last4(q: dict[str, float]) -> list[str]:
    ks = sorted(q)
    return ks[-4:] if len(ks) >= 4 else []


def metrics(c: dict) -> dict:
    """Last-12-month sales, growth, gross margin now and a year ago, capex and its growth for one company."""
    q = c.get("sales_q") or {}
    ks = _last4(q)
    if not ks:
        return {}
    prev = [_prev_year(k) for k in ks]
    s_now, s_prev = _sum(q, ks), _sum(q, prev)
    gp = c.get("gp_q") or {}
    g_now, g_prev = _sum(gp, ks), _sum(gp, prev)
    cx = c.get("capex_q") or {}
    cx_now, cx_prev = _sum(cx, ks), _sum(cx, prev)
    m = {"quarters": ks, "sales": s_now, "sales_prev": s_prev,
         "growth": (s_now / s_prev - 1) * 100 if s_prev else None,
         "gm": g_now / s_now * 100 if g_now is not None and s_now else None,
         "gm_prev": g_prev / s_prev * 100 if g_prev is not None and s_prev else None,
         "capex": cx_now, "capex_prev": cx_prev,
         "capex_growth": (cx_now / cx_prev - 1) * 100 if cx_now is not None and cx_prev else None}
    m["gm_change"] = (m["gm"] - m["gm_prev"]) if m["gm"] is not None and m["gm_prev"] is not None else None
    m["capex_sales"] = (cx_now / s_now) if cx_now is not None and s_now else None
    return m


def pricing_word(m: dict) -> str:
    if m.get("growth") is None or m.get("gm_change") is None:
        return "not enough history"
    up, better = m["growth"] > 0, m["gm_change"] > 0.5
    worse = m["gm_change"] < -0.5
    if up and better:
        return "pricing power"
    if up and worse:
        return "buying share with price"
    if not up and better:
        return "holding price, losing volume"
    if not up and worse:
        return "losing on both"
    return "margin flat"


def market_size(text: str) -> dict | None:
    m = re.search(r"(?im)^market size\s*:\s*\$?\s*([\d.,]+)\s*(tn|trillion|bn|billion|b|m|million)?"
                  r"(?:\s*(?:by|in)\s*(\d{4}))?(.*)$", text or "")
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "bn").lower()
    mult = {"tn": 1e12, "trillion": 1e12, "bn": 1e9, "billion": 1e9, "b": 1e9, "m": 1e6, "million": 1e6}[unit]
    return {"value": v * mult, "year": int(m.group(3)) if m.group(3) else None, "note": m.group(4).strip(" |-–"),
            "raw": m.group(0).strip()}


def implied_sales(pod: Path, c: dict, years: int, as_of: dt.date) -> dict:
    """Sales in `years` that today's price needs, at the company's own margin (pie.solve on growth, CAP = years)."""
    import pie
    import valuation
    nd = pod / "names" / c["ticker"]
    facts = c.get("facts") or {}
    if not facts or not c.get("price"):
        return {}
    import idea_screens
    f = idea_screens.fundamentals(facts, c["price"]) or {}
    if not f.get("shares") or not f.get("rev_ttm"):
        return {}
    import themes
    nd_raw = themes.net_debt(facts)
    sv = {"price": c["price"], "shares": f["shares"] / 1e6, "net_debt": (nd_raw or 0) / 1e6, "sales": f["rev_ttm"] / 1e6,
          "src": {}, "missing": [], "drivers": {}, "hist": {}}
    if f.get("rev_yoy") is not None:
        sv["drivers"]["growth"] = (f["rev_yoy"] / 100, "")
    op = idea_screens._q(facts, ["OperatingIncomeLoss"])
    if len(op) >= 4:
        sv["drivers"]["margin"] = (sum(v for _, v, _ in op[-4:]) / f["rev_ttm"], "")
    yours = valuation.yours(nd) if nd.is_dir() else None
    d, _ = pie.drivers(sv, {k: v for k, v in (yours or {}).items() if k in ("tax", "invest", "discount")})
    if d.get("margin") is None or d.get("growth") is None:
        return {}
    r = pie.solve(sv, {**d, "cap": years}, "growth")
    if "value" not in r:
        return {"why": r["why"]}
    return {"growth": r["value"], "sales": sv["sales"] * (1 + r["value"]) ** years * 1e6, "now": sv["sales"] * 1e6}


def analyse(pod: Path, theme_path: Path, as_of: dt.date | None = None) -> dict:
    import themes
    as_of = as_of or dt.date.today()
    text = theme_path.read_text(encoding="utf-8", errors="replace")
    th = themes.parse(text)
    cs = [company(pod, t, as_of) for t in th["tickers"]]
    for c in cs:
        c["m"] = metrics(c) if "sales_q" in c else {}
    usable = [c for c in cs if c["m"]]
    out = {"title": th["title"] or theme_path.stem, "key": theme_path.stem, "companies": cs, "as_of": as_of}
    # share: on the quarters every usable company reports
    if len(usable) >= 2:
        common = set.intersection(*[set(c["sales_q"]) for c in usable])
        ks = sorted(common)
        if len(ks) >= 8:
            now, before = ks[-4:], ks[-8:-4]
            tot_now = sum(_sum(c["sales_q"], now) for c in usable)
            tot_before = sum(_sum(c["sales_q"], before) for c in usable)
            for c in usable:
                c["share"] = _sum(c["sales_q"], now) / tot_now * 100
                c["share_prev"] = _sum(c["sales_q"], before) / tot_before * 100
                c["share_change"] = c["share"] - c["share_prev"]
            out["share_quarters"] = (now[0], now[-1])
            out["group_growth"] = (tot_now / tot_before - 1) * 100
    # capacity across the group
    with_cx = [c for c in usable if c["m"].get("capex") is not None and c["m"].get("capex_prev")]
    if len(with_cx) >= 2:
        cx_now = sum(c["m"]["capex"] for c in with_cx)
        cx_prev = sum(c["m"]["capex_prev"] for c in with_cx)
        s_now = sum(c["m"]["sales"] for c in with_cx)
        s_prev = sum(c["m"]["sales_prev"] for c in with_cx if c["m"]["sales_prev"])
        out["capacity"] = {"capex_growth": (cx_now / cx_prev - 1) * 100, "sales_growth": (s_now / s_prev - 1) * 100
                           if s_prev else None, "n": len(with_cx)}
    for c in usable:
        m = c["m"]
        c["pricing"] = pricing_word(m)
        lev = c.get("leverage")
        c["borrowed_build"] = bool(lev is not None and lev > BORROWED[0] and (m.get("capex_sales") or 0) > BORROWED[1])
    # do the implied numbers add up?
    ms = market_size(text)
    years = (ms["year"] - as_of.year) if ms and ms.get("year") and ms["year"] > as_of.year else 10
    imp = []
    for c in usable:
        x = implied_sales(pod, c, years, as_of)
        if x.get("sales"):
            imp.append({"ticker": c["ticker"], **x})
    out["implied"] = {"years": years, "rows": imp, "market": ms,
                      "total": sum(x["sales"] for x in imp) if imp else None,
                      "total_now": sum(x["now"] for x in imp) if imp else None}
    out["ranked"] = rank(usable)
    return out


def rank(usable: list[dict]) -> list[dict]:
    gs = [c["m"]["growth"] for c in usable if c["m"].get("growth") is not None]
    med = statistics.median(gs) if gs else 0.0
    for c in usable:
        m = c["m"]
        c["score"] = ((c.get("share_change") or 0.0) + (m.get("gm_change") or 0.0) / 2
                      + ((m.get("growth") or med) - med) / 10)
    return sorted(usable, key=lambda c: -c["score"])


def _money(v: float) -> str:
    for size, unit in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if abs(v) >= size:
            return f"${v / size:,.1f}{unit}"
    return f"${v:,.0f}"


def _p(v, signed=True) -> str:
    return "–" if v is None else (f"{v:+.1f}" if signed else f"{v:.1f}")


def why(c: dict, med: float | None, winner: bool) -> list[str]:
    m = c["m"]
    steps = []
    if c.get("share_change") is not None:
        steps.append(f"{c['ticker']} has {c['share']:.1f}% of the group's sales over the last four quarters, "
                     f"{_p(c['share_change'])} points on a year earlier [calc].")
    if m.get("growth") is not None:
        steps.append(f"Sales grew {_p(m['growth'])}% against a group median of {_p(med)}% [calc].")
    if m.get("gm_change") is not None:
        steps.append(f"Gross margin is {m['gm']:.1f}% ({_p(m['gm_change'])} points on a year earlier): "
                     f"{c['pricing']} [calc].")
    if c.get("borrowed_build"):
        steps.append(f"It is adding capacity with borrowed money: capex is {m['capex_sales'] * 100:.0f}% of sales and "
                     f"net debt is {c['leverage']:.1f} years of cash profit [calc].")
    steps.append("Weakest link: " + ("one good year of share can come from a single large order; check whether the "
                                     "customer list widened." if winner else
                                     "a company losing share on purpose (dropping low-margin work) can look like a "
                                     "loser here; check whether its margin rose as share fell."))
    return steps


def html_block(pod: Path, theme_path: Path, as_of: dt.date | None = None) -> str:
    import dashboard
    r = analyse(pod, theme_path, as_of)
    usable = [c for c in r["companies"] if c.get("m")]
    head = ("<div class='subpanel compete'><div class='small'><b>Competition</b> <span class='muted'>(share, pricing "
            "power, capacity and whether the prices add up; SEC numbers by calendar quarter; Python only)</span></div>")
    if len(usable) < 2:
        return head + ("<p class='small muted'>Needs two or more companies in this theme with a year of SEC sales "
                       "(they arrive with the weekly fetch).</p></div>")
    rows = []
    for c in r["companies"]:
        m = c.get("m") or {}
        if not m:
            reason = "Taiwan-listed: growth only, from monthly sales" if c.get("tw") else c.get("why", "no numbers")
            rows.append(f"<tr><td>{e(c['ticker'])}</td><td colspan='7' class='small muted'>{e(reason)}</td></tr>")
            continue
        flag = " <span class='pill'>building on debt</span>" if c.get("borrowed_build") else ""
        rows.append(f"<tr><td><b>{e(c['ticker'])}</b>{flag}</td><td class='num'>{_p(c.get('share'), False)}%</td>"
                    f"<td class='num'>{_p(c.get('share_change'))}</td><td class='num'>{_p(m.get('growth'))}%</td>"
                    f"<td class='num'>{_p(m.get('gm'), False)}%</td><td class='num'>{_p(m.get('gm_change'))}</td>"
                    f"<td>{e(c.get('pricing', ''))}</td>"
                    f"<td class='num'>{_p(m.get('capex_growth'))}%</td></tr>")
    table = ("<table class='tbl small'><tr><th>Company</th><th>Share of group sales</th><th>Change (pts)</th>"
             "<th>Sales growth</th><th>Gross margin</th><th>Change (pts)</th><th>Reading</th><th>Capex growth</th></tr>"
             + "".join(rows) + "</table>")
    sq = r.get("share_quarters")
    note = (f"<div class='small muted'>Share = last four calendar quarters ({e(sq[0])} to {e(sq[1])}) against the four "
            f"before, among the companies above only.</div>" if sq else "")
    cap = ""
    if r.get("capacity") and r["capacity"].get("sales_growth") is not None:
        k = r["capacity"]
        gap = k["capex_growth"] - k["sales_growth"]
        word = ("Capital spending is growing much faster than sales across the group: if it keeps up, capacity can "
                "outrun demand and pricing gets harder." if gap > GLUT_GAP else
                "Capital spending and sales are growing at a similar pace." if abs(gap) <= GLUT_GAP else
                "Sales are growing faster than capital spending: capacity is getting tighter.")
        cap = (f"<div class='small'><b>Capacity:</b> group capex {_p(k['capex_growth'])}% against sales "
               f"{_p(k['sales_growth'])}% over a year ({k['n']} companies). {e(word)}</div>")
    imp = r["implied"]
    add = ""
    if imp["rows"]:
        tot, now = imp["total"], imp["total_now"]
        ms = imp["market"]
        line = (f"Today's prices need these {len(imp['rows'])} companies to sell {_money(tot)} a year in "
                f"{imp['years']} years, {tot / now:.1f}x the {_money(now)} of sales they make today (each at its own margin, "
                f"with {imp['years']} years of advantage) [calc].")
        if ms:
            share = tot / ms["value"] * 100
            verdict = ("more than the whole market you wrote: some of these prices must be wrong" if share > 100 else
                       f"{share:.0f}% of the market you wrote")
            line += f" Against your market size ({e(ms['raw'])}) that is {verdict} [calc]."
        else:
            line += " Write a line like <code>Market size: $400bn by 2030</code> in the theme to test it against the market."
        each = ", ".join(f"{x['ticker']} {x['growth'] * 100:.0f}%/yr" for x in imp["rows"])
        add = (f"<div class='small'><b>Do the implied numbers add up?</b> {dashboard.inline(line, True)} "
               f"<span class='muted'>Growth each price needs: {e(each)}.</span></div>")
    gs = [c["m"]["growth"] for c in usable if c["m"].get("growth") is not None]
    med = statistics.median(gs) if gs else None
    wl = ""
    ranked = r["ranked"]
    k = min(2, len(ranked) // 2)   # never show the same company as both winner and loser
    if len(ranked) >= 3:
        def card(c, winner):
            return (f"<div class='flag'><b>{e(c['ticker'])}</b> <span class='muted small'>"
                    f"{'winning' if winner else 'losing'}</span><ol class='small reasoning'>"
                    + "".join(f"<li>{dashboard.inline(s, True)}</li>" for s in why(c, med, winner)) + "</ol></div>")
        wl = ("<div class='small' style='margin-top:6px'><b>Who is winning and who is losing</b> <span class='muted'>"
              "(losers are short candidates to research, never a trade)</span></div>"
              + "".join(card(c, True) for c in ranked[:k]) + "".join(card(c, False) for c in ranked[-k:][::-1]))
    return head + table + note + cap + add + wl + "</div>"


def company_line(pod: Path, ticker: str, as_of: dt.date | None = None) -> str:
    """One line per theme the company sits in: its share change and pricing reading."""
    import themes
    out = []
    for p, th in themes.load(pod):
        if ticker.upper() not in th["tickers"]:
            continue
        try:
            r = analyse(pod, p, as_of)
        except Exception:
            continue
        c = next((x for x in r["companies"] if x["ticker"] == ticker.upper() and x.get("m")), None)
        if not c:
            continue
        bits = []
        if c.get("share_change") is not None:
            bits.append(f"{c['share']:.1f}% of the group's sales ({_p(c['share_change'])} pts on a year)")
        bits.append(c.get("pricing", ""))
        if c.get("borrowed_build"):
            bits.append("building capacity on debt")
        out.append(f"<div class='small'><b>Competition in {e(r['title'])}:</b> {e('; '.join(b for b in bits if b))}. "
                   f"<a href='#theme-{e(p.stem)}' onclick=\"goTheme && goTheme('{e(p.stem)}')\">See the theme</a></div>")
    return "".join(out)


def markdown(r: dict) -> str:
    lines = [f"## {r['title']}"]
    for c in r["companies"]:
        m = c.get("m") or {}
        if m:
            lines.append(f"- {c['ticker']}: share {_p(c.get('share'), False)}% ({_p(c.get('share_change'))} pts), sales "
                         f"{_p(m.get('growth'))}%, gross margin {_p(m.get('gm'), False)}% ({_p(m.get('gm_change'))} pts), "
                         f"{c.get('pricing', '')}" + ("; building capacity on debt" if c.get("borrowed_build") else ""))
    imp = r["implied"]
    if imp["rows"]:
        lines.append(f"- Prices together need {_money(imp['total'])} of sales in {imp['years']} years vs "
                     f"{_money(imp['total_now'])} now" + (f"; your market size: {imp['market']['raw']}"
                                                                if imp["market"] else ""))
    return "\n".join(lines) + "\n"


def build(pod: Path = POD, as_of: dt.date | None = None) -> Path:
    import themes
    as_of = as_of or dt.date.today()
    parts = [f"# Competition digest {as_of} (mechanical, tools/competition.py: leads, never a source)", ""]
    for p, _ in themes.load(pod):
        try:
            parts.append(markdown(analyse(pod, p, as_of)))
        except Exception as ex:   # one bad theme never stops the rest
            parts.append(f"## {p.stem}\n- could not be read: {ex}\n")
    out = pod / "data" / "competition" / "digest.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "show"])
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    p = build(Path(a.pod))
    if a.cmd == "show":
        print(p.read_text(encoding="utf-8"))
    else:
        print(f"Saved {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
