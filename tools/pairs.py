"""Pairs as one position: one combined profit or loss, one market exposure figure and one set of loss lines.
Plain Python, no AI, no trading.

A pair is any rules sheet with "Pair other leg" filled in (Style: pair). The two legs are read from the two
sheets (Direction or Status says which is long and which is short). For each leg the pod uses the entry
price in your rules sheet, or Alpaca's average cost if you hold it and haven't written one.

    combined return = (long weight x long return + short weight x short return) / (long weight + short weight)
    where a short leg's return is the fall in its price since entry. With no weights, each leg counts the same.

The pair's loser lines are the house defaults (review at 10%, exit at 20%, from the long leg's Risk line if it
sets others), measured on the combined return. The Monitor then checks the pair as one position: a rally that
lifts both legs no longer trips a false stop on the short leg while the pair as a whole is fine. Kill rules on
each sheet still fire as before.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import positions as pos  # noqa: E402
import rules_sheet as rs  # noqa: E402

REVIEW, EXIT = 10.0, 20.0


def _sheet(pod: Path, t: str) -> rs.Sheet | None:
    p = pod / "names" / t / "rules_sheet.md"
    return rs.parse(p) if p.exists() else None


def _side(sheet: rs.Sheet | None, held: dict | None) -> str:
    if sheet:
        d = (sheet.get("direction") or "").lower()
        st = (sheet.get("status") or "").lower()
        if d in ("long", "short"):
            return d
        if st in ("long", "short"):
            return st
    if held:
        return (held.get("side") or "long").lower()
    return ""


def find(pod: Path, as_of: dt.date | None = None) -> list[tuple[str, str]]:
    """[(long leg, short leg)] from rules sheets that name a pair leg. Each pair once."""
    out, seen = [], set()
    _, held = pos.load_latest(pod, as_of or dt.date.today())
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")):
        s = rs.parse(sp)
        other = (s.get("pair other leg") or "").strip().upper().split()[0] if s.get("pair other leg") else ""
        if not other or other in ("-", "NONE"):
            continue
        a = s.ticker.upper()
        key = frozenset((a, other))
        if key in seen:
            continue
        seen.add(key)
        sa = _side(s, held.get(a))
        so = _side(_sheet(pod, other), held.get(other))
        if sa == "short" or so == "long":
            out.append((other, a))
        else:
            out.append((a, other))
    return out


def _leg(pod: Path, t: str, as_of: dt.date, held: dict) -> dict:
    s = _sheet(pod, t)
    h = held.get(t) or {}
    entry = (s.number("entry price") if s else None) or pos._f(h.get("avg_entry_price"))
    px = sorted(book_risk.load_prices(pod, t, as_of).items())
    last = px[-1][1] if px else pos._f(h.get("current_price"))
    w = (s.number("position size (% of book)") if s else None) or abs(pos._f(h.get("pct_of_book")) or 0) or None
    return {"ticker": t, "entry": entry, "last": last, "weight": w, "sheet": s, "px": px}


def paper_moves(L: dict, S: dict, days=(5, 21)) -> list[tuple[int, float, float, float]]:
    """For a pair with no entry yet: how an equal-weight pair would have done over the last N trading days.
    [(days, long leg %, short leg % in the short's favour, pair %)], only where both legs have the history."""
    out = []
    for n in days:
        if len(L["px"]) > n and len(S["px"]) > n:
            lr = (L["px"][-1][1] / L["px"][-1 - n][1] - 1) * 100
            sr = (1 - S["px"][-1][1] / S["px"][-1 - n][1]) * 100
            out.append((n, lr, sr, (lr + sr) / 2))
    return out


def analyse(pod: Path, as_of: dt.date | None = None) -> list[dict]:
    """One dict per pair: legs, leg returns (in the leg's favour), combined return, net market beta, lines, state."""
    as_of = as_of or dt.date.today()
    _, held = pos.load_latest(pod, as_of)
    spy = book_risk.load_prices(pod, book_risk.MARKET, as_of)
    out = []
    for lt, st in find(pod, as_of):
        L, S = _leg(pod, lt, as_of, held), _leg(pod, st, as_of, held)
        r = {"name": f"Long {lt} / short {st}", "long": L, "short": S, "combined": None, "beta": None,
             "missing": [x["ticker"] for x in (L, S) if not (x["entry"] and x["last"])]}
        if not r["missing"]:
            L["ret"] = (L["last"] / L["entry"] - 1) * 100
            S["ret"] = (1 - S["last"] / S["entry"]) * 100        # a short gains when the price falls
            wl, ws = (L["weight"] or 1.0), (S["weight"] or 1.0)
            r["combined"] = (wl * L["ret"] + ws * S["ret"]) / (wl + ws)
            bl = book_risk.beta(*book_risk.returns(book_risk.load_prices(pod, lt, as_of), spy)) if spy else None
            bs = book_risk.beta(*book_risk.returns(book_risk.load_prices(pod, st, as_of), spy)) if spy else None
            if bl is not None and bs is not None:
                r["beta"] = (wl * bl - ws * bs) / (wl + ws)
        sheet = L["sheet"] or S["sheet"]
        r["review"] = sheet.risk_number("review line", REVIEW) if sheet else REVIEW
        r["exit"] = (sheet.risk_number("exit line", None) or sheet.risk_number("kill line", EXIT)) if sheet else EXIT
        c = r["combined"]
        r["state"] = ("no data" if c is None else "past exit line" if -c >= r["exit"] else
                      "past review line" if -c >= r["review"] else "ok")
        out.append(r)
    return out


def legs(pod: Path) -> set[str]:
    return {t for p in find(pod) for t in p}


def monitor_alerts(pod: Path, as_of: dt.date, Alert) -> tuple[set[str], list]:
    """(legs whose single-name loser lines are replaced, pair-level alerts). Only pairs with both legs priced."""
    replaced, out = set(), []
    for r in analyse(pod, as_of):
        if r["combined"] is None:
            continue
        lt, st = r["long"]["ticker"], r["short"]["ticker"]
        replaced |= {lt, st}
        loss = -r["combined"]
        if loss >= r["exit"]:
            out.append(Alert(lt, "EXIT LINE", f"the pair {r['name']} is down {loss:.1f}% combined, past the "
                             f"{r['exit']:g}% exit line (the two legs are checked as one position). Information only: "
                             "what you do is your call"))
        elif loss >= r["review"]:
            out.append(Alert(lt, "REVIEW", f"the pair {r['name']} is down {loss:.1f}% combined, past the "
                             f"{r['review']:g}% review line. Re-read the memo and write a re-underwrite in notes/"))
    return replaced, out


def render(pod: Path, as_of: dt.date) -> str:
    import html
    e = html.escape
    rows = analyse(pod, as_of)
    if not rows:
        return ""
    out = ["<h2>Pairs</h2><p class='lede small muted'>Each pair counted as one position: one combined result, one "
           "market exposure and one set of loss lines. Fill in “Pair other leg” on a rules sheet to add one.</p>"]
    for r in rows:
        L, S = r["long"], r["short"]
        if r["combined"] is None:
            no_px = [x["ticker"] for x in (L, S) if not x["last"]]
            no_entry = [x["ticker"] for x in (L, S) if not x["entry"]]
            bits = []
            for x in (L, S):
                if x["last"]:
                    when = f" on {x['px'][-1][0].isoformat()}" if x["px"] else ""
                    bits.append(f"{e(x['ticker'])} last {x['last']:,.2f}{e(when)}")
            moves = paper_moves(L, S)
            mv = "".join(f"<li>Last {n} trading days: {e(L['ticker'])} {lr:+.1f}%, {e(S['ticker'])} {sr:+.1f}% for a short "
                         f"(a fall counts as a gain), so an equal-weight pair {pr:+.1f}%</li>" for n, lr, sr, pr in moves)
            why = []
            if no_entry:
                why.append(f"no entry price yet for {', '.join(no_entry)} (write one in the rules sheet when you open it)")
            if no_px:
                why.append(f"no price file yet for {', '.join(no_px)} (the app's 15-minute refresh fetches it once the "
                           "ticker is on your watchlist)")
            out.append(f"<div class='card pairrow'><b>{e(r['name'])}</b> <span class='small muted'>Not tracked as a "
                       f"position: {e('; '.join(why))}.</span>"
                       + (f"<p class='small'>{' · '.join(bits)}</p>" if bits else "")
                       + (f"<ul class='small'>{mv}</ul>" if mv else "") + "</div>")
            continue
        c = r["combined"]
        tone = "good" if c >= 0 else ("crit" if r["state"] != "ok" else "warn")
        beta = (f"{r['beta']:+.2f}" if r["beta"] is not None else "n/a")
        pct = max(0.0, min(100.0, -c / r["exit"] * 100))
        out.append(
            f"<div class='card pairrow'><div class='row'><b>{e(r['name'])}</b><span class='{tone}' style='font:400 22px "
            f"var(--serif)'>{c:+.1f}%</span></div><p class='small'>{e(L['ticker'])} {L['ret']:+.1f}% for the long leg · "
            f"{e(S['ticker'])} {S['ret']:+.1f}% for the short leg (a fall in its price counts as a gain) · market exposure "
            f"(beta to the S&amp;P 500) {beta}</p><div class='riskbar{' hot' if r['state'] != 'ok' else ''}'><span "
            f"class='lab small muted'>Toward the {r['exit']:g}% pair exit line</span><span class='bar'><i style='width:"
            f"{pct:.0f}%'></i></span><span class='num small'>{max(0.0, -c):.1f}%</span></div></div>")
    return "".join(out)
