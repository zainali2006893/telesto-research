"""Quiet risk flags for the book and watchlist. Plain Python, no AI, never a trade suggestion.

Each flag is a short headline plus its numbered reasoning, ending with the weakest link, so you can see why it
fired and how much weight it deserves.

    crowding(pod, as_of)        LONGS that mostly just follow semis (high beta and high correlation to SMH over
                                60 days) while the Street's estimates have stopped rising; SHORTS at risk of a
                                squeeze (short interest rising, failed deliveries, a print or catalyst within 14 days).
    dead_money(pod, as_of)      names held or on Long/Short whose main catalyst date passed 45+ days ago and whose
                                price has gone nowhere since (within +/-5%).
    estimate_trend(pod, as_of)  the Street's estimates moving one way while the price moves the other, from your
                                dated consensus exports (two or more).
    options_gap(pod, as_of)     before a print: the move options imply, the move you expect (your earnings card),
                                and how far the stock moved on past prints. Shown side by side; nothing is suggested.
"""
from __future__ import annotations

import datetime as dt
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import earnings  # noqa: E402
import models  # noqa: E402
import moves  # noqa: E402
import positions as pos  # noqa: E402
import rules_sheet as rs  # noqa: E402
import trackers  # noqa: E402

e = html.escape
CROWD_BETA, CROWD_CORR = 1.2, 0.8
DEAD_DAYS, DEAD_BAND = 45, 5.0
TREND_PRICE, TREND_EST = 5.0, 2.0
EVENT_DAYS = 14


def _flag(t: str, kind: str, title: str, steps: list[str]) -> dict:
    return {"ticker": t, "kind": kind, "title": title, "steps": steps}


def _book(pod: Path, as_of: dt.date) -> dict[str, str]:
    """ticker -> long/short for names you hold (Alpaca copy) or have as Long/Short in a rules sheet."""
    out = {}
    _, held = pos.load_latest(pod, as_of)
    for t, p in held.items():
        out[t.upper()] = (p.get("side") or "long").lower()
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")):
        s = rs.parse(sp)
        st = (s.get("status") or "").lower()
        if st in ("long", "short"):
            out.setdefault(s.ticker.upper(), st)
    return out


def _price_on(px: list[tuple[dt.date, float]], d: dt.date) -> float | None:
    before = [v for day, v in px if day <= d]
    return before[-1] if before else None


def estimate_change(name_dir: Path, as_of: dt.date) -> tuple[float, dt.date, dt.date, int] | None:
    """(average % change of the Street's numbers, from date, to date, lines compared) between the first and last
    consensus export of the last 120 days."""
    files = [f for f in models.consensus_files(name_dir, as_of) if (as_of - f[0]).days <= 120]
    if len(files) < 2:
        return None
    a, b = models.parse(files[0][1]), models.parse(files[-1][1])
    ch = [(b[k][0] / a[k][0] - 1) * 100 for k in set(a) & set(b) if a[k][0]]
    if not ch:
        return None
    return sum(ch) / len(ch), files[0][0], files[-1][0], len(ch)


def estimate_trend(pod: Path, as_of: dt.date) -> list[dict]:
    out = []
    for d in sorted(p for p in (pod / "names").glob("*") if p.is_dir()):
        t = d.name.upper()
        ec = estimate_change(d, as_of)
        if not ec:
            continue
        est, d0, d1, n = ec
        px = sorted(book_risk.load_prices(pod, t, as_of).items())
        p0, p1 = _price_on(px, d0), _price_on(px, as_of)
        if not (p0 and p1):
            continue
        pr = (p1 / p0 - 1) * 100
        if (pr <= -TREND_PRICE and est >= TREND_EST) or (pr >= TREND_PRICE and est <= -TREND_EST):
            way = "fell while the Street's estimates rose" if pr < 0 else "rose while the Street's estimates fell"
            out.append(_flag(t, "Estimates vs price", f"{t} {pr:+.1f}% since {d0:%d %b}: the price {way} ({est:+.1f}%)", [
                f"Your consensus exports of {d0:%d %b} and {d1:%d %b} share {n} line(s); on average they moved {est:+.1f}%.",
                f"Over the same stretch the share price moved {pr:+.1f}%.",
                "When price and estimates part ways, one of them is wrong: either the market doubts the numbers, or it "
                "hasn't caught up with them yet.",
                "Weakest link: an average across lines can hide one line that matters (one year's revenue, say), and "
                "the exports may not cover the same analysts."]))
    return out


def crowding(pod: Path, as_of: dt.date) -> list[dict]:
    out = []
    book = _book(pod, as_of)
    smh = book_risk.load_prices(pod, moves.BENCH, as_of)
    series = trackers.load_all(pod, as_of)
    soon = _events_soon(pod, as_of)
    for t, side in sorted(book.items()):
        if side == "long" and smh:
            x, m = book_risk.returns(book_risk.load_prices(pod, t, as_of), smh)
            b, c = book_risk.beta(x, m), book_risk.corr(x, m)
            if b is None or c is None or b < CROWD_BETA or c < CROWD_CORR:
                continue
            d = pod / "names" / t
            ec = estimate_change(d, as_of) if d.is_dir() else None
            if ec and ec[0] > 0.5:
                continue     # the Street is still raising numbers: following semis is less of a worry
            est_word = (f"the Street's estimates moved only {ec[0]:+.1f}% between your last two exports" if ec
                        else "there is no consensus history in the pod to show whether upgrades are slowing")
            out.append(_flag(t, "Crowding", f"{t} long mostly moves with semis (beta {b:.1f}, correlation {c:.2f})", [
                f"Over the last 60 trading days {t} moved about {b:.1f}x SMH on the same day, with a correlation of {c:.2f}.",
                "So most of its day-to-day move is the sector, which many funds own the same way.",
                f"Meanwhile {est_word}.",
                "A crowded sector trade can fall together when it unwinds, whatever this company does.",
                "Weakest link: 60 days is a short window, and high correlation in a rising market is normal; this is a "
                "prompt to check what is truly company-specific in the thesis."]))
        elif side == "short":
            si = series.get(f"short:{t.lower()}:short_interest") or []
            ftd = series.get(f"short:{t.lower()}:ftd_max_shares") or []
            rising = len(si) >= 2 and si[-2][1] and (si[-1][1] / si[-2][1] - 1) * 100 >= 10
            fails = bool(ftd) and ftd[-1][1] > 0 and (as_of - ftd[-1][0]).days <= 30
            event = soon.get(t)
            if sum((bool(rising), fails, bool(event))) < 2:
                continue
            steps = []
            if rising:
                steps.append(f"Short interest rose {(si[-1][1] / si[-2][1] - 1) * 100:+.0f}% between the last two "
                             f"reports ({si[-2][0]:%d %b} to {si[-1][0]:%d %b}): more people are short alongside you.")
            if fails:
                steps.append(f"Shares failed to deliver recently (up to {ftd[-1][1]:,.0f} on {ftd[-1][0]:%d %b}): "
                             "borrowing may be getting tight.")
            if event:
                steps.append(f"{event[1]} on {event[0]:%d %b}: a surprise then could force shorts to buy back at once.")
            steps.append("Two or more of these together is the usual set-up for a squeeze (shorts rushing to buy back).")
            steps.append("Weakest link: short-interest data comes twice a month and lags, and failed deliveries can "
                         "be plain settlement noise.")
            out.append(_flag(t, "Squeeze risk", f"{t} short: squeeze set-up building", steps))
    return out


def _events_soon(pod: Path, as_of: dt.date) -> dict[str, tuple[dt.date, str]]:
    out: dict[str, tuple[dt.date, str]] = {}
    for card in sorted((pod / "names").glob("*/earnings_cards/*.md")):
        if card.stem.endswith("_score"):
            continue
        meta, _, _ = earnings.parse_card(card)
        try:
            d = dt.date.fromisoformat((meta.get("print date") or "")[:10])
        except ValueError:
            continue
        if as_of <= d <= as_of + dt.timedelta(days=EVENT_DAYS):
            out[card.parent.parent.name.upper()] = (d, "Earnings")
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")):
        s = rs.parse(sp)
        d = s.date("main catalyst date")
        if d and as_of <= d <= as_of + dt.timedelta(days=EVENT_DAYS):
            out.setdefault(s.ticker.upper(), (d, "Main catalyst"))
    return out


def dead_money(pod: Path, as_of: dt.date) -> list[dict]:
    out = []
    book = _book(pod, as_of)
    for t in sorted(book):
        sp = pod / "names" / t / "rules_sheet.md"
        if not sp.exists():
            continue
        cat = rs.parse(sp).date("main catalyst date")
        if not cat or (as_of - cat).days < DEAD_DAYS:
            continue
        px = sorted(book_risk.load_prices(pod, t, as_of).items())
        p0, p1 = _price_on(px, cat), _price_on(px, as_of)
        if not (p0 and p1):
            continue
        r = (p1 / p0 - 1) * 100
        if abs(r) > DEAD_BAND:
            continue
        days = (as_of - cat).days
        out.append(_flag(t, "Dead money", f"{t} has gone nowhere ({r:+.1f}%) in the {days} days since its catalyst", [
            f"Your rules sheet set the main catalyst for {cat:%d %b %Y}; that was {days} days ago.",
            f"Since then the price moved {r:+.1f}%, inside a ±{DEAD_BAND:g}% band.",
            "If the event that should have proved the idea has passed and the market didn't react, either it was "
            "priced in, or the thesis needs a new catalyst.",
            "Weakest link: some ideas take more than one event to play out; a new dated catalyst in the rules sheet "
            "clears this flag."]))
    return out


def past_print_moves(pod: Path, t: str, as_of: dt.date) -> list[tuple[dt.date, float]]:
    out = []
    px = sorted(book_risk.load_prices(pod, t, as_of).items())
    for card in sorted((pod / "names" / t / "earnings_cards").glob("*.md")) if (pod / "names" / t).is_dir() else []:
        if card.stem.endswith("_score"):
            continue
        meta, _, _ = earnings.parse_card(card)
        try:
            d = dt.date.fromisoformat((meta.get("print date") or "")[:10])
        except ValueError:
            continue
        before = [v for day, v in px if day < d]
        after = [v for day, v in px if day > d]
        if d < as_of and before and after:
            out.append((d, (after[0] / before[-1] - 1) * 100))
    return out


def options_gap(pod: Path, as_of: dt.date, days: int = 21) -> list[dict]:
    """Prints in the next `days` days: options-implied move, your expected move, past moves on prints."""
    out = []
    for card in sorted((pod / "names").glob("*/earnings_cards/*.md")):
        if card.stem.endswith("_score"):
            continue
        meta, _, _ = earnings.parse_card(card)
        try:
            d = dt.date.fromisoformat((meta.get("print date") or "")[:10])
        except ValueError:
            continue
        if not (as_of <= d <= as_of + dt.timedelta(days=days)):
            continue
        t = (meta.get("ticker") or card.parent.parent.name).upper()
        clean = lambda x: rs.to_number((x or "").replace("±", "").replace("+/-", ""))  # noqa: E731
        row = earnings.options_move(pod, t, d.isoformat(), as_of)
        implied = clean(row.get("implied_move_pct")) if row else clean(meta.get("implied move"))
        mine = clean(meta.get("my expected move"))
        past = past_print_moves(pod, t, as_of)
        avg_past = sum(abs(m) for _, m in past) / len(past) if past else None
        out.append({"ticker": t, "date": d, "implied": implied, "mine": mine, "past": past, "avg_past": avg_past,
                    "gap": (mine - implied) if (mine is not None and implied is not None) else None})
    return out


def options_gap_html(rows: list[dict]) -> str:
    if not rows:
        return ""
    trs = []
    for r in rows:
        f = lambda v: f"±{v:.1f}%" if v is not None else "–"  # noqa: E731
        gap = ""
        if r["gap"] is not None:
            gap = (f"<span class='{'warn' if abs(r['gap']) >= 3 else 'muted'}'>{r['gap']:+.1f} pts</span>")
        trs.append(f"<tr><td><b>{e(r['ticker'])}</b> <span class='small muted'>{r['date']:%a %d %b}</span></td>"
                   f"<td>{f(r['implied'])}</td><td>{f(r['mine'])}</td><td>{gap or '–'}</td>"
                   f"<td>{f(r['avg_past'])}<div class='small muted'>{len(r['past'])} past print(s)</div></td></tr>")
    return ("<h2>Prints ahead: options vs your view</h2><p class='lede small muted'>The move options are pricing for the "
            "print, the move you expect (from your earnings card) and how much it moved on past prints. A big gap means "
            "you and the options market disagree about how much the print matters. Information only.</p>"
            f"<div class='card'><table><tr><th>Print</th><th>Options imply</th><th>You expect</th><th>Gap</th>"
            f"<th>Average past move</th></tr>{''.join(trs)}</table></div>")


def all_flags(pod: Path, as_of: dt.date) -> list[dict]:
    out = []
    for fn in (crowding, dead_money, estimate_trend):
        try:
            out += fn(pod, as_of)
        except Exception:
            continue
    return out


def flags_html(flags: list[dict]) -> str:
    if not flags:
        return ""
    cards = []
    for f in flags:
        steps = "".join(f"<li>{e(s)}</li>" for s in f["steps"][:-1])
        cards.append(f"<div class='card flag'><div class='small muted'>{e(f['kind'])}</div><b>{e(f['title'])}</b>"
                     f"<details><summary class='small'>Why this flag?</summary><ol class='small'>{steps}</ol>"
                     f"<p class='small muted'>{e(f['steps'][-1])}</p></details></div>")
    return ("<h2>Risk flags</h2><p class='lede small muted'>Patterns worth a second look: crowding, squeeze set-ups, "
            "dead money and estimates moving against the price. Each says why it fired. Information only.</p>"
            + "".join(cards))
