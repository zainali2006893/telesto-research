"""Earnings tools: score a print against your earnings card, and track guidance accuracy. No AI.

card       Scores one earnings card against the reported numbers in metrics.csv.
           Card file: names/TICKER/earnings_cards/2027Q1.md (template: templates/earnings_card.md)
             | Line | Market expects | I need to see | Comparison |
             | revenue $m | 1,150 | 1,200 | >= |
             | gross margin | 38% | 38% | >= |
           "Comparison" says which way is good: >= means higher is better, <= means lower is better.
           The Line name must match the metric name used in metrics.csv. Only numbers dated on the
           print date (or up to 3 days after) count, so an old quarter can't be mistaken for the new one.

playbook   The earnings-day playbook on the same card (fill it in before the print):
             | Implied move | ±8% |            what options price for the day (manual: your broker's
                                                 option chain, or the straddle price / share price)
             | Kill trigger | gross margin < 35 |  metric, comparison, value: checked against the print
             | If it beats | ... |  | If it misses | ... |   your plan, in your words (shown, never written)
           After the print: the actual move (last close before vs first close after the print date, from
           data/prices/TICKER.csv) against the implied move, and whether the kill trigger fired.

guidance   Guidance accuracy across quarters from names/TICKER/guidance.csv:
             period,metric,given_on,low,high,actual,source
           For each period: was the actual below, inside or above the guided range, and by how much
           against the midpoint. This is the mechanical half of A4's guidance score.

Usage:
    python tools/earnings.py card names/CBRS/earnings_cards/2027Q1.md
    python tools/earnings.py guidance names/CBRS/guidance.csv
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_sheet as rs  # noqa: E402

GOOD_HIGH = {">=", ">"}
GOOD_LOW = {"<=", "<"}


def parse_card(path: Path) -> tuple[dict, list[dict], list[str]]:
    meta, lines, problems = {}, [], []
    for heading, rows in rs._tables(path.read_text(encoding="utf-8")):
        header = [c.lower() for c in rows[0][1]]
        if header[:2] == ["field", "value"]:
            meta.update({c[0].lower(): c[1] for _, c in rows[1:] if len(c) >= 2})
        elif header and header[0] == "line":
            for n, cells in rows[1:]:
                cells = (cells + [""] * 4)[:4]
                if not cells[0]:
                    continue
                exp, need, op = rs.to_number(cells[1]), rs.to_number(cells[2]), cells[3].strip()
                if need is None or op not in GOOD_HIGH | GOOD_LOW:
                    problems.append(f"line {n} ({cells[0]}): needs a number in 'I need to see' and a comparison (>= or <=)")
                    continue
                lines.append({"line": cells[0], "metric": cells[0].lower(), "expects": exp, "need": need, "op": op})
    return meta, lines, problems


def score_card(card: Path, metrics_csv: Path | None = None, window_days: int = 3,
               as_of: dt.date | None = None) -> str:
    meta, lines, problems = parse_card(card)
    metrics_csv = metrics_csv or card.parent.parent / "metrics.csv"
    try:
        print_date = dt.date.fromisoformat(meta.get("print date", ""))
    except ValueError:
        return f"{card.name}: fill in 'Print date' (YYYY-MM-DD) in the card first.\n"
    if as_of and print_date > as_of:
        return (f"# Earnings card: {meta.get('ticker', card.parent.parent.name)} {meta.get('quarter', card.stem)}\n"
                f"Print date {print_date.isoformat()}: not reported yet ({len(lines)} line(s) on the card).\n")
    found: dict[str, tuple[dt.date, float]] = {}
    if metrics_csv.exists():
        with open(metrics_csv, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    d = dt.date.fromisoformat(row["date"][:10])
                except (KeyError, ValueError, TypeError):
                    continue
                v = rs.to_number(row.get("value", ""))
                if (v is not None and print_date <= d <= print_date + dt.timedelta(days=window_days)
                        and (as_of is None or d <= as_of)):
                    found[row.get("metric", "").strip().lower()] = (d, v)
    out = [f"# Earnings card score: {meta.get('ticker', card.parent.parent.name)} {meta.get('quarter', card.stem)}",
           f"Print date {print_date.isoformat()}", "",
           "| Line | Market expected | You needed | Actual | vs market | vs your line |", "|---|---|---|---|---|---|"]
    met = scored = 0
    for ln in lines:
        actual = found.get(ln["metric"])
        if actual is None:
            out.append(f"| {ln['line']} | {format(ln['expects'], 'g') if ln['expects'] is not None else ''} | {ln['op']} {ln['need']:g} "
                       f"| no data | | |")
            continue
        a = actual[1]
        higher_good = ln["op"] in GOOD_HIGH
        vs_mkt = ""
        if ln["expects"] is not None and ln["expects"] != 0:
            diff = (a - ln["expects"]) / abs(ln["expects"]) * 100
            good = diff > 0 if higher_good else diff < 0
            vs_mkt = "in line" if abs(diff) < 0.5 else f"{'beat' if good else 'miss'} ({diff:+.1f}%)"
        ok = rs.compare(a, ln["op"], ln["need"])
        met += ok
        scored += 1
        out.append(f"| {ln['line']} | {format(ln['expects'], 'g') if ln['expects'] is not None else ''} | {ln['op']} {ln['need']:g} "
                   f"| {a:g} | {vs_mkt} | {'MET' if ok else 'NOT MET'} |")
    out += ["", f"**{met} of {scored} of your lines met** ({len(lines) - scored} with no data yet)."]
    if problems:
        out += ["", "Card problems:"] + [f"- {p}" for p in problems]
    return "\n".join(out) + "\n"


def _prices(path: Path) -> list[tuple[dt.date, float]]:
    out = []
    if path.exists():
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                try:
                    out.append((dt.date.fromisoformat(r["date"][:10]), float(r["close"])))
                except (KeyError, ValueError, TypeError):
                    continue
    return sorted(out)


def parse_trigger(text: str) -> tuple[str, str, float] | None:
    """'gross margin < 35%' -> ('gross margin', '<', 35.0)."""
    m = re.match(r"\s*(.+?)\s*(>=|<=|>|<|=)\s*(-?[\d.,]+%?)\s*$", text or "")
    if not m:
        return None
    v = rs.to_number(m.group(3))
    return (m.group(1).strip().lower(), m.group(2), v) if v is not None else None


def options_move(pod: Path, ticker: str, print_date: str, as_of: dt.date) -> dict | None:
    """Latest options-implied move saved by tools/market.py for this print, fetched on or before as_of."""
    p = Path(pod) / "data" / "options" / "implied_moves.csv"
    if not p.exists():
        return None
    best = None
    with open(p, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("ticker", "").upper() == ticker.upper() and r.get("print_date") == print_date
                    and r.get("fetched", "")[:10] <= as_of.isoformat()):
                best = r
    return best


def playbook(card: Path, prices_csv: Path | None = None, metrics_csv: Path | None = None,
             as_of: dt.date | None = None, window_days: int = 3) -> dict:
    """The playbook half of the card: implied move vs actual move, and the kill trigger, once reported."""
    meta, _, _ = parse_card(card)
    name_dir = card.parent.parent
    t = meta.get("ticker") or name_dir.name
    as_of = as_of or dt.date.today()
    res = {"implied": rs.to_number((meta.get("implied move") or "").replace("±", "").replace("+/-", "")),
           "trigger_text": meta.get("kill trigger", ""), "beats": meta.get("if it beats", ""),
           "misses": meta.get("if it misses", ""), "print_date": None, "reported": False, "move": None,
           "vs_implied": "", "trigger": None, "trigger_fired": None, "trigger_actual": None, "problems": []}
    try:
        pd_ = dt.date.fromisoformat(meta.get("print date", ""))
    except ValueError:
        res["problems"].append("no print date on the card")
        return res
    res["print_date"] = pd_.isoformat()
    res["implied_source"] = "your card" if res["implied"] is not None else ""
    if res["implied"] is None:
        row = options_move(name_dir.parent.parent, t, pd_.isoformat(), as_of)
        if row:
            res["implied"] = rs.to_number(row.get("implied_move_pct", ""))
            res["implied_source"] = (f"Alpaca options, {row.get('fetched', '')[:10]}, {row.get('expiry', '')} expiry "
                                     "(free indicative feed: approximate)")
    trig = parse_trigger(res["trigger_text"]) if res["trigger_text"] else None
    if res["trigger_text"] and not trig:
        res["problems"].append("kill trigger should read: metric, comparison, value (e.g. gross margin < 35%)")
    res["trigger"] = trig
    if pd_ > as_of:
        return res
    prices_csv = prices_csv or name_dir.parent.parent / "data" / "prices" / f"{t}.csv"
    px = [p for p in _prices(prices_csv) if p[0] <= as_of]
    before = [p for p in px if p[0] < pd_]
    after = [p for p in px if p[0] > pd_]
    if before and after:
        res["move"] = (after[0][1] - before[-1][1]) / before[-1][1] * 100
        res["reported"] = True
        if res["implied"]:
            res["vs_implied"] = ("bigger than the options implied" if abs(res["move"]) > res["implied"]
                                 else "smaller than the options implied")
    if trig:
        metrics_csv = metrics_csv or name_dir / "metrics.csv"
        if metrics_csv.exists():
            with open(metrics_csv, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    try:
                        d = dt.date.fromisoformat(r["date"][:10])
                    except (KeyError, ValueError, TypeError):
                        continue
                    v = rs.to_number(r.get("value", ""))
                    if (v is not None and r.get("metric", "").strip().lower() == trig[0]
                            and pd_ <= d <= min(as_of, pd_ + dt.timedelta(days=window_days))):
                        res["trigger_actual"] = v
                        res["trigger_fired"] = rs.compare(v, trig[1], trig[2])
                        res["reported"] = True
    return res


def render_playbook(pb: dict) -> str:
    out = ["## Playbook"]
    if pb["implied"] is not None:
        out.append(f"- Implied move: ±{pb['implied']:g}%" + (f" (from {pb['implied_source']})" if pb.get("implied_source") else ""))
    if pb["trigger_text"]:
        out.append(f"- Kill trigger: {pb['trigger_text']}")
    if pb["beats"]:
        out.append(f"- If it beats (your plan): {pb['beats']}")
    if pb["misses"]:
        out.append(f"- If it misses (your plan): {pb['misses']}")
    if pb["move"] is not None:
        out.append(f"- **After the print:** the stock moved {pb['move']:+.1f}%"
                   + (f", {pb['vs_implied']} (±{pb['implied']:g}%)" if pb["vs_implied"] else ""))
    if pb["trigger_fired"] is not None:
        out.append(f"- **Kill trigger {'FIRED' if pb['trigger_fired'] else 'did not fire'}**: reported {pb['trigger_actual']:g}")
    out += [f"- Card problem: {p}" for p in pb["problems"]]
    return "\n".join(out) + "\n"


def guidance(path: Path) -> str:
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8-sig")))
    out = [f"# Guidance accuracy: {path.parent.name}", "",
           "| Period | Metric | Guided | Actual | Result | vs midpoint |", "|---|---|---|---|---|---|"]
    tally: dict[str, list] = {}
    for r in rows:
        lo, hi, act = rs.to_number(r.get("low", "")), rs.to_number(r.get("high", "")), rs.to_number(r.get("actual", ""))
        if lo is None and hi is None:
            continue
        lo = lo if lo is not None else hi
        hi = hi if hi is not None else lo
        guided = f"{lo:g}" if lo == hi else f"{lo:g} to {hi:g}"
        if act is None:
            out.append(f"| {r.get('period')} | {r.get('metric')} | {guided} | pending | | |")
            continue
        mid = (lo + hi) / 2
        res = "below" if act < lo else "above" if act > hi else "inside"
        vs = (act - mid) / abs(mid) * 100 if mid else 0.0
        tally.setdefault(r.get("metric", "").strip().lower(), []).append((res, vs))
        out.append(f"| {r.get('period')} | {r.get('metric')} | {guided} | {act:g} | {res} | {vs:+.1f}% |")
    out += ["", "| Metric | Periods | Below | Inside | Above | Avg vs midpoint |", "|---|---|---|---|---|---|"]
    for m, xs in tally.items():
        n = len(xs)
        c = {k: sum(1 for x in xs if x[0] == k) for k in ("below", "inside", "above")}
        out.append(f"| {m} | {n} | {c['below']} | {c['inside']} | {c['above']} | {sum(x[1] for x in xs) / n:+.1f}% |")
    out += ["", "Below = missed own guidance. For a cost line, 'above' is the bad side: read it that way round."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("card")
    c.add_argument("card")
    c.add_argument("--metrics", help="metrics.csv (default: the name folder's)")
    c.add_argument("--save", action="store_true")
    g = sub.add_parser("guidance")
    g.add_argument("csv")
    a = ap.parse_args(argv)
    if a.cmd == "card":
        text = score_card(Path(a.card), Path(a.metrics) if a.metrics else None)
        text += "\n" + render_playbook(playbook(Path(a.card), metrics_csv=Path(a.metrics) if a.metrics else None))
        print(text)
        if a.save:
            out = Path(a.card).with_name(Path(a.card).stem + "_score.md")
            out.write_text(text, encoding="utf-8")
            print(f"Saved: {out}")
    else:
        print(guidance(Path(a.csv)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
