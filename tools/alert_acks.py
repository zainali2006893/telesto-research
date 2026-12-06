"""Acknowledge or snooze Monitor alerts, so a decision you've already made stops cluttering Today.

No AI, no trading. This only changes what the app SHOWS: the Monitor still checks every rule every
day and still writes every alert to alerts/. Nothing here touches your rules sheet or call log.

    Acknowledge   hide this alert while it keeps firing. If it stops firing and later fires again,
                  it comes back (a new breach is new news).
    Snooze 7d     hide it for 7 days, then it comes back if it is still firing.
    Undo          show it again now.

An alert is known by ticker + kind (e.g. "AXTI|EXIT LINE"), because its message carries today's
price and changes every day. State lives in alerts/acks.json (gitignored with the rest of alerts/).

Usage:
    python3 tools/alert_acks.py list
    python3 tools/alert_acks.py ack AXTI "EXIT LINE"
    python3 tools/alert_acks.py snooze AXTI "EXIT LINE" [--days 7]
    python3 tools/alert_acks.py undo AXTI "EXIT LINE"
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
SNOOZE_DAYS = 7


def key(ticker: str, kind: str) -> str:
    return f"{ticker.strip().upper()}|{kind.strip().upper()}"


def path(pod: Path) -> Path:
    return pod / "alerts" / "acks.json"


def load(pod: Path) -> dict:
    p = path(pod)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(pod: Path, data: dict) -> None:
    p = path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def ack(pod: Path, ticker: str, kind: str, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    data = load(pod)
    data[key(ticker, kind)] = {"mode": "ack", "on": today.isoformat()}
    save(pod, data)
    return data[key(ticker, kind)]


def snooze(pod: Path, ticker: str, kind: str, days: int = SNOOZE_DAYS, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    data = load(pod)
    data[key(ticker, kind)] = {"mode": "snooze", "on": today.isoformat(),
                               "until": (today + dt.timedelta(days=days)).isoformat()}
    save(pod, data)
    return data[key(ticker, kind)]


def undo(pod: Path, ticker: str, kind: str) -> bool:
    data = load(pod)
    hit = data.pop(key(ticker, kind), None)
    if hit is not None:
        save(pod, data)
    return hit is not None


def hidden(entry: dict | None, today: dt.date) -> bool:
    if not entry:
        return False
    if entry.get("mode") == "snooze":
        try:
            return today < dt.date.fromisoformat(entry.get("until", ""))
        except ValueError:
            return False
    return entry.get("mode") == "ack"


def split(pod: Path, alerts: list, today: dt.date | None = None, prune: bool = True) -> tuple[list, list]:
    """(shown, hidden) for today's alerts. With prune=True, acknowledgements for alerts that no
    longer fire are dropped (so a fresh breach shows again), and expired snoozes are cleared."""
    today = today or dt.date.today()
    data = load(pod)
    firing = {key(a.ticker, a.kind) for a in alerts}
    shown, quiet = [], []
    for a in alerts:
        (quiet if hidden(data.get(key(a.ticker, a.kind)), today) else shown).append(a)
    if prune:
        keep = {k: v for k, v in data.items() if k in firing and (v.get("mode") == "ack" or hidden(v, today))}
        if keep != data:
            save(pod, keep)
    return shown, quiet


def describe(entry: dict) -> str:
    if entry.get("mode") == "snooze":
        return f"snoozed until {entry.get('until', '?')}"
    return f"acknowledged {entry.get('on', '')}".strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("ack", "snooze", "undo"):
        s = sub.add_parser(name)
        s.add_argument("ticker")
        s.add_argument("kind")
        if name == "snooze":
            s.add_argument("--days", type=int, default=SNOOZE_DAYS)
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "list":
        data = load(pod)
        for k, v in sorted(data.items()):
            print(f"{k}: {describe(v)}")
        if not data:
            print("Nothing acknowledged or snoozed.")
        return 0
    if a.cmd == "ack":
        ack(pod, a.ticker, a.kind)
    elif a.cmd == "snooze":
        snooze(pod, a.ticker, a.kind, a.days)
    else:
        print("undone" if undo(pod, a.ticker, a.kind) else "nothing to undo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
