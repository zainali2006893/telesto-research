"""Offensive research mode: a whole research team on one company, for testing research judgement. No trading.

Zain (2026-12-15): "run something fully through the engine and gauge the output". The normal helpers each do one
narrow job from a fixed input bundle. This mode works like a small buy-side pod instead:

  1. Lead analyst: breaks "what drives the value over 1-3 years?" into 10-20 ranked narrow questions plus at least
     3 case-crackers (overlooked bottlenecks, second-order effects, odd angles), and picks N branches.
  2. Specialists (one per branch, a few at a time): go deep on one branch with the full toolset: web search and
     fetch, Python, their own datasets, tests and charts, the filings in raw/.
  3. Short seller: attacks every finding, re-checks numbers against the original sources.
  4. PM / editor: the final report (two-sentence thesis, ranked tree, workstreams with charts, what's priced in,
     the judgement log, the wall, short-seller verdicts).

Each role's output is saved separately so each role can be scored on its own (by hand for now: Zain, 2026-12-15).
Every run lives in names/<T>/agents/offense/<run id>/ ; the logs are in runs/<run id>/. Stance "bear" runs the
same brief with "Use a bear thesis" on top.

What is loosened compared with the normal helpers: no input bundle (they read the pod and the web freely), full
web and Python, much higher turn caps, no process boilerplate. What is kept: Zain's files and raw/ are never
changed (permission rules, then put back if touched), no broker keys reach the agents (ALPACA* variables are
removed, .env and data/positions/ are refused), Opus 5.5 only, the house style, cite or drop.

Usage:
    python3 tools/offense.py start CBRS --thesis-file my_thesis.md [--stance thesis|bear] [--specialists 6]
    python3 tools/offense.py list CBRS
    python3 tools/offense.py check CBRS <run id>
    python3 tools/offense.py finish CBRS <run id>    # do only the parts a cut-off run is missing

A run can stop part way (Zain's 15 Dec CBRS run hit the 5-hour usage limit after the lead and one specialist).
When a role's reply says the usage limit ran out, the team stops at once (no fix attempts that can't work) and the
run is marked "paused". "Finish this run" (finish(), the app's button) reruns only the roles whose files are missing
or fail their check, tells a cut-off specialist to reuse what it left in its work folder, and then redoes the short
seller and the editor if anything they depend on changed.
Set POD_CLAUDE to use a different claude binary (tests use a fake one).
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import csv
import datetime as dt
import html
import io
import json
import os
import re
import shlex
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_runner  # noqa: E402
import check_agent_output  # noqa: E402
import usage  # noqa: E402

POD = Path(__file__).resolve().parent.parent
ROLES_FILE = Path(__file__).resolve().parent / "offense_roles.md"
AGENT = "OFFENSE"
TEAM_NAME = "Offensive research team"
STANCES = {"thesis": "Work from the starting thesis above and attack it: find where it is right, where it is wrong, "
                     "and where it is right for the wrong reasons. Revise it if the work says so.",
           "bear": "Use a bear thesis: start from the opposite of the thesis above (it is wrong, too small to "
                   "matter, or already in the price) and build the strongest bear case, then test that as hard as "
                   "you would test a long. Revise it if the work says so."}
STANCE_LABEL = {"thesis": "from your thesis", "bear": "bear thesis"}
DEFAULT_SPECIALISTS, MIN_SPECIALISTS, MAX_SPECIALISTS = 6, 3, 10
DEFAULT_PARALLEL = 3          # specialists working at the same time (Claude plans limit how many calls run at once)
FIXES = 2                     # times a role is sent back to fix what the checker found
ROLE_TIMEOUT_S = 90 * 60
# Turn and budget caps per role. Token cost doesn't matter for this mode (Zain, 2026-12-15); the caps only stop a
# role that goes round in circles. Budget = Claude Code's API-price yardstick, not money on a Pro plan.
LIMITS = {"lead": {"turns": 80, "budget": 25.0}, "specialist": {"turns": 150, "budget": 40.0},
          "short": {"turns": 100, "budget": 25.0}, "editor": {"turns": 120, "budget": 40.0}}
ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite",
           "Bash(python3:*)", "Bash(python:*)", "Bash(pip3 install:*)", "Bash(curl:*)", "Bash(mkdir:*)",
           "Bash(ls:*)", "Bash(cd:*)", "Bash(wc:*)", "Bash(cp:*)", "Bash(date:*)"]   # reads go through Read/Grep,
# which honour the deny rules below
OFF = ["Agent", "Task", "NotebookEdit"]     # the run is the team: no sub-agents inside a role
NO_TOUCH = ["tools/**", "skills/**", ".claude/**", "pod_config.json", "CLAUDE.md", "README.md", "data/**",
            "desk/**", "sectors/**", "templates/**", "examples/**", "calls/**", "alerts/**"]
SECRET_ENV = re.compile(r"ALPACA|APCA|BROKER", re.I)
# A Python script can open any file, so after each role the app also reads what its tools were asked to do and
# flags anything that went near the keys or a broker (shown on the run; nothing is hidden).
SECRET_USE = re.compile(r"(?<![\w])\.env\b|alpaca|apca|/v2/order|data/positions", re.I)
RID_RE = re.compile(r"^\d{8}-\d{6}_(thesis|bear)$")
# Claude Code's reply when the plan's usage runs out ("You've hit your 5-hour limit · resets 9pm (Europe/London)")
LIMIT_RE = re.compile(r"(?i)hit your [\w -]{0,20}limit|out of (?:usage|extra usage)? ?credits|usage limit reached")
STALE_RUNNING_S = 3 * 3600    # a "running" run with no update for this long was cut off (the app was closed)
MAX_THESIS = 6000
MAX_IMG_BYTES = 4_000_000


# ---------- where things live ----------

def offense_dir(pod: Path, ticker: str) -> Path:
    return pod / "names" / ticker / "agents" / "offense"


def run_dir_of(pod: Path, ticker: str, rid: str) -> Path | None:
    if not RID_RE.match(rid or ""):
        return None
    d = offense_dir(pod, ticker) / rid
    return d if d.is_dir() else None


def company_name(pod: Path, ticker: str) -> str:
    wl = pod / "watchlist.csv"
    if wl.exists():
        try:
            with open(wl, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if (r.get("ticker") or "").strip().upper() == ticker:
                        return (r.get("company") or ticker).strip() or ticker
        except (OSError, csv.Error):
            pass
    return ticker


# ---------- the role prompts ----------

def roles(path: Path = ROLES_FILE) -> dict[str, str]:
    """The sections of tools/offense_roles.md: Mission, Lead, Specialist, Short seller, Editor."""
    text = path.read_text(encoding="utf-8")
    out, cur, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^## (Mission|Lead|Specialist|Short seller|Editor)\s*$", line)
        if m:
            if cur:
                out[cur] = "\n".join(buf).strip()
            cur, buf = m.group(1), []
        elif cur:
            buf.append(line)
    if cur:
        out[cur] = "\n".join(buf).strip()
    return out


def fill(text: str, values: dict) -> str:
    """Fill {name} placeholders that we know; leave anything else as written; {{ and }} become { and }."""
    text = re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
    return text.replace("{{", "{").replace("}}", "}")


def prompt_for(role: str, values: dict, rp: dict | None = None) -> str:
    rp = rp or roles()
    return (fill(rp["Mission"], values) + "\n\n" + fill(rp[role], values)
            + "\n\nWork headless: nobody is there to answer questions. Do the whole job, write the files, then stop "
              "with one line saying which files you wrote.\n")


def file_list(run_dir: Path, pod: Path) -> str:
    rel = lambda p: p.relative_to(pod).as_posix()   # noqa: E731
    files = [run_dir / "lead.md"] + sorted((run_dir / "specialists").glob("*.md"))
    if (run_dir / "short_seller.md").exists():
        files.append(run_dir / "short_seller.md")
    return "\n".join(f"- `{rel(p)}`" for p in files if p.exists()) or "- (none)"


# ---------- reading the outputs (no AI) ----------

def _section(text: str, heading: str) -> str:
    """Body of the first '## heading...' section (up to the next ## heading)."""
    m = re.search(rf"(?mi)^##\s+{re.escape(heading)}[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.S)
    return m.group(1) if m else ""


def table_rows(body: str) -> list[list[str]]:
    rows = [ln.strip() for ln in body.splitlines() if ln.strip().startswith("|")]
    rows = [r for r in rows if not re.fullmatch(r"\|?[\s:|-]+\|?", r)]
    return [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]


def images(text: str) -> list[str]:
    return re.findall(r"(?m)^\s*!\[[^\]]*\]\(([^)\s]+)\)\s*$", text)


def _missing_images(text: str, run_dir: Path, base: Path) -> list[str]:
    out = []
    for ref in images(text):
        if re.match(r"https?://", ref):
            continue
        if not ((run_dir / ref).is_file() or (base / ref).is_file()):
            out.append(f"chart `{ref}` is embedded but the file isn't there (paths are relative to the run folder)")
    return out


def _headings(text: str, need: list[str]) -> list[str]:
    out, pos = [], 0
    for h in need:
        m = re.compile(rf"(?mi)^{re.escape(h)}").search(text, pos)
        if not m:
            out.append(f"missing heading `{h}` (or it is out of order)")
        else:
            pos = m.end()
    return out


def check_lead(run_dir: Path, n: int, today: dt.date) -> list[str]:
    p = run_dir / "lead.md"
    if not p.exists():
        return ["lead.md was not written"]
    text = p.read_text(encoding="utf-8", errors="replace")
    probs = _headings(text, ["# Issue tree", "## The value question", "## Ranked questions", "## Case-crackers",
                             "## Assignments", "## First calls"])
    qs = set(re.findall(r"(?m)^\s*(?:[-*]\s*)?(?:\*\*|###\s*)?(Q\d+)\b", _section(text, "Ranked questions")))
    if not 10 <= len(qs) <= 20:
        probs.append(f"Ranked questions: need 10 to 20 (Q1, Q2...), found {len(qs)}")
    cs = set(re.findall(r"(?m)^\s*(?:[-*]\s*)?(?:\*\*|###\s*)?(C\d+)\b", _section(text, "Case-crackers")))
    if len(cs) < 3:
        probs.append(f"Case-crackers: need at least 3 (C1, C2, C3...), found {len(cs)}")
    probs += check_agent_output.ai_tics(text)
    try:
        br = load_branches(run_dir)
    except ValueError as ex:
        return probs + [str(ex)]
    if len(br) != n:
        probs.append(f"branches.json: needs exactly {n} branches, found {len(br)}")
    ids = [b["id"] for b in br]
    if ids != [f"B{i}" for i in range(1, len(br) + 1)]:
        probs.append("branches.json: ids must be B1, B2, ... in order")
    for b in br:
        for k in ("title", "question", "why", "method", "source_q"):
            if not str(b.get(k, "")).strip():
                probs.append(f"branches.json: {b.get('id', '?')} has no '{k}'")
    if br and not any(str(b.get("source_q", "")).strip().upper().startswith("C") for b in br):
        probs.append("branches.json: at least one branch must come from a case-cracker (source_q C1, C2...)")
    return probs


def load_branches(run_dir: Path) -> list[dict]:
    p = run_dir / "branches.json"
    if not p.exists():
        raise ValueError("branches.json was not written")
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as ex:
        raise ValueError(f"branches.json isn't valid JSON ({ex})")
    br = j.get("branches") if isinstance(j, dict) else j
    if not isinstance(br, list) or not all(isinstance(b, dict) for b in br):
        raise ValueError('branches.json must be {"branches": [{"id": "B1", ...}, ...]}')
    return br


SPECIALIST_HEADINGS = ["## Question", "## Why it moves value", "## Method", "## Chain of reasoning", "## Result",
                       "## Confidence", "## What would flip it", "## Charts", "## Calls", "## Wall", "## Sources"]


def specialist_file(run_dir: Path, b: dict) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "_", str(b.get("title", "")).lower()).strip("_")[:40] or "branch"
    return run_dir / "specialists" / f"{b['id']}_{slug}.md"


def check_specialist(path: Path, run_dir: Path, bid: str, today: dt.date) -> list[str]:
    if not path.exists():
        return [f"{path.name} was not written"]
    text = path.read_text(encoding="utf-8", errors="replace")
    probs = _headings(text, [f"# {bid}"] + SPECIALIST_HEADINGS)
    if "**Answer:**" not in _section(text, "Result"):
        probs.append("Result: the first line must be `**Answer:** ...`")
    if not re.search(r"(?i)weakest link", _section(text, "Chain of reasoning")):
        probs.append("Chain of reasoning: the last numbered step must start `Weakest link:`")
    if not re.search(r"(?i)\b(high|medium|low)\b", _section(text, "Confidence")):
        probs.append("Confidence: say High, Medium or Low, and why")
    if not re.search(r"(?i)trust:", _section(text, "Sources")):
        probs.append("Sources: every source needs a trust label `(trust: high|medium|low, why)`")
    probs += _missing_images(text, run_dir, path.parent)
    probs += check_agent_output.ai_tics(text)
    return probs


def check_short(run_dir: Path, today: dt.date) -> list[str]:
    p = run_dir / "short_seller.md"
    if not p.exists():
        return ["short_seller.md was not written"]
    text = p.read_text(encoding="utf-8", errors="replace")
    probs = _headings(text, ["# Short-seller attack", "## Attack 1", "## Spot checks", "## Strongest bear case",
                             "## Calls"])
    attacks = re.split(r"(?m)^## Attack \d+", text)[1:]
    if len(attacks) < 4:
        probs.append(f"needs at least 4 '## Attack N:' sections, found {len(attacks)}")
    for i, a in enumerate(attacks, 1):
        if not re.search(r"(?mi)^\s*\**Verdict:?\**:?\s*(Survives|Partly survives|Falls)", a):
            probs.append(f"Attack {i}: needs a line 'Verdict: Survives', 'Verdict: Partly survives' or 'Verdict: Falls'")
    spot = table_rows(_section(text, "Spot checks"))
    if len(spot) - 1 < 5:
        probs.append(f"Spot checks: re-check at least 5 numbers in the table, found {max(len(spot) - 1, 0)}")
    probs += check_agent_output.ai_tics(text)
    return probs


REPORT_HEADINGS = ["## 1. Thesis", "## 2. Issue tree", "## 3. Workstreams", "## 4. What's priced in",
                   "## 5. Judgement log", "## 6. The wall", "## 7. Short-seller verdicts", "## 8. Sources"]


def wall_items(text: str) -> list[str]:
    body = _section(text, "6. The wall")
    parts = re.split(r"(?m)^(?:\d+[.)]|###\s*\d+[.)]?)\s+", body)
    return [x.strip() for x in parts[1:] if x.strip()]


def check_editor(run_dir: Path, today: dt.date) -> list[str]:
    p = run_dir / "report.md"
    if not p.exists():
        return ["report.md was not written"]
    text = p.read_text(encoding="utf-8", errors="replace")
    probs = _headings(text, ["# "] + REPORT_HEADINGS)
    thesis = _section(text, "1. Thesis")
    if "Changed from the starting thesis:" not in thesis:
        probs.append("1. Thesis: add a line 'Changed from the starting thesis: ...'")
    items = wall_items(text)
    if not 5 <= len(items) <= 10:
        probs.append(f"6. The wall: needs 5 to 10 numbered questions, found {len(items)}")
    for i, it in enumerate(items, 1):
        if "who would know" not in it.lower() or not re.search(r"(?i)\bask:", it):
            probs.append(f"6. The wall, item {i}: needs a 'Who would know:' line and an 'Ask: \"...\"' line")
    probs += _missing_images(text, run_dir, run_dir)
    probs += check_agent_output.ai_tics(text)
    if not table_rows(_section(text, "5. Judgement log")):
        probs.append("5. Judgement log: put the calls in a table | id | call | probability | deadline | wrong if |")
    return probs


# ---------- state ----------

def load_state(run_dir: Path) -> dict:
    try:
        return json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(run_dir: Path, st: dict) -> None:
    tmp = run_dir / "state.json.tmp"
    tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
    tmp.replace(run_dir / "state.json")


def list_runs(pod: Path, ticker: str) -> list[dict]:
    d = offense_dir(pod, ticker)
    out = []
    for r in sorted(d.glob("*/state.json"), reverse=True) if d.is_dir() else []:
        st = load_state(r.parent)
        if st.get("id"):
            out.append(st)
    return out


# ---------- running ----------

def env_for_agents() -> dict:
    """The agents' environment: no claude.ai connectors and no broker keys at all."""
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    return env


def system_file(pod: Path) -> Path:
    """The house playbook (Zain's method) for every role; the normal helpers' bundle rules don't apply here."""
    book = pod / "tools" / agent_runner.PLAYBOOK
    text = ("# House method\n\nYou are part of Zain's research pod (Telesto). The role brief in your prompt says how "
            "this offensive research run works and overrides anything below about input bundles, checkers or "
            "output files. Never place or suggest placing an order through any system: Zain trades himself.\n\n"
            + (book.read_text(encoding="utf-8").strip() + "\n" if book.is_file() else ""))
    out = pod / "runs" / "offense_system.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.is_file() or out.read_text(encoding="utf-8") != text:
        out.write_text(text, encoding="utf-8")
    return out


def denied() -> list[str]:
    rules = [f"Edit(./names/*/{p})" for p in agent_runner.YOURS_PER_NAME + ["raw/**"]]
    rules += [f"Edit(./{p})" for p in agent_runner.YOURS_DESK + NO_TOUCH]
    rules += ["Read(./.env)", "Edit(./.env)", "Read(./data/positions/**)", "Edit(./runs/**)",
              "Edit(./names/*/agents/history/**)"]
    seen, out = set(), []
    for r in rules:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def command(role: str, pod: Path, resume: str = "") -> list[str]:
    lim = LIMITS[role]
    cmd = [agent_runner.claude_bin() or "claude", "-p"]
    if resume:
        cmd += ["--resume", resume]
    return cmd + ["--permission-mode", "acceptEdits", "--allowedTools", *ALLOWED,
                  "--disallowedTools", *denied(), *OFF,
                  "--max-turns", str(lim["turns"]), "--max-budget-usd", f"{lim['budget']:.2f}",
                  "--settings", json.dumps({"claudeMdExcludes": [str(pod / "CLAUDE.md")]}),
                  "--append-system-prompt-file", str(system_file(pod)),
                  *agent_runner.LEAN_FLAGS, "--output-format", "stream-json", "--verbose"]


WATCHED = {"Bash", "Read", "Grep", "Glob", "WebFetch"}   # what a role ran or opened; its own writing is not scanned


def secret_uses(events: Path) -> list[str]:
    """Tool calls in a role's stream that mention the keys file, a broker or your account data."""
    out = []
    try:
        lines = events.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("type") != "assistant":
            continue
        for b in (ev.get("message") or {}).get("content", []) or []:
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in WATCHED:
                blob = json.dumps(b.get("input") or {})
                m = SECRET_USE.search(blob)
                if m:
                    out.append(f"{b.get('name')} mentioned '{m.group(0)}'")
    return out[:10]


def fix_prompt(problems: list[str]) -> str:
    return ("The pod's checker found these problems in what you wrote:\n\n" + "\n".join(f"- {p}" for p in problems)
            + "\n\nFix every one in the same files (edit them; keep everything that was right), then stop.\n")


class UsageLimit(Exception):
    """Claude Code said the plan's usage limit ran out."""


def limit_message(said: str) -> str:
    m = re.search(r"(?i)resets?\s+([^·|\n]{1,40})", said or "")
    when = f" (Claude says it resets {m.group(1).strip()})" if m else ""
    return (f"Paused: your Claude usage limit ran out{when}. Nothing is lost. Once it resets, press "
            "Finish this run and only the missing parts are done.")


class Team:
    """One offensive run: the roles one after another (specialists a few at a time), each checked, logged and
    sent back to fix what the checker found at most FIXES times."""

    def __init__(self, pod: Path, ticker: str, thesis: str, stance: str = "thesis", n: int = DEFAULT_SPECIALISTS,
                 parallel: int = DEFAULT_PARALLEL, on_line=None, today: dt.date | None = None, finish: str = ""):
        self.finishing = bool(finish)
        if finish:   # pick up a run that stopped part way: same folder, thesis, team size and date
            d = run_dir_of(pod, ticker.upper(), finish)
            old = load_state(d) if d else {}
            if not old:
                raise ValueError("That run isn't on file.")
            thesis, stance, n = old.get("thesis", ""), old.get("stance", "thesis"), old.get("specialists", n)
            today = today or dt.date.fromisoformat((old.get("started") or dt.date.today().isoformat())[:10])
        self.pod, self.ticker = pod, ticker.upper()
        self.thesis = (thesis or "").strip()[:MAX_THESIS]
        self.stance = stance if stance in STANCES else "thesis"
        self.n = max(MIN_SPECIALISTS, min(MAX_SPECIALISTS, int(n or DEFAULT_SPECIALISTS)))
        self.parallel = max(1, min(self.n, int(parallel or DEFAULT_PARALLEL)))
        self.say = on_line or (lambda s: None)
        self.today = today or dt.date.today()
        stamp = finish.split("_", 1)[0] if finish else dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.rid = finish or f"{stamp}_{self.stance}"
        self.run_dir = offense_dir(pod, self.ticker) / self.rid
        self.log_dir = pod / "runs" / f"{stamp}_{AGENT}_{self.ticker}"
        self.lock = threading.Lock()
        self.rp = roles()
        self.values = {"company": company_name(pod, self.ticker), "ticker": self.ticker,
                       "today": self.today.isoformat(), "thesis": self.thesis, "stance": STANCES[self.stance],
                       "run_dir": self.run_dir.relative_to(pod).as_posix(), "n": self.n}
        self.state = {"id": self.rid, "ticker": self.ticker, "stance": self.stance, "thesis": self.thesis,
                      "specialists": self.n, "started": dt.datetime.now().isoformat(timespec="seconds"),
                      "ended": "", "status": "running", "stage": "lead", "roles": {}, "message": "",
                      "log_dir": self.log_dir.relative_to(pod).as_posix(), "your_files_changed": [], "raw_changed": []}
        self.rec = {"id": self.log_dir.name, "agent": AGENT, "agent_name": TEAM_NAME, "ticker": self.ticker,
                    "started": self.state["started"], "status": "running", "message": "", "check": "",
                    "problems": [], "output": "", "offense": self.rid, "ended": "",
                    "request": f"Offensive research ({STANCE_LABEL[self.stance]}): {self.thesis[:200]}"}
        if finish:
            for k in ("started", "branches", "secret_flags"):
                if k in old:
                    self.state[k] = old[k]
            self.state["roles"] = old.get("roles") or {}
            self.state["finished_parts"] = old.get("finished_parts", 0) + 1
            self.rec["started"] = self.state["started"]

    # -- records
    def _save(self, message: str = "") -> None:
        with self.lock:
            if message:
                self.state["message"] = self.rec["message"] = message
            save_state(self.run_dir, self.state)
            agent_runner._save(self.log_dir, self.rec)

    def _role(self, key: str, **kw) -> None:
        with self.lock:
            self.state["roles"].setdefault(key, {}).update(kw)

    # -- one role
    def call(self, key: str, role: str, prompt: str, check) -> bool:
        """Run one role; check its files; send it back to fix them at most FIXES times. True when the check passes."""
        self._role(key, status="working", started=dt.datetime.now().isoformat(timespec="seconds"))
        self._save()
        rec: dict = {"exit_code": None}
        tools: dict = {}
        total = None
        probs: list[str] = []
        cmd, text = command(role, self.pod), prompt
        with open(self.log_dir / f"{key}.log", "a", encoding="utf-8") as log, \
                open(self.log_dir / f"{key}.events.jsonl", "a", encoding="utf-8") as events:
            if self.finishing:
                log.write(f"\n== finishing the run, {dt.datetime.now().isoformat(timespec='seconds')} ==\n")
            log.write(f"$ {' '.join(shlex.quote(c) for c in cmd[:2])} ... ({role})\n\n")
            for attempt in range(FIXES + 1):
                ev = agent_runner._stream(cmd, self.pod, text, log, events, rec, tools,
                                          lambda s: None, env=env_for_agents(), timeout_s=ROLE_TIMEOUT_S)
                if ev is not None:
                    total = agent_runner.add_usage(total, usage.from_result(ev))
                said = f"{(ev or {}).get('result') or ''} {rec.get('last_words') or ''}"
                if LIMIT_RE.search(said):     # out of usage: a fix attempt can't work, so stop the whole team now
                    rec["limit"] = said.strip()[:200]
                    break
                probs = check()
                if rec.get("not_logged_in") or not probs or attempt == FIXES or not (ev or {}).get("session_id"):
                    break
                log.write(f"\n== check found {len(probs)} problem(s); sent back to fix them ==\n"
                          + "".join(f"- {p}\n" for p in probs))
                self.say(f"{key}: {len(probs)} problem(s), sent back to fix them")
                cmd, text = command(role, self.pod, resume=ev["session_id"]), fix_prompt(probs)
        hits = secret_uses(self.log_dir / f"{key}.events.jsonl")
        if hits:
            with self.lock:
                self.state.setdefault("secret_flags", []).extend(f"{key}: {h}" for h in hits)
        u = {**(total or {}), "tools": tools}
        usage.record(self.pod, "run", AGENT, self.ticker, u, note=f"{self.rid}:{key}")
        if rec.get("limit"):
            self._role(key, status="paused", problems=["stopped: the Claude usage limit ran out"],
                       ended=dt.datetime.now().isoformat(timespec="seconds"), usage=total or {},
                       stop="usage limit", last_words=rec["limit"])
            self._save()
            raise UsageLimit(rec["limit"])
        ok = not probs
        self._role(key, status="ok" if ok else "problems", problems=probs[:20],
                   ended=dt.datetime.now().isoformat(timespec="seconds"), usage=total or {},
                   stop=rec.get("stop_reason", ""), last_words=(rec.get("last_words") or "")[-300:])
        if rec.get("not_logged_in"):
            raise RuntimeError(agent_runner.LOGIN_HINT)
        self._save()
        return ok

    # -- the whole team
    def run(self) -> dict:
        pod = self.pod
        if not (pod / "names" / self.ticker).is_dir():
            return {"ok": False, "message": f"names/{self.ticker}/ doesn't exist"}
        if len(self.thesis) < 20:
            return {"ok": False, "message": "Write the thesis first (a few sentences at least)."}
        if not agent_runner.claude_bin():
            return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
        try:
            lock = agent_runner._lock(pod)
        except agent_runner.Busy as ex:
            return {"ok": False, "message": str(ex)}
        stop = threading.Event()

        def beat():   # the run takes hours: keep the one-agent-at-a-time lock fresh so nothing thinks it's stale
            while not stop.wait(60):
                try:
                    os.utime(lock)
                except OSError:
                    pass
        threading.Thread(target=beat, daemon=True).start()
        try:
            (self.run_dir / "specialists").mkdir(parents=True, exist_ok=True)
            (self.run_dir / "work").mkdir(exist_ok=True)
            self.log_dir.mkdir(parents=True, exist_ok=True)
            if not (self.run_dir / "brief.md").exists():
                (self.run_dir / "brief.md").write_text(
                    f"# Brief: {self.ticker} ({STANCE_LABEL[self.stance]}, {self.today})\n\n"
                    + fill(self.rp["Mission"], self.values) + "\n", encoding="utf-8")
            self._save("Finishing the parts this run is missing." if self.finishing
                       else "The lead analyst is building the issue tree.")
            before, raw_before, t0 = agent_runner.snapshot(pod), agent_runner.raw_state(pod), time.time()
            try:
                self._team()
            except UsageLimit as ex:
                self.state["status"] = self.rec["status"] = "paused"
                self.state["ended"] = self.rec["ended"] = dt.datetime.now().isoformat(timespec="seconds")
                self.rec["check"] = ""
                self.rec["problems"] = []
                self._save(limit_message(str(ex)))
                self.say("PAUSED: " + self.state["message"])
            finally:
                self.state["your_files_changed"] = agent_runner.restore(pod, before, self.log_dir / "quarantine",
                                                                        since=t0)
                raw_after = agent_runner.raw_state(pod)
                self.state["raw_changed"] = sorted(k for k in set(raw_before) | set(raw_after)
                                                   if raw_before.get(k) != raw_after.get(k))
        except Exception as ex:   # never leave a run marked as running
            self.state["status"] = self.rec["status"] = "failed"
            self.state["ended"] = self.rec["ended"] = dt.datetime.now().isoformat(timespec="seconds")
            self._save(f"{ex.__class__.__name__}: {ex}")
            return {"ok": False, "message": self.state["message"], "id": self.rid}
        finally:
            stop.set()
            try:
                lock.unlink()
            except OSError:
                pass
        flags = []
        if self.state["your_files_changed"]:
            flags.append(f"an agent touched {len(self.state['your_files_changed'])} of your files; they were put back")
        if self.state["raw_changed"]:
            flags.append("raw/ changed during the run: run raw_guard verify")
        if self.state.get("secret_flags"):
            flags.append("a tool call mentioned your keys, a broker or your account data: "
                         + "; ".join(self.state["secret_flags"][:3]))
        if flags:
            self._save("; ".join([self.state["message"]] + flags))
        return {"ok": self.state["status"] == "finished", "message": self.state["message"], "id": self.rid,
                "status": self.state["status"]}

    def _team(self) -> None:
        rd, today = self.run_dir, self.today
        redone = False      # did anything the short seller and editor build on change in this pass?
        # 1. Lead
        self.state["stage"] = "lead"
        if self.finishing and (rd / "lead.md").exists() and (rd / "branches.json").exists() \
                and self.state["roles"].get("lead", {}).get("status") == "ok":
            self.say("Lead analyst: already done")
        else:
            self.say("Lead analyst: building the issue tree")
            self.call("lead", "lead", prompt_for("Lead", self.values, self.rp), lambda: check_lead(rd, self.n, today))
            redone = True
        try:
            branches = load_branches(rd)[:MAX_SPECIALISTS]
        except ValueError as ex:
            return self._end("failed", f"The lead analyst didn't produce usable branches ({ex}).")
        branches = [b for b in branches if str(b.get("id", "")).strip() and str(b.get("question", "")).strip()]
        if not branches:
            return self._end("failed", "The lead analyst produced no branches to work on.")
        self.state["branches"] = [{"id": b["id"], "title": b.get("title", ""), "question": b.get("question", ""),
                                   "source_q": b.get("source_q", ""),
                                   "file": specialist_file(rd, b).relative_to(rd).as_posix()} for b in branches]
        # 2. Specialists, a few at a time
        self.state["stage"] = "specialists"
        self._save(f"{len(branches)} specialists at work, {self.parallel} at a time.")

        def one(b):
            bid = str(b["id"])
            out, work = specialist_file(rd, b), rd / "work" / bid
            work.mkdir(parents=True, exist_ok=True)
            vals = {**self.values, "branch_id": bid, "branch_title": b.get("title", ""),
                    "branch_question": b.get("question", ""), "branch_why": b.get("why", ""),
                    "branch_method": b.get("method", ""), "work_dir": work.relative_to(self.pod).as_posix(),
                    "out": out.relative_to(self.pod).as_posix()}
            prompt = prompt_for("Specialist", vals, self.rp)
            if self.finishing and not check_specialist(out, rd, bid, today):
                self.say(f"Specialist {bid}: already done")
                self._role(f"specialist_{bid}", status="ok", problems=[])
                return True
            if self.finishing and any(p.is_file() for p in work.rglob("*")):
                prompt += (f"\nAn earlier attempt at this branch was cut off (the usage limit ran out) before it wrote "
                           f"{out.name}. Its scripts, data and charts are still in `{vals['work_dir']}`: read them "
                           f"first, reuse whatever holds up, and only redo what is missing or wrong.\n")
            self.say(f"Specialist {bid}: {b.get('title', '')}")
            changed.append(bid)
            try:
                return self.call(f"specialist_{bid}", "specialist", prompt,
                                 lambda: check_specialist(out, rd, bid, today))
            except RuntimeError:
                raise
            except Exception as ex:   # one broken specialist must not stop the others
                self._role(f"specialist_{bid}", status="error", problems=[f"{ex.__class__.__name__}: {ex}"])
                return False

        changed: list[str] = []
        with cf.ThreadPoolExecutor(max_workers=self.parallel) as ex:
            done = list(ex.map(one, branches))
        redone = redone or bool(changed)
        wrote = [b for b in branches if specialist_file(rd, b).exists()]
        self._save(f"Specialists done: {sum(done)} of {len(branches)} passed their check.")
        if not wrote:
            return self._end("failed", "No specialist wrote a file, so there is nothing to attack or edit.")
        # 3. Short seller
        self.state["stage"] = "short seller"
        self._save("The short seller is attacking the findings.")
        vals = {**self.values, "files": file_list(rd, self.pod)}
        if self.finishing and not redone and not check_short(rd, today):
            self.say("Short seller: already done")
        else:
            self.call("short_seller", "short", prompt_for("Short seller", vals, self.rp), lambda: check_short(rd, today))
            redone = True
        # 4. Editor
        self.state["stage"] = "editor"
        self._save("The PM/editor is writing the report and the judgement log.")
        vals = {**self.values, "files": file_list(rd, self.pod)}
        if self.finishing and not redone and not check_editor(rd, today):
            ok = True
            self._role("editor", status="ok", problems=[])
        else:
            ok = self.call("editor", "editor", prompt_for("Editor", vals, self.rp), lambda: check_editor(rd, today))
        bad = [k for k, v in self.state["roles"].items() if v.get("status") != "ok"]
        self.rec["check"] = "PASS" if ok else "FAIL"
        self.rec["problems"] = (self.state["roles"].get("editor", {}).get("problems") or [])[:6]
        self.rec["output"] = (rd / "report.md").relative_to(self.pod).as_posix() if (rd / "report.md").exists() else ""
        head = "Report written" if (rd / "report.md").exists() else "No final report yet"
        msg = (head + (f"; {len(bad)} part(s) still had checker problems ({', '.join(bad)})" if bad else
                       ", every role passed its check") + ".")
        self._end("finished", msg)

    def _end(self, status: str, message: str) -> None:
        self.state["status"] = self.rec["status"] = status
        self.state["stage"] = "done" if status == "finished" else self.state.get("stage", "")
        self.state["ended"] = self.rec["ended"] = dt.datetime.now().isoformat(timespec="seconds")
        self._save(message)
        self.say(f"{status.upper()}: {message}")


def start(pod: Path, ticker: str, thesis: str, stance: str = "thesis", n: int = DEFAULT_SPECIALISTS,
          parallel: int = DEFAULT_PARALLEL, on_line=None) -> dict:
    return Team(pod, ticker, thesis, stance, n, parallel, on_line).run()


def is_stale(st: dict, run_dir: Path) -> bool:
    """A 'running' run whose state file hasn't moved for hours: the app was closed under it."""
    try:
        return time.time() - (run_dir / "state.json").stat().st_mtime > STALE_RUNNING_S
    except OSError:
        return True


def missing_parts(run_dir: Path, st: dict | None = None) -> list[str]:
    """Plain names of the parts of a run that aren't done (file missing or failing its check). [] = complete."""
    st = st if st is not None else load_state(run_dir)
    try:
        today = dt.date.fromisoformat((st.get("started") or "")[:10])
    except ValueError:
        today = dt.date.today()
    out = []
    if check_lead(run_dir, int(st.get("specialists") or DEFAULT_SPECIALISTS), today) and \
            not ((run_dir / "lead.md").exists() and (run_dir / "branches.json").exists()):
        out.append("lead analyst")
    for b in st.get("branches", []):
        if check_specialist(run_dir / b["file"], run_dir, b["id"], today):
            out.append(f"specialist {b['id']}")
    if check_short(run_dir, today):
        out.append("short seller")
    if check_editor(run_dir, today):
        out.append("final report")
    return out


def progress(run_dir: Path) -> dict:
    """What the app shows for a run: word (Working / Paused / Partly done / Finished / Failed), missing parts and
    whether Finish this run makes sense."""
    st = load_state(run_dir)
    status = st.get("status", "")
    running = status == "running" and not is_stale(st, run_dir)
    miss = [] if running else missing_parts(run_dir, st)
    has_work = (run_dir / "lead.md").exists()
    if running:
        word = "working"
    elif status == "paused":
        word = "paused"
    elif miss and has_work:
        word = "partly done"
    elif miss:
        word = "failed"
    else:
        word = "finished"
    return {"word": word, "missing": miss, "can_finish": bool(miss) and not running, "status": status}


def finish(pod: Path, ticker: str, rid: str, parallel: int = DEFAULT_PARALLEL, on_line=None) -> dict:
    """Do only what a run that stopped part way is missing (see the top of this file)."""
    d = run_dir_of(pod, ticker.upper(), rid)
    if not d:
        return {"ok": False, "message": "That run isn't on file."}
    p = progress(d)
    if p["word"] == "working":
        return {"ok": False, "message": "That run is still working."}
    if not p["missing"]:
        return {"ok": True, "message": "Nothing to finish: every part of that run is done.", "id": rid}
    return Team(pod, ticker, "", parallel=parallel, on_line=on_line, finish=rid).run()


# ---------- the app ----------

def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _md_with_images(text: str, run_dir: Path, base: Path) -> str:
    import dashboard
    out, buf = [], []
    for line in text.splitlines():
        m = re.match(r"^\s*!\[([^\]]*)\]\(([^)\s]+)\)\s*$", line)
        if not m:
            buf.append(line)
            continue
        out.append(dashboard.md("\n".join(buf)))
        buf = []
        out.append(_img(m.group(2), m.group(1), run_dir, base))
    out.append(dashboard.md("\n".join(buf)))
    return "\n".join(out)


def _img(ref: str, alt: str, run_dir: Path, base: Path) -> str:
    kinds = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
             ".gif": "image/gif", ".webp": "image/webp"}
    for root in (run_dir, base):
        p = (root / ref).resolve()
        if p.is_file() and p.is_relative_to(run_dir.resolve()) and p.suffix.lower() in kinds:
            if p.stat().st_size > MAX_IMG_BYTES:
                return f"<p class='muted'>Chart too big to show here: {e(ref)}</p>"
            data = base64.b64encode(p.read_bytes()).decode()
            return (f"<figure class='offimg'><img alt='{e(alt)}' src='data:{kinds[p.suffix.lower()]};base64,{data}'>"
                    f"<figcaption>{e(alt)}</figcaption></figure>")
    return f"<p class='muted'>Chart not found: {e(ref)}</p>"


def _csv_html(p: Path) -> str:
    try:
        rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8", errors="replace"))))
    except csv.Error:
        return "<p class='muted'>Can't read this file.</p>"
    if not rows:
        return "<p class='muted'>Empty.</p>"
    h = "".join(f"<th>{e(c)}</th>" for c in rows[0])
    b = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
    return f"<div class='scroll'><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>"


def files_of(run_dir: Path) -> list[tuple[str, str]]:
    """(label, file relative to the run folder) for the viewer's tabs, report first."""
    out = []
    for f, lab in (("report.md", "Report"), ("lead.md", "Lead: issue tree")):
        if (run_dir / f).exists():
            out.append((lab, f))
    st = load_state(run_dir)
    titles = {b["id"]: b.get("title", "") for b in st.get("branches", [])}
    for p in sorted((run_dir / "specialists").glob("*.md")):
        bid = p.name.split("_", 1)[0]
        out.append((f"{bid}: {titles.get(bid, '')}"[:60], p.relative_to(run_dir).as_posix()))
    for f, lab in (("short_seller.md", "Short seller"), ("brief.md", "Brief")):
        if (run_dir / f).exists():
            out.append((lab, f))
    return out


WORK_KINDS = {".csv", ".md", ".txt", ".py", ".json", ".png", ".jpg", ".jpeg", ".svg"}   # work files the viewer opens
MAX_WORK_BYTES = 600_000
# a file path the agents print in `code`: raw filings, the pod's price files, or the run's own work files
PATH_CODE = re.compile(r"<code>((?:names/[A-Z0-9.\-]+/(?:raw|packet)/|raw/|data/prices/|data/trackers/|"
                       r"(?:names/[A-Z0-9.\-]+/agents/offense/[\w.\-]+/)?(?:work|specialists)/)[^<\s][^<]*?)</code>")


def _work_file(d: Path, rel: str) -> Path | None:
    """A file under the run's work/ or specialists/ folder that the viewer may show, or None."""
    rel = re.sub(r"^names/[A-Z0-9.\-]+/agents/offense/[\w.\-]+/", "", rel.strip())
    if not re.match(r"^(work|specialists)/", rel):
        return None
    p = (d / rel).resolve()
    if p.is_file() and p.is_relative_to(d.resolve()) and p.suffix.lower() in WORK_KINDS:
        return p
    return None


def _short_label(path: str) -> str:
    import dashboard
    name = path.rsplit("/", 1)[-1]
    if "/raw/" in "/" + path or path.startswith("raw/"):
        return dashboard._compact_src_label(path)
    if path.startswith("data/prices/"):
        return f"Prices {re.sub(r'[.]csv$', '', name)}"
    return name if len(name) <= 40 else name[:38] + "…"


def link_paths(html_text: str, ticker: str, rid: str, d: Path) -> str:
    """File paths printed in full (`names/CBRS/raw/2026-12-05/CBRS_SEC_10Q_...htm`) become short chips: a raw
    filing opens in the source viewer, one of the run's own files opens here; the full path shows on hover."""
    def one(m):
        path = html.unescape(m.group(1)).strip()
        label = e(_short_label(path))
        if "/raw/" in "/" + path or "/packet/" in path:
            return (f"<span class='srclink srctext offsrc' role='button' tabindex='0' data-ref='{e(path)}' data-near='' "
                    f"title='{e(path)}. Click to open it.'>{label}</span>")
        if _work_file(d, path):
            rel = re.sub(r"^names/[A-Z0-9.\-]+/agents/offense/[\w.\-]+/", "", path)
            js = f"offView({json.dumps(ticker)},{json.dumps(rid)},{json.dumps(rel)})"
            return (f"<span class='offsrc offfile' role='button' tabindex='0' onclick='{e(js)}' "
                    f"title='{e(path)}. Click to open it.'>{label}</span>")
        return f"<span class='offsrc' title='{e(path)}'>{label}</span>"
    return PATH_CODE.sub(one, html_text)


def _work_html(p: Path, d: Path) -> str:
    if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".svg"}:
        return _img(p.relative_to(d).as_posix(), p.name, d, d)
    if p.stat().st_size > MAX_WORK_BYTES:
        return f"<p class='muted'>Too big to show here ({p.stat().st_size:,} bytes). It is in the run folder.</p>"
    if p.suffix == ".csv":
        return _csv_html(p)
    if p.suffix == ".md":
        return _md_with_images(p.read_text(encoding="utf-8", errors="replace"), d, p.parent)
    return f"<pre class='offpre'>{e(p.read_text(encoding='utf-8', errors='replace'))}</pre>"


def status_html(ticker: str, rid: str, pr: dict) -> str:
    """The line at the top of a run: partly done / paused, what is missing, and the Finish this run button."""
    if not pr["missing"] or pr["word"] in ("working", "finished"):
        return ""
    what = ", ".join(pr["missing"])
    lead = {"paused": "Paused when your usage limit ran out.", "partly done": "Partly done.",
            "failed": "This run stopped before anything useful was written."}.get(pr["word"], "")
    js = f"offFinish({json.dumps(ticker)},{json.dumps(rid)})"
    return (f"<div class='offstatus'><div><b>{e(lead)}</b> Still to do: {e(what)}. Finish this run does only those "
            f"parts (specialists cut off part way reuse what they left behind) and keeps everything already written."
            f"</div><button class='run' onclick='{e(js)}'>Finish this run</button></div>")


def view(pod: Path, ticker: str, rid: str, file: str = "") -> dict:
    d = run_dir_of(pod, ticker, rid)
    if not d:
        return {"ok": False, "message": "That run isn't on file."}
    tabs = files_of(d)
    if not tabs:
        return {"ok": False, "message": "Nothing written yet: the lead analyst is still on the issue tree."}
    file = file if file and (file in {f for _, f in tabs} or _work_file(d, file)) else ("" if file else tabs[0][1])
    if not file:
        return {"ok": False, "message": "Not a file of this run."}
    p = (d / file).resolve()
    if not p.is_relative_to(d.resolve()) or not p.is_file():
        return {"ok": False, "message": "Not a file of this run."}
    if file in {f for _, f in tabs}:
        body = _csv_html(p) if p.suffix == ".csv" else _md_with_images(p.read_text(encoding="utf-8", errors="replace"), d, p.parent)
    else:
        body = f"<div class='kick'>Work file</div><h3 class='offwh'>{e(file)}</h3>" + _work_html(p, d)
    body = link_paths(body, ticker, rid, d)
    st = load_state(d)
    pr = progress(d)
    nav = "".join(f"<button class='run{'' if f == file else ' ghost'}' onclick=\"offView({e(json.dumps(ticker))},"
                  f"{e(json.dumps(rid))},{e(json.dumps(f))})\">{e(lab)}</button>" for lab, f in tabs)
    head = (f"<div class='help'>{e(STANCE_LABEL.get(st.get('stance'), ''))} · started {e(st.get('started', '')[:16].replace('T', ' '))}"
            f" · {e(pr['word'])}</div>")
    return {"ok": True, "title": f"{ticker} offensive research", "html": head + status_html(ticker, rid, pr)
            + f"<div class='offnav'>{nav}</div><div class='offbody'>{body}</div>"}


STAGE_WORDS = {"lead": "lead analyst on the issue tree", "specialists": "specialists at work",
               "short seller": "short seller attacking", "editor": "editor writing the report", "done": "done"}


def card_html(pod: Path, ticker: str, have: bool = True) -> str:
    """The company page card: start a run (thesis, stance, team size) and the runs so far."""
    t = ticker
    runs = list_runs(pod, t)
    last = runs[0]["thesis"] if runs else ""
    rows = []
    for r in runs[:12]:
        stg = STAGE_WORDS.get(r.get("stage", ""), r.get("stage", ""))
        pr = progress(offense_dir(pod, t) / r["id"])
        word = f"working: {stg}" if pr["word"] == "working" else pr["word"]
        bits = sum(1 for v in (r.get("roles") or {}).values() if v.get("status") == "ok")
        rows.append(f"<tr><td>{e(r.get('started', '')[:16].replace('T', ' '))}</td><td>{e(STANCE_LABEL.get(r.get('stance'), ''))}</td>"
                    f"<td>{e(word)}</td><td class='small muted'>{e((r.get('message') or '')[:160])}</td>"
                    f"<td>{bits} role(s) passed</td><td><button class='run ghost' onclick=\"offView({e(json.dumps(t))},"
                    f"{e(json.dumps(r['id']))},'')\">Open</button>"
                    + (f" <button class='run' onclick=\"offFinish({e(json.dumps(t))},{e(json.dumps(r['id']))})\">"
                       f"Finish this run</button>" if pr["can_finish"] else "") + "</td></tr>")
    table = (f"<div class='scroll'><table><thead><tr><th>Started</th><th>Stance</th><th>Status</th><th>Latest</th>"
             f"<th>Checks</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>" if rows else
             "<p class='muted small'>No runs yet.</p>")
    dis = "" if have else " disabled"
    return (f"<details class='rsec offense' id='offense-{e(t)}'{' open' if any(r.get('status') == 'running' for r in runs) else ''}>"
            f"<summary><b>Offensive research</b> <span class='muted small'>a whole team on one thesis, for testing "
            f"research judgement</span></summary>"
            f"<p class='small muted'>A lead analyst builds and ranks the issue tree and the case-crackers, specialists "
            f"go deep on one branch each (web, their own datasets, tests and charts), a short seller attacks every "
            f"finding, and an editor writes the report, the judgement log (every call a dated bet) and the wall. "
            f"Each role's work is kept separately so you can score it. A run takes hours and many times the tokens of "
            f"a normal helper; your other helpers wait until it is done.</p>"
            f"<label class='small'>Thesis to attack</label>"
            f"<textarea id='off_thesis_{e(t)}' rows='6' style='width:100%' placeholder='Your thesis, in your words'>{e(last)}</textarea>"
            f"<div class='offrow'><label class='small'>Stance <select id='off_stance_{e(t)}'>"
            f"<option value='thesis'>Work from my thesis</option><option value='bear'>Use a bear thesis</option>"
            f"</select></label>"
            f"<label class='small'>Specialists <input id='off_n_{e(t)}' type='number' min='{MIN_SPECIALISTS}' "
            f"max='{MAX_SPECIALISTS}' value='{DEFAULT_SPECIALISTS}' style='width:4em'></label>"
            f"<button class='run' onclick=\"offStart({e(json.dumps(t))})\"{dis}>Start the team</button></div>"
            f"{table}</details>")


JS = r"""
function offStart(t){ var th=document.getElementById('off_thesis_'+t), st=document.getElementById('off_stance_'+t),
  n=document.getElementById('off_n_'+t);
  api('/api/offense/start',{ticker:t,thesis:th?th.value:'',stance:st?st.value:'thesis',specialists:n?n.value:6}).then(function(j){
    toast(j.message); if(j.ok) after(j); }); }
function offView(t,id,f){ api('/api/offense/view',{ticker:t,id:id,file:f||''}).then(function(j){ if(!j.ok){toast(j.message);return;}
  drawer("<div class='head'><h2>"+esc(j.title)+"</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div>"+j.html);
  document.body.classList.add('drawer-wide'); var b=document.querySelector('#drawer .offbody'); if(b) b.scrollTop=0; }); }
function offFinish(t,id){ api('/api/offense/finish',{ticker:t,id:id}).then(function(j){ toast(j.message); if(j.ok) after(j); }); }
"""

CSS = """
.offense summary{cursor:pointer}
.offense textarea{font:inherit;padding:8px;border-radius:8px;border:1px solid var(--line,#ddd);margin:4px 0 8px}
.offrow{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:8px 0}
.offnav{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 14px;flex:none}
/* The run viewer scrolls inside the drawer: the drawer is fixed to the window, so without this the bottom of a
   long report was cut off and could not be reached (Zain, 2026-12-20, Mac app). */
#drawer .offbody{flex:1 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding-right:6px}
#drawer .offbody+*{flex:none}
.offstatus{display:flex;gap:12px;align-items:center;justify-content:space-between;flex:none;margin:8px 0 4px;
padding:10px 12px;border:1px solid var(--line,#ddd);border-left:3px solid var(--warn,#b7791f);border-radius:8px;font-size:13px}
.offstatus .run{white-space:nowrap}
.offsrc{display:inline-block;font:12px/1.5 Inter,system-ui,sans-serif;padding:0 7px;border:1px solid var(--line,#ddd);
border-radius:99px;color:var(--ink2,#555);background:var(--card2,#f6f5f2);white-space:nowrap;vertical-align:baseline}
.offsrc.srclink,.offsrc.offfile{cursor:pointer;color:var(--accent,#4A47A3)}
.offsrc.srclink:hover,.offsrc.offfile:hover{border-color:var(--accent,#4A47A3)}
.offpre{white-space:pre-wrap;font:12px/1.5 'JetBrains Mono',ui-monospace,monospace;background:var(--card2,#f6f5f2);
padding:10px;border-radius:8px}.offwh{margin:2px 0 10px;font-size:15px}
.offimg{margin:12px 0}.offimg img{max-width:100%;border:1px solid var(--line,#ddd);border-radius:6px}
.offimg figcaption{font-size:12px;color:var(--muted,#777)}
"""


# ---------- command line ----------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["start", "list", "check", "finish"])
    ap.add_argument("ticker")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--thesis", default="")
    ap.add_argument("--thesis-file")
    ap.add_argument("--stance", choices=list(STANCES), default="thesis")
    ap.add_argument("--specialists", type=int, default=DEFAULT_SPECIALISTS)
    ap.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL)
    a = ap.parse_args(argv)
    pod, t = Path(a.pod), a.ticker.upper()
    if a.cmd == "start":
        thesis = Path(a.thesis_file).read_text(encoding="utf-8") if a.thesis_file else a.thesis
        r = start(pod, t, thesis, a.stance, a.specialists, a.parallel, on_line=print)
        print(r["message"])
        return 0 if r["ok"] else 1
    if a.cmd == "finish":
        r = finish(pod, t, a.args[0] if a.args else "", a.parallel, on_line=print)
        print(r["message"])
        return 0 if r["ok"] else 1
    if a.cmd == "list":
        for r in list_runs(pod, t):
            print(f"{r['id']}  {r.get('status', ''):9} {r.get('stage', ''):13} {r.get('message', '')[:100]}")
        return 0
    if a.cmd == "check":
        d = run_dir_of(pod, t, a.args[0] if a.args else "")
        if not d:
            print("no such run")
            return 1
        today = dt.date.fromisoformat(load_state(d).get("started", dt.date.today().isoformat())[:10])
        n = int(load_state(d).get("specialists") or DEFAULT_SPECIALISTS)
        probs = {"lead": check_lead(d, n, today), "short seller": check_short(d, today), "editor": check_editor(d, today)}
        for b in load_state(d).get("branches", []):
            probs[b["id"]] = check_specialist(d / b["file"], d, b["id"], today)
        bad = 0
        for k, v in probs.items():
            print(f"{k}: {'PASS' if not v else 'FAIL'}")
            for p in v:
                print(f"  - {p}")
            bad += bool(v)
        return 1 if bad else 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
