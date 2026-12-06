"""The app's pipeline board and agent status badges (used by tools/pod_app.py). No AI, no trading.

One card per name, in status columns, with:
    - where the name stands in the 12 steps ("Step 3 of 8")
    - a badge per agent: Locked (the Gatekeeper says not yet, hover for why), Ready, Queued/Running, Done
    - one "Run ready" button for that name; the board has one "Run all ready" for the whole desk

This replaces the old grid of buttons where most cells repeated the same "write your first read" reason.
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_inputs  # noqa: E402
import agent_runner  # noqa: E402
import dashboard  # noqa: E402
import pod_steps  # noqa: E402

e = html.escape
# What each agent does, in one plain line (badge hover text and the "What each agent does" box).
ROLES = {"A0": "Sparring partner: argues the other side of your worldview so you find its weak spots.",
         "A1": "Weekly radar: up to 5 new ideas, who loses to the winners (shorts), and hedges for shared risks.",
         "A2": "Fact builder: pulls every number from the filings with its exact quote and source. Facts only, no views.",
         "A3": "Variant analyst: sets your estimates beside the Street's and shows what would have to be true for yours.",
         "A4": "Credibility analyst: did management do what it said? Guidance hits, dodged questions, use of cash.",
         "A5": "Expression analyst: compares ways to express the idea (stock, pair, options). Never sizes or times a trade.",
         "A6": "Bear panel: five outside critics make the strongest case against your thesis; you answer each.",
         "A7": "Writing coach: asks you questions before your memo and grades it after. Never writes it for you.",
         "A8": "Post-mortem: after a call closes, what went right or wrong, and the one main cause.",
         "A9": "Link hunter: outside data (credit, hiring, web traffic, prediction markets) that could move the story early."}
NAME_AGENTS = ["A2", "A4", "A9", "A3", "A5", "A6"]   # in the order they usually run; A8 joins when a call closes
WORD = {"locked": "Locked", "ready": "Ready", "queued": "Queued", "running": "Running", "done": "Done", "redo": "Fix"}

CSS = """
.board2{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;margin:8px 0 18px}
.pcol h3{margin:0 0 6px;font-size:13px;letter-spacing:.06em}
.pcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin-bottom:10px}
.pcard .top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.pcard .top a{font:700 15px/1.2 'JetBrains Mono',ui-monospace,monospace;text-decoration:none}
.prog{height:5px;border-radius:9px;background:var(--line);margin:8px 0 6px;overflow:hidden}
.prog i{display:block;height:100%;background:var(--accent)}
.badges{display:flex;flex-wrap:wrap;gap:4px;margin:6px 0}
.badge{font:600 11px/1 Inter,system-ui,sans-serif;padding:4px 7px;border-radius:99px;border:1px solid var(--line);color:var(--muted);
background:transparent;white-space:nowrap}
button.badge{cursor:pointer}
.badge.ready{border-color:var(--accent);color:var(--accent)}.badge.done{border-color:var(--good);color:var(--good)}
.badge.running,.badge.queued{border-color:var(--warn);color:var(--warn)}.badge.redo{border-color:var(--crit);color:var(--crit)}
.badge.locked:before{content:"\\1F512  ";font-size:9px}
.pcard .next{font-size:12px;color:var(--ink2)}
"""


def queued_pairs(current: dict | None, pending: list[dict]) -> tuple[set, set]:
    """({(agent, ticker)} running now, {(agent or '*', ticker)} waiting)."""
    run, wait = set(), set()
    if current:
        run.add((current.get("agent", "*"), current.get("ticker", "")))
    for j in pending:
        wait.add((j.get("agent", "*"), j.get("ticker", "")))
    return run, wait


def agent_state(agent: str, t: str, pod: Path, run: set, wait: set) -> tuple[str, str]:
    if (agent, t) in run:
        return "running", "running now"
    if (agent, t) in wait or ("*", t) in wait:
        return "queued", "waiting in the queue"
    try:
        ok, why = agent_runner.gate(agent, t, pod)
    except Exception as ex:   # a half-written folder must not break the page
        return "locked", str(ex)
    d = pod / "names" / t
    out = d / agent_inputs.SPECS[agent].writes
    if out.exists():
        done, why_done = pod_steps.agent_done(agent, d, pod)
        if done:
            return "done", why_done
        return ("redo" if ok else "locked"), why_done if ok else why
    if agent == "A5" and ok:
        return "ready", why
    return ("ready" if ok else "locked"), why


def agents_for(n: dict) -> list[str]:
    out = list(NAME_AGENTS)
    if n.get("call") and str(n["call"].get("status", "")).lower() == "closed":
        out.append("A8")
    return out


def badges(n: dict, pod: Path, run: set, wait: set, have: bool, names: bool = True) -> tuple[str, int]:
    """Badge row for one name, and how many agents are ready to run."""
    t = n["ticker"]
    parts, ready = [], 0
    for a in agents_for(n):
        st, why = agent_state(a, t, pod, run, wait)
        label = f"{a} {agent_inputs.SPECS[a].name}" if names else a
        text = f"{e(label)} · {WORD[st]}"
        tip = e(f"{ROLES.get(a, agent_inputs.SPECS[a].name)} Now: {why}")
        if st in ("ready", "redo"):
            ready += 1
            dis = "" if have else " disabled"
            parts.append(f"<button class='badge {st}' title='{tip} (click to run)' "
                         f"onclick=\"runAgent('{a}','{e(t)}')\"{dis}>{text}</button>")
        else:
            parts.append(f"<span class='badge {st}' title='{tip}'>{text}</span>")
    return f"<div class='badges'>{''.join(parts)}</div>", ready


def progress(steps) -> tuple[int, str]:
    """(steps 1-8 done, what's next in plain words)."""
    if isinstance(steps, Exception) or not steps:
        return 0, "couldn't read the steps"
    done = sum(1 for s in steps if s.num <= 8 and s.state == "done")
    cur = next((s for s in steps if s.num <= 8 and s.state != "done"), None)
    if cur is None:
        return done, "steps 1-8 done; the Monitor watches it"
    who = "your turn" if cur.state == "you" else "agents can run" if cur.state == "ready" else "waiting"
    return done, f"Step {cur.num} {cur.title}: {who}"


def card(n: dict, steps, pod: Path, run: set, wait: set, have: bool) -> tuple[str, int]:
    t = n["ticker"]
    done, nxt = progress(steps)
    row, ready = badges(n, pod, run, wait, have, names=False)
    btn = (f"<button class='run' onclick=\"runAll('{e(t)}')\"{'' if have else ' disabled'}>Run {ready} ready</button>"
           if ready else "")
    alerts = sorted(n["alerts"], key=lambda a: dashboard.monitor.ORDER.index(a.kind))
    al = (f"<div class='small {dashboard.ALERT_TONE.get(alerts[0].kind, 'info')}'>{len(alerts)} alert(s): "
          f"{e(alerts[0].kind)}</div>") if alerts else ""
    return (f"<div class='pcard'><div class='top'><a href='#name-{e(t)}'>{e(t)}</a>"
            f"<span class='small muted'>{done} of 8 steps</span></div>"
            f"<div class='prog'><i style='width:{done / 8 * 100:.0f}%'></i></div>"
            f"<div class='next'>{e(nxt)}</div>{row}{al}{btn}</div>"), ready


def board(g: dict, w: dict, pod: Path, current, pending, have: bool) -> str:
    run, wait = queued_pairs(current, pending)
    cols, total = [], 0
    for st in dashboard.STATUSES:
        group = [n for n in g["names"] if n["status"] == st]
        if not group:
            continue
        cards = []
        for n in group:
            c, r = card(n, w.get(n["ticker"]), pod, run, wait, have)
            cards.append(c)
            total += r
        cols.append(f"<div class='pcol'><h3 style='color:{dashboard.STATUS_COLOR[st]}'>{st.upper()} "
                    f"<span class='muted'>· {len(group)}</span></h3>{''.join(cards)}</div>")
    if not cols:
        return "<p class='muted'>No names yet. Start one below.</p>"
    top = (f"<p><button class='run'{'' if have and total else ' disabled'} onclick=\"runAll('')\">"
           f"Run all ready across the desk ({total})</button> <span class='small muted'>Queued one at a time on your "
           "Pro plan. Locked badges say why on hover.</span></p>")
    return top + f"<div class='board2'>{''.join(cols)}</div>"
