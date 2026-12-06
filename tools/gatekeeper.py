"""Gatekeeper: says which research steps a name is allowed to start, and blocks the rest.

No AI. It looks at which files exist and whether they are filled in, and applies the
house rules in order:

    step          allowed when
    first_read    always (this is where every idea starts)
    facts         raw/ holds at least one file                          (A2 fact builder may start:
                  facts only, no opinions, so it can run before your first read)
    fact_base     notes/first_read.md is dated and filled in          (A4, A9 may start)
    variant       fact base exists AND your estimates.csv has numbers   (A3 may start)
    bear_panel    thesis.md is filled in                                (A6 may start)
    memo          every bear panel point has your rebuttal under it     (A7 coaching may start)
    check         memo.md is filled in
    log_call      the memo PASSES the Checker now, and the rules sheet has a kill rule
                  (and, for Watch, an upgrade trigger) with no vague rules

"Filled in" means at least --min-words of your own words, ignoring the template's headings,
comments and blanks. Agent outputs live in names/TICKER/agents/.

Usage:
    python tools/gatekeeper.py status names/CBRS           # table of every step
    python tools/gatekeeper.py can variant names/CBRS      # exit code 0 = allowed, 1 = blocked
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_memo  # noqa: E402
import rules_sheet as rs  # noqa: E402

STEPS = ["first_read", "facts", "fact_base", "variant", "bear_panel", "memo", "check", "log_call"]
MIN_WORDS = 20


TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "name_folder"


def _template_lines(path: Path) -> set[str]:
    """Lines of the matching template, so untouched template text doesn't count as your words."""
    for parent in [path.parent, path.parent.parent]:
        rel = path.relative_to(parent)
        t = TEMPLATES / rel
        if t.exists():
            ticker = parent.name if parent == path.parent else path.parent.parent.name
            return {ln.strip().replace("TICKER", ticker) for ln in t.read_text(encoding="utf-8").splitlines()}
    return set()


def own_words(path: Path) -> int:
    """Words you wrote, ignoring template text, headings, comments, placeholders and empty table cells."""
    if not path.exists():
        return 0
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    template = _template_lines(path)
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s in template or s.startswith("#") or re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        s = re.sub(r"\[(src|mine|calc|skip)[^\]]*\]", " ", s)
        s = re.sub(r"YYYY-MM-DD|Watch / Long / Short / Avoid", " ", s)
        keep.append(s)
    body = " ".join(keep)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'%.$,-]*", body))


def first_read_date(name_dir: Path) -> dt.date | None:
    p = name_dir / "notes" / "first_read.md"
    if not p.exists():
        return None
    m = re.search(r"Date started:\s*(\d{4}-\d{2}-\d{2})", p.read_text(encoding="utf-8"))
    try:
        return dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def has_estimates(name_dir: Path) -> bool:
    p = name_dir / "estimates.csv"
    if not p.exists():
        return False
    with open(p, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if rs.to_number(row.get("value", "")) is not None:
                return True
    return False


def bear_points(name_dir: Path) -> tuple[int, int]:
    """(points, points with a rebuttal). A point is a '## ' section; a rebuttal is a filled 'Rebuttal:' line."""
    p = name_dir / "agents" / "bear_panel.md"
    if not p.exists():
        return 0, 0
    text = re.sub(r"(?s)<!--.*?-->", " ", p.read_text(encoding="utf-8"))
    sections = re.split(r"(?m)^##\s+", text)[1:]
    rebutted = 0
    for sec in sections:
        m = re.search(r"(?im)^\s*\**rebuttal\**\s*:\s*(.*(?:\n(?!\s*\**[A-Za-z ]+\**\s*:).*)*)", sec)
        if m and len(m.group(1).split()) >= 5:
            rebutted += 1
    return len(sections), rebutted


def evaluate(name_dir: str | Path, min_words: int = MIN_WORDS) -> dict[str, tuple[bool, str]]:
    d = Path(name_dir)
    res: dict[str, tuple[bool, str]] = {"first_read": (True, "always allowed")}

    raw = [p for p in (d / "raw").rglob("*") if p.is_file() and not p.name.startswith(".")
           and p.name not in ("README.md", "raw_manifest.json")] if (d / "raw").exists() else []
    res["facts"] = ((True, f"{len(raw)} raw file(s): facts only, so this may run before your first read") if raw
                    else (False, "raw/ is empty: add filings or transcripts first"))

    frd = first_read_date(d)
    fr_words = own_words(d / "notes" / "first_read.md")
    if frd and fr_words >= min_words:
        res["fact_base"] = (True, f"first read dated {frd.isoformat()}, {fr_words} words")
    else:
        res["fact_base"] = (False, "write and date notes/first_read.md first (you read first)")

    fact = d / "agents" / "fact_base.md"
    if not res["fact_base"][0]:
        res["variant"] = (False, "first read missing")
    elif not fact.exists():
        res["variant"] = (False, "no agents/fact_base.md yet")
    elif not has_estimates(d):
        res["variant"] = (False, "add your own numbers to estimates.csv (A3 never invents them)")
    else:
        res["variant"] = (True, "fact base and your estimates exist")

    th_words = own_words(d / "thesis.md")
    if not res["fact_base"][0]:
        res["bear_panel"] = (False, "first read missing")
    elif th_words < min_words:
        res["bear_panel"] = (False, "write thesis.md first (one sentence, causal chain, catalyst)")
    else:
        res["bear_panel"] = (True, f"thesis has {th_words} words")

    pts, reb = bear_points(d)
    if pts == 0:
        res["memo"] = (False, "no bear panel yet (agents/bear_panel.md)")
    elif reb < pts:
        res["memo"] = (False, f"{pts - reb} of {pts} bear points have no rebuttal yet")
    else:
        res["memo"] = (True, f"all {pts} bear points rebutted")

    memo_words = own_words(d / "memo.md")
    res["check"] = ((True, f"memo has {memo_words} words") if memo_words >= min_words
                    else (False, "memo.md is not written yet"))

    problems = []
    if res["check"][0]:
        report = check_memo.check(d / "memo.md")
        if not report.passed:
            problems.append(f"memo FAILS the Checker ({len(report.failures)} failure(s)); run check_memo.py")
    else:
        problems.append("memo not written")
    sheet_path = d / "rules_sheet.md"
    if not sheet_path.exists():
        problems.append("no rules_sheet.md")
    else:
        sheet = rs.parse(sheet_path)
        types = {r.type for r in sheet.rules}
        if sheet.problems:
            problems.append(f"rules sheet has {len(sheet.problems)} vague rule(s)")
        if "kill" not in types:
            problems.append("rules sheet has no kill rule")
        if sheet.get("status").lower() == "watch" and "upgrade" not in types:
            problems.append("Watch status needs an upgrade trigger")
    res["log_call"] = (not problems, "memo passes and rules sheet is complete" if not problems else "; ".join(problems))

    # House rule check across steps: agent work before your first read.
    agent_dir = d / "agents"
    agent_files = [p for p in agent_dir.glob("*") if p.name != "README.md"] if agent_dir.exists() else []
    agent_files = [p for p in agent_files if p.name != "fact_base.md" and p.is_file()]  # facts may come first
    if agent_files and not res["fact_base"][0]:
        res["first_read"] = (True, "WARNING: agent files exist but your first read is missing")
    return res


def render(name_dir: Path, res: dict) -> str:
    lines = [f"# Gatekeeper: {Path(name_dir).name}", "", "| Step | Allowed | Why |", "|---|---|---|"]
    for s in STEPS:
        ok, why = res[s]
        lines.append(f"| {s} | {'yes' if ok else 'BLOCKED'} | {why} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("name_dir")
    c = sub.add_parser("can")
    c.add_argument("step", choices=STEPS)
    c.add_argument("name_dir")
    for p in (s, c):
        p.add_argument("--min-words", type=int, default=MIN_WORDS)
    a = ap.parse_args(argv)
    res = evaluate(a.name_dir, a.min_words)
    if a.cmd == "status":
        print(render(Path(a.name_dir), res))
        return 0
    ok, why = res[a.step]
    print(f"{a.step}: {'ALLOWED' if ok else 'BLOCKED'} ({why})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
