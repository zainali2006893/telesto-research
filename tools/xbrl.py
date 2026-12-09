"""Read SEC XBRL company facts (the tagged numbers in every 10-Q and 10-K). Plain Python, no AI.

The SEC's companyfacts file lists every number a company tagged, with its period and filing date. This module
turns that into clean quarterly series:

    load(pod, t)                      the newest saved facts for a ticker (data/sec/xbrl/T/*.json from the collector,
                                      or data/ledger/xbrl/T.json from the capex ledger)
    quarterly(facts, concepts)        one value per fiscal quarter. Cash-flow lines (like capex) are reported
                                      year-to-date in 10-Qs, so a quarter is worked out as the difference between
                                      two year-to-date numbers with the same start date.
    instants(facts, concepts)         point-in-time values (inventory, purchase commitments) by period end
    cal_quarter(start, end)           which calendar quarter a fiscal quarter counts as: the one its middle day falls
                                      in (NVIDIA's quarter ending 26 Oct 2025 counts as 2025Q3)
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

UNITS = ("USD", "shares", "pure", "USD/shares")


def load(pod: Path, t: str) -> dict:
    t = t.upper()
    cands = sorted((pod / "data" / "sec" / "xbrl" / t).glob("*.json")) if (pod / "data" / "sec" / "xbrl" / t).exists() else []
    led = pod / "data" / "ledger" / "xbrl" / f"{t}.json"
    paths = ([led] if led.exists() else []) + cands[-1:]
    if not paths:
        return {}
    newest = max(paths, key=lambda p: p.stat().st_mtime)
    import memo_cache

    def read() -> dict:
        try:
            return json.loads(newest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    # Read-only for callers: the same parsed dict is handed back while the file is unchanged.
    return memo_cache.cached(("xbrl", str(newest)), memo_cache.signature([newest]), read)


def _facts(facts: dict, concept: str) -> list[dict]:
    for ns in ("us-gaap", "dei", "ifrs-full"):
        c = (facts.get("facts") or {}).get(ns, {}).get(concept)
        if c:
            for u in UNITS + tuple(c.get("units", {}).keys()):
                if u in c.get("units", {}):
                    return c["units"][u]
    return []


def _d(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s[:10])
    except (TypeError, ValueError):
        return None


def quarterly(facts: dict, concepts: list[str]) -> list[tuple[dt.date, dt.date, float, str, str]]:
    """[(start, end, value, concept, filed)] one per quarter end, oldest first. The first concept with data wins per quarter."""
    out: dict[dt.date, tuple] = {}
    for concept in concepts:
        rows = []
        for f in _facts(facts, concept):
            s, e = _d(f.get("start", "")), _d(f.get("end", ""))
            if s and e and f.get("val") is not None and (f.get("form") or "").startswith(("10-Q", "10-K", "20-F", "6-K", "40-F")):
                rows.append((s, e, float(f["val"]), f.get("filed", "")))
        latest: dict[tuple[dt.date, dt.date], tuple[float, str]] = {}
        for s, e, v, filed in rows:
            k = (s, e)
            if k not in latest or filed >= latest[k][1]:
                latest[k] = (v, filed)
        by_start: dict[dt.date, list[tuple[dt.date, float]]] = {}
        for (s, e), (v, _) in latest.items():
            days = (e - s).days
            if 80 <= days <= 100 and e not in out:
                out[e] = (s, e, v, concept, latest[(s, e)][1])
            by_start.setdefault(s, []).append((e, v, latest[(s, e)][1]))
        for s, xs in by_start.items():           # year-to-date figures: quarter = this YTD minus the previous one
            xs.sort()
            for (e0, v0, _), (e1, v1, f1) in zip(xs, xs[1:]):
                if 80 <= (e1 - e0).days <= 100 and e1 not in out:
                    out[e1] = (e0 + dt.timedelta(days=1), e1, v1 - v0, concept, f1)
    return [out[k] for k in sorted(out)]


def instants(facts: dict, concepts: list[str]) -> list[tuple[dt.date, float, str]]:
    """[(period end, value, concept)] for point-in-time lines; the newest filing wins, first concept wins per date."""
    out: dict[dt.date, tuple[float, str, str]] = {}
    for concept in concepts:
        mine: dict[dt.date, tuple[float, str]] = {}
        for f in _facts(facts, concept):
            e = _d(f.get("end", ""))
            if e and not f.get("start") and f.get("val") is not None:
                if e not in mine or f.get("filed", "") >= mine[e][1]:
                    mine[e] = (float(f["val"]), f.get("filed", ""))
        for e, (v, filed) in mine.items():
            out.setdefault(e, (v, filed, concept))
    return [(k, v[0], v[2]) for k, v in sorted(out.items())]


def cal_quarter(start: dt.date, end: dt.date) -> str:
    mid = start + (end - start) / 2
    return f"{mid.year}Q{(mid.month - 1) // 3 + 1}"
