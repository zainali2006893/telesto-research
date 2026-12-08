"""Thesis scorecard: one light per rule in your rules sheet, from the latest numbers. Plain Python, no AI.

Each signpost, upgrade or kill rule you wrote (metric, comparison, value, deadline) gets a light:

    Confirmed      a signpost or upgrade rule is met
    Moving toward  not met yet, but the last two numbers moved toward your line
    Unchanged      not met, no move toward it (or only one number so far)
    Challenged     a kill rule fired, or a signpost/upgrade deadline passed without it happening
    Near kill      a kill rule is within 10% of firing
    Holding        a kill or review rule is nowhere near firing
    Review due     a review rule fired: time to re-read the memo
    Near review    a review rule is within 10% of firing
    No data        nothing in metrics.csv or the trackers for that metric yet

Loss lines (drawdown, gain, days held, price) are left out: Book and the Monitor show those. The light is
information for your judgement; it never says what to do with the position.
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
SKIP = {"drawdown from entry", "gain from entry", "days held", "price"}
NEAR = 0.10
COLOUR = {"Confirmed": "ok", "Moving toward": "ok", "Unchanged": "", "Holding": "", "No data": "",
          "Near kill": "warn", "Challenged": "bad", "Review due": "warn", "Near review": "warn"}


def history(path: Path, metric: str, as_of: dt.date) -> list[tuple[dt.date, float, str]]:
    """Every value of one metric public on or before as_of, oldest first. The metric name is matched
    the way the Monitor matches it (case, units and bracket notes ignored)."""
    out = []
    if not path.exists():
        return out
    with open(path, newline="", encoding="utf-8-sig") as f:
        names = {(r.get("metric") or "").strip().lower(): (r.get("metric") or "").strip().lower()
                 for r in csv.DictReader(f)}
    metric = rs.lookup(names, metric) or metric
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if row.get("metric", "").lower() != metric:
                continue
            try:
                d = dt.date.fromisoformat(row.get("date", "")[:10])
            except ValueError:
                continue
            v = rs.to_number(row.get("value", ""))
            if v is not None and d <= as_of:
                out.append((d, v, row.get("source", "")))
    return sorted(out)


def _tracker(pod: Path, metric: str, as_of: dt.date) -> list[tuple[dt.date, float, str]]:
    try:
        import trackers
        v = trackers.latest_values(pod, as_of).get(metric)
    except Exception:
        v = None
    return [v] if v else []


def _toward(op: str, a: float, b: float) -> bool:
    return b > a if op in (">", ">=") else b < a if op in ("<", "<=") else abs(b) != abs(a)


def light(rule: rs.Rule, hist: list, as_of: dt.date) -> dict:
    """One rule -> {light, rule, latest, steps}. steps are plain-English numbered reasoning ending in the weakest link."""
    past = rule.deadline is not None and as_of > rule.deadline
    usable = [h for h in hist if rule.deadline is None or h[0] <= rule.deadline]
    when = f"by {rule.deadline.isoformat()}" if rule.deadline else "at any time"
    said = f"You wrote: {rule.type} if {rule.metric_text} {rule.comparison} {rule.value_text} {when}."
    if not usable:
        lt = "Challenged" if past and rule.type not in ("kill", "review") else "No data"
        steps = [said, f"There is no number for '{rule.metric_text}' in metrics.csv or the trackers"
                 + (" from before the deadline." if hist else " yet."),
                 "Weakest link: the light can only be as current as the last number you or the pod saved."]
        if lt == "Challenged":
            steps.insert(2, "The deadline has passed without a number that meets it.")
        return {"light": lt, "rule": rule.describe(), "latest": "", "steps": steps}
    d, v, src = usable[-1]
    met = rs.compare(v, rule.comparison, rule.value)
    latest = f"{v:g} on {d.isoformat()}" + (f" ({src})" if src else "")
    steps = [said, f"The latest number is {latest}."]
    if rule.type == "review":
        gap = abs(v - rule.value) / abs(rule.value) if rule.value else 1.0
        if met:
            lt = "Review due"
            steps.append("That meets your review condition: you asked to stop and re-read the memo when this happened.")
        elif gap <= NEAR:
            lt = "Near review"
            steps.append(f"It is {gap * 100:.0f}% away from your review value, inside the {NEAR * 100:.0f}% warning band.")
        else:
            lt = "Holding"
            steps.append(f"It is {gap * 100:.0f}% away from your review value.")
    elif rule.type == "kill":
        gap = abs(v - rule.value) / abs(rule.value) if rule.value else 1.0
        if met:
            lt = "Challenged"
            steps.append("That meets your kill condition: the reason you gave for being wrong has happened.")
        elif gap <= NEAR:
            lt = "Near kill"
            steps.append(f"It is {gap * 100:.0f}% away from your kill value, inside the {NEAR * 100:.0f}% warning band.")
        else:
            lt = "Holding"
            steps.append(f"It is {gap * 100:.0f}% away from your kill value.")
    elif met:
        lt = "Confirmed"
        steps.append("That meets the rule, so this part of the thesis has happened.")
    elif past:
        lt = "Challenged"
        steps.append("The deadline passed without the number getting there.")
    elif len(usable) >= 2 and _toward(rule.comparison, usable[-2][1], v):
        lt = "Moving toward"
        steps.append(f"Not met yet, but it moved from {usable[-2][1]:g} ({usable[-2][0].isoformat()}) toward your line.")
    else:
        lt = "Unchanged"
        steps.append("Not met yet" + (f", and it did not move toward your line since {usable[-2][0].isoformat()}."
                                       if len(usable) >= 2 else ", and there is only one number so far."))
    steps.append("Weakest link: one metric stands in for part of the thesis; check it still measures what you meant.")
    return {"light": lt, "rule": rule.describe(), "latest": latest, "steps": steps}


def score(name_dir: Path, pod: Path = POD, as_of: dt.date | None = None) -> list[dict]:
    as_of = as_of or dt.date.today()
    sp = name_dir / "rules_sheet.md"
    if not sp.exists():
        return []
    out = []
    for r in rs.parse(sp).rules:
        if r.metric in SKIP or r.type not in ("signpost", "upgrade", "kill", "review"):
            continue
        hist = history(name_dir / "metrics.csv", r.metric, as_of) or _tracker(pod, r.metric, as_of)
        out.append(light(r, hist, as_of))
    return out


def html_block(lights: list[dict]) -> str:
    if not lights:
        return ""
    e = html.escape
    counts = {}
    for x in lights:
        counts[x["light"]] = counts.get(x["light"], 0) + 1
    head = " · ".join(f"{n} {k.lower()}" for k, n in counts.items())
    rows = []
    for x in lights:
        steps = "".join(f"<li>{e(s)}</li>" for s in x["steps"])
        rows.append(f"<div class='light {COLOUR.get(x['light'], '')}'><b class='tag'>{e(x['light'])}</b> "
                    f"<span>{e(x['rule'])}</span><details class='why'><summary>Why this light?</summary>"
                    f"<ol>{steps}</ol></details></div>")
    return (f"<div class='scorecard'><div class='kick'>Thesis scorecard</div><p class='small muted'>{e(head)}. "
            f"From your rules sheet and the latest numbers. Loss lines (drawdown from entry) are on Book. Information only.</p>{''.join(rows)}</div>")


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else None
    for x in score(Path(a.name_dir), POD, as_of):
        print(f"[{x['light']}] {x['rule']}")
        for i, s in enumerate(x["steps"], 1):
            print(f"   {i}. {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
