"""The `pod` command: one entry point for the whole pod. No trading, ever.

    ./pod                     start the Telesto Research app (same as ./pod app)
    ./pod app                 start the local app in your browser (http://127.0.0.1:8765), live-refreshing
    ./pod run CBRS            walk the 12 steps for CBRS: run what may run, stop at the first step that is yours
    ./pod run CBRS --yes      same, without asking before each agent (each agent uses your Pro plan)
    ./pod status CBRS         just show where CBRS stands in the 12 steps
    ./pod agent A6 CBRS       run one agent (gate first, guard your files, check the output)
    ./pod file                file everything in inbox/ into raw/ and lock it (filer + raw_guard)
    ./pod daily               the daily mechanical run (daily.sh)
    ./pod mac [--applications]  build the Telesto Research Mac app (a window around ./pod app; Mac only)

`pod run` never writes your words. When it reaches a step that is yours (first read, estimates, thesis,
rebuttals, memo, rules sheet, your call) it stops and says exactly what to do, then you run it again.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_runner  # noqa: E402
import check_memo  # noqa: E402
import filer  # noqa: E402
import pod_steps  # noqa: E402

POD = Path(__file__).resolve().parent.parent
MARK = {"done": "[x]", "ready": "[>]", "you": "[YOU]", "blocked": "[ ]", "later": "[..]", "optional": "[~]"}


def show(steps, out=print) -> None:
    for s in steps:
        out(f"{MARK[s.state]:6} {s.num:>2}. {s.title:<24} {s.detail}")


def ask(q: str, yes: bool) -> bool:
    if yes:
        return True
    try:
        return input(f"{q} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def run_name(ticker: str, pod: Path = POD, yes: bool = False, out=print, max_agents: int = 8) -> int:
    """Walk steps 2 to 8 in order. Returns 0 when everything up to step 8 is done, 2 when stopped at a gate."""
    t = ticker.upper()
    d = pod / "names" / t
    if not d.exists():
        out(f"names/{t}/ doesn't exist. Start it with: python3 tools/new_name.py {t} --sector <pack>")
        if (pod / "examples" / t).exists():
            out(f"{t} is a FAKE practice company in examples/. To try an agent on it safely: "
                f"python3 tools/skill_eval.py prepare a2_{t.lower()}  (then run the run.sh it prints)")
        return 1
    ran = 0
    while True:
        steps = pod_steps.walk(d, pod)
        out(f"\n== {t}: the 12 steps ==")
        show(steps, out)
        cur = next((s for s in steps if s.num <= 8 and s.state != "done"), None)
        # Facts-only work (A2) may run while an earlier step waits on you: run what is ready first.
        ready = next((s for s in steps if s.num <= 8 and s.state == "ready" and s.agents), None)
        if cur is not None and cur.state in ("you", "blocked") and ready is not None:
            cur = ready
        if cur is None:
            out("\nSteps 1 to 8 are done. From here the Monitor watches your rules every day (bash daily.sh),")
            out("step 10 waits for an alert, step 11 for the call to close, and step 12 is your A0 conversation.")
            return 0
        out(f"\nNext: step {cur.num} ({cur.title}).")
        if cur.state == "you":
            if cur.num == 7:
                out(check_memo.render(check_memo.check(d / "memo.md")))
            out(f"STOP: this step is yours. {cur.todo or cur.detail}")
            out(f"Then run ./pod run {t} again.")
            return 2
        if cur.state == "blocked":
            out(f"STOP: blocked: {cur.detail}")
            return 2
        # ready: agents may run
        if ran >= max_agents:
            out("Stopping: ran enough agents for one go.")
            return 2
        agent = cur.agents[0]
        if not ask(f"Run {agent} ({agent_runner.agent_inputs.SPECS[agent].name}) on {t} now? It uses your Pro plan.", yes):
            out(f"Not run. To run it later: ./pod agent {agent} {t}")
            return 2
        rec = agent_runner.start(agent, t, pod, on_line=lambda s: out("   " + s))
        ran += 1
        for p in rec.get("problems", [])[:15]:
            out(f"   - {p}")
        for p in rec.get("your_files_changed", []):
            out(f"   ! {p}")
        if rec["status"] == "skipped":
            out(f"STOP: {agent} skipped: {rec['message']} To run it anyway: ./pod agent {agent} {t} --force")
            return 2
        if rec["status"] != "finished" or rec.get("check") != "PASS":
            out(f"STOP: {agent} {rec['status']}: {rec['message']}. Look at runs/{rec['id']}/ and fix before going on.")
            return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pod", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd")
    a_app = sub.add_parser("app", help="start the local app")
    a_app.add_argument("--port", type=int, default=8765)
    a_app.add_argument("--no-open", action="store_true")
    a_run = sub.add_parser("run", help="walk the 12 steps for a name")
    a_run.add_argument("ticker")
    a_run.add_argument("--yes", action="store_true", help="don't ask before each agent")
    a_st = sub.add_parser("status", help="where a name stands")
    a_st.add_argument("ticker")
    a_ag = sub.add_parser("agent", help="run one agent")
    a_ag.add_argument("agent")
    a_ag.add_argument("ticker", nargs="?")
    a_ag.add_argument("--force", action="store_true", help="run even if nothing changed since the last passing run")
    sub.add_parser("file", help="file inbox/ into raw/")
    sub.add_parser("daily", help="run daily.sh")
    a_set = sub.add_parser("setup", help="one-time setup: ./pod setup alpaca | ./pod setup sec")
    a_set.add_argument("what", choices=["alpaca", "sec"])
    sub.add_parser("refresh", help="prices, latest quotes, positions and implied moves from Alpaca (read-only)")
    a_pr = sub.add_parser("primer", help="State of the stack packet for one layer of your supply-chain map")
    a_pr.add_argument("--layer", type=int, default=0)
    a_rt = sub.add_parser("readthroughs", help="rebuild the read-through log from your supply-chain map (facts only)")
    a_rt.add_argument("ticker", nargs="?")
    a_ck = sub.add_parser("check", help="smoke test: every page and tool on a temporary copy of your data")
    a_ck.add_argument("--names", nargs="*")
    a_mac = sub.add_parser("mac", help="build the Telesto Research Mac app (Mac only)")
    a_mac.add_argument("--applications", action="store_true", help="also put a copy in ~/Applications")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "check":
        import smoke
        return smoke.main(["--pod", str(pod)] + (["--names", *a.names] if a.names else []))
    if a.cmd == "mac":
        import build_mac_app
        print(f"Built {build_mac_app.build(pod, applications=a.applications)}")
        return 0
    if a.cmd is None:  # plain ./pod, or a double-click in Finder: start the app
        import pod_app
        return pod_app.serve(pod, 8765, open_browser=True)
    if a.cmd == "app":
        import pod_app
        return pod_app.serve(pod, a.port, open_browser=not a.no_open)
    if a.cmd == "run":
        return run_name(a.ticker, pod, a.yes)
    if a.cmd == "status":
        d = pod / "names" / a.ticker.upper()
        if not d.exists():
            print(f"names/{a.ticker.upper()}/ doesn't exist")
            return 1
        show(pod_steps.walk(d, pod))
        return 0
    if a.cmd == "agent":
        return agent_runner.main([a.agent] + ([a.ticker] if a.ticker else []) + ["--pod", str(pod)]
                                 + (["--force"] if a.force else []))
    if a.cmd == "file":
        (pod / "inbox").mkdir(exist_ok=True)
        filed, rejected = filer.file_inbox(pod)
        print(f"Filed {len(filed)} file(s).")
        for orig, dest, _ in filed:
            print(f"  {orig}  ->  {dest}")
        for orig, why in rejected:
            print(f"  left in inbox: {orig}: {why}")
        return 1 if rejected else 0
    if a.cmd == "setup" and a.what == "sec":
        import collector
        return collector.setup_sec(pod)
    if a.cmd == "setup":
        import alpaca_keys
        return alpaca_keys.setup(pod)
    if a.cmd == "refresh":
        import market
        r = market.refresh(pod)
        for line in r["steps"]:
            print("ok    " + line)
        for line in r["problems"]:
            print("note  " + line)
        return 0 if r["linked"] and not r["problems"] else 1
    if a.cmd == "primer":
        import primer
        return primer.main(["--layer", str(a.layer), "--pod", str(pod)])
    if a.cmd == "readthroughs":
        import read_throughs
        read_throughs.main(["build", "--pod", str(pod)])
        return read_throughs.main(["show", a.ticker, "--pod", str(pod)]) if a.ticker else 0
    if a.cmd == "daily":
        return subprocess.call(["bash", str(pod / "daily.sh")])
    return 1


if __name__ == "__main__":
    sys.exit(main())
