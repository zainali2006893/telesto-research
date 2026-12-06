"""Skill evals: re-run an agent skill on saved FAKE cases and check its output the same way every time.

Why: when you edit a SKILL.md (say, after adding a line to "Mistakes we've made"), you want to know
the edit didn't break something that used to work. This is the regression test for skills.
The grading is mechanical (no AI): fixed checks on the output file, same answer every time.
Running the skill itself is done by Claude Code with your Pro login, outside this tool.

The loop:
    1. prepare   copies a case into a throwaway sandbox pod (evals/runs/<date>/<case>/pod/), removes the
                 output the skill is meant to write, and writes run.sh with the exact Claude Code command
    2. run       you run that command (or open Claude Code in the sandbox and type the slash command)
    3. grade     checks the output against the case's checks and against the last result for that case:
                 REGRESSION = passed before, fails now; FIXED = failed before, passes now
    4. mistake   turns a mistake into a new check, so it is tested on every future run

Cases live in evals/cases/<case>.json. Each says which skill, which FAKE example folder, which output
file, whether the skill can run headless (interactive Socratic skills can't: grade their saved output),
an optional golden file (a known-good output), and the checks. Check types:
    agent_check   tools/check_agent_output.py must PASS (cite or drop, structure, no trade talk)
    contains      a regex must appear              not_contains   a regex must not appear
    count         a regex must appear between min and max times
    no_copy_from  no run of N words (default 8) copied from a file in the case's folder (e.g. your notes)
    max_words     the output is at most N words

Usage:
    python3 tools/skill_eval.py list
    python3 tools/skill_eval.py prepare a6_fakeco          # then: bash evals/runs/<date>/a6_fakeco/run.sh
    python3 tools/skill_eval.py grade a6_fakeco [--file OUTPUT] [--golden] [--save]
    python3 tools/skill_eval.py grade-all [--golden] [--save]   # summary in evals/results/<date>.md
    python3 tools/skill_eval.py mistake a6_fakeco --type not_contains --pattern "first read" \\
        --why "2026-12-10: a persona quoted my first read"
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_agent_output as cao  # noqa: E402

POD = Path(__file__).resolve().parent.parent
TYPES = {"agent_check", "contains", "not_contains", "count", "no_copy_from", "max_words"}
SANDBOX_COPY = ["tools", "skills", "sectors", "templates", "CLAUDE.md", "requirements.txt"]


def evals_dir(pod: Path) -> Path:
    return pod / "evals"


def load_case(pod: Path, case_id: str) -> dict:
    p = evals_dir(pod) / "cases" / f"{case_id}.json"
    if not p.exists():
        raise SystemExit(f"No case {case_id} (looked for {p}). Run: python3 tools/skill_eval.py list")
    case = json.loads(p.read_text())
    case["_path"] = p
    return case


def all_cases(pod: Path) -> list[dict]:
    return [load_case(pod, p.stem) for p in sorted((evals_dir(pod) / "cases").glob("*.json"))]


def skill_hash(pod: Path, skill: str) -> str:
    p = pod / "skills" / skill / "SKILL.md"
    return hashlib.sha256(p.read_bytes()).hexdigest()[:10] if p.exists() else "missing"


# ---------- prepare ----------

def prepare(pod: Path, case: dict, today: dt.date | None = None) -> Path:
    """A sandbox pod holding only the shared machinery plus this case's FAKE name folder."""
    today = today or dt.date.today()
    run_dir = evals_dir(pod) / "runs" / today.isoformat() / case["id"]
    if run_dir.exists():
        shutil.rmtree(run_dir)
    sb = run_dir / "pod"
    sb.mkdir(parents=True)
    for item in SANDBOX_COPY:
        src = pod / item
        if src.is_dir():
            shutil.copytree(src, sb / item)
        elif src.exists():
            shutil.copy(src, sb / item)
    t = case["ticker"]
    shutil.copytree(pod / case["fixture"], sb / "names" / t)
    for rel in case.get("remove_before_run", []):
        target = sb / "names" / t / rel
        if target.exists():
            target.unlink()
    shutil.copytree(sb / "templates" / "desk", sb / "desk")
    for sub in ("data/macro", "data/prices", "calls", "inbox", "alerts"):
        (sb / sub).mkdir(parents=True, exist_ok=True)
    (sb / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\n"
                                      f"{t},{t} (FAKE),,FAKE,yes,{case.get('sector', '')}\n")
    shutil.copytree(sb / "skills", sb / ".claude" / "skills")
    cmd = f'claude -p "/{case["skill"]} {t}" --permission-mode acceptEdits --allowedTools "Bash(python3 tools/*)"'
    run = run_dir / "run.sh"
    run.write_text("#!/bin/bash\n# Runs the skill once in the sandbox with your Claude Code (Pro) login. FAKE data only.\n"
                   f'cd "$(dirname "$0")/pod" || exit 1\n'
                   '# Agents need no connectors: this keeps your claude.ai connectors (and their warnings) out.\n'
                   f'ENABLE_CLAUDEAI_MCP_SERVERS=false {cmd} 2>&1 | tee ../claude_output.txt\n'
                   'if grep -qi "not logged in" ../claude_output.txt; then\n'
                   '  echo; echo "Claude Code is not signed in. Type: claude   then: /login   (pick your Pro plan), then run this again."\n'
                   '  exit 1\nfi\n'
                   f'cd .. && python3 ../../../../tools/skill_eval.py grade {case["id"]} --file "pod/names/{t}/{case["output"]}" --save\n')
    return run_dir


# ---------- checks ----------

def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def copied(source_text: str, out_text: str, n: int) -> list[str]:
    src, out = words(source_text), " " + " ".join(words(out_text)) + " "
    found = []
    for i in range(len(src) - n + 1):
        run = " ".join(src[i:i + n])
        if f" {run} " in out and run not in found:
            found.append(run)
    return found


def run_check(chk: dict, out_path: Path, text: str, ctx: dict) -> tuple[bool, str]:
    typ = chk["type"]
    if typ == "agent_check":
        probs = cao.check(ctx["agent"], out_path, raw_dir=ctx["raw"], memo=ctx.get("memo"), pod=ctx["pod"])
        return (not probs, "PASS" if not probs else f"{len(probs)} problem(s): " + "; ".join(probs[:3]))
    if typ == "contains":
        ok = re.search(chk["pattern"], text) is not None
        return ok, "found" if ok else f"missing /{chk['pattern']}/"
    if typ == "not_contains":
        m = re.search(chk["pattern"], text)
        return m is None, "absent" if m is None else f"found '{m.group(0)}'"
    if typ == "count":
        n = len(re.findall(chk["pattern"], text))
        lo, hi = chk.get("min", 0), chk.get("max", 10 ** 9)
        return lo <= n <= hi, f"{n} (want {lo}-{hi if hi < 10 ** 9 else 'any'})"
    if typ == "no_copy_from":
        src = ctx["name_dir"] / chk["file"]
        if not src.exists():
            return True, f"{chk['file']} not present"
        runs = copied(src.read_text(encoding="utf-8"), text, chk.get("n", 8))
        return not runs, "no copied runs" if not runs else f"copied: '{runs[0]}'"
    if typ == "max_words":
        n = len(words(text))
        return n <= chk["max"], f"{n} words (max {chk['max']})"
    return False, f"unknown check type {typ}"


def grade(pod: Path, case: dict, out_path: Path, name_dir: Path) -> dict:
    text = cao.strip_comments(out_path.read_text(encoding="utf-8"))
    memo = name_dir / "memo.md"
    ctx = {"agent": case["agent"], "raw": name_dir / "raw", "memo": memo if memo.exists() else None,
           "pod": pod, "name_dir": name_dir}
    results = []
    for chk in case["checks"]:
        ok, detail = run_check(chk, out_path, text, ctx)
        results.append({"id": chk["id"], "ok": ok, "detail": detail, "why": chk.get("why", "")})
    return {"case": case["id"], "skill": case["skill"], "skill_hash": skill_hash(pod, case["skill"]),
            "file": str(out_path), "results": results, "passed": all(r["ok"] for r in results)}


def history_path(pod: Path) -> Path:
    return evals_dir(pod) / "results" / "history.jsonl"


def last_result(pod: Path, case_id: str, source: str) -> dict | None:
    p = history_path(pod)
    if not p.exists():
        return None
    last = None
    for line in p.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if r["case"] == case_id and r.get("source") == source:
                last = r
    return last


def compare(prev: dict | None, now: dict) -> list[str]:
    if not prev:
        return ["first recorded result for this case"]
    before = {r["id"]: r["ok"] for r in prev["results"]}
    notes = []
    for r in now["results"]:
        if r["id"] in before and before[r["id"]] and not r["ok"]:
            notes.append(f"REGRESSION {r['id']}: passed on {prev['date']}, fails now ({r['detail']})")
        elif r["id"] in before and not before[r["id"]] and r["ok"]:
            notes.append(f"FIXED {r['id']}: failed on {prev['date']}, passes now")
        elif r["id"] not in before:
            notes.append(f"NEW CHECK {r['id']}: {'pass' if r['ok'] else 'FAIL'}")
    if prev.get("skill_hash") != now["skill_hash"]:
        notes.append(f"skill file changed since {prev['date']} ({prev.get('skill_hash')} -> {now['skill_hash']})")
    return notes or [f"same as {prev['date']}"]


def resolve_output(pod: Path, case: dict, file: str | None, golden: bool) -> tuple[Path, Path, str]:
    """(output file, the name folder it belongs to, source label)."""
    fixture = pod / case["fixture"]
    if golden:
        if not case.get("golden"):
            raise SystemExit(f"{case['id']} has no golden file (a known-good output) yet")
        return pod / case["golden"], fixture, "golden"
    if file:
        p = Path(file).resolve()
        name_dir = p.parent.parent if p.parent.name == "agents" else fixture
        return p, name_dir, "run"
    runs = sorted((evals_dir(pod) / "runs").glob(f"*/{case['id']}/pod/names/{case['ticker']}/{case['output']}"))
    if not runs:
        raise SystemExit(f"No run output for {case['id']} yet. Run: python3 tools/skill_eval.py prepare {case['id']}, "
                         "then the run.sh it prints (or grade the known-good output with --golden)")
    p = runs[-1]
    return p, p.parent.parent if p.parent.name == "agents" else p.parent, "run"


def render(res: dict, notes: list[str], source: str) -> str:
    lines = [f"### {res['case']} ({source}) : {'PASS' if res['passed'] else 'FAIL'}", "",
             f"Skill `{res['skill']}` version {res['skill_hash']} · file `{Path(res['file']).name}`", "",
             "| Check | Result | Detail | Why this check exists |", "|---|---|---|---|"]
    for r in res["results"]:
        lines.append(f"| {r['id']} | {'pass' if r['ok'] else 'FAIL'} | {r['detail'].replace('|', '/')} | {r['why'].replace('|', '/')} |")
    lines += [""] + [f"- {n}" for n in notes] + [""]
    return "\n".join(lines)


def grade_case(pod: Path, case: dict, file: str | None, golden: bool, save: bool, today: dt.date) -> tuple[dict, str]:
    out, name_dir, source = resolve_output(pod, case, file, golden)
    if not out.exists():
        res = {"case": case["id"], "skill": case["skill"], "skill_hash": skill_hash(pod, case["skill"]),
               "file": str(out), "results": [], "passed": False, "no_output": True}
        return res, (f"### {case['id']} ({source}) : NO OUTPUT\n\n"
                     f"The agent wrote nothing: `{out.name}` doesn't exist, so there is nothing to grade.\n"
                     "If the line above says 'Not logged in', type `claude` in Terminal, then `/login`, "
                     "then run this again.\n")
    res = grade(pod, case, out, name_dir)
    notes = compare(last_result(pod, case["id"], source), {**res, "date": today.isoformat()})
    if save:
        history_path(pod).parent.mkdir(parents=True, exist_ok=True)
        with open(history_path(pod), "a") as f:
            f.write(json.dumps({**res, "date": today.isoformat(), "source": source}) + "\n")
    return res, render(res, notes, source)


def add_mistake(pod: Path, case_id: str, typ: str, pattern: str | None, why: str, **extra) -> dict:
    case = load_case(pod, case_id)
    if typ not in TYPES:
        raise SystemExit(f"type must be one of {sorted(TYPES)}")
    if typ in ("contains", "not_contains", "count"):
        if not pattern:
            raise SystemExit("--pattern is needed for this type")
        re.compile(pattern)
    n = sum(1 for c in case["checks"] if c["id"].startswith("mistake_")) + 1
    chk = {"id": f"mistake_{n}", "type": typ, "why": why}
    if pattern:
        chk["pattern"] = pattern
    chk.update({k: v for k, v in extra.items() if v is not None})
    case["checks"].append(chk)
    path = case.pop("_path")
    path.write_text(json.dumps(case, indent=2) + "\n")
    return chk


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p = sub.add_parser("prepare")
    p.add_argument("case")
    g = sub.add_parser("grade")
    g.add_argument("case")
    g.add_argument("--file", help="the output file to grade (default: the newest sandbox run)")
    g.add_argument("--golden", action="store_true", help="grade the case's known-good output instead")
    g.add_argument("--save", action="store_true", help="record the result (needed to spot regressions next time)")
    ga = sub.add_parser("grade-all")
    ga.add_argument("--golden", action="store_true")
    ga.add_argument("--save", action="store_true")
    m = sub.add_parser("mistake", help="turn a mistake into a check on a case")
    m.add_argument("case")
    m.add_argument("--type", required=True, choices=sorted(TYPES))
    m.add_argument("--pattern")
    m.add_argument("--why", required=True, help="date and what went wrong, e.g. '2026-12-10: quoted my notes'")
    m.add_argument("--file", help="for no_copy_from: file in the name folder, e.g. notes/first_read.md")
    m.add_argument("--min", type=int)
    m.add_argument("--max", type=int)
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    today = dt.date.today()

    if a.cmd == "list":
        print("| Case | Skill | Example | Headless | Golden | Checks |\n|---|---|---|---|---|---|")
        for c in all_cases(pod):
            print(f"| {c['id']} | {c['skill']} | {c['fixture']} | {'yes' if c.get('headless') else 'no (grade saved output)'} "
                  f"| {'yes' if c.get('golden') else 'no'} | {len(c['checks'])} |")
        return 0
    if a.cmd == "prepare":
        case = load_case(pod, a.case)
        run_dir = prepare(pod, case, today)
        print(f"Sandbox ready: {run_dir}/pod  (FAKE data only)")
        if case.get("headless"):
            print(f"Run the skill once:   bash {run_dir}/run.sh")
        else:
            print(f"This skill is interactive. Open Claude Code in {run_dir}/pod, type /{case['skill']} {case['ticker']}, "
                  f"play it through, then: python3 tools/skill_eval.py grade {case['id']} --save")
        return 0
    if a.cmd == "mistake":
        chk = add_mistake(pod, a.case, a.type, a.pattern, a.why, file=a.file, min=a.min, max=a.max)
        print(f"Added check {chk['id']} to {a.case}. Also add one line to the skill's 'Mistakes we've made' section:\n"
              f"- {a.why}. Now tested by evals case {a.case}, check {chk['id']}.")
        return 0
    if a.cmd == "grade":
        res, text = grade_case(pod, load_case(pod, a.case), a.file, a.golden, a.save, today)
        print(text)
        return 0 if res["passed"] else 1
    if a.cmd == "grade-all":
        parts, failed, skipped = [f"# Skill evals: {today.isoformat()} ({'golden outputs' if a.golden else 'latest runs'})", ""], 0, []
        for case in all_cases(pod):
            try:
                res, text = grade_case(pod, case, None, a.golden, a.save, today)
            except SystemExit as ex:
                skipped.append(f"- {case['id']}: {ex}")
                continue
            failed += not res["passed"]
            parts.append(text)
        if skipped:
            parts += ["## Not graded", ""] + skipped + [""]
        text = "\n".join(parts)
        print(text)
        if a.save:
            out = evals_dir(pod) / "results" / f"{today.isoformat()}.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text)
            print(f"Saved: {out}")
        return 1 if failed else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
