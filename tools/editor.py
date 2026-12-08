"""Write your own files inside the app: first read, thesis, memo, rules sheet, estimates, other notes,
worldview, bottleneck map and supply-chain map. Plain Python, no AI.

House rule 4 still holds: these are YOUR words. The app saves exactly the text you typed, nothing else,
and agents still can't touch these files (agent_runner denies them and puts them back if touched).
What saving adds:
  - an automatic date: a "Date started: YYYY-MM-DD" or "Date: YYYY-MM-DD" placeholder becomes today's date
    the first time you save real words. A date that is already set never changes (point in time, rule 7).
  - a backup of the version you replaced, in runs/edits/<date>/ (private, never in git)
  - a refusal if the file changed since you opened it (say, in your own editor), so nothing is lost
  - checks after saving: rules too vague to monitor, coach words copied into your memo, a CSV that won't
    read, and which agents may start now (the Gatekeeper)
The journal has its own append-only form, so this editor leaves it alone.

Usage (mostly from the app):
    python3 tools/editor.py show names/CBRS/notes/first_read.md
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_agent_output  # noqa: E402
import gatekeeper  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
PER_NAME = {"notes/first_read.md": "First read", "thesis.md": "Thesis", "memo.md": "Memo",
            "rules_sheet.md": "Rules sheet", "estimates.csv": "Estimates",
            "valuation.md": "Valuation"}
DESK = {"desk/worldview.md": "Worldview", "desk/bottleneck_map.md": "Bottleneck map",
        "desk/supply_chain_map.md": "Supply-chain map"}
OTHER_NOTE = re.compile(r"^notes/[A-Za-z0-9][\w\-]{0,60}\.md$")
DESK_TOOL = re.compile(r"^desk/(models|evidence|themes)/[A-Za-z0-9][\w\-]{0,60}\.md$")   # your unit-economics models and exhibits
NOT_HERE = {"notes/journal.md"}         # append-only, through the journal form
DATE_PLACEHOLDER = re.compile(r"(?m)^([ \t]*(?:Date started|Date)[ \t]*:[ \t]*)YYYY-MM-DD[ \t]*$")
MAX_BYTES = 1_000_000
HELP = {
    "notes/first_read.md": "Your first read comes before any agent. The date fills in itself (today) when you save, "
                           "and never changes after that. Agents A2, A4 and A9 can start once it has your words.",
    "thesis.md": "The call in one sentence, the causal chain and the dated catalyst. The bear panel (A6) waits for this.",
    "memo.md": "Your memo, in the 12-part order. The coach (A7) asks questions; it never writes a line of this.",
    "rules_sheet.md": "Every rule needs metric, comparison, value and deadline. Rules too vague to check are flagged on save.",
    "estimates.csv": "One row per estimate: metric,period,value,reasoning.",
    "valuation.md": "Your valuation assumptions, each with your reason. Write numbers like 35%, 8x or auto. "
                    "Python works out the value; every change is logged with its reason.",
    "desk/worldview.md": "Your worldview. A0 argues with it; only you change it.",
    "desk/bottleneck_map.md": "Your bottleneck map, word for word yours. Agents only read it.",
    "desk/supply_chain_map.md": "Who sells to whom, shared bottlenecks and unit-economics hooks, in your words. "
                                "Read-throughs follow the links you write here. One ### TICKER block per company; "
                                "the format is in the comment at the top. The map coach asks questions about it; "
                                "nothing fills it in for you.",
}


class Refused(Exception):
    pass


def resolve(pod: Path, rel: str) -> tuple[Path, str, str]:
    """(path, part, label) for a file you may edit here; raises Refused for anything else."""
    rel = (rel or "").strip().replace("\\", "/")
    if rel in DESK:
        return pod / rel, rel, DESK[rel]
    if DESK_TOOL.match(rel):
        return pod / rel, rel, ("Unit-economics model: " if "/models/" in rel else "Theme: " if "/themes/" in rel else "Evidence exhibit: ") + Path(rel).stem
    m = re.match(r"^names/([^/]+)/(.+)$", rel)
    if not m or ".." in rel.split("/"):
        raise Refused(f"{rel}: not one of your files")
    t, part = m.group(1), m.group(2)
    if not TICKER_RE.match(t) or not (pod / "names" / t).is_dir():
        raise Refused(f"names/{t}/ doesn't exist")
    if part in NOT_HERE:
        raise Refused("the journal is append-only: use its form on the name page")
    if part in PER_NAME:
        return pod / rel, part, f"{t} {PER_NAME[part].lower()}"
    if OTHER_NOTE.match(part):
        return pod / rel, part, f"{t} note: {Path(part).stem}"
    raise Refused(f"{rel}: not one of your files (agents' files and raw/ can't be edited)")


def editable(rel: str) -> bool:
    """Pattern check only (no disk access): is this a path the in-app editor handles?"""
    rel = (rel or "").strip()
    if rel in DESK or DESK_TOOL.match(rel):
        return True
    m = re.match(r"^names/([A-Z0-9][A-Z0-9.\-]{0,11})/(.+)$", rel)
    return bool(m) and m.group(2) not in NOT_HERE and (m.group(2) in PER_NAME or bool(OTHER_NOTE.match(m.group(2))))


def version(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "new"


def template_text(pod: Path, rel: str, part: str) -> str:
    if rel == "desk/supply_chain_map.md":   # template + one EMPTY block per watchlist name (headings only)
        import supply_map
        return supply_map.scaffold(pod)
    if rel in DESK:
        tp = pod / "templates" / "desk" / Path(rel).name
        return tp.read_text(encoding="utf-8") if tp.exists() else ""
    t = rel.split("/")[1]
    if part == "valuation.md":
        import valuation
        return valuation.STARTER.format(t=t)
    tp = pod / "templates" / "name_folder" / part
    if tp.exists():
        return tp.read_text(encoding="utf-8").replace("TICKER", t)
    return f"# {t} {Path(part).stem.replace('_', ' ')}\n\nDate: YYYY-MM-DD\n\n"


def load(pod: Path, rel: str) -> dict:
    p, part, label = resolve(pod, rel)
    exists = p.exists()
    text = p.read_text(encoding="utf-8") if exists else template_text(pod, rel, part)
    return {"ok": True, "path": rel, "label": label, "text": text, "version": version(p), "exists": exists,
            "help": HELP.get(part if part in HELP else rel, "Your own notes. Agents never write here."),
            "dated": bool(DATE_PLACEHOLDER.search(text)) or None}


def own_words(text: str, template: str = "") -> int:
    """Words you wrote: not template lines, headings, comments or the date line."""
    skip = {ln.strip() for ln in template.splitlines()}
    body = re.sub(r"(?s)<!--.*?-->", " ", text)
    body = "\n".join(s for s in body.splitlines()
                     if s.strip() and s.strip() not in skip and not s.strip().startswith("#"))
    body = DATE_PLACEHOLDER.sub(" ", body)
    body = re.sub(r"(?m)^\s*(Date started|Date)\s*:.*$", " ", body)
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'%.$,-]*", body))


def fill_date(text: str, today: dt.date, template: str = "") -> tuple[str, bool]:
    if own_words(text, template) == 0 or not DATE_PLACEHOLDER.search(text):
        return text, False
    return DATE_PLACEHOLDER.sub(lambda m: m.group(1) + today.isoformat(), text, count=1), True


def backup(pod: Path, rel: str, p: Path, now: dt.datetime) -> str | None:
    if not p.exists():
        return None
    d = pod / "runs" / "edits" / now.date().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    b = d / (rel.replace("/", "__") + f".{now:%H%M%S}.bak")
    b.write_bytes(p.read_bytes())
    return b.relative_to(pod).as_posix()


def checks(pod: Path, rel: str, part: str, p: Path) -> list[str]:
    warn = []
    if part == "rules_sheet.md":
        try:
            sheet = rs.parse(p)
            warn += [f"Rules sheet: {x}" for x in sheet.problems]
        except Exception as ex:   # a half-written sheet must still save
            warn.append(f"Rules sheet couldn't be read yet: {ex}")
    if part.endswith(".csv"):
        try:
            rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig"))))
            widths = {len(r) for r in rows if r}
            if len(widths) > 1:
                warn.append("CSV rows have different numbers of columns: check for a stray comma")
        except csv.Error as ex:
            warn.append(f"CSV doesn't read cleanly: {ex}")
    if rel == "desk/supply_chain_map.md":
        import read_throughs
        import supply_map
        m = supply_map.parse_text(p.read_text(encoding="utf-8"))
        warn += [f"Map: {x}" for x in m["problems"]]
        try:   # facts only, no AI: the links you just wrote take effect now
            s = read_throughs.build(pod)
            warn.append(f"Read-throughs rebuilt from your map: {len(m['nodes'])} companies, {s['entries']} entr(ies) "
                        f"across {s['names']} name(s).")
        except Exception as ex:
            warn.append(f"Read-throughs couldn't be rebuilt: {ex}")
    if rel in check_agent_output.YOUR_DESK_WORDS:   # the map coach asks; its words never belong in these files
        what = check_agent_output.YOUR_DESK_WORDS[rel]
        for log in sorted((pod / "desk" / "map_coach").glob("*.md"))[-30:] if (pod / "desk" / "map_coach").exists() else []:
            warn += [f"{what.capitalize()}: {x} ({log.name})" for x in check_agent_output.copied_runs(
                log.read_text(encoding="utf-8"), p.read_text(encoding="utf-8"), what=what, source="the map coach log")]
    if part == "memo.md":
        coach = p.parent / "agents" / "coach_notes.md"
        if coach.exists():
            warn += [f"Memo: {x}" for x in
                     check_agent_output.copied_runs(coach.read_text(encoding="utf-8"), p.read_text(encoding="utf-8"))]
    return warn


def gate_line(pod: Path, rel: str) -> str:
    if rel in DESK:
        return ""
    d = pod / "names" / rel.split("/")[1]
    try:
        res = gatekeeper.evaluate(d)
    except Exception:
        return ""
    if rel.endswith("/notes/first_read.md") and not res.get("fact_base", (True, ""))[0]:
        n = gatekeeper.own_words(d / "notes" / "first_read.md")
        return (f"Agents can start once your first read is dated and has {gatekeeper.MIN_WORDS}+ words of yours "
                f"(now {n}).")
    open_ = [s for s, (ok, _) in res.items() if ok and s != "first_read"]
    return ("Steps open now: " + ", ".join(s.replace("_", " ") for s in open_)) if open_ else \
        "Next step still waits on you: " + next((why for s, (ok, why) in res.items() if not ok), "")


def save(pod: Path, rel: str, text: str, base_version: str, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now()
    try:
        p, part, label = resolve(pod, rel)
    except Refused as ex:
        return {"ok": False, "message": f"Not saved: {ex}."}
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if len(text.encode("utf-8")) > MAX_BYTES:
        return {"ok": False, "message": "Not saved: over 1 MB."}
    cur = version(p)
    if base_version != cur:
        return {"ok": False, "conflict": True,
                "message": "Not saved: this file changed since you opened it (maybe in your own editor). "
                           "Copy your text somewhere, press Reload, and paste back what you need."}
    if not text.strip():
        return {"ok": False, "message": "Not saved: the text is empty. (To remove a file, do it in Finder.)"}
    if not text.endswith("\n"):
        text += "\n"
    dated = False
    if part.endswith(".md"):
        text, dated = fill_date(text, now.date(), template_text(pod, rel, part))
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return {"ok": True, "message": "No changes.", "version": cur, "text": text, "warnings": []}
    bak = backup(pod, rel, p, now)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)
    log = pod / "runs" / "edits" / "saves.jsonl"     # lets an agent run tell your saves from its own edits
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "path": rel, "sha": hashlib.sha256(p.read_bytes()).hexdigest()}) + "\n")
    if part == "estimates.csv":   # your model: keep a dated copy so past numbers stay on record
        import models
        models.snapshot_ours(p.parent, now.date())
    if part == "valuation.md":    # log what changed and how the value moved
        import valuation
        try:
            valuation.record(pod, p.parent, "your edit", now=now)
        except Exception:
            pass
    warns = checks(pod, rel, part, p)
    msg = f"Saved {label}." + (f" Dated {now.date().isoformat()}." if dated else "")
    gl = gate_line(pod, rel)
    return {"ok": True, "message": msg, "version": version(p), "text": text, "warnings": warns, "gate": gl,
            "backup": bak}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show"])
    ap.add_argument("path")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    try:
        r = load(Path(a.pod), a.path)
    except Refused as ex:
        print(f"Refused: {ex}")
        return 2
    print(f"{r['label']} ({'exists' if r['exists'] else 'not written yet: template shown'})\n{r['help']}\n")
    print(r["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
