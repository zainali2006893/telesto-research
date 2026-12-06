"""Positions: a READ-ONLY copy of what you hold in Alpaca, so the Monitor knows your real entry prices.

The pod never trades. This tool only ever sends two GET requests to Alpaca:
    GET /v2/account     your book's equity (to work out each position's % of the book)
    GET /v2/positions   what you hold: ticker, side, quantity, average entry price, current price
There is no order code here and no way to send anything other than those two GETs (a test checks this).

What it saves (private: your own account data, never publish it):
    data/positions/YYYY-MM-DD.csv   one row per position, dated the day you imported it

What it checks (`show`, and the Monitor does the same every day):
    NO RULES SHEET  you hold it but names/TICKER/rules_sheet.md is missing, or its status isn't Long/Short
    STATUS CHECK    the sheet says Long but you are short in Alpaca (or the other way round)
    OVER SIZE       the position is above the sheet's Max size (house rule: 10% of the book)
    ENTRY CHECK     Alpaca's average cost differs from the sheet's Entry price by more than 2%.
                    Usually that means you added. The sheet's entry stays the reference for the
                    loser lines (adding never resets it); fill in Last add date / Last add price.
    It also prints the review and exit PRICES that your Risk line implies, so you can see the lines.

Usage (Terminal, in the pod folder):
    ./pod setup alpaca          (once: keys go in .env, which git ignores; or export the two env variables)
    python3 tools/positions.py import            # paper account (default)
    python3 tools/positions.py import --live     # your live account, still read-only
    python3 tools/positions.py show [--as-of DATE]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpaca_keys  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
# Account hosts. Only the two read paths below are ever added to them.
HOSTS = {"paper": "https://paper-api.alpaca.markets", "live": "https://api.alpaca.markets"}
READ_PATHS = ("/v2/account", "/v2/positions", "/v2/account/portfolio/history")
FIELDS = ["date", "ticker", "side", "qty", "avg_entry_price", "current_price", "market_value",
          "unrealized_pl_pct", "pct_of_book", "account"]
ENTRY_TOLERANCE = 2.0   # % gap between Alpaca average cost and the sheet's entry before we say so
MAX_SIZE = 10.0         # house rule 9, unless the sheet's Risk line says otherwise
REVIEW_LINE, EXIT_LINE = 10.0, 20.0

Getter = Callable[[str, dict], bytes]


def http_get(url: str, headers: dict) -> bytes:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def read(host: str, path: str, headers: dict, get: Getter, params: dict | None = None) -> object:
    """The only way this module talks to Alpaca: a GET on one of the read paths."""
    if path not in READ_PATHS:
        raise ValueError(f"positions.py only reads {READ_PATHS}; refused {path}")
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    return json.loads(get(host + path + q, headers))


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def import_positions(pod: Path, account: str = "paper", get: Getter = http_get, env: dict | None = None,
                     today: dt.date | None = None) -> Path:
    env = env if env is not None else alpaca_keys.load(pod)
    key, secret = env.get("ALPACA_API_KEY_ID"), env.get("ALPACA_API_SECRET_KEY")
    if not key or not secret:
        raise SystemExit("Alpaca isn't linked yet: run ./pod setup alpaca (or set ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY).")
    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
    host = HOSTS[account]
    acct = read(host, "/v2/account", headers, get)
    equity = _f(acct.get("equity")) or _f(acct.get("portfolio_value"))
    rows = []
    today = today or dt.date.today()
    for p in read(host, "/v2/positions", headers, get):
        mv = _f(p.get("market_value"))
        plpc = _f(p.get("unrealized_plpc"))
        rows.append({
            "date": today.isoformat(), "ticker": p.get("symbol", "").upper(), "side": p.get("side", ""),
            "qty": p.get("qty", ""), "avg_entry_price": p.get("avg_entry_price", ""),
            "current_price": p.get("current_price", ""), "market_value": p.get("market_value", ""),
            "unrealized_pl_pct": f"{plpc * 100:.2f}" if plpc is not None else "",
            "pct_of_book": f"{abs(mv) / equity * 100:.2f}" if (mv is not None and equity) else "",
            "account": account,
        })
    out_dir = pod / "data" / "positions"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "account.json").write_text(json.dumps({   # no extra request: from the /v2/account reply above
        "date": today.isoformat(), "account": account, "equity": _f(acct.get("equity")),
        "last_equity": _f(acct.get("last_equity")), "cash": _f(acct.get("cash")),
        "long_market_value": _f(acct.get("long_market_value")), "short_market_value": _f(acct.get("short_market_value"))},
        indent=1))
    out = out_dir / f"{today.isoformat()}.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["ticker"]))
    return out


HISTORY_FIELDS = ["date", "equity", "profit_loss"]


def import_history(pod: Path, account: str = "paper", get: Getter = http_get, env: dict | None = None) -> Path:
    """Daily account value since the account opened (GET /v2/account/portfolio/history) -> data/positions/history.csv."""
    env = env if env is not None else alpaca_keys.load(pod)
    headers = {"APCA-API-KEY-ID": env["ALPACA_API_KEY_ID"], "APCA-API-SECRET-KEY": env["ALPACA_API_SECRET_KEY"]}
    h = read(HOSTS[account], "/v2/account/portfolio/history", headers, get, {"period": "all", "timeframe": "1D"})
    rows = []
    for ts, eq, pl in zip(h.get("timestamp") or [], h.get("equity") or [], h.get("profit_loss") or []):
        if eq is None:
            continue
        d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).date()
        rows.append({"date": d.isoformat(), "equity": eq, "profit_loss": pl if pl is not None else 0})
    out = pod / "data" / "positions" / "history.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return out


LEGACY_KEY = "legacy_pre_system"


def legacy(pod: Path) -> set[str]:
    """Positions you opened before the pod existed (pod_config.json "legacy_pre_system": ["AXTI", ...]).
    They get a "pre-system" tag, a retro write-up instead of a first read, and no entry-date gaps."""
    try:
        cfg = json.loads((pod / "pod_config.json").read_text())
    except (OSError, ValueError):
        return set()
    return {str(t).upper() for t in (cfg.get(LEGACY_KEY) or []) if str(t).strip()}


def set_legacy(pod: Path, ticker: str, on: bool) -> set[str]:
    """Add or remove one ticker from the legacy list in pod_config.json, keeping every other setting."""
    p = pod / "pod_config.json"
    try:
        cfg = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        raise ValueError("pod_config.json isn't valid JSON: fix it by hand first")
    cur = {str(t).upper() for t in (cfg.get(LEGACY_KEY) or [])}
    cur = (cur | {ticker.upper()}) if on else (cur - {ticker.upper()})
    cfg[LEGACY_KEY] = sorted(cur)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    tmp.replace(p)
    return cur


def load_latest(pod: Path, as_of: dt.date) -> tuple[dt.date | None, dict[str, dict]]:
    """The newest positions file dated on or before as_of (point in time)."""
    best = None
    for p in (pod / "data" / "positions").glob("*.csv"):
        try:
            d = dt.date.fromisoformat(p.stem)
        except ValueError:
            continue
        if d <= as_of and (best is None or d > best[0]):
            best = (d, p)
    if not best:
        return None, {}
    with open(best[1], newline="") as f:
        return best[0], {r["ticker"].upper(): r for r in csv.DictReader(f) if r.get("ticker")}


def lines_for(sheet: rs.Sheet, entry: float, short: bool) -> dict[str, float]:
    review = sheet.risk_number("review line", REVIEW_LINE)
    exit_ = sheet.risk_number("exit line", None) or sheet.risk_number("kill line", EXIT_LINE)
    sign = 1 if short else -1
    return {"review_pct": review, "exit_pct": exit_,
            "review_price": entry * (1 + sign * review / 100), "exit_price": entry * (1 + sign * exit_ / 100)}


def check(pod: Path, as_of: dt.date) -> tuple[dt.date | None, list[tuple[str, str, str]], list[dict]]:
    """Returns (positions date, findings as (ticker, kind, message), one summary row per position)."""
    day, held = load_latest(pod, as_of)
    findings, table = [], []
    for t, pos in sorted(held.items()):
        side = (pos.get("side") or "long").lower()
        short = side == "short"
        avg = _f(pos.get("avg_entry_price"))
        pct = _f(pos.get("pct_of_book"))
        sheet_path = pod / "names" / t / "rules_sheet.md"
        row = {"ticker": t, "side": side, "pct_of_book": pct, "avg_entry": avg,
               "current": _f(pos.get("current_price")), "status": "", "sheet_entry": None, "lines": None}
        if not sheet_path.exists():
            findings.append((t, "NO RULES SHEET", f"you hold {t} ({side}) in Alpaca but there is no names/{t}/rules_sheet.md, "
                             "so the Monitor checks only the house loser lines from Alpaca's average cost. Start one with tools/new_name.py"))
            if avg:
                row["lines"] = {"review_pct": REVIEW_LINE, "exit_pct": EXIT_LINE,
                                "review_price": avg * (1 + (1 if short else -1) * REVIEW_LINE / 100),
                                "exit_price": avg * (1 + (1 if short else -1) * EXIT_LINE / 100)}
            table.append(row)
            continue
        sheet = rs.parse(sheet_path)
        status = sheet.get("status").lower()
        row["status"] = sheet.get("status")
        if status not in ("long", "short"):
            findings.append((t, "NO RULES SHEET", f"you hold {t} in Alpaca but its rules sheet says '{sheet.get('status') or 'no status'}'. "
                             "Until you set Status to Long or Short, the Monitor checks only the house loser lines "
                             f"({REVIEW_LINE:g}% review, {EXIT_LINE:g}% exit) from Alpaca's average cost"))
        elif (status == "short") != short:
            findings.append((t, "STATUS CHECK", f"the rules sheet says {status} but Alpaca shows a {side} position"))
        max_size = sheet.risk_number("max size", MAX_SIZE)
        if pct is not None and pct > max_size:
            findings.append((t, "OVER SIZE", f"{pct:.1f}% of the book in Alpaca, above the {max_size:g}% max size "
                             "(house rule 9). Information only: every decision is yours"))
        entry = sheet.number("entry price")
        row["sheet_entry"] = entry
        if entry and avg and abs(avg - entry) / entry * 100 > ENTRY_TOLERANCE:
            findings.append((t, "ENTRY CHECK", f"Alpaca average cost {avg:g} vs rules sheet entry {entry:g}. If you added, "
                             "fill in Last add date / Last add price; the sheet entry stays the reference for the loser lines"))
        ref = entry or avg
        if ref:
            row["lines"] = lines_for(sheet, ref, short)
        table.append(row)
    return day, findings, table


def render(day, findings, table, as_of: dt.date) -> str:
    out = [f"# Positions (read-only copy from Alpaca) as of {as_of.isoformat()}", ""]
    if not day:
        return "\n".join(out + ["No positions imported yet. Run: python3 tools/positions.py import", ""])
    out += [f"Imported {day.isoformat()}. Prices here are from the import, not live.", "",
            "| Ticker | Side | % of book | Entry (sheet) | Alpaca avg | Last | Review price | Exit price | Sheet status |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in table:
        ln = r["lines"] or {}
        fmt = lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else "-"  # noqa: E731
        out.append(f"| {r['ticker']} | {r['side']} | {fmt(r['pct_of_book'])} | {fmt(r['sheet_entry'])} | {fmt(r['avg_entry'])} "
                   f"| {fmt(r['current'])} | {fmt(ln.get('review_price'))} | {fmt(ln.get('exit_price'))} | {r['status'] or 'none'} |")
    out += ["", "Review and exit prices come from the rules sheet's entry and Risk line (or the Alpaca average "
            "cost and the house defaults if there is no sheet)."]
    if findings:
        out += ["", "## Needs a look", ""] + [f"- **{k}** {t}: {m}" for t, k, m in findings]
    out += ["", "Information only. The pod never places, times or sizes a trade."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import", help="read your positions from Alpaca (GET only)")
    i.add_argument("--live", action="store_true", help="read the live account (default: ALPACA_ACCOUNT in .env, else paper)")
    s = sub.add_parser("show", help="positions vs rules sheets, with review/exit prices")
    s.add_argument("--as-of")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "import":
        out = import_positions(pod, "live" if a.live else alpaca_keys.load(pod)["ALPACA_ACCOUNT"])
        print(f"Saved {out} (private: never publish this file)")
        a.as_of = None
    as_of = dt.date.fromisoformat(a.as_of) if getattr(a, "as_of", None) else dt.date.today()
    print(render(*check(pod, as_of), as_of))
    return 0


if __name__ == "__main__":
    sys.exit(main())
