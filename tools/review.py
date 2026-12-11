"""Review helpers: thesis drift, "what changed since you last looked", and the weekly review. No AI.

thesis drift     A thesis written (or last reviewed) before the company's latest print is flagged: re-read it
                 against what was reported. The thesis date is a "Last reviewed: YYYY-MM-DD" line in
                 thesis.md if you write one, else the date the file was last saved. The latest print is the
                 newest of: a raw/ folder holding a 10-Q, 10-K, 8-K, transcript or release, and any earnings
                 card whose print date has passed.
changes          Everything in a name's folder that is new or changed since a moment (your last look):
                 new raw files, agent outputs, Checker reports, new metrics rows, the journal, and the price move.
weekly review    desk/weekly/YYYY-MM-DD.md, built on Sundays by daily.sh (or by hand): the week's alerts, agent
                 runs, calls opened and closed, drills, book risk, thesis drift, steps waiting on you, and the
                 next two weeks of catalysts. Facts only; the decisions stay yours.

Usage:
    python3 tools/review.py weekly [--as-of DATE] [--if-sunday]
    python3 tools/review.py drift names/CBRS
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import drills  # noqa: E402
import gatekeeper  # noqa: E402
import monitor  # noqa: E402
import pod_steps  # noqa: E402
import moves  # noqa: E402
import risk_flags  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
PRINT_FILES = re.compile(r"(?i)SEC_(10Q|10K|8K|20F|6K)|TRANSCRIPT|RELEASE")
SKIP = {"inputs", "packet", "substack"}


def latest_print(name_dir: Path, as_of: dt.date) -> dt.date | None:
    best = None
    raw = name_dir / "raw"
    if raw.exists():
        for d in raw.iterdir():
            try:
                day = dt.date.fromisoformat(d.name)
            except ValueError:
                continue
            if day <= as_of and d.is_dir() and any(PRINT_FILES.search(p.name) for p in d.iterdir()):
                best = max(best or day, day)
    for card in (name_dir / "earnings_cards").glob("*.md") if (name_dir / "earnings_cards").exists() else []:
        m = re.search(r"(?im)^\|\s*Print date\s*\|\s*(\d{4}-\d{2}-\d{2})", card.read_text(encoding="utf-8"))
        if m:
            day = dt.date.fromisoformat(m.group(1))
            if day <= as_of:
                best = max(best or day, day)
    return best


def thesis_date(name_dir: Path) -> dt.date | None:
    p = name_dir / "thesis.md"
    if not p.exists() or gatekeeper.own_words(p) < gatekeeper.MIN_WORDS:
        return None
    m = re.search(r"(?im)^\s*Last reviewed:\s*(\d{4}-\d{2}-\d{2})", p.read_text(encoding="utf-8"))
    if m:
        return dt.date.fromisoformat(m.group(1))
    return dt.date.fromtimestamp(p.stat().st_mtime)


def drift(name_dir: str | Path, as_of: dt.date | None = None) -> str | None:
    d = Path(name_dir)
    as_of = as_of or dt.date.today()
    th, pr = thesis_date(d), latest_print(d, as_of)
    if th and pr and th < pr:
        return (f"Thesis last written {th.isoformat()}, before the latest print ({pr.isoformat()}). Re-read it against "
                "what was reported; add a 'Last reviewed: YYYY-MM-DD' line once you have.")
    return None


YOUR_FILES = {"thesis.md": "your thesis", "memo.md": "your memo", "rules_sheet.md": "your rules sheet",
              "estimates.csv": "your estimates", "valuation.md": "your valuation", "reverse_dcf.json": "your reverse DCF",
              "notes/why_we_differ.md": "your view on why you differ", "notes/first_read.md": "your first read",
              "notes/journal.md": "your journal", "kpi_terms.txt": "your KPI words"}


def _words(stem: str) -> str:
    return stem.replace("_", " ").replace("-", " ").strip()


def changes_since(name_dir: str | Path, pod: Path, since: dt.datetime, limit: int = 12) -> list[str]:
    """What changed on a company since you last looked, in plain words. App bookkeeping files (the report's log
    and state, model logs, bundles) are left out: they change on their own and mean nothing to read."""
    d = Path(name_dir)
    t = d.name
    cut = since.timestamp()
    out, raw_new, drafts_new, approved = [], [], 0, []
    for p in sorted(d.rglob("*"), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
        if not p.is_file() or set(p.relative_to(d).parts) & SKIP or p.name.startswith(".") or p.name == "raw_manifest.json":
            continue
        if p.stat().st_mtime <= cut:
            continue
        rel = p.relative_to(d).as_posix()
        if rel.startswith("raw/"):
            if p.name != "README.md":
                raw_new.append(p.name)
        elif rel.startswith("agents/"):
            if p.suffix == ".md" and p.name != "README.md":
                drafts_new += 1
        elif rel.startswith("report/"):
            if p.suffix == ".md":
                approved.append(_words(p.stem))
        elif rel.startswith("check_reports/"):
            out.append("a new memo check report")
        elif rel.startswith("earnings_cards/"):
            out.append(f"your earnings card for {p.stem}")
        elif rel == "metrics.csv":
            n = 0
            with open(p, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    try:
                        if dt.date.fromisoformat((r.get("date") or "")[:10]) >= since.date():
                            n += 1
                    except ValueError:
                        pass
            out.append(f"{n} new number{'s' if n != 1 else ''} in the metrics" if n else "the metrics were edited")
        elif rel in YOUR_FILES:
            out.append(f"{YOUR_FILES[rel]} was saved")
        elif rel.startswith("notes/") and p.suffix == ".md":
            out.append(f"your notes: {_words(p.stem)}")
        # anything else (models/ logs, json state, csv copies) is the app's own bookkeeping: not worth a line
    if approved:
        out.insert(0, "you approved " + ", ".join(sorted(set(approved))))
    if drafts_new:
        out.insert(0, f"{drafts_new} new or updated draft{'s' if drafts_new != 1 else ''} from the research helpers")
    if raw_new:
        out.insert(0, f"new filings and calls: {raw_summary(raw_new)}")
    px = book_risk.load_prices(pod, t.upper(), dt.date.today())
    if px:
        days = sorted(px)
        before = [x for x in days if x <= since.date()]
        if before and days[-1] > before[-1]:
            move = (px[days[-1]] / px[before[-1]] - 1) * 100
            out.append(f"price {move:+.1f}% since {before[-1]:%-d %b}")
    return out[:limit]


def raw_kind(filename: str) -> str:
    """'CBRS_SEC_8K_2026-09-30__x.htm' -> 'SEC 8K'; 'CBRS_TRANSCRIPT_2026Q3__x.pdf' -> 'TRANSCRIPT'."""
    head = filename.split("__", 1)[0]
    parts = head.split("_")
    if len(parts) >= 3:
        src, typ = parts[1], parts[2]
        if src == "SEC":
            return f"Form {typ}" if typ.isdigit() else f"{src} {typ}"
        return src if not typ or typ[:1].isdigit() or typ.startswith("FY") else f"{src} {typ}"
    return parts[1] if len(parts) == 2 else "other"


def raw_summary(filenames: list[str]) -> str:
    """'3x SEC 8K, 2x SEC EX99, 1x TRANSCRIPT': one short line instead of a list of long file names."""
    counts: dict[str, int] = {}
    for f in filenames:
        k = raw_kind(f)
        counts[k] = counts.get(k, 0) + 1
    return ", ".join(f"{n}\u00d7 {k}" for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def new_raw_files(name_dir: str | Path, since: dt.datetime) -> list[str]:
    """Raw file names added after `since`, newest first (the expandable detail under the summary)."""
    d = Path(name_dir) / "raw"
    if not d.exists():
        return []
    cut = since.timestamp()
    files = [p for p in d.rglob("*") if p.is_file() and not p.name.startswith(".")
             and p.name not in ("README.md", "raw_manifest.json") and p.stat().st_mtime > cut]
    return [p.name for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)]


# ---------- "last looked" state (the app's own memory, not your files) ----------

def _state_path(pod: Path) -> Path:
    return pod / "data" / "app_state.json"


def load_state(pod: Path) -> dict:
    try:
        return json.loads(_state_path(pod).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mark_seen(pod: Path, ticker: str, now: dt.datetime | None = None, gap_minutes: int = 30) -> None:
    """A visit counts as new when it starts more than gap_minutes after the last one."""
    now = now or dt.datetime.now()
    st = load_state(pod)
    seen = st.setdefault("seen", {}).setdefault(ticker, {})
    cur = seen.get("now")
    if not cur or now - dt.datetime.fromisoformat(cur) > dt.timedelta(minutes=gap_minutes):
        seen["last"] = cur
    seen["now"] = now.isoformat(timespec="seconds")
    p = _state_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, indent=1), encoding="utf-8")


def last_seen(pod: Path, ticker: str) -> dt.datetime | None:
    v = load_state(pod).get("seen", {}).get(ticker, {})
    v = v.get("last") or None
    return dt.datetime.fromisoformat(v) if v else None


# ---------- weekly review ----------

def _dated(folder: Path, start: dt.date, end: dt.date, pattern: str = "*.md") -> list[Path]:
    out = []
    for p in sorted(folder.glob(pattern)) if folder.exists() else []:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        if m and start <= dt.date.fromisoformat(m.group(1)) <= end:
            out.append(p)
    return out


def weekly(pod: Path = POD, as_of: dt.date | None = None) -> str:
    as_of = as_of or dt.date.today()
    start = as_of - dt.timedelta(days=6)
    out = [f"# Weekly review: week to {as_of.strftime('%A %d %B %Y')}", "",
           "Built by tools/review.py from the pod's files. Facts only: every decision is yours.", ""]

    out += sunday_sections(pod, as_of)

    kinds: dict[str, int] = {}
    for p in _dated(pod / "alerts", start, as_of):
        for k in re.findall(r"(?m)^\|\s*([A-Z][A-Z ]+?)\s*\|\s*[A-Z0-9.\-]+\s*\|", p.read_text(encoding="utf-8")):
            if k != "Alert":
                kinds[k] = kinds.get(k, 0) + 1
    alerts_now, _, _ = monitor.run(pod, as_of)
    out += ["## Alerts", f"Today: {len(alerts_now)}. This week's alert files: "
            + (", ".join(f"{k} x{n}" for k, n in sorted(kinds.items())) or "none") + ".", ""]
    out += [f"- {a.ticker}: {a.kind}: {a.message}" for a in alerts_now[:15]]

    out += ["", "## Steps waiting on you"]
    names = sorted(p for p in (pod / "names").glob("*") if p.is_dir())
    waiting, drifting = [], []
    for d in names:
        try:
            steps = pod_steps.walk(d, pod, as_of, alerts=alerts_now)
        except Exception:
            continue
        cur = next((s for s in steps if s.num <= 8 and s.state != "done"), None)
        if cur and cur.state == "you":
            waiting.append(f"- {d.name}: step {cur.num} {cur.title}: {cur.todo or cur.detail}")
        dr = drift(d, as_of)
        if dr:
            drifting.append(f"- {d.name}: {dr}")
    out += waiting or ["- none"]
    out += ["", "## Thesis drift"] + (drifting or ["- none: every thesis is newer than its latest print"])

    runs = []
    for p in sorted((pod / "runs").glob("*/run.json")) if (pod / "runs").exists() else []:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            if start.isoformat() <= r.get("started", "")[:10] <= as_of.isoformat():
                runs.append(r)
        except (OSError, ValueError):
            continue
    out += ["", "## Agent runs", f"{len(runs)} run(s); output checks: "
            f"{sum(r.get('check') == 'PASS' for r in runs)} PASS, {sum(r.get('check') == 'FAIL' for r in runs)} FAIL."]
    out += [f"- {r.get('started', '')[:10]} {r['agent']} {r.get('ticker', '')}: {r.get('status')} {r.get('check', '')}"
            for r in runs[-10:]]

    calls = []
    log = pod / "calls" / "call_log.csv"
    if log.exists():
        with open(log, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                for k, word in (("open_date", "opened"), ("close_date", "closed")):
                    v = (r.get(k) or "")[:10]
                    if v and start.isoformat() <= v <= as_of.isoformat():
                        calls.append(f"- {word}: {r.get('call_id')} {r.get('ticker')} {r.get('direction')} "
                                     f"({r.get('confidence_pct')}%)" + (f", outcome {r.get('outcome')}" if word == "closed" else ""))
    out += ["", "## Calls"] + (calls or ["- none opened or closed this week"])

    s = drills.score(pod)
    week = [a for a in drills.answers(pod) if start.isoformat() <= a.get("date", "") <= as_of.isoformat()]
    out += ["", "## Calibration drills",
            (f"{len(week)} this week. Brier (last {s['last']}): {s['brier']:.3f} (0 perfect, 0.25 = always 50%)."
             if s["n"] else "None answered yet: the box is on the Today screen.")]

    r = book_risk.analyse(pod, as_of)
    out += ["", "## Book risk"]
    if r["holdings"]:
        out.append(f"Gross {r['gross']:.0f}%, net {r['net']:+.0f}%"
                   + (f", book beta {r['book_beta']:+.2f}" if r["book_beta"] is not None else "") + f" ({r['source']}).")
        out += [f"- {f}" for f in r["flags"]] or ["- no concentration or same-bet flags"]
    else:
        out.append("No open positions found.")

    up = []
    cal = pod / "desk" / "calendar.csv"
    if cal.exists():
        with open(cal, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    d = dt.date.fromisoformat((row.get("date") or "")[:10])
                except ValueError:
                    continue
                if as_of < d <= as_of + dt.timedelta(days=14):
                    up.append((d, f"- {d.strftime('%a %d %b')}: {row.get('ticker', '')} {row.get('event', '')}"))
    out += ["", "## Next two weeks"] + ([x for _, x in sorted(up)] or ["- nothing on the calendar"])
    return "\n".join(out) + "\n"


def sunday_sections(pod: Path, as_of: dt.date) -> list[str]:
    """The Sunday part: what drove each position (the stock itself or semis), signposts due in 2 weeks, names held
    30+ days with no progress, risk flags, and the most complete research (a candidate for a Substack piece)."""
    out = ["## What drove each position this week",
           "The week's return split into the part semis (SMH) explain, given how closely the stock usually follows "
           "them (beta, last 60 trading days), and the part that is the stock's own.", ""]
    book = risk_flags._book(pod, as_of)
    for t, side in sorted(book.items()):
        px = sorted(book_risk.load_prices(pod, t, as_of).items())
        smh = sorted(book_risk.load_prices(pod, moves.BENCH, as_of).items())
        r, m = moves._ret(px, 5), moves._ret(smh, 5)
        b = moves.semis_beta(pod, t, as_of)
        if r is None or m is None:
            out.append(f"- {t} ({side}): not enough prices this week.")
            continue
        sector = (b if b is not None else 1.0) * m
        out.append(f"- {t} ({side}): {r:+.1f}% this week. Semis explain about {sector:+.1f}%"
                   f"{'' if b is not None else ' (beta assumed 1.0)'}; the stock's own part is {r - sector:+.1f} points.")
    if not book:
        out.append("- no open positions found")
    due = []
    for sp in sorted((pod / "names").glob("*/rules_sheet.md")):
        sh = rs.parse(sp)
        if (sh.get("status") or "").lower() not in ("watch", "long", "short"):
            continue
        for r in sh.rules:
            if r.deadline and as_of <= r.deadline <= as_of + dt.timedelta(days=14):
                due.append((r.deadline, f"- {r.deadline:%a %d %b}: {sh.ticker} {r.type}: {r.describe()}"))
    out += ["", "## Signposts and rules due in the next two weeks"] + ([x for _, x in sorted(due)] or ["- none"])
    stuck = []
    for t in sorted(book):
        sp = pod / "names" / t / "rules_sheet.md"
        sh = rs.parse(sp) if sp.exists() else None
        ed, entry = (sh.entry_date(), sh.number("entry price")) if sh else (None, None)
        px = sorted(book_risk.load_prices(pod, t, as_of).items())
        if ed and entry and px and (as_of - ed).days >= 30:
            g_ = (px[-1][1] / entry - 1) * 100 * (-1 if book[t] == "short" else 1)
            if abs(g_) < 5:
                stuck.append(f"- {t}: held {(as_of - ed).days} days, {g_:+.1f}% from entry.")
    out += ["", "## Held 30+ days with little progress"] + (stuck or ["- none"])
    flags = risk_flags.all_flags(pod, as_of)
    out += ["", "## Risk flags"] + ([f"- {f['kind']}: {f['title']}" for f in flags] or ["- none"])
    best = None
    for d in sorted(p for p in (pod / "names").glob("*") if p.is_dir()):
        rep = d / "report"
        secs = [p for p in rep.glob("*.md")] if rep.exists() else []
        fresh = [p for p in secs if dt.date.fromtimestamp(p.stat().st_mtime) >= as_of - dt.timedelta(days=7)]
        if secs and fresh and (best is None or len(secs) > best[1]):
            best = (d.name, len(secs))
    out += ["", "## Closest to a Substack piece",
            (f"- {best[0]}: {best[1]} report section(s) approved, at least one this week. The X thread kit and the "
             "exhibits tool lay it out; the words are yours." if best else "- nothing approved into a report this week")]
    return out + [""]


def save_weekly(pod: Path = POD, as_of: dt.date | None = None) -> Path:
    as_of = as_of or dt.date.today()
    p = pod / "desk" / "weekly" / f"{as_of.isoformat()}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(weekly(pod, as_of), encoding="utf-8")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("weekly")
    w.add_argument("--as-of")
    w.add_argument("--if-sunday", action="store_true", help="only on Sundays (for daily.sh)")
    dr = sub.add_parser("drift")
    dr.add_argument("name_dir")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "weekly":
        as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
        if a.if_sunday and as_of.weekday() != 6:
            return 0
        print(f"Weekly review saved: {save_weekly(pod, as_of)}")
        return 0
    print(drift(a.name_dir) or "No drift: the thesis is newer than the latest print.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
