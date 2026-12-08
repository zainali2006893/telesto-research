"""The overnight analyst: the work comes to you. Runs before you wake, on your Mac, within a budget you set.

What one run does, in order:
    1. rebuilds the evidence ledger (facts checked word for word against raw/)
    2. runs the chart finder (patterns worth a look on Morning; plain Python, no tokens)
    3. starts helper drafts the night's events call for, most useful first, up to your nightly budget:
         a. a company you follow got new filings  -> the fact builder (so the ledger and every helper see them)
         b. a company you hold or follow moved 5% or more in a day -> the signal hunter, asked why it moved
       Helpers with nothing new to read are skipped by the runner (no tokens). Every result is a DRAFT in that
       company's Drafts tray; nothing enters a report until you approve it.
    4. writes a short log (data/overnight/log_DATE.md) that Morning summarises.

The budget is "overnight_budget" in pod_config.json: the most helper runs a night (default 0 = steps 1, 2 and
4 only, so nothing spends your Claude allowance until you choose a number). Overnight runs share your Claude Pro
limits with daytime runs.

Information only: it never trades, sizes or suggests an order, and it never writes into your own files.

Usage:
    python3 tools/overnight.py run [--dry-run]     # what the schedule runs (dry run: list what it would start)
    python3 tools/overnight.py plan                # show tonight's triggers without running anything
    python3 tools/overnight.py install             # Mac: write the 5 AM schedule (prints the two commands to turn it on)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
LABEL = "com.telesto.overnight"
HOUR = 5


def config(pod: Path) -> dict:
    p = pod / "pod_config.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def budget(pod: Path) -> int:
    try:
        return max(0, int(config(pod).get("overnight_budget", 0)))
    except (TypeError, ValueError):
        return 0


def last_run(pod: Path) -> dt.date | None:
    logs = sorted((pod / "data" / "overnight").glob("log_*.md")) if (pod / "data" / "overnight").exists() else []
    try:
        return dt.date.fromisoformat(logs[-1].stem[4:]) if logs else None
    except ValueError:
        return None


def triggers(pod: Path, as_of: dt.date, since: dt.date | None = None) -> list[dict]:
    """Tonight's jobs, most useful first. Each: agent, ticker, request, why."""
    import evidence_log
    since = since or (as_of - dt.timedelta(days=3))
    names = sorted(d.name for d in (pod / "names").glob("*") if d.is_dir()) if (pod / "names").exists() else []
    jobs: list[dict] = []
    for t in names:
        new = [x for x in evidence_log.new_files(pod, t, since + dt.timedelta(days=1), as_of)]
        if new:
            jobs.append({"agent": "A2", "ticker": t, "request": "",
                         "why": f"new files since {since.isoformat()}: " + "; ".join(x["text"] for x in new[:2])})
    for t in names:
        for x in evidence_log.big_moves(pod, t, since + dt.timedelta(days=1), as_of)[-1:]:
            jobs.append({"agent": "A9", "ticker": t, "why": x["text"],
                         "request": (f"Why did {t} move on {x['date'].isoformat()} ({x['text']})? Split the sector "
                                     "move from the company's own, name the cause with its source, and say whether "
                                     "it bears on the thesis. Facts and reasoning only.")})
    return jobs


def run(pod: Path = POD, as_of: dt.date | None = None, dry_run: bool = False) -> dict:
    as_of = as_of or dt.date.today()
    out = {"date": as_of.isoformat(), "ledger": "", "charts": "", "started": [], "skipped": [], "left": []}
    try:
        import ledger
        s = ledger.build(pod)
        out["ledger"] = f"{s.get('checked', 0)} checked facts, {s.get('unchecked', 0)} kept out"
    except Exception as ex:
        out["ledger"] = f"skipped ({ex})"
    try:
        import chart_finder
        res = chart_finder.find(pod, as_of)
        chart_finder.save(pod, res)
        out["charts"] = f"{len(res['found'])} of {res['tests']} tests cleared the bar"
    except Exception as ex:
        out["charts"] = f"skipped ({ex})"
    try:
        import connections
        res = connections.build(pod, as_of)
        out["links"] = f"{res['links']} links, {len(res['found'])} worth a look"
    except Exception as ex:
        out["links"] = f"skipped ({ex})"
    jobs = triggers(pod, as_of, last_run(pod))
    cap = budget(pod)
    for j in jobs:
        if len(out["started"]) >= cap:
            out["left"].append(j)
            continue
        if dry_run:
            out["started"].append(dict(j, result="dry run"))
            continue
        try:
            import agent_runner
            rec = agent_runner.start(j["agent"], j["ticker"], pod, request=j["request"])
            j = dict(j, result=rec.get("status", ""))
            (out["skipped"] if rec.get("status") == "skipped" else out["started"]).append(j)
        except Exception as ex:
            out["left"].append(dict(j, result=f"could not start: {ex}"))
    write_log(pod, out)
    return out


WHO = {"A2": "fact builder", "A9": "signal hunter"}


def write_log(pod: Path, out: dict) -> Path:
    p = pod / "data" / "overnight" / f"log_{out['date']}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    line = lambda j: f"- {j['ticker']}: the {WHO.get(j['agent'], j['agent'])} ({j['why']})" + (  # noqa: E731
        f" -> {j['result']}" if j.get("result") else "")
    lines = [f"# Overnight run {out['date']}", "", f"- Evidence ledger: {out['ledger']}", f"- Chart finder: {out['charts']}",
             f"- Connections: {out.get('links', 'not run')}",
             "", "## Drafts started", ""] + ([line(j) for j in out["started"]] or ["- none"])
    if out["skipped"]:
        lines += ["", "## Nothing new to read (no tokens used)", ""] + [line(j) for j in out["skipped"]]
    if out["left"]:
        lines += ["", "## Left for later (over tonight's budget)", ""] + [line(j) for j in out["left"]]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def summary_line(pod: Path) -> str:
    """One quiet line for Morning: what ran overnight."""
    d = last_run(pod)
    if d is None:
        return ""
    text = (pod / "data" / "overnight" / f"log_{d.isoformat()}.md").read_text(encoding="utf-8")
    started = text.split("## Drafts started", 1)[-1].split("##", 1)[0].count("\n- ") - text.split(
        "## Drafts started", 1)[-1].split("##", 1)[0].count("\n- none")
    left = text.split("## Left for later", 1)[1].count("\n- ") if "## Left for later" in text else 0
    msg = f"Overnight ({d:%-d %b}): {started} draft(s) started"
    if left:
        msg += f", {left} left over budget"
    return msg + "."


def morning_html(pod: Path) -> str:
    """The Overnight strip on Morning (top charts) with one line on what ran. Empty when nothing has run yet."""
    import html
    import chart_finder
    import connections
    strip = chart_finder.strip_html(pod)
    links = connections.cards_html(pod, limit=2)
    if links:
        strip = (strip.replace("</section>", f"<div class='ovgrid'>{links}</div></section>", 1) if strip else
                 f"<section class='overnight'><div class='kick'>Overnight</div><div class='ovgrid'>{links}</div></section>")
    line = summary_line(pod)
    if not line:
        return strip
    note = f"<p class='small muted' style='margin:0 0 14px'>{html.escape(line)} See Workshop for the log.</p>"
    return strip.replace("</section>", note + "</section>", 1) if strip else note


def plist(pod: Path, python: str = "/usr/bin/python3") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>-lc</string>
    <string>cd "{pod}" &amp;&amp; bash daily.sh &gt; runs/overnight_daily.log 2&gt;&amp;1; {python} tools/overnight.py run &gt; runs/overnight.log 2&gt;&amp;1</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>{HOUR}</integer><key>Minute</key><integer>0</integer></dict>
</dict></plist>
"""


def install(pod: Path) -> str:
    target = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    py = str(pod / ".venv" / "bin" / "python") if (pod / ".venv" / "bin" / "python").exists() else "/usr/bin/python3"
    target.parent.mkdir(parents=True, exist_ok=True)
    (pod / "runs").mkdir(exist_ok=True)
    target.write_text(plist(pod, py), encoding="utf-8")
    return (f"Wrote {target}.\nTurn it on (once):\n  launchctl load {target}\n"
            f"Wake the Mac a few minutes before (asks for your Mac password):\n  sudo pmset repeat wakeorpoweron MTWRFSU 04:55:00\n"
            "Keep the Mac plugged in. To stop it later: launchctl unload " + str(target))


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ("run", "plan", "install"):
        print(__doc__)
        return 1
    if args[0] == "install":
        print(install(POD))
        return 0
    if args[0] == "plan":
        jobs = triggers(POD, dt.date.today(), last_run(POD))
        print(f"Budget: {budget(POD)} helper run(s) a night (pod_config.json overnight_budget)")
        for j in jobs:
            print(f"- {j['ticker']}: the {WHO.get(j['agent'], j['agent'])} ({j['why']})")
        if not jobs:
            print("- nothing tonight")
        return 0
    out = run(POD, dry_run="--dry-run" in args)
    print(f"Overnight: ledger {out['ledger']}; charts {out['charts']}; {len(out['started'])} started, "
          f"{len(out['skipped'])} skipped, {len(out['left'])} left over budget")
    return 0


if __name__ == "__main__":
    sys.exit(main())
