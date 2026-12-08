"""Monitor: checks every open idea's rules sheet against the latest data and dates.

It only raises alerts. It never says buy, sell or size: every decision is yours.

What it reads:
    names/*/rules_sheet.md    status, entry price and date, target, and the Rules table
    data/prices/TICKER.csv    daily prices: columns date,close (from the Collector or an export)
    names/TICKER/metrics.csv  reported numbers: columns date,metric,value,source
                              date = the day the number became public (point in time)

Metrics it works out itself (use these names in the Rules table):
    price                 latest close
    drawdown from entry   % loss since entry (for a short, a price RISE is the loss)
    gain from entry       % gain since entry (for a short, a price FALL is the gain)
    days held             days since entry date
Any other metric (e.g. "gross margin", "same-store sales") is looked up in metrics.csv by name.
A metric written "tracker:<series>" is looked up in data/trackers/*.csv (free alternative data from
tools/trackers.py), e.g. "tracker:pm:some-market-slug" for a prediction-market probability.

Winners and losers (from the Risk line; proposed defaults that you can change in each sheet):
    LOSERS   Long/Short ideas always get a forced REVIEW at the Review line (default 10% drawdown
             from entry) and a hard EXIT LINE alert at the Exit line (default 20%), even if those
             rows were deleted from the Rules table. Any kill rule firing first wins.
             AVERAGED DOWN fires if you added below entry (above, on a short) without a
             written re-underwrite note in the sheet.
    WINNERS  No profit cap and no trailing stop: drawdown is measured from entry, never from the
             high. TARGET is a prompt to re-check the thesis, not a reason to close.
             INVESTMENT CHECK fires when a "trade" is in profit and its main catalyst has passed:
             rewrite the thesis for 12 months (Horizon -> investment) or call the trade done.
             TRADE SPENT fires when the catalyst or timeframe has passed and it is not working.

Only Watch, Long and Short ideas are checked. Alerts appear only when something fires.

Positions (optional): if you have run tools/positions.py import (a read-only copy of your Alpaca
positions in data/positions/), the Monitor also flags NO RULES SHEET (you hold it, nothing watches it),
OVER SIZE (above the max size), STATUS CHECK and ENTRY CHECK, fills a missing Entry price from Alpaca's
average cost (and says so), and uses the imported price when it is newer than data/prices/.

Usage:
    python tools/monitor.py                     # check everything as of today
    python tools/monitor.py --as-of 2027-01-15  # as it would have looked on that date
    python tools/monitor.py --save              # also save alerts/YYYY-MM-DD.md
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector  # noqa: E402
import rules_sheet as rs  # noqa: E402
import trackers  # noqa: E402
import positions as pos  # noqa: E402
import pairs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
REVIEW_LINE, EXIT_LINE = 10.0, 20.0   # proposed house defaults; each sheet's Risk line overrides
DRAWDOWN = "drawdown from entry"
CHECKED = {"watch", "long", "short"}
ORDER = ["EXIT LINE", "KILL", "NO RULES SHEET", "OVER SIZE", "AVERAGED DOWN", "REVIEW", "STATUS CHECK", "ENTRY CHECK", "TRADE SPENT", "SIGNPOST MISSED", "WATCH EXPIRED", "INVESTMENT CHECK", "UPGRADE", "TARGET", "DEADLINE SOON",
         "SIGNPOST HIT", "RULE EXPIRED", "SHEET PROBLEM"]


@dataclass
class Alert:
    ticker: str
    kind: str
    message: str


def load_prices(path: Path, as_of: dt.date) -> list[tuple[dt.date, float]]:
    if not path.exists():
        return []
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                d = dt.date.fromisoformat(row["date"][:10])
                c = float(row.get("close") or row.get("adj close") or row.get("price"))
            except (KeyError, ValueError, TypeError):
                continue
            if d <= as_of:
                out.append((d, c))
    return sorted(out)


def load_metrics(path: Path, as_of: dt.date) -> dict[str, tuple[dt.date, float, str]]:
    """Latest known value of each metric, using only numbers public on or before as_of."""
    latest: dict[str, tuple[dt.date, float, str]] = {}
    if not path.exists():
        return latest
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                d = dt.date.fromisoformat(row["date"][:10])
            except (KeyError, ValueError):
                continue
            v = rs.to_number(row.get("value", ""))
            name = row.get("metric", "").lower()
            if v is None or not name or d > as_of:
                continue
            if name not in latest or d >= latest[name][0]:
                latest[name] = (d, v, row.get("source", ""))
    return latest


def derived(sheet: rs.Sheet, prices, as_of: dt.date, entry: float | None = None) -> dict[str, tuple[dt.date, float, str]]:
    """Numbers worked out from prices. entry: a stand-in entry price (Alpaca's average cost) used only
    when the rules sheet has none; the sheet itself is never changed."""
    out = {}
    if prices:
        d, close = prices[-1]
        out["price"] = (d, close, "prices")
        entry = sheet.number("entry price") or entry
        if entry:
            move = (close - entry) / entry * 100
            short = sheet.get("direction").lower() == "short" or sheet.get("status").lower() == "short"
            loss = move if short else -move
            out["drawdown from entry"] = (d, max(loss, 0.0), "prices")
            out["gain from entry"] = (d, -loss, "prices")
    ed = sheet.entry_date()
    if ed:
        out["days held"] = (as_of, float((as_of - ed).days), "calendar")
    return out


def check_sheet(sheet: rs.Sheet, prices, metrics, as_of: dt.date, warn_days: int = 14) -> tuple[list[Alert], list[str]]:
    t = sheet.ticker
    alerts, gaps = [], []
    status = sheet.get("status").lower()
    for p in sheet.problems:
        alerts.append(Alert(t, "SHEET PROBLEM", p))
    types = {r.type for r in sheet.rules}
    if status == "watch" and not {"upgrade", "kill"} <= types:
        missing = " and ".join(k + " trigger" for k in ("upgrade", "kill") if k not in types)
        alerts.append(Alert(t, "SHEET PROBLEM", f"Watch is never open-ended: add an {missing}"))
    if status in ("long", "short") and "kill" not in types:
        alerts.append(Alert(t, "SHEET PROBLEM", f"{status} idea has no kill rule"))

    values = {**metrics, **derived(sheet, prices, as_of)}
    short = sheet.get("direction").lower() == "short" or status == "short"
    review_line = sheet.risk_number("review line", REVIEW_LINE)
    exit_line = sheet.risk_number("exit line", None) or sheet.risk_number("kill line", EXIT_LINE)
    rules = list(sheet.rules)
    if status in ("long", "short"):
        have_types = {r.type for r in rules if r.metric == DRAWDOWN}
        for typ, line in (("review", review_line), ("kill", exit_line)):
            if typ not in have_types:  # the Risk line always applies, even if the row was deleted
                rules.append(rs.Rule(typ, DRAWDOWN, DRAWDOWN, ">=", line, f"{line:g}%", None, 0))
        for r in rules:
            if r.metric == DRAWDOWN and r.type == "kill" and r.value > exit_line:
                alerts.append(Alert(t, "SHEET PROBLEM", f"line {r.line}: kill at {r.value_text} lets a loser run past "
                                    f"your Exit line of {exit_line:g}%"))

    for r in rules:
        past = r.deadline is not None and as_of > r.deadline
        have = rs.lookup(values, r.metric)
        # A number only counts toward a deadline rule if it was public by the deadline.
        usable = have if (have and (r.deadline is None or have[0] <= r.deadline)) else None
        met = usable is not None and rs.compare(usable[1], r.comparison, r.value)
        shown = f"latest {r.metric} = {usable[1]:g} on {usable[0].isoformat()}" if usable else ""
        if have is None and not past:
            if r.metric in ("drawdown from entry", "gain from entry") and not sheet.number("entry price"):
                gaps.append(f"{t}: '{r.metric}' needs an Entry price in the rules sheet (line {r.line})")
            elif r.metric == "days held" and not sheet.entry_date():
                gaps.append(f"{t}: 'days held' needs an Entry date in the rules sheet (line {r.line})")
            else:
                gaps.append(f"{t}: no data yet for '{r.metric}' (rule on line {r.line})")

        if r.type == "signpost":
            if met:
                alerts.append(Alert(t, "SIGNPOST HIT", f"{r.describe()} ({shown})"))
            elif past:
                alerts.append(Alert(t, "SIGNPOST MISSED", f"{r.describe()}: deadline passed without it happening"
                                    + (f" ({shown})" if shown else "")))
            elif r.deadline and (r.deadline - as_of).days <= warn_days:
                alerts.append(Alert(t, "DEADLINE SOON", f"{r.describe()}: {(r.deadline - as_of).days} day(s) left, not met yet"))
        else:
            kind = {"kill": "KILL", "review": "REVIEW", "upgrade": "UPGRADE"}[r.type]
            if met and r.metric == DRAWDOWN and r.type == "kill":
                alerts.append(Alert(t, "EXIT LINE", f"down {usable[1]:.1f}% from entry, past the {r.value_text} exit line. "
                                    "This is the exit line you set in your losers rule. Information only: what you do is your call"))
            elif met and r.metric == DRAWDOWN and r.type == "review":
                alerts.append(Alert(t, "REVIEW", f"down {usable[1]:.1f}% from entry, past the {r.value_text} review line. "
                                    f"Your losers rule asks for a written re-underwrite in notes/ at this line, and no adding until "
                                    f"then. Exit line is {exit_line:g}%. Information only: what you do is your call"))
            elif met:
                alerts.append(Alert(t, kind, f"{r.describe()} ({shown})"))
            elif past and r.type == "upgrade" and status == "watch":
                alerts.append(Alert(t, "WATCH EXPIRED", f"{r.describe()}: deadline passed without the upgrade."
                                    " Watch is never open-ended: re-decide the status"))
            elif past:
                alerts.append(Alert(t, "RULE EXPIRED", f"{r.describe()}: deadline passed, did not fire"))
            elif r.type == "upgrade" and r.deadline and (r.deadline - as_of).days <= warn_days:
                alerts.append(Alert(t, "DEADLINE SOON", f"{r.describe()}: {(r.deadline - as_of).days} day(s) left, not met yet"))

    target = sheet.number("target price")
    if target and "price" in values:
        price = values["price"][1]
        if (price <= target) if short else (price >= target):
            alerts.append(Alert(t, "TARGET", f"price {price:g} has reached your target {target:g}. Winners rule: no "
                                "profit cap while the thesis holds. Re-check the thesis and raise the target, "
                                "or write down why it is finished"))
    if status in ("long", "short"):
        alerts += averaging_down(sheet, short)
        alerts += horizon_check(sheet, values, as_of, short)
    if not prices and status in ("long", "short"):
        gaps.append(f"{t}: no price file at data/prices/{t}.csv")
    return alerts, gaps


def averaging_down(sheet: rs.Sheet, short: bool) -> list[Alert]:
    """Adding to a loser needs a written re-underwrite first (a file named in the sheet)."""
    entry, add = sheet.number("entry price"), sheet.number("last add price")
    if not entry or not add:
        return []
    worse = add > entry if short else add < entry
    if not worse:
        return []
    note = sheet.get("re-underwrite note")
    note_path = sheet.path.parent / note if note else None
    add_date = sheet.date("last add date")
    if note_path and note_path.is_file():
        written = sheet.date("re-underwrite date") or _date_in_name(note_path)
        if not (written and add_date and written > add_date):
            return []
        problem = f"the re-underwrite is dated {written.isoformat()}, after the add on {add_date.isoformat()}"
    else:
        problem = "no re-underwrite note found" + (f" at {note}" if note else " (fill in 'Re-underwrite note')")
    side = "above" if short else "below"
    return [Alert(sheet.ticker, "AVERAGED DOWN", f"added at {add:g}, {side} the entry of {entry:g}, but {problem}. "
                  "Losers rule: no averaging down without a written re-underwrite first. The loser lines still "
                  "count from the original entry")]


def _date_in_name(path: Path) -> dt.date | None:
    import re
    m = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    try:
        return dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def horizon_check(sheet: rs.Sheet, values, as_of: dt.date, short: bool) -> list[Alert]:
    """Trade -> investment upgrade check, and the 'trade is spent' check."""
    if (sheet.get("horizon") or "trade").lower() != "trade" or DRAWDOWN not in values:
        return []
    gain = values["gain from entry"][1]
    catalyst = sheet.date("main catalyst date")
    ed = sheet.entry_date()
    months = sheet.number("timeframe (months)")
    over_time = bool(ed and months and (as_of - ed).days > months * 30.4)
    caught = bool(catalyst and as_of > catalyst)
    if not (caught or over_time):
        return []
    why = f"main catalyst ({catalyst.isoformat()}) has passed" if caught else f"the {months:g}-month timeframe is up"
    if gain > 0:
        return [Alert(sheet.ticker, "INVESTMENT CHECK", f"{why} and the idea is up {gain:.1f}% from entry. "
                      "Trade -> investment check: if the thesis is proven, rewrite it for 12 months with new "
                      "signposts and kill rules and set Horizon to investment; if not, the trade is finished")]
    return [Alert(sheet.ticker, "TRADE SPENT", f"{why} and the idea is {gain:+.1f}% from entry. The 1-3 month "
                  "thesis has had its test and is not working: re-underwrite in writing or close it")]


def run(pod: Path, as_of: dt.date, warn_days: int = 14) -> tuple[list[Alert], list[str], int]:
    alerts, gaps, checked = [], [], 0
    tracker_values = trackers.latest_values(pod, as_of)
    pos_day, held = pos.load_latest(pod, as_of)   # read-only Alpaca import, if you have run it
    old_book = pos.legacy(pod)
    for sheet_path in sorted((pod / "names").glob("*/rules_sheet.md")):
        sheet = rs.parse(sheet_path)
        if sheet.get("status").lower() not in CHECKED or not sheet.started:
            continue  # an untouched template is "not started", not a problem
        checked += 1
        prices = load_prices(pod / "data" / "prices" / f"{sheet.ticker}.csv", as_of)
        p = held.get(sheet.ticker.upper())
        if p and sheet.get("status").lower() in ("long", "short"):
            if not sheet.number("entry price") and pos._f(p.get("avg_entry_price")):
                # Alpaca is the source of truth for what you hold: its average cost is the entry until you
                # write one. Your rules sheet is never written to (your words only), and this is not a gap.
                sheet.status["entry price"] = p["avg_entry_price"]
            last = pos._f(p.get("current_price"))
            if last and (not prices or prices[-1][0] < pos_day):
                prices = prices + [(pos_day, last)]
        metrics = {**tracker_values, **load_metrics(sheet_path.parent / "metrics.csv", as_of)}
        a, g = check_sheet(sheet, prices, metrics, as_of, warn_days)
        alerts += a
        if sheet.ticker.upper() in old_book:   # opened before the pod: no entry date to give
            g = [x for x in g if "Entry date" not in x]
        gaps += g
    # Safety net: a position you hold whose sheet isn't Long/Short yet still gets the house loser lines,
    # measured from Alpaca's average cost, so real money is never unwatched while the sheet is being written.
    for t, p in sorted(held.items()):
        sp = pod / "names" / t / "rules_sheet.md"
        if sp.exists() and rs.parse(sp).get("status").lower() in ("long", "short"):
            continue
        avg = pos._f(p.get("avg_entry_price"))
        if not avg:
            continue
        side = (p.get("side") or "long").lower()
        stand_in = rs.Sheet(path=sp, status={"ticker": t, "status": side, "direction": side, "entry price": str(avg)})
        prices = load_prices(pod / "data" / "prices" / f"{t}.csv", as_of)
        last = pos._f(p.get("current_price"))
        if last and (not prices or prices[-1][0] < pos_day):
            prices = prices + [(pos_day, last)]
        a, _ = check_sheet(stand_in, prices, {}, as_of, warn_days)
        alerts += [x for x in a if x.kind in ("REVIEW", "EXIT LINE", "KILL")]
        checked += 1
    if held:
        quiet = collector.load_config(pod).get("held_exception", True)
        alerts += [Alert(t, k, m) for t, k, m in pos.check(pod, as_of)[1] if not (quiet and k == "NO RULES SHEET")]
    try:   # pairs are checked as one position: the pair's loss lines replace each leg's
        replaced, pair_alerts = pairs.monitor_alerts(pod, as_of, Alert)
    except Exception:
        replaced, pair_alerts = set(), []
    alerts = [a for a in alerts if not (a.ticker in replaced and a.kind in ("REVIEW", "EXIT LINE")
                                        and a.message.startswith("down "))] + pair_alerts
    exited = {a.ticker for a in alerts if a.kind == "EXIT LINE"}
    alerts = [a for a in alerts if not (a.kind == "REVIEW" and a.ticker in exited)]   # past the exit line says it all
    alerts.sort(key=lambda x: (ORDER.index(x.kind), x.ticker))
    return alerts, gaps, checked


def render(alerts: list[Alert], gaps: list[str], checked: int, as_of: dt.date) -> str:
    lines = [f"# Monitor: {as_of.isoformat()}", "", f"Checked {checked} open idea(s) (Watch, Long, Short)."]
    if not alerts:
        lines += ["", "No alerts. Nothing fired."]
    else:
        lines += ["", "| Alert | Ticker | What fired |", "|---|---|---|"]
        lines += [f"| {a.kind} | {a.ticker} | {a.message} |" for a in alerts]
        lines += ["", "Alerts are information only. Every decision is yours."]
    if gaps:
        lines += ["", "## Data gaps (rules that couldn't be checked)", ""] + [f"- {g}" for g in gaps]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD), help="pod folder (default: this one)")
    ap.add_argument("--as-of", help="date to check as of (YYYY-MM-DD), default today")
    ap.add_argument("--warn-days", type=int, default=14, help="warn this many days before a deadline")
    ap.add_argument("--save", action="store_true", help="save to alerts/<date>.md")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    pod = Path(a.pod)
    alerts, gaps, checked = run(pod, as_of, a.warn_days)
    text = render(alerts, gaps, checked, as_of)
    print(text)
    if a.save:
        (pod / "alerts").mkdir(exist_ok=True)
        out = pod / "alerts" / f"{as_of.isoformat()}.md"
        out.write_text(text, encoding="utf-8")
        print(f"Saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
