"""The daily data run, inside the app: new filings, SEC numbers and free data arrive without you.

The app runs this once a day, the first time it is open after 6 AM (your Mac's clock). It runs the free, mechanical
steps of daily.sh one after another in the background. Prices and positions are left to the app's 15-minute Alpaca
refresh. No AI, no tokens, nothing that trades. If you run `bash daily.sh` yourself, it records the day as done
too, so the app won't run it twice.

    python3 tools/daily_run.py            run now (same as the app does), then print what happened
    python3 tools/daily_run.py --mark     record today as done (daily.sh calls this at its end)
    python3 tools/daily_run.py --status   the "data as of" line, as text

It also builds the "Data as of" line on Morning: one date per source, amber when a source is more than
STALE_DAYS old, so a gap is visible instead of silent.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
START_HOUR = 6          # the run waits until this hour (local time), so it picks up the overnight filings
STALE_DAYS = 2          # a source older than this is shown in amber
STEP_TIMEOUT = 900      # seconds: one slow step never holds the rest forever
LOCK_MAX_AGE = 3 * 3600  # a lock older than this was left by a run that died
STATE = Path("data") / "daily_run.json"
LOCK = Path("runs") / "daily.lock"
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")

# (label, arguments after python3, needs the SEC contact). Same order as daily.sh, without Alpaca and the
# idea universe (the app's 15-minute refresh does those) and without the static dashboard page.
STEPS = [
    ("SEC filings (last 30 days)", ["tools/collector.py", "sec", "--days", "30"], True),
    ("SEC reported numbers (XBRL)", ["tools/collector.py", "xbrl"], True),
    ("Capex ledger", ["tools/capex_ledger.py", "fetch"], True),
    ("Macro series", ["tools/collector.py", "macro"], False),
    ("File new downloads into raw/", ["tools/filer.py"], False),
    ("Short-side data", ["tools/collector.py", "short"], False),
    ("Short panels", ["tools/short_panel.py", "all", "--save"], False),
    ("Guidance ledgers", ["tools/guidance.py", "all"], False),
    ("What changed", ["tools/changes.py", "all"], False),
    ("Free trackers", ["tools/trackers.py", "run"], False),
    ("Tracker digest", ["tools/trackers.py", "digest", "--save"], False),
    ("Check seeded metrics against raw/", ["tools/metrics_check.py", "all", "--save"], False),
    ("Evidence ledger", ["tools/ledger.py", "build"], False),
    ("Connections", ["tools/connections.py", "build"], False),
    ("Read-throughs", ["tools/read_throughs.py", "build"], False),
    ("Idea screens", ["tools/ideas.py", "screen"], False),
    ("Competition", ["tools/competition.py", "build"], False),
    ("Valuation logs", ["tools/valuation.py", "all", "--record"], False),
    ("Monitor", ["tools/monitor.py", "--save"], False),
    ("Weekly review (Sundays)", ["tools/review.py", "weekly", "--if-sunday"], False),
]


def load_state(pod: Path) -> dict:
    try:
        return json.loads((pod / STATE).read_text())
    except (OSError, ValueError):
        return {}


def _save_state(pod: Path, st: dict) -> None:
    p = pod / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(p)


def due(pod: Path, now: dt.datetime | None = None) -> bool:
    """True once a day, from START_HOUR, until a run (the app's or daily.sh's) has finished today."""
    now = now or dt.datetime.now()
    if now.hour < START_HOUR:
        return False
    return load_state(pod).get("date") != now.date().isoformat()


def _take_lock(pod: Path) -> bool:
    p = pod / LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        if p.exists() and time.time() - p.stat().st_mtime > LOCK_MAX_AGE:
            p.unlink()
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def _drop_lock(pod: Path) -> None:
    try:
        (pod / LOCK).unlink()
    except OSError:
        pass


def sec_ready(pod: Path) -> bool:
    sys.path.insert(0, str(pod / "tools"))
    try:
        import collector
        return bool(collector.sec_contact(collector.load_config(pod)))
    except Exception:
        return False


def _tail(text: str, n: int = 2) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return " / ".join(lines[-n:])[:240]


def run(pod: Path = POD, now: dt.datetime | None = None, steps: list | None = None, runner=None) -> dict:
    """Run every step once, in order. A failed step is noted and the rest carry on. Returns the saved state.
    `runner(argv, cwd)` -> (returncode, output) is swappable for tests."""
    now = now or dt.datetime.now()
    if not _take_lock(pod):
        return {"skipped": "another daily run is going"}
    runner = runner or _subprocess_runner
    have_sec = sec_ready(pod)
    st = {"date": None, "started": now.isoformat(timespec="seconds"), "finished": None, "steps": [], "running": True}
    _save_state(pod, {**load_state(pod), "running": True, "started": st["started"]})
    try:
        for label, args, needs_sec in (steps if steps is not None else STEPS):
            if needs_sec and not have_sec:
                st["steps"].append({"step": label, "ok": None, "note": "skipped: SEC contact not set (./pod setup sec)"})
                continue
            if not (pod / args[0]).exists():
                st["steps"].append({"step": label, "ok": None, "note": "skipped: tool not found"})
                continue
            t0 = time.time()
            try:
                code, out = runner([sys.executable, *args], pod)
                ok = code == 0
                note = "" if ok else _tail(out)
            except subprocess.TimeoutExpired:
                ok, note = False, f"stopped after {STEP_TIMEOUT // 60} minutes"
            except Exception as ex:   # one broken step never stops the rest
                ok, note = False, repr(ex)[:240]
            st["steps"].append({"step": label, "ok": ok, "secs": round(time.time() - t0, 1), "note": note})
        st["date"] = now.date().isoformat()
        st["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    finally:
        st["running"] = False
        _save_state(pod, st)
        _drop_lock(pod)
    return st


def _subprocess_runner(argv: list, cwd: Path) -> tuple[int, str]:
    p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=STEP_TIMEOUT)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def mark_done(pod: Path = POD, now: dt.datetime | None = None, by: str = "daily.sh") -> None:
    now = now or dt.datetime.now()
    st = load_state(pod)
    st.update({"date": now.date().isoformat(), "finished": now.isoformat(timespec="seconds"), "by": by,
               "running": False})
    _save_state(pod, st)


_STARTED: set = set()


def maybe_start(pod: Path, now: dt.datetime | None = None) -> bool:
    """Start the run in a background thread if it is due. Never raises (the app must not fall over)."""
    try:
        if not due(pod, now) or load_state(pod).get("running") and (pod / LOCK).exists():
            return False
        threading.Thread(target=run, args=(pod,), daemon=True).start()
        return True
    except Exception:
        return False


def loop(pod: Path, minutes: int = 15) -> None:
    """Check every 15 minutes whether today's run is due (the first check is right away)."""
    def tick():
        while True:
            maybe_start(pod)
            time.sleep(minutes * 60)
    threading.Thread(target=tick, daemon=True).start()


# ---------- "Data as of": one date per source ----------

def _last_date_in_csv(p: Path) -> str | None:
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 4096))
            tail = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return None
    best = None
    for ln in tail:
        m = DATE_RE.match(ln.strip().strip('"'))
        if m and (best is None or m.group(1) > best):
            best = m.group(1)
    return best


def _newest(dates) -> str | None:
    ds = [d for d in dates if d]
    return max(ds) if ds else None


def sources(pod: Path) -> list[tuple[str, str | None]]:
    """(label, newest date as YYYY-MM-DD or None) per data source."""
    names = [p for p in (pod / "names").glob("*") if p.is_dir()]
    filings = _newest(d.name for n in names for d in (n / "raw").glob("*") if d.is_dir() and DATE_RE.match(d.name))
    xbrl = _newest(DATE_RE.match(f.name).group(1) for f in (pod / "data" / "sec" / "xbrl").glob("*/*.json")
                   if DATE_RE.match(f.name))
    prices = _newest(_last_date_in_csv(f) for f in (pod / "data" / "prices").glob("*.csv"))
    trackers = _newest(_last_date_in_csv(f) for f in (pod / "data" / "trackers").glob("*.csv"))
    macro = _newest(_last_date_in_csv(f) for f in (pod / "data" / "macro").glob("*.csv"))
    st = load_state(pod)
    run_day = st.get("date")
    return [("Daily run", run_day), ("Filings", filings), ("SEC numbers", xbrl), ("Prices", prices),
            ("Trackers", trackers), ("Macro", macro)]


def _short(d: str) -> str:
    try:
        x = dt.date.fromisoformat(d)
        return f"{x.day} {x.strftime('%b')}"
    except ValueError:
        return d


def freshness_html(pod: Path, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    st = load_state(pod)
    parts = []
    for label, d in sources(pod):
        if not d:
            parts.append(f"<span class='stale' title='No data yet'>{label} none yet</span>")
            continue
        try:
            age = (today - dt.date.fromisoformat(d)).days
        except ValueError:
            age = 0
        cls = " class='stale'" if age > STALE_DAYS else ""
        parts.append(f"<span{cls} title='{age} day(s) old'>{label} {html.escape(_short(d))}</span>")
    busy = " · daily run going…" if st.get("running") and (pod / LOCK).exists() else ""
    bad = [s for s in st.get("steps", []) if s.get("ok") is False]
    warn = (f" <span class='stale' title='{html.escape('; '.join(s['step'] + ': ' + (s.get('note') or '') for s in bad))}'>"
            f"· {len(bad)} step(s) had a problem</span>") if bad else ""
    return ("<div class='small dataline freshline'>Data as of: " + " · ".join(parts) + busy + warn +
            "<style>.freshline .stale{color:var(--warn,#A86A12);font-weight:500}</style></div>")


def status_text(pod: Path, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    out = []
    for label, d in sources(pod):
        age = (today - dt.date.fromisoformat(d)).days if d else None
        out.append(f"{label}: {d or 'none yet'}" + (f" ({age} days old)" if age is not None else ""))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mark", action="store_true", help="record today as done (daily.sh calls this)")
    ap.add_argument("--status", action="store_true", help="print the data-as-of dates")
    a = ap.parse_args(argv)
    if a.mark:
        mark_done(POD)
        return 0
    if a.status:
        print(status_text(POD))
        return 0
    st = run(POD)
    if st.get("skipped"):
        print(st["skipped"])
        return 1
    for s in st["steps"]:
        mark = "ok " if s["ok"] else ("-- " if s["ok"] is None else "!! ")
        print(f"{mark}{s['step']}" + (f"  ({s['note']})" if s.get("note") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
