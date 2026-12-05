#!/usr/bin/env python3
"""Your X watch list and post log (manual: the X API costs money, so nothing here reads X).

    desk/x_accounts.csv   handle,url,added,note    the accounts you follow for the pod
    desk/x_log.csv        date,account,url,summary,tickers    posts worth keeping, in your words

    python3 tools/xlog.py add https://x.com/SomeOne/status/123 "what it says, in your words" NVDA,CBRS
    python3 tools/xlog.py follow SomeOne "why you follow them"
    python3 tools/xlog.py list

Every post is dated the day you log it (point in time). Summaries are yours; agents only read this file.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
ACCOUNT_FIELDS = ["handle", "url", "added", "note"]
LOG_FIELDS = ["date", "account", "url", "summary", "tickers"]
URL_RE = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})(?:/status/(\d+))?/?(?:\?.*)?$")


def _rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _append(p: Path, fields: list[str], row: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists() or not p.read_text(encoding="utf-8").strip()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow(row)


def accounts(pod: Path = POD) -> list[dict]:
    return [r for r in _rows(pod / "desk" / "x_accounts.csv") if r.get("handle")]


def log(pod: Path = POD) -> list[dict]:
    return _rows(pod / "desk" / "x_log.csv")


def follow(pod: Path, handle: str, note: str = "", today: dt.date | None = None) -> bool:
    handle = handle.strip().lstrip("@")
    m = URL_RE.match(handle)
    handle = m.group(1) if m else handle
    if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", handle):
        raise ValueError(f"'{handle}' isn't an X handle")
    if handle.lower() in {a["handle"].lower() for a in accounts(pod)}:
        return False
    _append(pod / "desk" / "x_accounts.csv", ACCOUNT_FIELDS, {"handle": handle, "url": f"https://x.com/{handle}",
                                                               "added": (today or dt.date.today()).isoformat(), "note": note})
    return True


def add(pod: Path, url: str, summary: str, tickers: str = "", today: dt.date | None = None) -> dict:
    m = URL_RE.match(url.strip())
    if not m or not m.group(2):
        raise ValueError("give the post's link, like https://x.com/handle/status/123")
    if not summary.strip():
        raise ValueError("write a one-line summary in your words")
    if any(r.get("url") == url.strip() for r in log(pod)):
        raise ValueError("that post is already in the log")
    tick = ",".join(t.strip().upper() for t in tickers.replace(" ", ",").split(",") if t.strip())
    row = {"date": (today or dt.date.today()).isoformat(), "account": m.group(1), "url": url.strip(),
           "summary": " ".join(summary.split()), "tickers": tick}
    _append(pod / "desk" / "x_log.csv", LOG_FIELDS, row)
    row["followed"] = m.group(1).lower() in {a["handle"].lower() for a in accounts(pod)}
    return row


def counts(pod: Path = POD) -> dict[str, tuple[int, str]]:
    """Posts logged per account (lower-case handle) and the latest date."""
    out: dict[str, tuple[int, str]] = {}
    for r in log(pod):
        h = (r.get("account") or "").lstrip("@").lower()
        n, last = out.get(h, (0, ""))
        out[h] = (n + 1, max(last, r.get("date", "")))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("url")
    a.add_argument("summary")
    a.add_argument("tickers", nargs="?", default="")
    f = sub.add_parser("follow")
    f.add_argument("handle")
    f.add_argument("note", nargs="?", default="")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    pod = Path(args.pod)
    try:
        if args.cmd == "add":
            row = add(pod, args.url, args.summary, args.tickers)
            print(f"Logged @{row['account']} ({row['date']})." + ("" if row["followed"] else
                  f" Not on your list: python3 tools/xlog.py follow {row['account']}"))
        elif args.cmd == "follow":
            print("Added." if follow(pod, args.handle, args.note) else "Already on your list.")
        else:
            c = counts(pod)
            for r in accounts(pod):
                n, last = c.get(r["handle"].lower(), (0, ""))
                print(f"@{r['handle']:18} {n:3} logged" + (f", last {last}" if last else ""))
    except ValueError as ex:
        print(f"Not done: {ex}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
