"""Credit: what a company owes, when it is due, whether it can pay, and what the share price says about it.
Plain Python, no AI, no trading.

Zain (2026-12-08): for any company with debt, what's going on with the credit is mandatory. And the equity is a
claim that sits behind the lenders, so the share price itself carries a view on the credit.

What it shows (everything from SEC XBRL, the company's own filings in raw/, daily closes and FRED):
    1. The debt stack: borrowings, leases and cash, and when the debt falls due (the maturity table companies tag
       in their 10-K).
    2. Can it pay: net debt to EBITDA (operating profit plus depreciation: how many years of cash profit the debt
       equals), interest cover (operating profit / interest: how many times profit pays the interest bill), and
       free cash flow plus cash against the next 24 months of maturities.
    3. New borrowing: debt raised in the last 12 months (cash-flow statement) and new prospectuses (424B) or
       8-Ks that report a new obligation (Item 2.03) in raw/.
    4. Lines worth reading: sentences from the newest 10-K/10-Q that mention covenants, default, collateral,
       going concern and the like (plus any words in the sector pack's "credit_terms" list), quoted word for word.
    5. The share price as a view on credit (the Merton model): equity works like a call option on the whole
       business, with the debt as the price lenders must be paid first. From the market value of the shares, how
       much they swing (volatility of daily closes over a year) and the debt, the model backs out the value of the
       business, how much it swings, and the distance to default: how many normal-sized swings the business is
       from being worth less than its debt. It also gives the extra yield over government bonds (the spread) a
       lender would need at that risk, which can be set against what junk and investment-grade bonds pay in
       the market (FRED BAMLH0A0HYM2 and BAMLC0A0CM).
    6. Stress flags, each with numbered reasoning ending with the weakest link.

Bond prices: no free automatic feed is wired in. FINRA's public bond lookup shows trades by bond; nothing here
fetches it.

Usage:
    python3 tools/credit.py names/NBIS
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

DEBT_LT = ["LongTermDebtNoncurrent", "LongTermDebt", "ConvertibleNotesPayable", "SeniorNotes"]
DEBT_ST = ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"]
LEASE = ["FinanceLeaseLiability", "FinanceLeaseLiabilityNoncurrent", "OperatingLeaseLiability"]
CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]
INTEREST = ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestPaidNet"]
RAISED = ["ProceedsFromIssuanceOfLongTermDebt", "ProceedsFromIssuanceOfDebt", "ProceedsFromConvertibleDebt",
          "ProceedsFromIssuanceOfSeniorLongTermDebt"]
MATURITY = [("next 12 months", "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"),
            ("year 2", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo"),
            ("year 3", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree"),
            ("year 4", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFour"),
            ("year 5", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFive"),
            ("after year 5", "LongTermDebtMaturitiesRepaymentsOfPrincipalAfterYearFive")]
STRESS_WORDS = ["covenant", "event of default", "going concern", "substantial doubt", "acceleration", "collateral",
                "secured by", "minimum liquidity", "springing", "waiver", "forbearance", "refinanc"]
RISK_FREE_DEFAULT = 0.04
FLAGS = {"leverage": 4.0, "cover": 2.0, "dd": 2.0}


# ---------- numbers from SEC XBRL ----------

def _latest(facts: dict, concepts: list[str]) -> tuple[float | None, str, dt.date | None]:
    import xbrl
    pts = xbrl.instants(facts, concepts)
    return (pts[-1][1], pts[-1][2], pts[-1][0]) if pts else (None, "", None)


def _sum_at(facts: dict, concepts: list[str], day: dt.date | None) -> float:
    """Sum of different concepts reported for the same date (current + non-current debt)."""
    import xbrl
    if day is None:
        return 0.0
    seen, total = set(), 0.0
    for c in concepts:
        for d, v, concept in xbrl.instants(facts, [c]):
            if d == day and concept not in seen:
                seen.add(concept)
                total += v
    return total


def _ttm(facts: dict, concepts: list[str]) -> float | None:
    import idea_screens
    q = idea_screens._q(facts, concepts)
    return sum(abs(v) for _, v, _ in q[-4:]) if len(q) >= 4 else None


def stack(facts: dict) -> dict:
    import idea_screens
    out: dict = {}
    _, _, day = _latest(facts, DEBT_LT + DEBT_ST)
    st = (_sum_at(facts, ["LongTermDebtCurrent"], day) or _sum_at(facts, ["DebtCurrent"], day)) \
        + _sum_at(facts, ["ShortTermBorrowings"], day)
    lt = _sum_at(facts, ["LongTermDebtNoncurrent"], day)
    if not lt:
        # LongTermDebt is the total including the part due within a year; take that part out
        lt = max(_sum_at(facts, ["LongTermDebt"], day) - _sum_at(facts, ["LongTermDebtCurrent"], day), 0.0)
        lt = lt or _sum_at(facts, ["ConvertibleNotesPayable", "SeniorNotes"], day)
    lease_v, _, lday = _latest(facts, LEASE)
    cash, _, cday = _latest(facts, CASH)
    out.update({"as_of": day, "long": lt / 1e6, "short": st / 1e6, "debt": (lt + st) / 1e6,
                "leases": (lease_v or 0) / 1e6, "cash": (cash or 0) / 1e6, "cash_day": cday})
    out["net_debt"] = out["debt"] - out["cash"]
    mats = []
    for label, c in MATURITY:
        v, _, d = _latest(facts, [c])
        if v is not None:
            mats.append((label, v / 1e6, d))
    out["maturities"] = mats
    q_op = idea_screens._q(facts, ["OperatingIncomeLoss"])
    op = sum(v for _, v, _ in q_op[-4:]) if len(q_op) >= 4 else None
    import pie
    da = _ttm(facts, pie.DA)
    interest = _ttm(facts, INTEREST)
    cfo = idea_screens._q(facts, ["NetCashProvidedByUsedInOperatingActivities"])
    capex = _ttm(facts, ["PaymentsToAcquirePropertyPlantAndEquipment"])
    fcf = (sum(v for _, v, _ in cfo[-4:]) - (capex or 0)) if len(cfo) >= 4 else None
    raised = _ttm(facts, RAISED)
    out.update({"ebit": op / 1e6 if op is not None else None,
                "ebitda": (op + (da or 0)) / 1e6 if op is not None else None, "da_known": da is not None,
                "interest": interest / 1e6 if interest else None, "fcf": fcf / 1e6 if fcf is not None else None,
                "raised": raised / 1e6 if raised else None})
    out["leverage"] = (out["net_debt"] / out["ebitda"]) if out["ebitda"] and out["ebitda"] > 0 else None
    out["cover"] = (out["ebit"] / out["interest"]) if out["interest"] and out["ebit"] is not None else None
    due24 = sum(v for label, v, _ in mats if label in ("next 12 months", "year 2"))
    out["due24"] = due24 if mats else None
    return out


# ---------- the share price as a view on credit (Merton) ----------

def _n(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def equity_vol(closes: list[float]) -> float | None:
    """Yearly volatility from up to 252 daily closes (log returns)."""
    xs = closes[-253:]
    rets = [math.log(b / a) for a, b in zip(xs, xs[1:]) if a > 0 and b > 0]
    if len(rets) < 60:
        return None
    return statistics.pstdev(rets) * math.sqrt(252)


def merton(equity: float, sigma_e: float, debt_point: float, r: float = RISK_FREE_DEFAULT, t: float = 1.0) -> dict:
    """Solve E = V N(d1) - D e^-rT N(d2) and sigma_E E = N(d1) sigma_V V for V and sigma_V.
    Returns asset value, asset volatility, distance to default, the risk-neutral chance of default within T and
    the spread a lender would need. Money in any one unit."""
    if equity <= 0 or debt_point <= 0 or sigma_e <= 0:
        raise ValueError("needs equity, debt and volatility above 0")
    v, sv = equity + debt_point, sigma_e * equity / (equity + debt_point)
    for _ in range(500):
        d1 = (math.log(v / debt_point) + (r + sv * sv / 2) * t) / (sv * math.sqrt(t))
        d2 = d1 - sv * math.sqrt(t)
        # Newton step on V for the first equation, then update sigma_V from the second
        f = v * _n(d1) - debt_point * math.exp(-r * t) * _n(d2) - equity
        v_new = v - f / max(_n(d1), 1e-9)
        v_new = max(v_new, equity * 0.5)
        sv_new = sigma_e * equity / (max(_n(d1), 1e-9) * v_new)
        if abs(v_new - v) < 1e-9 * v and abs(sv_new - sv) < 1e-9:
            v, sv = v_new, sv_new
            break
        v, sv = v_new, min(max(sv_new, 1e-4), 5.0)
    d1 = (math.log(v / debt_point) + (r + sv * sv / 2) * t) / (sv * math.sqrt(t))
    d2 = d1 - sv * math.sqrt(t)
    dd = (math.log(v / debt_point) + (r - sv * sv / 2) * t) / (sv * math.sqrt(t))
    debt_value = v - equity
    y = -math.log(debt_value / debt_point) / t if debt_value > 0 else float("inf")
    return {"assets": v, "asset_vol": sv, "dd": dd, "pd": _n(-dd), "spread": y - r, "d1": d1, "d2": d2}


def _risk_free(pod: Path, as_of: dt.date) -> tuple[float, str]:
    import themes
    for sid in ("DGS1", "DGS2", "DGS3MO"):
        pts = themes._macro(pod, sid, as_of)
        if pts:
            return pts[-1][1] / 100, f"FRED {sid} {pts[-1][0]}"
    return RISK_FREE_DEFAULT, "standard 4% (no Treasury yield on file)"


def market_spreads(pod: Path, as_of: dt.date) -> dict:
    import themes
    out = {}
    for key, sid in (("hy", "BAMLH0A0HYM2"), ("ig", "BAMLC0A0CM")):
        pts = themes._macro(pod, sid, as_of)
        if pts:
            back = [p for p in pts if (pts[-1][0] - p[0]).days >= 28]
            out[key] = {"now": pts[-1][1], "day": pts[-1][0], "month_ago": back[-1][1] if back else None, "sid": sid}
    return out


# ---------- lines worth reading in the filings ----------

def terms(pod: Path, ticker: str) -> list[str]:
    import sector_pack
    out = list(STRESS_WORDS)
    try:
        for name in ["core", sector_pack.sector_of(ticker, pod)]:
            if name:
                out += [w.lower() for w in sector_pack.read_pack(name, pod).get("credit_terms", []) if w.lower() not in out]
    except (Exception, SystemExit):
        pass
    return out


def newest_report(name_dir: Path, as_of: dt.date | None = None) -> Path | None:
    raw = name_dir / "raw"
    if not raw.exists():
        return None
    best = None
    for p in raw.rglob("*"):
        if p.is_file() and re.search(r"_SEC_(10Q|10K|20F|40F)", p.name.upper()):
            try:
                day = dt.date.fromisoformat(p.relative_to(raw).parts[0])
            except ValueError:
                continue
            if as_of and day > as_of:
                continue
            if best is None or (day, p.name) > best[0]:
                best = ((day, p.name), p)
    return best[1] if best else None


def lines_worth_reading(pod: Path, name_dir: Path, as_of: dt.date | None = None, limit: int = 8) -> list[dict]:
    from rawtext import UnreadableFile, read_text
    p = newest_report(name_dir, as_of)
    if p is None:
        return []
    try:
        text = read_text(p)
    except (UnreadableFile, OSError):
        return []
    words = terms(pod, name_dir.name)
    out, seen = [], set()
    for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)):
        low = s.lower()
        hit = next((w for w in words if w in low), None)
        if hit and 30 <= len(s) <= 600 and s not in seen:
            seen.add(s)
            out.append({"term": hit, "quote": s.strip(), "src": p.name})
            if len(out) >= limit:
                break
    return out


def new_borrowing_files(name_dir: Path, as_of: dt.date, days: int = 365) -> list[str]:
    raw = name_dir / "raw"
    out = []
    if not raw.exists():
        return out
    from rawtext import UnreadableFile, read_text
    for p in sorted(raw.rglob("*")):
        if not p.is_file():
            continue
        try:
            day = dt.date.fromisoformat(p.relative_to(raw).parts[0])
        except ValueError:
            continue
        if not (0 <= (as_of - day).days <= days):
            continue
        up = p.name.upper()
        if "_SEC_424B" in up:
            out.append(f"{day} prospectus {p.name}")
        elif "_SEC_8K" in up:
            try:
                if re.search(r"item\s*2\.03", read_text(p), re.I):
                    out.append(f"{day} 8-K reporting a new obligation (Item 2.03) {p.name}")
            except (UnreadableFile, OSError):
                pass
    return out


# ---------- putting it together ----------

def analyse(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> dict:
    """Same answer while its inputs are unchanged (memo_cache): the app asks for it twice per company per redraw."""
    import memo_cache
    as_of = as_of or dt.date.today()
    t = name_dir.name.upper()
    files = [pod / "data" / "ledger" / "xbrl" / f"{t}.json", pod / "data" / "universe" / "xbrl" / f"{t}.json",
             pod / "data" / "prices" / f"{t}.csv", pod / "data" / "universe" / "prices" / f"{t}.csv",
             name_dir / "valuation.md", name_dir / "metrics.csv", pod / "watchlist.csv"]
    files += [pod / "data" / "macro" / f"{s}.csv" for s in ("DGS1", "DGS2", "DGS3MO", "BAMLH0A0HYM2", "BAMLC0A0CM")]
    files += sorted((pod / "sectors").glob("*/*")) if (pod / "sectors").exists() else []
    dirs = [pod / "data" / "sec" / "xbrl" / t, name_dir / "raw"]
    return memo_cache.cached(("credit", str(pod), str(name_dir), as_of), memo_cache.signature(files, dirs),
                             lambda: _analyse(pod, name_dir, as_of))


def _analyse(pod: Path, name_dir: Path, as_of: dt.date) -> dict:
    import valuation
    t = name_dir.name.upper()
    facts, fsrc = valuation.facts_for(pod, t)
    out = {"ticker": t, "src": fsrc, "as_of": as_of}
    if not facts:
        return {**out, "ok": False, "why": "no SEC numbers yet (run the collector's XBRL step)"}
    s = stack(facts)
    out.update({"ok": True, "s": s})
    if s["debt"] <= 0 and s["leases"] <= 0:
        out["no_debt"] = True
    import themes
    px, psrc = themes._prices(pod, t, as_of)
    b = valuation.base(pod, name_dir, as_of)
    out["price_src"] = psrc
    if px and b.get("shares") and s["debt"] > 0:
        vol = equity_vol([c for _, c in px])
        mcap = px[-1][1] * b["shares"]
        r, rsrc = _risk_free(pod, as_of)
        dp = s["short"] + 0.5 * s["long"] if s["short"] + 0.5 * s["long"] > 0 else s["debt"]
        if vol:
            try:
                out["merton"] = {**merton(mcap, vol, dp, r), "equity": mcap, "vol": vol, "debt_point": dp, "r": r,
                                 "r_src": rsrc}
            except (ValueError, OverflowError, ZeroDivisionError) as ex:
                out["merton_why"] = str(ex)
        else:
            out["merton_why"] = "needs about three months of daily closes for the volatility"
    out["market"] = market_spreads(pod, as_of)
    out["lines"] = lines_worth_reading(pod, name_dir, as_of)
    out["new_files"] = new_borrowing_files(name_dir, as_of)
    out["flags"] = flags(out)
    return out


def flags(r: dict) -> list[dict]:
    s, out = r["s"], []
    if s.get("leverage") is not None and s["leverage"] > FLAGS["leverage"]:
        out.append({"title": f"Debt is {s['leverage']:.1f} years of cash profit", "steps": [
            f"Net debt ${s['net_debt']:,.0f}m against EBITDA of ${s['ebitda']:,.0f}m over the last 12 months [calc].",
            f"Above {FLAGS['leverage']:.0f}x most lenders treat a company as highly indebted [calc].",
            "Weakest link: a company growing fast can grow into its debt; next year's EBITDA matters more than last year's."]})
    if s.get("cover") is not None and s["cover"] < FLAGS["cover"]:
        out.append({"title": f"Operating profit covers interest {s['cover']:.1f} times", "steps": [
            f"Operating profit ${s['ebit']:,.0f}m against interest of ${s['interest']:,.0f}m over 12 months [calc].",
            f"Below {FLAGS['cover']:.0f}x a small fall in profit leaves interest unpaid from earnings [calc].",
            "Weakest link: some interest may be capitalised into assets and not show in the expense line."]})
    if s.get("due24") and s["due24"] > s["cash"] + max(s.get("fcf") or 0, 0):
        out.append({"title": "More debt falls due in 24 months than cash and cash flow cover", "steps": [
            f"${s['due24']:,.0f}m is due in the next two years (the company's own maturity table) [calc].",
            f"Cash is {_m(s['cash'])} and free cash flow over 12 months {_m(s['fcf'] or 0)} [calc].",
            "So it must refinance or raise money, on whatever terms the market offers then [calc].",
            "Weakest link: undrawn credit lines don't show in these numbers and may cover the gap."]})
    m = r.get("merton")
    if m and m["dd"] < FLAGS["dd"]:
        out.append({"title": f"The share price puts the business {m['dd']:.1f} swings from its debt", "steps": [
            f"Shares worth ${m['equity']:,.0f}m swinging {m['vol'] * 100:.0f}% a year, with ${m['debt_point']:,.0f}m "
            f"of debt due soon (short-term plus half of long-term), imply a business worth ${m['assets']:,.0f}m [calc].",
            f"That value swings about {m['asset_vol'] * 100:.0f}% a year, so it is {m['dd']:.1f} normal-sized swings "
            f"from being worth less than the debt [calc].",
            "Weakest link: the model takes one year and one debt figure; covenants or a maturity wall can bite sooner."]})
    if any(x["term"] in ("going concern", "substantial doubt") for x in r.get("lines") or []):
        out.append({"title": "The filing raises doubt about the company carrying on", "steps": [
            "The newest report mentions going concern or substantial doubt (quoted below) [calc].",
            "Auditors and managers write this when they can't show the bills will be paid for the next 12 months.",
            "Weakest link: the sentence may describe a risk that was resolved; read the quote in full."]})
    if r.get("ok") and s.get("raised") and s["raised"] > max(s["debt"] * 0.25, 1):
        out.append({"title": f"Borrowed ${s['raised']:,.0f}m in the last 12 months", "steps": [
            f"Debt raised over four quarters is ${s['raised']:,.0f}m against ${s['debt']:,.0f}m outstanding [calc].",
            "New debt at this pace means the business is funding itself through lenders [calc].",
            "Weakest link: some of it may refinance older debt rather than add to it."]})
    return out


def _m(v) -> str:
    return "–" if v is None else (f"-${-v:,.0f}m" if v < 0 else f"${v:,.0f}m")


def reasoning(r: dict) -> list[str]:
    if not r.get("ok") or r.get("no_debt"):
        return []
    s, steps = r["s"], []
    steps.append(f"It owes {_m(s['debt'])} ({_m(s['short'])} due within a year) and holds {_m(s['cash'])} cash, so net "
                 f"debt is {_m(s['net_debt'])}" + (f"; leases add {_m(s['leases'])}" if s["leases"] else "") + " [calc].")
    if s.get("leverage") is not None or s.get("cover") is not None:
        bits = []
        if s.get("leverage") is not None:
            bits.append(f"net debt is {s['leverage']:.1f} years of EBITDA")
        if s.get("cover") is not None:
            bits.append(f"operating profit covers interest {s['cover']:.1f} times")
        steps.append("Over the last 12 months " + " and ".join(bits) + " [calc].")
    m = r.get("merton")
    if m:
        steps.append(f"Read as a call option on the business, today's share price implies a business worth "
                     f"${m['assets']:,.0f}m that swings {m['asset_vol'] * 100:.0f}% a year: {m['dd']:.1f} swings from "
                     f"its debt, and a lender would need about "
                     + (f"{m['spread'] * 1e4:,.0f} basis points (hundredths of a percent)" if m["spread"] * 1e4 >= 1
                        else "nothing")
                     + " over government bonds for that risk [calc].")
        mk = r.get("market") or {}
        if mk.get("hy"):
            word = "more" if m["spread"] * 100 > mk["hy"]["now"] else "less"
            steps.append(f"Junk bonds on average pay {mk['hy']['now'] * 100:,.0f} basis points "
                         f"[macro: BAMLH0A0HYM2 {mk['hy']['day']}], so the share price treats this company as "
                         f"{word} risky than the average junk borrower [calc].")
    steps.append("Weakest link: these numbers are as of the last filing; a new loan or bond since then isn't in them, "
                 "and the Merton model reads risk from the share price's swings, which also move for reasons that "
                 "have nothing to do with credit.")
    return steps


def html_block(pod: Path, name_dir: Path, as_of: dt.date | None = None) -> str:
    import dashboard
    r = analyse(pod, name_dir, as_of)
    head = ("<div class='subpanel credit'><div class='small'><b>Credit</b> <span class='muted'>(what it owes, when, "
            "whether it can pay, and what the share price says about it; Python only)</span></div>")
    if not r.get("ok"):
        return head + f"<p class='small muted'>{e(r['why'])}.</p></div>"
    if r.get("no_debt"):
        return head + "<p class='small muted'>No borrowings in the latest SEC filing.</p></div>"
    s, m = r["s"], r.get("merton")
    lev = "–" if s["leverage"] is None else f"{s['leverage']:.1f}x"
    cov = "–" if s["cover"] is None else f"{s['cover']:.1f}x"
    dd = "–" if not m else f"{m['dd']:.1f}"
    dd_note = "swings, from the share price" if m else e(r.get("merton_why", "needs prices"))
    tiles = (f"<div class='vtiles'>"
             f"<div class='vtile'><div class='kicker'>Net debt</div><div class='v'>{_m(s['net_debt'])}</div>"
             f"<div class='s'>debt {_m(s['debt'])}, cash {_m(s['cash'])}</div></div>"
             f"<div class='vtile'><div class='kicker'>Debt / EBITDA</div><div class='v'>{lev}</div>"
             f"<div class='s'>years of cash profit</div></div>"
             f"<div class='vtile'><div class='kicker'>Interest cover</div><div class='v'>{cov}</div>"
             f"<div class='s'>operating profit / interest</div></div>"
             f"<div class='vtile'><div class='kicker'>Distance to default</div><div class='v'>{dd}</div>"
             f"<div class='s'>{dd_note}</div></div></div>")
    flags_html = "".join(f"<div class='flag'><b>{e(f['title'])}</b><ol class='small reasoning'>"
                         + "".join(f"<li>{dashboard.inline(x, True)}</li>" for x in f["steps"]) + "</ol></div>"
                         for f in r["flags"])
    steps = "".join(f"<li>{dashboard.inline(x, True)}</li>" for x in reasoning(r))
    mats = ""
    if s["maturities"]:
        mats = ("<table class='tbl small'><tr><th>Falls due</th>" + "".join(f"<th>{e(lbl)}</th>" for lbl, _, _ in s["maturities"])
                + "</tr><tr><td>Debt $m</td>" + "".join(f"<td class='num'>{v:,.0f}</td>" for _, v, _ in s["maturities"])
                + "</tr></table>")
    lines = ""
    if r["lines"]:
        lines = ("<details class='small'><summary><b>Lines worth reading</b> (newest report, word for word)</summary><ul>"
                 + "".join(f"<li>“{e(x['quote'])}” {dashboard.inline('[src: ' + x['src'] + ']', True)}</li>"
                           for x in r["lines"]) + "</ul></details>")
    new = ""
    if r["new_files"] or s.get("raised"):
        new = ("<div class='small'><b>New borrowing:</b> "
               + (f"{_m(s['raised'])} raised over 12 months. " if s.get("raised") else "")
               + e("; ".join(r["new_files"])) + "</div>")
    mk = r.get("market") or {}
    mkt = ""
    if mk:
        bits = []
        for k, name in (("hy", "Junk bonds"), ("ig", "Investment-grade bonds")):
            if k in mk:
                x = mk[k]
                ch = f", {(x['now'] - x['month_ago']) * 100:+.0f} bp on a month" if x.get("month_ago") is not None else ""
                bits.append(f"{name} pay {x['now'] * 100:,.0f} bp over government bonds{ch} ({x['sid']} {x['day']})")
        mkt = "<div class='small muted'>Market: " + e("; ".join(bits)) + ".</div>"
    return (head + tiles + f"<ol class='small reasoning'>{steps}</ol>{flags_html}{mats}{new}{lines}{mkt}"
            f"<div class='small muted'>From {e(r['src'])} (as of {e(str(s['as_of'] or ''))}); bond prices aren't fetched "
            f"(no free feed).</div></div>")


def summary(pod: Path, t: str, as_of: dt.date | None = None) -> dict:
    """Small credit numbers for other tools (comps, competition): leverage, cover, distance to default."""
    nd = pod / "names" / t
    try:
        r = analyse(pod, nd, as_of)
    except Exception:
        return {}
    if not r.get("ok"):
        return {}
    m = r.get("merton") or {}
    return {"leverage": r["s"].get("leverage"), "cover": r["s"].get("cover"), "dd": m.get("dd"),
            "net_debt": r["s"]["net_debt"], "flags": len(r["flags"])}


def markdown(r: dict) -> str:
    if not r.get("ok"):
        return f"# Credit: {r['ticker']}\n\n{r['why']}.\n"
    if r.get("no_debt"):
        return f"# Credit: {r['ticker']}\n\nNo borrowings in the latest SEC filing.\n"
    lines = [f"# Credit: {r['ticker']} (mechanical, tools/credit.py)", ""]
    lines += [f"{i}. {x}" for i, x in enumerate(reasoning(r), 1)]
    for f in r["flags"]:
        lines += ["", f"## Flag: {f['title']}"] + [f"{i}. {x}" for i, x in enumerate(f["steps"], 1)]
    if r["lines"]:
        lines += ["", "## Lines worth reading"] + [f"- \"{x['quote']}\" [src: {x['src']}]" for x in r["lines"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    nd = Path(a.name_dir) if Path(a.name_dir).is_absolute() else pod / a.name_dir
    print(markdown(analyse(pod, nd)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
