"""Earnings dates for the Calendar, from the SEC's own filing record. Plain Python, no AI, free data.

Companies announce results in an 8-K with Item 2.02 ("Results of Operations"). The SEC's submissions file
lists every 8-K with its items, so each SEC fetch (collector.py sec) saves the dates of past results
announcements to data/sec/earnings_dates.csv (ticker,date).

The next date is an ESTIMATE, labelled as one:
    a report about a year ago      -> the same weekday 52 weeks later (companies keep their rhythm)
    otherwise (e.g. a new listing)  -> 13 weeks after the latest report
A date you put in desk/calendar.csv (an event with "earnings" or "results" in it) always wins.
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

FILE = Path("data") / "sec" / "earnings_dates.csv"


def from_submissions(recent: dict) -> list[dt.date]:
    """Dates of 8-Ks carrying Item 2.02, from the SEC submissions JSON 'recent' block."""
    out = set()
    items = recent.get("items") or [""] * len(recent.get("form", []))
    for form, filed, it in zip(recent.get("form", []), recent.get("filingDate", []), items):
        if form.upper().startswith("8-K") and "2.02" in (it or ""):
            try:
                out.add(dt.date.fromisoformat(filed[:10]))
            except ValueError:
                continue
    return sorted(out)


def load(pod: Path) -> dict[str, list[dt.date]]:
    p = pod / FILE
    out: dict[str, list[dt.date]] = {}
    if not p.exists():
        return out
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                out.setdefault(r["ticker"].upper(), []).append(dt.date.fromisoformat(r["date"][:10]))
            except (KeyError, ValueError):
                continue
    return {t: sorted(set(v)) for t, v in out.items()}


def record(pod: Path, ticker: str, dates: list[dt.date]) -> None:
    if not dates:
        return
    allx = load(pod)
    allx[ticker.upper()] = sorted(set(allx.get(ticker.upper(), [])) | set(dates))
    p = pod / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ticker", "date"])
        for t in sorted(allx):
            for d in allx[t]:
                w.writerow([t, d.isoformat()])


def estimate(past: list[dt.date], as_of: dt.date) -> tuple[dt.date, str] | None:
    """(estimated next results date on or after as_of, how it was worked out) or None."""
    past = sorted(d for d in past if d <= as_of)
    if not past:
        return None
    for d in past:
        nxt = d + dt.timedelta(weeks=52)
        if nxt >= as_of and (nxt - as_of).days <= 120:
            return nxt, (f"Estimate, not confirmed: results came out on {d.isoformat()} a year earlier, and companies "
                         "usually keep the same rhythm (same weekday, 52 weeks on).")
    last = past[-1]
    nxt = last + dt.timedelta(weeks=13)
    while nxt < as_of:
        nxt += dt.timedelta(weeks=13)
    return nxt, (f"Estimate, not confirmed: 13 weeks after the last results on {last.isoformat()} (no report a year "
                 "earlier to go by).")


def upcoming(pod: Path, tickers: set[str], as_of: dt.date, days: int) -> list[tuple[dt.date, str, str]]:
    """[(date, ticker, how)] for estimated results dates within the window."""
    out = []
    for t, past in load(pod).items():
        if t not in tickers:
            continue
        est = estimate(past, as_of)
        if est and est[0] <= as_of + dt.timedelta(days=days):
            out.append((est[0], t, est[1]))
    return sorted(out)
