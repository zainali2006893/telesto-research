"""Agent runner: runs one agent skill through Claude Code on your Mac, behind every gate. No trading.

The pod app and `./pod run` both use this. For one agent on one name it:
  1. asks the Gatekeeper (via tools/agent_inputs.py, which also builds the agent's input bundle).
     BLOCKED means Claude is never started and nothing is used from your Pro plan;
  2. takes a fingerprint of YOUR files (notes/, thesis.md, estimates.csv, memo.md, rules_sheet.md,
     desk/worldview.md, desk/bottleneck_map.md, calls/call_log.csv) and of raw/;
  3. runs Claude Code headless with your normal Pro login:
        claude -p "/<skill> TICKER" --permission-mode acceptEdits --allowedTools "Bash(python3 tools/*)"
               --disallowedTools <Edit rules for all your files> <Read rules for files this agent must not see>
     (e.g. the bear panel is refused any read of notes/, estimates.csv, memo.md and the variant note);
  4. afterwards puts back any of your files the agent changed (the agent's version is kept in
     runs/<id>/quarantine/ so you can see what happened) and flags the run;
  5. runs tools/check_agent_output.py on the agent's output and records PASS or FAIL.

Before step 3 it compares a fingerprint of everything the agent would read (its inputs, the sector pack,
its skill) with the last run that passed: if nothing changed it skips the run ("nothing new since ...")
instead of spending tokens on the same answer. --force runs it anyway. Token numbers from every run go to
runs/usage.jsonl (tools/usage.py, Workshop tab).

Every run is saved in runs/<id>/ : run.json (what happened), log.txt (readable progress) and
events.jsonl (Claude Code's raw stream). Only one agent runs at a time, to go easy on your weekly limit.

A0 (sparring), A7 (synthesis coach) and A10 (map coach) are conversations, so they are not run headless: the app's
Talk panel runs them (tools/agent_chat.py).

Usage:
    python3 tools/agent_runner.py A2 CBRS            # gate, run, guard, check
    python3 tools/agent_runner.py A1                 # desk agent
    python3 tools/agent_runner.py A6 CBRS --dry-run  # show the gate result and the exact command only
Set POD_CLAUDE to use a different claude binary (tests use a fake one).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_inputs  # noqa: E402
import check_agent_output  # noqa: E402
import gatekeeper  # noqa: E402
import raw_guard  # noqa: E402
import usage  # noqa: E402

POD = Path(__file__).resolve().parent.parent
SKILLS = {"A0": "a0-sparring-partner", "A1": "a1-radar-hedges", "A2": "a2-fact-builder",
          "A3": "a3-variant-analyst", "A4": "a4-credibility-analyst", "A5": "a5-expression-analyst",
          "A6": "a6-bear-panel", "A7": "a7-synthesis-coach", "A8": "a8-post-mortem", "A9": "a9-link-hunter",
          "A10": "a10-map-coach", "A11": "a11-idea-pitcher", "A12": "a12-doc-helper",
          "A13": "a13-limits-to-growth", "A14": "a14-investor-lens", "A15": "a15-starter-pack",
          "A16": "a16-valuation-checker", "A17": "a17-theme-writer"}
INTERACTIVE = {"A0", "A7", "A10", "A14"}          # conversations: talked to in the app (tools/agent_chat.py), never one-shot runs
TIMEOUT_S = 45 * 60

# Your files, per name and for the desk. Agents may never change them (house rule 4).
YOURS_PER_NAME = ["notes/**", "thesis.md", "estimates.csv", "memo.md", "rules_sheet.md", "report/**",
                  "earnings_cards/**", "reverse_dcf.json", "models/**", "valuation.md"]   # report/ = what Zain approved; then his app forms
YOURS_DESK = ["desk/worldview.md", "desk/bottleneck_map.md", "desk/supply_chain_map.md", "desk/private_marks.csv",
              "calls/call_log.csv", "watchlist.csv", "desk/models/**", "desk/evidence/**",
              "desk/themes/**", "desk/articles/**", "desk/ideas/brief.md"]
# What each agent may not even read (on top of "read the bundle only"). Paths relative to the name folder.
NO_READ = {
    "A0": ["notes/**", "memo.md"], "A1": ["notes/**", "memo.md", "estimates.csv"],
    "A2": ["notes/**", "thesis.md", "estimates.csv", "memo.md"],
    "A3": ["notes/**", "memo.md", "agents/bear_panel.md"],
    "A4": ["notes/**", "thesis.md", "estimates.csv", "memo.md"],
    "A5": ["notes/**", "memo.md", "estimates.csv"],
    "A6": ["notes/**", "estimates.csv", "memo.md", "agents/variant_note.md", "agents/coach_notes.md",
           "agents/expression_note.md"],
    "A7": ["raw/**", "agents/variant_note.md"],
    "A8": [], "A9": ["memo.md", "agents/fact_base.md"],
    "A10": ["notes/**", "memo.md", "estimates.csv", "raw/**"],
    "A11": ["notes/**", "memo.md", "estimates.csv"],
    "A12": ["notes/**", "memo.md", "estimates.csv"],
    "A17": ["notes/**", "memo.md", "estimates.csv"],
    "A13": ["notes/**", "thesis.md", "memo.md", "estimates.csv"],
    "A15": ["notes/**", "thesis.md", "memo.md", "estimates.csv"],
    "A16": ["notes/**", "thesis.md", "memo.md", "estimates.csv"],
    "A14": ["raw/**", "memo.md", "estimates.csv", "notes/journal.md", "notes/first_read*"],
}
# Agents whose bundle holds the read-through files: rebuilt (mechanically) before they start.
READ_THROUGH_AGENTS = {"A0", "A1", "A9", "A10"}


def refresh_read_throughs(agent: str, pod: Path) -> None:
    """Rebuild the read-through log (no AI, only rewrites files that changed) so the agent sees today's."""
    if agent.upper() not in READ_THROUGH_AGENTS:
        return
    try:
        import read_throughs
        read_throughs.build(pod)
    except Exception:   # a broken map or data file must never stop the agent; the old files stay
        pass


class Busy(Exception):
    pass



LOGIN_HINT = ("Claude Code is not signed in. In Terminal type `claude`, then `/login`, pick your Pro plan, "
              "close it with /exit and run the agent again.")


def agent_env() -> dict:
    """Agents need no connectors: keep your claude.ai connectors (and their warnings) out of agent runs."""
    return {**os.environ, "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}


def logged_out(line: str) -> bool:
    """True if Claude Code said it is not signed in (it prints 'Not logged in · Please run /login')."""
    return "not logged in" in line.lower()

def claude_bin() -> str | None:
    return os.environ.get("POD_CLAUDE") or shutil.which("claude")


def ensure_skills(pod: Path) -> None:
    """Claude Code finds skills in .claude/skills; link it to skills/ once (README setup step)."""
    link = pod / ".claude" / "skills"
    if link.exists() or link.is_symlink():
        return
    link.parent.mkdir(exist_ok=True)
    try:
        link.symlink_to(Path("..") / "skills", target_is_directory=True)
    except OSError:
        shutil.copytree(pod / "skills", link)


def output_path(agent: str, ticker: str | None, pod: Path, day: dt.date | None = None) -> Path:
    spec = agent_inputs.SPECS[agent]
    w = spec.writes.replace("YYYY-MM-DD", (day or dt.date.today()).isoformat())
    return pod / w if spec.desk else pod / "names" / ticker / w


def disallowed(agent: str, ticker: str | None) -> list[str]:
    """Permission rules for --disallowedTools. Paths are relative to the pod folder (Claude's working dir)."""
    rules = [f"Edit(./names/*/{p})" for p in YOURS_PER_NAME + ["raw/**"]]
    rules += [f"Edit(./{p})" for p in YOURS_DESK]
    rules += [f"Read(./names/*/{p})" for p in NO_READ.get(agent, [])]
    rules += ["Read(./.env)", "Edit(./.env)", "Read(./data/positions/**)"]  # keys and your account: never for agents
    rules += ["Edit(./runs/**)", "Edit(./names/*/agents/history/**)"]   # earlier drafts are kept as they were   # run records, your chats and the editor's save log are not the agents' to touch
    seen, out = set(), []
    for r in rules:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


# Hard caps per one-shot run, so a run that goes round in circles can't eat the 5-hour limit.
# turns = Claude Code's --max-turns; budget = --max-budget-usd, Claude Code's own API-price estimate
# (on Pro you pay nothing extra: it is just a yardstick for how much of the limit a run uses).
LIMITS = {"A2": {"turns": 30, "budget": 2.50}, "A15": {"turns": 30, "budget": 3.00},
          "A9": {"turns": 30, "budget": 2.00}, "A17": {"turns": 30, "budget": 2.50}}   # A9 searches the web: a few more steps
DEFAULT_LIMITS = {"turns": 25, "budget": 1.50}
# Tools a one-shot run never needs. Sub-agents start cold and re-read everything (the old A6 cost); the to-do
# list and notebooks are padding. Web tools only for the agents whose skill uses the web (A9 finds free sources).
# They must be ALLOWED as well as not denied: in a headless run an un-allowed tool is refused (the test drive's
# "Find out why" got no web at all because of this).
ONE_SHOT_OFF = ["Agent", "Task", "TodoWrite", "NotebookEdit"]
NO_WEB = ["WebSearch", "WebFetch"]
WEB_AGENTS = {"A9", "A12", "A17"}   # A17: the theme writer maps the ecosystem (Substack, X, company sites)
HEADLESS = "headless"   # tells the skill nobody is there to answer: do the whole job, ask nothing mid-way
# Every agent and chat runs on Opus 5.5 (Zain's choice: never downgrade). Pinned here so a change in Claude Code's
# default model can't move them.
MODEL = "claude-opus-5-5"
# Overhead every run used to carry before reading a word of its bundle (measured on Zain's Mac, 2026-12-11: 26-35k
# tokens at the first turn, re-sent on every turn): 17 plugin MCP servers (financial data connectors the agents
# never use) and 146 plugin slash commands from the user settings. The pod's own skills are project skills, so
# loading only the project and local settings keeps them and drops the rest.
LEAN_FLAGS = ["--model", MODEL, "--strict-mcp-config", "--setting-sources", "project,local"]


def lean_rules(pod: Path | None = None) -> list[str]:
    """Agents get the short tools/agent_rules.md instead of the pod's CLAUDE.md (about 16k characters of coding
    rules for building the pod, loaded on every turn otherwise)."""
    pod = pod or POD
    return ["--settings", json.dumps({"claudeMdExcludes": [str(pod / "CLAUDE.md")]}),
            "--append-system-prompt-file", str(system_prompt_file(pod))]


PLAYBOOK = "playbook.md"   # tools/playbook.md: the house research playbook (Zain's method), read by every agent


def system_prompt_file(pod: Path | None = None) -> Path:
    """The file every agent gets on top of its skill: tools/agent_rules.md, plus the house research playbook
    (tools/playbook.md) when it exists, joined into runs/agent_system.md. Without a playbook: agent_rules.md."""
    pod = pod or POD
    rules = pod / "tools" / "agent_rules.md"
    book = pod / "tools" / PLAYBOOK
    if not book.is_file():
        return rules
    text = rules.read_text(encoding="utf-8").rstrip() + "\n\n" + book.read_text(encoding="utf-8").strip() + "\n"
    out = pod / "runs" / "agent_system.md"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if not out.is_file() or out.read_text(encoding="utf-8") != text:
            out.write_text(text, encoding="utf-8")
    except OSError:
        return rules
    return out


MAX_REQUEST = 2000


def ask_prompt(request: str) -> str:
    """The extra words after the skill name: always headless; plus Zain's request when he typed one."""
    req = " ".join((request or "").split())[:MAX_REQUEST]
    return HEADLESS + (f" Zain asks: {req}" if req else "")


def command(agent: str, ticker: str | None, extra: str = HEADLESS) -> list[str]:
    prompt = f"/{SKILLS[agent]}" + (f" {ticker}" if ticker else "") + (f" {extra}" if extra else "")
    lim = LIMITS.get(agent, DEFAULT_LIMITS)
    return [claude_bin() or "claude", "-p", prompt, "--permission-mode", "acceptEdits",
            "--allowedTools", "Bash(python3 tools/*)", *(NO_WEB if agent in WEB_AGENTS else []),
            "--disallowedTools", *disallowed(agent, ticker), *ONE_SHOT_OFF,
            *([] if agent in WEB_AGENTS else NO_WEB),
            "--max-turns", str(lim["turns"]), "--max-budget-usd", f"{lim['budget']:.2f}",
            *lean_rules(), *LEAN_FLAGS, "--output-format", "stream-json", "--verbose"]


# ---------- one-pass runs (2026-12-11: the token-efficiency pass) ----------
# In the tool loop above the agent pages through its bundle, writes, runs the checker, edits, checks again: every
# step is a new turn that re-sends everything so far (Zain's runs: 5 to 77 turns, 0.1M to 9.3M tokens). In a
# one-pass run the app does the steps that need a command itself (gate, bundle, checker) and hands the agent its
# skill and its whole bundle in ONE message, with no file or shell tools. The agent's reply is the file. If the
# checker finds problems, the agent gets the list and replies with the corrected file (at most ONE_PASS_FIXES
# times). Same model (Opus 5.5), same skill, same bundle, same checker; only the back-and-forth is gone.
# Agents whose skill uses the web keep the two web tools (each search is still a turn, but a small one).
# Switch: pod_config.json "agent_mode": "one_pass" (python3 tools/agent_runner.py --mode one-pass);
# "tools" (or no setting) keeps the tool loop.
ONE_PASS_FIXES = 2
ONE_PASS_MAX_CHARS = 640_000   # about 160k tokens: a bigger bundle can't sit in one message, so it uses the tool loop
ONE_PASS_OUTPUT_TOKENS = "64000"   # room for a long fact base in one reply (Claude Code's default is lower)
ONE_PASS_NOTE = """
---

# How this run works: one pass (read this last; it overrides any step above that says otherwise)

The app has already done every step that needs a command: it checked the gate, built your input bundle (below,
complete: it is everything you may read) and it will run the checker on what you write. You have no file or
shell tools in this run, so skip any step above that says to run a command, open a file, read the bundle or run
the checker. Where the skill says to write your output file, your reply IS that file.

Reply with the complete contents of `{out}` and nothing else: start at its first line, no preamble, no code
fences, no remarks after it. The app saves your reply to that file word for word, then checks it. If the check
finds problems you get the list and reply once more with the whole corrected file.
{web}
"""
WEB_NOTE = ("\nYou do have web search and web fetch for the steps that use the web. Search first, then write the "
            "file as your final reply.\n")


def agent_mode(pod: Path = POD) -> str:
    """'one_pass' or 'tools' (the default), from pod_config.json "agent_mode"."""
    try:
        cfg = json.loads((pod / "pod_config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "tools"
    return "one_pass" if str(cfg.get("agent_mode", "")).replace("-", "_").lower() == "one_pass" else "tools"


def set_mode(pod: Path, mode: str) -> str:
    """Write "agent_mode" into pod_config.json, keeping every other setting as it is."""
    mode = mode.replace("-", "_").lower()
    if mode not in ("one_pass", "tools"):
        raise ValueError("mode is one-pass or tools")
    p = pod / "pod_config.json"
    try:
        cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        raise ValueError("pod_config.json isn't valid JSON: fix it first")
    cfg["agent_mode"] = mode
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return mode


def skill_text(agent: str, arguments: str, pod: Path = POD) -> str:
    """The agent's SKILL.md without its front matter, with $ARGUMENTS filled in (what `/skill ARGS` does)."""
    p = pod / "skills" / SKILLS[agent] / "SKILL.md"
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4:]
    return text.replace("$ARGUMENTS", arguments).strip()


def one_pass_prompt(agent: str, ticker: str | None, extra: str, bundle: Path, out_rel: str, pod: Path = POD,
                    helpers: str = "") -> str:
    args = (f"{ticker} " if ticker else "") + extra
    bundle_rel = bundle.relative_to(pod).as_posix() if bundle.is_relative_to(pod) else bundle.name
    return (skill_text(agent, args.strip(), pod)
            + ONE_PASS_NOTE.format(out=out_rel, web=WEB_NOTE if agent in WEB_AGENTS else "")
            + helpers
            + f"\n# Your input bundle ({bundle_rel})\n\n"
            + bundle.read_text(encoding="utf-8", errors="replace").strip() + "\n\n"
            + f"# Now write `{out_rel}`\n\nYour reply is the complete file, from its first line.\n")


PRE_RUN_CHARS = 30_000   # per helper output pasted into a one-pass message


def _newest(name_dir: Path, kinds: set, n: int = 2) -> list[Path]:
    raw = name_dir / "raw"
    if not raw.is_dir():
        return []
    files = [f for f in raw.rglob("*") if f.is_file() and agent_inputs.raw_kind(f) in kinds]
    files.sort(key=lambda f: (f.parent.name, f.name))
    return files[-n:]


def pre_runs(agent: str, name_dir: Path | None, pod: Path = POD) -> list[tuple[str, list[str]]]:
    """The mechanical helpers a skill tells its agent to run itself. A one-pass agent has no shell, so the app runs
    them first and pastes their output into the message (same commands, same output, no AI)."""
    if name_dir is None:
        return [("python3 tools/score_calls.py calls/call_log.csv", ["tools/score_calls.py", "calls/call_log.csv"])] \
            if agent == "A8" and (pod / "calls" / "call_log.csv").exists() else []
    rel = name_dir.relative_to(pod).as_posix() if name_dir.is_relative_to(pod) else str(name_dir)
    out: list[tuple[str, list[str]]] = []
    if agent == "A2":
        two = _newest(name_dir, {"10Q", "10K"})
        if len(two) == 2:
            a, b = (f.relative_to(pod).as_posix() for f in two)
            out.append((f"python3 tools/filing_diff.py {a} {b} --risk-factors",
                        ["tools/filing_diff.py", a, b, "--risk-factors"]))
    if agent == "A3" and (name_dir / "reverse_dcf.json").exists():
        out.append((f"python3 tools/reverse_dcf.py --config {rel}/reverse_dcf.json",
                    ["tools/reverse_dcf.py", "--config", f"{rel}/reverse_dcf.json"]))
    if agent == "A4":
        out.append((f"python3 tools/guidance.py {rel}", ["tools/guidance.py", rel]))
        if (name_dir / "guidance.csv").exists():
            out.append((f"python3 tools/earnings.py guidance {rel}/guidance.csv",
                        ["tools/earnings.py", "guidance", f"{rel}/guidance.csv"]))
        two = _newest(name_dir, {"TRANSCRIPT", "CALL"})
        if len(two) == 2 and (name_dir / "kpi_terms.txt").exists():
            a, b = (f.relative_to(pod).as_posix() for f in two)
            out.append((f"python3 tools/transcript.py compare {a} {b} --terms {rel}/kpi_terms.txt",
                        ["tools/transcript.py", "compare", a, b, "--terms", f"{rel}/kpi_terms.txt"]))
    if agent == "A8" and (pod / "calls" / "call_log.csv").exists():
        out.append(("python3 tools/score_calls.py calls/call_log.csv", ["tools/score_calls.py", "calls/call_log.csv"]))
    return out


def run_pre(agent: str, name_dir: Path | None, pod: Path = POD) -> str:
    """Run pre_runs and return their outputs as one markdown block ('' if none)."""
    parts = []
    for label, args in pre_runs(agent, name_dir, pod):
        try:
            pr = subprocess.run([sys.executable, *args], cwd=pod, capture_output=True, text=True, timeout=300)
            text = (pr.stdout or "") + (("\n" + pr.stderr) if pr.returncode not in (0, 1) and pr.stderr else "")
        except (OSError, subprocess.TimeoutExpired) as ex:
            text = f"(could not run: {ex})"
        text = text.strip() or "(no output)"
        if len(text) > PRE_RUN_CHARS:
            text = text[:PRE_RUN_CHARS] + "\n(... cut here)"
        parts.append(f"## `{label}`\n\n{text}\n")
    if not parts:
        return ""
    return ("\n# Helper output the app ran for you (the commands your skill names; paste from here, don't "
            "recompute)\n\n" + "\n".join(parts))


def one_pass_command(agent: str, pod: Path = POD, resume: str = "") -> list[str]:
    lim = LIMITS.get(agent, DEFAULT_LIMITS)
    web = agent in WEB_AGENTS
    cmd = [claude_bin() or "claude", "-p"]
    if resume:
        cmd += ["--resume", resume]
    return cmd + ["--model", MODEL, "--system-prompt-file", str(system_prompt_file(pod)),
                  "--tools", ",".join(NO_WEB) if web else "", *(["--allowedTools", *NO_WEB] if web else []),
                  "--strict-mcp-config", "--setting-sources", "project,local", "--disable-slash-commands",
                  "--max-turns", str(lim["turns"] if web else 2), "--max-budget-usd", f"{lim['budget']:.2f}",
                  "--output-format", "stream-json", "--verbose"]


def clean_reply(text: str) -> str:
    """The reply as the file: drop a code fence wrapped round the whole thing, keep everything else as written."""
    t = (text or "").strip()
    m = re.match(r"^```[a-zA-Z]*\n(.*)\n```$", t, re.S)
    if m:
        t = m.group(1).strip()
    return t + "\n" if t else ""


def fix_prompt(problems: list[str]) -> str:
    return ("The checker found these problems in the file you wrote:\n\n" + "\n".join(f"- {p}" for p in problems)
            + "\n\nFix every one. Reply with the complete corrected file and nothing else (no preamble, no code "
              "fences): it replaces the old file word for word.\n")


def add_usage(total: dict | None, more: dict | None) -> dict | None:
    """Sum the usage of a one-pass run and its fix passes. Tokens, turns and seconds are per call, but a resumed
    session reports total_cost_usd as a running total for the whole session, so the cost is the latest, not a sum
    (summing counted the first pass twice: Zain's first one-pass idea pitch showed $1.38 for about $0.76)."""
    if not more:
        return total
    if not total:
        return dict(more)
    out = dict(total)
    for k, v in more.items():
        if k == "cost_usd" and isinstance(v, (int, float)):
            out[k] = round(max(out.get(k, 0), v), 4)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = round(out.get(k, 0) + v, 4)
    return out


def interactive_command(agent: str, ticker: str | None, pod: Path = POD) -> str:
    prompt = f"/{SKILLS[agent]}" + (f" {ticker}" if ticker else "")
    rules = " ".join(shlex.quote(r) for r in disallowed(agent, ticker))
    return f"cd {shlex.quote(str(pod))} && claude {shlex.quote(prompt)} --disallowedTools {rules}"


# ---------- guarding your files ----------

def _yours(pod: Path) -> list[Path]:
    out = []
    for d in sorted((pod / "names").glob("*")):
        if not d.is_dir():
            continue
        for p in YOURS_PER_NAME:
            out += [q for q in d.glob(p) if q.is_file()]
    for p in YOURS_DESK:
        out += [q for q in pod.glob(p) if q.is_file()] if "*" in p else ([pod / p] if (pod / p).is_file() else [])
    return out


def snapshot(pod: Path) -> dict[str, bytes]:
    return {p.relative_to(pod).as_posix(): p.read_bytes() for p in _yours(pod)}


SAVES_LOG = "runs/edits/saves.jsonl"   # written by tools/editor.py each time YOU save in the app


def your_saves(pod: Path, since: float) -> set[tuple[str, str]]:
    """(file, sha256) of every save you made in the app's editor since `since` (a time.time())."""
    p = pod / SAVES_LOG
    out = set()
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("t", 0) >= since:
            out.add((j.get("path", ""), j.get("sha", "")))
    return out


def restore(pod: Path, before: dict[str, bytes], quarantine: Path, since: float | None = None) -> list[str]:
    """Put your files back exactly as they were. Returns what had changed.
    A change you made yourself in the app's editor while the agent was working is kept."""
    changed = []
    mine = your_saves(pod, since) if since is not None else set()
    now = {p.relative_to(pod).as_posix(): p for p in _yours(pod)}
    for rel, p in now.items():
        if (rel, hashlib.sha256(p.read_bytes()).hexdigest()) in mine:
            continue
        if rel not in before or p.read_bytes() != before[rel]:
            q = quarantine / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)
            changed.append(rel + (" (new file, moved out)" if rel not in before else " (changed, put back)"))
            if rel in before:
                p.write_bytes(before[rel])
            else:
                p.unlink()
    for rel, data in before.items():
        if rel not in now:
            (pod / rel).parent.mkdir(parents=True, exist_ok=True)
            (pod / rel).write_bytes(data)
            changed.append(rel + " (deleted, put back)")
    return changed


def raw_state(pod: Path) -> dict[str, str]:
    out = {}
    for d in (pod / "names").glob("*/raw"):
        for p in d.rglob("*"):
            if p.is_file():
                out[p.relative_to(pod).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


# ---------- runs ----------

THIN_MARK = "<!-- not-enough-history -->"
MIN_CALLS = 2


def call_transcripts(name_dir: Path) -> list[Path]:
    """Earnings call transcripts in raw/ (file names with TRANSCRIPT or CALL, as the Filer labels them)."""
    raw = name_dir / "raw"
    if not raw.exists():
        return []
    return sorted(p for p in raw.rglob("*") if p.is_file() and not p.name.startswith(".")
                  and re.search(r"transcript|(?:^|_)call(?:_|\b)", p.name, re.I))


def thin_card(name_dir: Path, day: dt.date) -> str:
    """A4's card when there isn't enough call history: written by the pod, no AI, no tokens."""
    import review
    t = name_dir.name
    n = len(call_transcripts(name_dir))
    others = [p.name for p in (name_dir / "raw").rglob("*") if p.is_file() and not p.name.startswith(".")
              and p.name != "README.md" and p.name != "raw_manifest.json"] if (name_dir / "raw").exists() else []
    return f"""# {t} credibility card: not enough history yet
{THIN_MARK}

Written by the pod on {day.isoformat()} without running an agent, so it used no tokens. The credibility
analyst (A4) checks whether management did what it said, call after call. It needs at least two earnings
call transcripts, and {t} has {n} [calc].

## What is there

- Earnings call transcripts: {n} [calc]
- Other files in raw/: {review.raw_summary(others) or "none"} [skip]

## What to add

- The last two to eight earnings call transcripts (Bloomberg, Capital IQ or the company's own site). Drop
  them on {t}'s page; A4 becomes ready again by itself.
- A company that only just listed has no calls yet. If you want a card from the prospectus and public
  statements alone, use "Run anyway" on the A4 badge: it will be labelled as having no call history.

Reasoning:
1. A4 scores management on whether their words matched what happened later.
2. That needs at least two calls: one to say what was promised, and a later one to see if it happened.
3. {t} has {n} call transcript(s) in raw/ [calc], so there is nothing to compare yet.
4. Weakest link: a transcript filed under another name is missed; its file name needs TRANSCRIPT in it.
"""


def thin_history(name_dir: Path) -> bool:
    """True when A4 would have too little to work on (fewer than MIN_CALLS transcripts)."""
    return len(call_transcripts(name_dir)) < MIN_CALLS


_HASHES: dict[tuple[str, int, int], str] = {}


def _file_hash(p: Path) -> str:
    st = p.stat()
    k = (str(p), st.st_size, st.st_mtime_ns)
    if k not in _HASHES:
        _HASHES[k] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _HASHES[k]


def fingerprint(agent: str, ticker: str | None, pod: Path = POD) -> str:
    """One hash of everything the agent would read (inputs, sector pack, its skill). Same hash = nothing new."""
    agent = agent.upper()
    spec = agent_inputs.SPECS[agent]
    name_dir = None if spec.desk else pod / "names" / (ticker or "")
    files = agent_inputs.sources(agent, name_dir, pod)
    skill = pod / "skills" / SKILLS[agent]
    if skill.is_dir():
        files += sorted(p for p in skill.rglob("*") if p.is_file())
    for extra in ("agent_rules.md", PLAYBOOK):
        if (pod / "tools" / extra).is_file():
            files.append(pod / "tools" / extra)
    h = hashlib.sha256()
    for p in files:
        try:
            h.update(p.relative_to(pod).as_posix().encode() + b"\0" + _file_hash(p).encode() + b"\n")
        except (OSError, ValueError):
            continue
    return h.hexdigest()[:16]


def last_pass(agent: str, ticker: str | None, pod: Path = POD) -> dict | None:
    """The newest run of this agent on this name that finished and passed its check."""
    for r in list_runs(pod, limit=400):
        if (r.get("agent") == agent.upper() and (r.get("ticker") or "") == (ticker or "").upper()
                and r.get("status") == "finished" and r.get("check") == "PASS"):
            return r
    return None


def unchanged(agent: str, ticker: str | None, pod: Path = POD) -> dict | None:
    """The passing run whose inputs are exactly today's inputs (and whose output is still there), else None."""
    agent = agent.upper()
    if agent in INTERACTIVE or agent not in SKILLS:
        return None
    r = last_pass(agent, ticker, pod)
    if not r or not r.get("input_hash") or not r.get("output") or not (pod / r["output"]).exists():
        return None
    if r["input_hash"] != fingerprint(agent, ticker, pod):
        return None
    probs = check_agent_output.check(agent, pod / r["output"], pod=pod)
    if agent == "A6":   # your rebuttals may be filled in by now
        probs = [p for p in probs if "Rebuttal" not in p]
    return None if probs else r


STARTER_PARTS = (("street", "starter_street.md"), ("valuation", "starter_valuation.md"),
                 ("limits", "starter_limits.md"), ("bear", "starter_risks.md"))


def split_starter(path: Path) -> list[str]:
    """Split the starter pack into one draft per report section ('# Part N: ...' headings). Returns the files written."""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^# Part (\d)\s*:[^\n]*\n", text)
    out = []
    t = path.parent.parent.name
    for i in range(1, len(parts) - 1, 2):
        n = int(parts[i])
        if not 1 <= n <= len(STARTER_PARTS):
            continue
        body = parts[i + 1].strip()
        if not body:
            continue
        name = STARTER_PARTS[n - 1][1]
        title = {1: "What the street thinks", 2: "Valuation", 3: "Limits to growth", 4: "Bear case"}[n]
        (path.parent / name).write_text(f"# {t}: {title} (starter pack draft)\n\n{body}\n", encoding="utf-8")
        out.append(name)
    return out


def runs_dir(pod: Path) -> Path:
    return pod / "runs"


def list_runs(pod: Path, limit: int = 30) -> list[dict]:
    out = []
    for p in sorted(runs_dir(pod).glob("*/run.json"), reverse=True)[:limit]:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def _save(run_dir: Path, rec: dict) -> None:
    tmp = run_dir / "run.json.tmp"
    tmp.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    tmp.replace(run_dir / "run.json")


def _readable(event: dict) -> list[str]:
    """One stream-json event -> short readable lines for log.txt."""
    out = []
    t = event.get("type")
    if t == "assistant":
        for b in (event.get("message") or {}).get("content", []) or []:
            if b.get("type") == "text" and b.get("text", "").strip():
                out.append(b["text"].strip())
            elif b.get("type") == "tool_use":
                inp = b.get("input") or {}
                what = inp.get("command") or inp.get("file_path") or inp.get("description") or ""
                rng = f" (from line {inp['offset']})" if inp.get("offset") else ""
                out.append(f"  [{b.get('name')}] {str(what)[:200]}{rng}")
    elif t == "result":
        out.append(f"== Claude finished: {event.get('subtype', '')} ==")
    elif t == "system" and event.get("subtype") == "permission_denied":
        out.append(f"  [refused by the pod's rules] {json.dumps(event)[:200]}")
    return out


def _lock(pod: Path) -> Path:
    lock = runs_dir(pod) / ".running"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        age = time.time() - lock.stat().st_mtime
        if age < TIMEOUT_S + 300:
            raise Busy(f"another agent is running ({lock.read_text(errors='ignore').strip()}); one at a time")
        lock.unlink()  # stale lock from a crash
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return lock


def running(pod: Path) -> bool:
    return (runs_dir(pod) / ".running").exists()


def gate(agent: str, ticker: str | None, pod: Path = POD) -> tuple[bool, str]:
    """Gatekeeper answer without building anything (used to grey out buttons)."""
    agent = agent.upper()
    if agent not in SKILLS:
        return False, f"unknown agent {agent}"
    spec = agent_inputs.SPECS[agent]
    if spec.desk:
        return True, "desk agent (no per-name gate)"
    if not ticker:
        return False, "pick a name"
    return agent_inputs.allowed(agent, pod / "names" / ticker, pod)


def start(agent: str, ticker: str | None, pod: Path = POD, as_of: dt.date | None = None,
          dry_run: bool = False, on_line=None, force: bool = False, request: str = "", fired_by: str = "") -> dict:
    """Gate, run, guard, check. Returns the run record (also saved as runs/<id>/run.json).
    request: what Zain typed in the app's prompt box (or his feedback on a draft); the agent focuses on it."""
    agent = agent.upper()
    ticker = ticker.upper() if ticker else None
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    rid = f"{stamp}_{agent}" + (f"_{ticker}" if ticker else "")
    rec = {"id": rid, "agent": agent, "agent_name": agent_inputs.SPECS[agent].name if agent in agent_inputs.SPECS else "",
           "ticker": ticker or "", "started": dt.datetime.now().isoformat(timespec="seconds"),
           "status": "", "message": "", "gatekeeper": "", "check": "", "problems": [], "your_files_changed": [],
           "raw_changed": [], "output": "", "command": "", "exit_code": None, "ended": "",
           "request": (request or "").strip()[:MAX_REQUEST]}
    if fired_by:   # started by one of Zain's standing orders (tools/standing_orders.py)
        rec["fired_by"] = fired_by[:200]
    say = on_line or (lambda s: None)

    def finish(status: str, message: str, run_dir: Path | None = None) -> dict:
        rec["status"], rec["message"] = status, message
        rec["ended"] = dt.datetime.now().isoformat(timespec="seconds")
        if run_dir is not None:
            _save(run_dir, rec)
        say(f"{status.upper()}: {message}")
        return rec

    if agent not in SKILLS:
        return finish("blocked", f"unknown agent {agent}")
    spec = agent_inputs.SPECS[agent]
    name_dir = None if spec.desk else pod / "names" / (ticker or "")
    if not spec.desk and (not ticker or not name_dir.exists()):
        return finish("blocked", f"names/{ticker}/ doesn't exist")
    if agent in INTERACTIVE:
        return finish("interactive", "this agent is a conversation: use its Talk button in the app "
                      "(or in Terminal: " + interactive_command(agent, ticker, pod) + ")")

    # 1. Gatekeeper first, every time.
    if name_dir is not None:
        gk = gatekeeper.evaluate(name_dir)
        step = spec.step
        rec["gatekeeper"] = (f"{step}: {'ALLOWED' if gk[step][0] else 'BLOCKED'} ({gk[step][1]})" if step
                             else "no per-name step")
    # 2. A4 with too little call history: the pod writes a short "not enough history" card itself.
    if (agent == "A4" and not force and not dry_run and name_dir is not None and thin_history(name_dir)
            and gate(agent, ticker, pod)[0]):
        out = output_path(agent, ticker, pod)
        if not out.exists() or THIN_MARK in out.read_text(encoding="utf-8", errors="replace"):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(thin_card(name_dir, dt.date.today()), encoding="utf-8")
            rec["output"] = out.relative_to(pod).as_posix()
            probs = check_agent_output.check(agent, out, pod=pod)
            rec["check"], rec["problems"] = ("PASS" if not probs else "FAIL"), probs
            n = len(call_transcripts(name_dir))
            return finish("finished", f"Not enough history: {ticker} has {n} earnings call transcript(s) and A4 needs "
                          f"at least {MIN_CALLS}. The pod wrote a short note saying what to add; no agent ran, no "
                          "tokens used.")

    # 3. Nothing new since the last passing run? Then don't spend tokens on the same answer.
    if not as_of:
        refresh_read_throughs(agent, pod)
    same = None if (force or as_of or dry_run or rec["request"]) else unchanged(agent, ticker, pod)
    if same:
        usage.record(pod, "skipped", agent, ticker, note=same["id"])
        rec["output"] = same["output"]
        rec["check"] = "PASS"
        return finish("skipped", f"nothing new since {same['started'][:16].replace('T', ' ')}: same inputs as run "
                      f"{same['id']}, whose output passed its check. Use force to run it anyway.")
    rec["input_hash"] = fingerprint(agent, ticker, pod) if not as_of else ""
    ok, msg, bundle = agent_inputs.build(agent, name_dir, pod, as_of, full=force and agent == "A2",
                                         request=rec["request"])
    rec["gatekeeper"] = (rec["gatekeeper"] + " | " if rec["gatekeeper"] else "") + msg
    say(msg)
    if not ok:
        return finish("blocked", msg)
    if (agent == "A2" and not force and not rec["request"] and bundle is not None
            and "## Update or first run: UPDATE (0 new file(s))" in bundle.read_text(encoding="utf-8", errors="replace")):
        usage.record(pod, "skipped", agent, ticker, note="no new filings")
        return finish("skipped", "nothing new for the fact base: the only new files are ones A2 skips (insider forms, "
                      "older copies) or already has. Use Run anyway for a full rebuild.")
    cmd = command(agent, ticker, ask_prompt(rec["request"]))
    if (agent_mode(pod) == "one_pass" and bundle is not None and bundle.exists()
            and bundle.stat().st_size <= ONE_PASS_MAX_CHARS):
        rec["mode"] = "one_pass"
        cmd = one_pass_command(agent, pod)
    rec["command"] = " ".join(shlex.quote(c) for c in cmd)
    if dry_run:
        return finish("dry-run", "gate passed; command not run")
    if not claude_bin():
        return finish("failed", "Claude Code is not installed or not on PATH. Install it, run `claude` once to "
                      "sign in with your Pro plan, then try again.")

    try:
        lock = _lock(pod)
    except Busy as ex:
        return finish("busy", str(ex))
    run_dir = runs_dir(pod) / rid
    run_dir.mkdir(parents=True, exist_ok=True)
    rec["status"] = "running"
    _save(run_dir, rec)
    try:
        ensure_skills(pod)
        before, raw_before, t0 = snapshot(pod), raw_state(pod), time.time()
        out_path = output_path(agent, ticker, pod)
        out_before = out_path.read_bytes() if out_path.exists() else None
        drafts_before = draft_versions(agent, name_dir)
        log = open(run_dir / "log.txt", "w", encoding="utf-8")
        events = open(run_dir / "events.jsonl", "w", encoding="utf-8")
        log.write(f"$ {rec['command']}\n\n")
        log.flush()
        tool_counts: dict = {}
        one_pass = rec.get("mode") == "one_pass"
        try:
            if not one_pass:
                ev = _stream(cmd, pod, None, log, events, rec, tool_counts, say)
                if ev is not None:
                    rec["usage"] = usage.from_result(ev)
            else:
                helpers = run_pre(agent, name_dir, pod)
                if helpers and agent == "A4":   # the guidance ledger feeds the bundle: rebuild it (no AI)
                    agent_inputs.build(agent, name_dir, pod, request=rec["request"])
                prompt = one_pass_prompt(agent, ticker, ask_prompt(rec["request"]), bundle,
                                         out_path.relative_to(pod).as_posix(), pod, helpers)
                rec["prompt_chars"] = len(prompt)
                fixes = 0
                while True:
                    ev = _stream(cmd, pod, prompt, log, events, rec, tool_counts, say, one_pass=True)
                    if ev is not None:
                        rec["usage"] = add_usage(rec.get("usage"), usage.from_result(ev))
                    if rec["exit_code"] not in (0, None) or rec.get("not_logged_in") or ev is None:
                        break
                    text = clean_reply(str(ev.get("result") or ""))
                    if not text:
                        break
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(text, encoding="utf-8")
                    rec["passes"] = fixes + 1
                    memo = (name_dir / "memo.md") if (agent == "A7" and name_dir) else None
                    probs = check_agent_output.check(agent, out_path, memo=memo if memo and memo.exists() else None,
                                                     pod=pod)
                    if not probs or fixes >= ONE_PASS_FIXES or not ev.get("session_id"):
                        break
                    fixes += 1
                    log.write(f"\n== check found {len(probs)} problem(s); asking for the corrected file "
                              f"(fix {fixes} of {ONE_PASS_FIXES}) ==\n" + "".join(f"- {p}\n" for p in probs))
                    say(f"Check found {len(probs)} problem(s); asking for a corrected file")
                    cmd = one_pass_command(agent, pod, resume=ev["session_id"])
                    prompt = fix_prompt(probs)
        finally:
            log.close()
            events.close()
            if rec.get("usage") is not None or tool_counts:
                rec["usage"] = {**(rec.get("usage") or {}), "tools": tool_counts,
                                "cap_hit": rec.get("stop_reason", "") in usage.CAP_HIT}
                if one_pass:
                    rec["usage"]["mode"] = "one_pass"
            usage.record(pod, "run", agent, ticker, rec.get("usage"), note=rid)

        # 4. Guard: your files back as they were; raw must be untouched.
        rec["your_files_changed"] = restore(pod, before, run_dir / "quarantine", since=t0)
        raw_after = raw_state(pod)
        rec["raw_changed"] = sorted(k for k in set(raw_before) | set(raw_after) if raw_before.get(k) != raw_after.get(k))

        # 5. Check the output.
        rec["output"] = out_path.relative_to(pod).as_posix()
        if not out_path.exists() or (out_before is not None and out_path.read_bytes() == out_before):
            rec["check"] = "NO OUTPUT"
            rec["problems"] = [f"the agent did not write {rec['output']}"]
        else:
            memo = (name_dir / "memo.md") if (agent == "A7" and name_dir) else None
            probs = check_agent_output.check(agent, out_path, memo=memo if memo and memo.exists() else None, pod=pod)
            if rec["request"] and agent not in ("A11", "A17"):   # a pitch or a theme topic is not a yes/no question
                probs += check_agent_output.verdict_problem(out_path.read_text(encoding="utf-8", errors="replace"))
            rec["check"] = "PASS" if not probs else "FAIL"
            rec["problems"] = probs
            if agent == "A17" and not probs:   # several pieces a day: name the file from its title
                import theme_pieces
                out_path = theme_pieces.finish(out_path)
                rec["output"] = out_path.relative_to(pod).as_posix()
            if agent == "A15" and not probs and name_dir is not None:   # four drafts, one per report section
                rec["drafts"] = split_starter(out_path)
            if agent == "A2" and not probs and name_dir is not None:   # remember what this fact base covers
                inp = name_dir / "agents" / "inputs"
                if (inp / "A2_pending.txt").exists():
                    old = (inp / "A2_read.txt").read_text(encoding="utf-8") if (inp / "A2_read.txt").exists() else ""
                    names = sorted(set(old.split()) | set((inp / "A2_pending.txt").read_text(encoding="utf-8").split()))
                    (inp / "A2_read.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
                try:   # the new facts go through the ledger's gate, so every helper sees them next run
                    import ledger
                    ledger.build(pod)
                except Exception:
                    pass
        kept = keep_history(name_dir, drafts_before, rid)
        if kept:
            rec["history"] = kept
        flags = []
        if rec["your_files_changed"]:
            flags.append(f"the agent touched {len(rec['your_files_changed'])} of your files; they were put back")
        if rec["raw_changed"]:
            flags.append("raw/ changed during the run: run raw_guard verify")
        if rec.get("not_logged_in"):
            status = "failed"
            msg = LOGIN_HINT
        elif rec["exit_code"] not in (0, None):
            status = "failed"
            msg = f"Claude Code stopped with exit code {rec['exit_code']} (see log)"
        elif rec["check"] == "NO OUTPUT":
            status = "finished"
            cut = {"error_max_turns": "it hit the turn limit", "error_max_budget_usd": "it hit the token budget"}.get(
                rec.get("stop_reason", ""), "")
            msg = ("The agent stopped without writing its file" + (f" ({cut})" if cut else "") + ". "
                   + (f"Its last words: \"{rec['last_words'][:300]}\"" if rec.get("last_words") else
                      "Open the log to see where it stopped."))
        else:
            status = "finished"
            msg = f"output check: {rec['check']}"
        return finish(status, "; ".join([msg] + flags), run_dir)
    except Exception as ex:  # never leave a run marked as running
        return finish("failed", f"{ex.__class__.__name__}: {ex}", run_dir)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _stream(cmd: list[str], pod: Path, stdin_text: str | None, log, events, rec: dict, tool_counts: dict, say,
            one_pass: bool = False, env: dict | None = None, timeout_s: int = TIMEOUT_S) -> dict | None:
    """Run one Claude Code call, logging its stream; returns its "result" event (None if it never came).
    env/timeout_s: the offensive research mode (tools/offense.py) passes its own."""
    result = None
    env = dict(env) if env is not None else agent_env()
    if one_pass:
        env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = ONE_PASS_OUTPUT_TOKENS
    proc = subprocess.Popen(cmd, cwd=pod, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                            text=True, bufsize=1)
    if stdin_text is not None:
        try:
            proc.stdin.write(stdin_text)
            proc.stdin.close()
        except OSError:
            pass
    deadline = time.time() + timeout_s
    for line in proc.stdout:
        events.write(line)
        if logged_out(line):
            rec["not_logged_in"] = True
        try:
            ev = json.loads(line)
            if isinstance(ev, dict):
                usage.count_tools(ev, tool_counts)
            if isinstance(ev, dict) and ev.get("type") == "result":
                result = ev
                rec["stop_reason"] = ev.get("subtype", "")
            if isinstance(ev, dict) and ev.get("type") == "assistant":
                said = [b.get("text", "") for b in (ev.get("message") or {}).get("content", []) or []
                        if b.get("type") == "text" and b.get("text", "").strip()]
                if said:
                    rec["last_words"] = said[-1].strip()[-600:]
            lines = _readable(ev)
            if one_pass and isinstance(ev, dict) and ev.get("type") == "assistant":
                lines = [ln if ln.startswith("  [") else f"(wrote {len(ln):,} characters)" for ln in lines]
        except ValueError:
            lines = [line.rstrip()] if line.strip() else []
        for s_ in lines:
            log.write(s_ + "\n")
            say(s_)
        log.flush()
        if time.time() > deadline:
            proc.terminate()
            log.write("== stopped: took longer than the time limit ==\n")
            break
    rec["exit_code"] = proc.wait(timeout=60)
    return result


def draft_versions(agent: str, name_dir: Path | None) -> dict[str, bytes]:
    """The agent's current draft files on this name, before a run (a rerun must never lose them)."""
    if name_dir is None:
        return {}
    import drafts
    out = {}
    for f, a in drafts.OUTPUT_AGENT.items():
        p = name_dir / "agents" / f
        if a == agent and p.exists():
            out[f] = p.read_bytes()
    return out


def keep_history(name_dir: Path | None, before: dict[str, bytes], rid: str) -> list[str]:
    """Save each draft the run replaced to agents/history/<file stem>__<run id>.md, so 'what changed between
    runs' can be shown and an earlier answer is never lost. Agents can't edit that folder."""
    if name_dir is None:
        return []
    kept = []
    for f, old in before.items():
        p = name_dir / "agents" / f
        new = p.read_bytes() if p.exists() else None
        if new == old or not old.strip():
            continue
        h = name_dir / "agents" / "history"
        h.mkdir(parents=True, exist_ok=True)
        dest = h / f"{Path(f).stem}__{rid}.md"
        dest.write_bytes(old)
        kept.append(dest.relative_to(name_dir).as_posix())
    return kept


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent", nargs="?")
    ap.add_argument("ticker", nargs="?")
    ap.add_argument("--mode", choices=["one-pass", "tools"],
                    help="switch every agent run to one-pass (fewer tokens) or back to the tool loop, then stop")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="run even if nothing changed since the last passing run")
    a = ap.parse_args(argv)
    if a.mode:
        m = set_mode(Path(a.pod), a.mode)
        print(f"Agent runs now use the {'one-pass' if m == 'one_pass' else 'tool-loop'} mode (pod_config.json \"agent_mode\").")
        return 0
    if not a.agent:
        ap.error("name an agent, e.g. A6 CBRS (or use --mode)")
    rec = start(a.agent, a.ticker, Path(a.pod), dt.date.fromisoformat(a.as_of) if a.as_of else None,
                a.dry_run, on_line=print, force=a.force)
    if rec.get("command") and a.dry_run:
        print(rec["command"])
    for p in rec.get("problems", []):
        print(f"  - {p}")
    for p in rec.get("your_files_changed", []):
        print(f"  ! {p}")
    return 0 if rec["status"] in ("finished", "dry-run", "skipped") and rec.get("check") in ("PASS", "") else 1


if __name__ == "__main__":
    sys.exit(main())
