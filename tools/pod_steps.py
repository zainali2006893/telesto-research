"""The 12-step research loop for one name: where it stands, and what happens next. No AI, no trading.

Each step is one of:
    done      finished
    ready     an agent or a mechanical job may run now
    you       waiting on YOU (your first read, numbers, thesis, rebuttals, memo, decision)
    blocked   can't start yet; the reason says what comes first
    later     only happens when something else does (a call closes, an alert fires)
    optional  a conversation you can open whenever you like (A0, A7)

The steps follow the spec: 1 On the radar, 2 Your first read, 3 Fact base, 4 Your numbers vs the Street,
5 Thesis and bear panel, 6 Memo, 7 Fact check, 8 Your decision, 9 Daily monitoring, 10 Act on alerts,
11 Post-mortem, 12 Worldview review.
Step 8 is always yours: you act in Alpaca yourself; the pod only records the call in the call log.
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_inputs  # noqa: E402
import check_agent_output  # noqa: E402
import check_memo  # noqa: E402
import gatekeeper  # noqa: E402
import journal  # noqa: E402
import monitor  # noqa: E402
import positions  # noqa: E402

TITLES = {1: "On the radar", 2: "Your first read", 3: "Fact base", 4: "Your numbers vs the Street",
          5: "Thesis and bear panel", 6: "Memo", 7: "Fact check", 8: "Your decision", 9: "Daily monitoring",
          10: "Act on alerts", 11: "Post-mortem", 12: "Worldview review"}
WHO = {1: "A1", 2: "You", 3: "A2 (any time), then A4, A9", 4: "You, then A3, A5", 5: "You, then A6, then you",
       6: "You (A7 coaches)", 7: "The pod (automatic)", 8: "You (in Alpaca, yourself)", 9: "The pod (automatic)",
       10: "You", 11: "A8, then the pod scores it", 12: "A0, then you"}
# What each step is for, in one plain sentence (shown in the app next to the step).
WHY = {1: "The idea gets onto your list, from the weekly radar or from you.",
       2: "You read the filings yourself and write what you think, before any agent gives a view.",
       3: "Agents pull every number from the filings with its exact quote, check management's track record, "
          "and look for outside data that could move the story.",
       4: "You write your own estimates; agents set them beside the Street's and compare ways to express the idea.",
       5: "You write the thesis; five critics attack it; you answer every point.",
       6: "You write the full memo. The coach can ask you questions first, but never writes it.",
       7: "The pod checks every number in your memo against the original filings.",
       8: "You decide, trade yourself in Alpaca, and log the call with how confident you are.",
       9: "Every day the pod checks your price lines and rules, and raises an alert when one is hit.",
       10: "When an alert fires, you decide: exit, hold, or rewrite the thesis.",
       11: "After the call closes, an agent compares what happened with what your memo said.",
       12: "Once a month, test your big-picture views against the sparring partner."}


@dataclass
class Step:
    num: int
    state: str
    detail: str
    agents: list[str] = field(default_factory=list)   # agents that may run now (headless)
    todo: str = ""                                     # what YOU do, in plain words
    files: list[str] = field(default_factory=list)     # pod-relative files (or folders) you work on for this step

    @property
    def title(self) -> str:
        return TITLES[self.num]

    @property
    def why(self) -> str:
        return WHY[self.num]

    @property
    def who(self) -> str:
        return WHO[self.num]


def agent_done(agent: str, name_dir: Path, pod: Path) -> tuple[bool, str]:
    """An agent step is done when its output exists and passes check_agent_output."""
    spec = agent_inputs.SPECS[agent]
    out = name_dir / spec.writes
    if not out.exists():
        return False, f"no {spec.writes} yet"
    if agent == "A4":
        import agent_runner
        if agent_runner.THIN_MARK in out.read_text(encoding="utf-8", errors="replace"):
            n = len(agent_runner.call_transcripts(name_dir))
            if n >= agent_runner.MIN_CALLS:
                return False, f"{n} call transcripts now: A4 can run properly"
            return True, f"not enough call history yet ({n} transcript(s); A4 needs {agent_runner.MIN_CALLS})"
    import memo_cache
    # macro/ and trackers/: the checker looks up [macro: ...] and [tracker: ...] tags there (files are swapped in
    # whole, which changes the folder's time)
    sig = memo_cache.signature([out, pod / "pod_config.json"],
                               [name_dir / "raw", pod / "data" / "macro", pod / "data" / "trackers"])
    probs = memo_cache.disk_cached(pod, ("agent_done", agent, str(out)), sig,
                                   lambda: check_agent_output.check(agent, out, pod=pod))
    if agent == "A6":  # your rebuttals may be filled in by now; the structure check still applies
        probs = [p for p in probs if "Rebuttal" not in p]
    return (not probs), ("passes its check" if not probs else f"{spec.writes} FAILS its check ({len(probs)} problem(s))")


def has_raw(name_dir: Path) -> bool:
    return any(p.is_file() and p.name != "README.md" and not p.name.startswith(".")
               for p in (name_dir / "raw").rglob("*")) if (name_dir / "raw").exists() else False


def call_row(pod: Path, ticker: str) -> dict | None:
    p = pod / "calls" / "call_log.csv"
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("ticker") or "").upper() == ticker.upper()]
    return rows[-1] if rows else None


def walk(name_dir: str | Path, pod: Path | None = None, as_of: dt.date | None = None, alerts=None) -> list[Step]:
    """alerts: today's Monitor alerts, if you already have them (saves running the Monitor again)."""
    d = Path(name_dir)
    pod = pod or d.parent.parent
    t = d.name.upper()
    as_of = as_of or dt.date.today()
    g = gatekeeper.evaluate(d)
    steps: list[Step] = [Step(1, "done", f"{t} is on your list (A1 radar runs weekly for the whole desk)")]

    # 2 First read
    if g["fact_base"][0]:
        steps.append(Step(2, "done", g["fact_base"][1]))
    else:
        legacy = t in positions.legacy(pod)
        steps.append(Step(2, "you", g["fact_base"][1],
                          todo=(f"Pre-system position: write names/{t}/notes/first_read.md as a retro write-up (why you "
                                "bought, what you knew then, what would make you sell). It gets today's date, which is "
                                "honest about when it was written") if legacy else
                          f"Read the raw filings and transcripts yourself, then write and date names/{t}/notes/first_read.md",
                          files=[f"names/{t}/notes/first_read.md"]))

    # 3 Fact base. A2 (facts only) may run as soon as raw/ has files, even before your first read;
    #   A4 and A9 form views, so they wait for it.
    if not has_raw(d):
        steps.append(Step(3, "you" if g["fact_base"][0] else "blocked",
                          "raw/ is empty: the agents need filings and transcripts to cite",
                          todo="Add raw files: drop them on this name's page (or put them in inbox/ and run ./pod file)"
                          if g["fact_base"][0] else ""))
    else:
        pending = [(a, agent_done(a, d, pod)) for a in ("A2", "A4", "A9")]
        if not g["fact_base"][0]:
            pending = pending[:1]
        todo = [a for a, (ok, _) in pending if not ok]
        detail = "; ".join(f"{a}: {why}" for a, (ok, why) in pending)
        if not g["fact_base"][0]:
            detail += "; A4 and A9 wait for your first read"
            state = "ready" if todo else "blocked"
        else:
            state = "done" if not todo else "ready"
        steps.append(Step(3, state, detail, agents=todo))

    # 4 Variant and expression
    if not g["fact_base"][0] or not (d / "agents" / "fact_base.md").exists():
        steps.append(Step(4, "blocked", "waits for the fact base (A2)"))
    elif not g["variant"][0]:
        steps.append(Step(4, "you", g["variant"][1],
                          todo=f"Put YOUR numbers for the next two years in names/{t}/estimates.csv (metric,period,value,reasoning)"))
    else:
        a3 = agent_done("A3", d, pod)
        a5 = agent_done("A5", d, pod)
        todo = [a for a, (ok, _) in (("A3", a3), ("A5", a5)) if not ok]
        if "A3" in todo and "A5" in todo:
            todo = ["A3"]  # A5 needs A3's note first
        steps.append(Step(4, "done" if not todo else "ready", f"A3: {a3[1]}; A5: {a5[1]}", agents=todo))

    # 5 Bear panel
    if not g["bear_panel"][0]:
        steps.append(Step(5, "you" if g["fact_base"][0] else "blocked", g["bear_panel"][1],
                          todo=f"Write names/{t}/thesis.md: the call in one sentence, a causal chain of 3 to 5 links, the catalyst and date"
                          if g["fact_base"][0] else ""))
    elif not (d / "agents" / "bear_panel.md").exists():
        tip = "" if (d / "agents" / "fact_base.md").exists() else " (better after A2: the bears cite the fact base)"
        steps.append(Step(5, "ready", "thesis written; the bear panel can attack it" + tip, agents=["A6"]))
    elif not g["memo"][0]:
        ok, why = agent_done("A6", d, pod)
        steps.append(Step(5, "you", g["memo"][1] + ("" if ok else f" (and {why})"),
                          todo=f"Write your rebuttal (5+ words) under every bear point in names/{t}/agents/bear_panel.md"))
    else:
        steps.append(Step(5, "done", g["memo"][1]))

    # 6 Memo
    if not g["memo"][0]:
        steps.append(Step(6, "blocked", "waits until every bear point has your rebuttal"))
    elif not g["check"][0]:
        steps.append(Step(6, "you", g["check"][1],
                          todo=f"Write names/{t}/memo.md (12 parts, every number tagged). Optional: open the A7 coach first"))
    else:
        steps.append(Step(6, "done", g["check"][1]))

    # 7 Check
    if not g["check"][0]:
        steps.append(Step(7, "blocked", "waits for your memo"))
    else:
        rep = check_memo.check(d / "memo.md")
        steps.append(Step(7, "done" if rep.passed else "you",
                          "memo PASSES the Checker" if rep.passed else f"memo FAILS the Checker ({len(rep.failures)} failure(s))",
                          todo="" if rep.passed else "Fix the failing lines in memo.md (cite or drop), then check again"))

    # 8 Your decision
    row = call_row(pod, t)
    if row and not journal.has_premortem(d):
        steps.append(Step(8, "you", f"call {row.get('call_id', '')} is in the call log, but there is no decision journal "
                                    "entry with a pre-mortem yet",
                          todo="Write your decision journal and pre-mortem (the form on this name's page): confidence, "
                               "why, mood, and three reasons it could lose 20% in 6 months"))
    elif row:
        steps.append(Step(8, "done", f"call {row.get('call_id', '')} in the call log ({row.get('status', '')}, "
                                     f"{row.get('confidence_pct', '')}% confidence)"))
    elif not g["log_call"][0]:
        steps.append(Step(8, "blocked" if not g["check"][0] else "you", g["log_call"][1],
                          todo="" if not g["check"][0] else
                          f"Finish names/{t}/rules_sheet.md (status, entry, target, kill rule; upgrade trigger for Watch)"))
    else:
        steps.append(Step(8, "you", "memo passes and the rules sheet is complete",
                          todo="Make your call. Add your row (with confidence %) to calls/call_log.csv and write your "
                               "decision journal and pre-mortem (the form on this page). Anything you do in the market, "
                               "you do yourself in Alpaca"))

    # 9 Monitor
    alerts = [a for a in (monitor.run(pod, as_of)[0] if alerts is None else alerts) if a.ticker.upper() == t]
    if not row and not (d / "rules_sheet.md").exists():
        steps.append(Step(9, "later", "starts once the rules sheet is filled in"))
    else:
        steps.append(Step(9, "done", f"{len(alerts)} alert(s) today" if alerts else "checked today: nothing fired"))

    # 10 Exit or promote
    if alerts:
        kinds = ", ".join(sorted({a.kind for a in alerts}))
        steps.append(Step(10, "you", f"alerts to look at: {kinds}",
                          todo="Read the alerts on Today or Book (Acknowledge or Snooze once decided) and decide; write your decision in the call log"))
    else:
        steps.append(Step(10, "later", "nothing to decide today (no alerts)"))

    # 11 Post-mortem
    closed, why = agent_inputs.closed_call(d, pod)
    if not closed:
        steps.append(Step(11, "later", "when the call closes"))
    else:
        ok, w = agent_done("A8", d, pod)
        steps.append(Step(11, "done" if ok else "ready", w, agents=[] if ok else ["A8"]))

    # 12 Worldview review
    steps.append(Step(12, "optional", "A0 is a conversation: open it on the Desk tab whenever you like "
                                      "(full review on the first Sunday of each month)"))
    files = {2: [f"names/{t}/notes/first_read.md", f"names/{t}/raw/"], 3: [f"names/{t}/raw/"],
             4: [f"names/{t}/estimates.csv"],
             5: [f"names/{t}/thesis.md"] if not g["bear_panel"][0] else [f"names/{t}/agents/bear_panel.md"],
             6: [f"names/{t}/memo.md"], 7: [f"names/{t}/memo.md"],
             8: [f"names/{t}/rules_sheet.md", "calls/call_log.csv"], 10: [f"names/{t}/rules_sheet.md", "calls/call_log.csv"]}
    for s in steps:
        if s.state == "you":
            s.files = files.get(s.num, [])
    return steps


def next_step(steps: list[Step]) -> Step | None:
    for s in steps:
        if s.state in ("ready", "you", "blocked"):
            return s
    return None
