"""Scorer: grades how well your confidence % matched what actually happened.

Reads the call log (calls/call_log.csv). For every closed call it works out the
Brier score: (confidence - outcome)^2, where outcome is 1 if the call was right
and 0 if wrong.
    0.00 = perfect, 0.25 = no better than always saying 50%, 1.00 = confidently wrong every time.

It also shows calibration: when you said "70% sure", were you right about 70% of the time?

Usage:
    python tools/score_calls.py calls/call_log.csv
    python tools/score_calls.py calls/call_log.csv --write   # fill in the brier column (keeps a .bak copy)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import shutil
import sys
from pathlib import Path

COLUMNS = ["call_id", "ticker", "status", "direction", "style", "open_date", "confidence_pct",
           "horizon_months", "catalyst_date", "thesis", "close_date", "outcome", "brier", "notes"]
RIGHT = {"right", "1", "yes", "y", "true", "correct", "win"}
WRONG = {"wrong", "0", "no", "n", "false", "incorrect", "loss"}
BUCKETS = [(0, 50), (50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]


def parse_outcome(v: str) -> int | None:
    v = (v or "").strip().lower()
    if v in RIGHT:
        return 1
    if v in WRONG:
        return 0
    return None


def brier(conf_pct: float, outcome: int) -> float:
    return (conf_pct / 100 - outcome) ** 2


def load(path: str | Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows


def score(rows: list[dict], today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    closed, open_, problems, overdue = [], [], [], []
    for i, r in enumerate(rows, start=2):  # row 1 is the header
        cid = r.get("call_id") or f"row {i}"
        try:
            conf = float(str(r.get("confidence_pct", "")).strip().rstrip("%"))
        except ValueError:
            problems.append(f"{cid}: confidence_pct '{r.get('confidence_pct')}' is not a number")
            continue
        if not 0 <= conf <= 100:
            problems.append(f"{cid}: confidence_pct must be 0-100")
            continue
        out = parse_outcome(r.get("outcome", ""))
        raw_out = (r.get("outcome") or "").strip()
        if raw_out and out is None:
            problems.append(f"{cid}: outcome '{raw_out}' should be right or wrong")
            continue
        if out is None:
            open_.append(r)
            try:
                opened = dt.date.fromisoformat(r["open_date"].strip())
                months = float(r.get("horizon_months") or 0)
                due = opened + dt.timedelta(days=round(months * 30.44))
                if months and due < today:
                    overdue.append(f"{cid} ({r.get('ticker')}): horizon ended {due.isoformat()}, no outcome yet")
            except (ValueError, KeyError):
                problems.append(f"{cid}: open_date should look like 2026-12-05")
            continue
        if not (r.get("close_date") or "").strip():
            problems.append(f"{cid}: has an outcome but no close_date")
        closed.append({**r, "_conf": conf, "_out": out, "_brier": brier(conf, out)})

    def summary(group: list[dict]) -> dict | None:
        if not group:
            return None
        n = len(group)
        return {"n": n,
                "brier": sum(c["_brier"] for c in group) / n,
                "avg_conf": sum(c["_conf"] for c in group) / n,
                "hit_rate": 100 * sum(c["_out"] for c in group) / n}

    buckets = []
    for lo, hi in BUCKETS:
        g = [c for c in closed if lo <= c["_conf"] < hi]
        s = summary(g)
        if s:
            buckets.append({"range": f"{lo}-{min(hi, 100) - (0 if hi > 100 else 1)}%", **s})
    by = {}
    for key in ("direction", "style"):
        vals = sorted({(c.get(key) or "?").strip().lower() for c in closed})
        by[key] = {v: summary([c for c in closed if (c.get(key) or "?").strip().lower() == v]) for v in vals}
    return {"overall": summary(closed), "buckets": buckets, "by": by, "closed": closed,
            "open": open_, "overdue": overdue, "problems": problems}


def verdict(s: dict) -> str:
    gap = s["avg_conf"] - s["hit_rate"]
    if abs(gap) < 5:
        return "well calibrated"
    return f"overconfident by {gap:.0f} pts" if gap > 0 else f"underconfident by {-gap:.0f} pts"


def render(res: dict) -> str:
    o = res["overall"]
    lines = ["# Call log score", ""]
    if not o:
        lines.append("No closed calls yet, so nothing to score.")
    else:
        skill = 1 - o["brier"] / 0.25
        lines += [
            f"Closed calls: {o['n']}. Open: {len(res['open'])}.",
            "",
            f"**Average Brier score: {o['brier']:.3f}** (0 = perfect, 0.25 = coin-flip level)."
            f" That is {skill:+.0%} versus always saying 50%.",
            f"On average you said {o['avg_conf']:.0f}% and were right {o['hit_rate']:.0f}% of the time: {verdict(o)}.",
        ]
        if o["n"] < 20:
            lines.append(f"Caution: {o['n']} calls is a small sample; treat this as a rough read until you have 20+.")
        lines += ["", "## Calibration", "", "| You said | Calls | Avg said | Actually right | Read |", "|---|---|---|---|---|"]
        for b in res["buckets"]:
            bar = "#" * round(b["hit_rate"] / 10)
            lines.append(f"| {b['range']} | {b['n']} | {b['avg_conf']:.0f}% | {b['hit_rate']:.0f}% {bar} | {verdict(b)} |")
        for key, groups in res["by"].items():
            lines += ["", f"## By {key}", "", "| " + key + " | Calls | Brier | Avg said | Right |", "|---|---|---|---|---|"]
            for v, s in groups.items():
                lines.append(f"| {v} | {s['n']} | {s['brier']:.3f} | {s['avg_conf']:.0f}% | {s['hit_rate']:.0f}% |")
        lines += ["", "## Each closed call", "", "| Call | Ticker | Said | Outcome | Brier |", "|---|---|---|---|---|"]
        for c in res["closed"]:
            lines.append(f"| {c.get('call_id')} | {c.get('ticker')} | {c['_conf']:.0f}% |"
                         f" {'right' if c['_out'] else 'wrong'} | {c['_brier']:.3f} |")
    if res["overdue"]:
        lines += ["", "## Past their horizon with no outcome recorded", ""] + [f"- {x}" for x in res["overdue"]]
    if res["problems"]:
        lines += ["", "## Rows that need fixing", ""] + [f"- {x}" for x in res["problems"]]
    return "\n".join(lines) + "\n"


def write_back(path: str | Path, rows: list[dict], res: dict) -> None:
    """Fill the brier column for closed calls. Changes nothing else. Keeps a .bak copy."""
    path = Path(path)
    shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    by_id = {c.get("call_id"): c["_brier"] for c in res["closed"]}
    fields = list(rows[0].keys()) if rows else COLUMNS
    if "brier" not in fields:
        fields.append("brier")
    for r in rows:
        if r.get("call_id") in by_id:
            r["brier"] = f"{by_id[r['call_id']]:.4f}"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("call_log")
    ap.add_argument("--write", action="store_true", help="fill in the brier column")
    ap.add_argument("--out", help="save the report to this file")
    a = ap.parse_args(argv)
    rows = load(a.call_log)
    res = score(rows)
    text = render(res)
    print(text)
    if a.write:
        write_back(a.call_log, rows, res)
        print(f"Wrote Brier scores into {a.call_log} (backup: {a.call_log}.bak)")
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
