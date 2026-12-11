"""Company report, drafts tray and prompt routing for the app's Companies tab. No AI, no trading.

The company page is the fund's research report on one name, in sections (Thesis, What the street thinks,
Why we differ, Facts, Valuation, ...). Each section says who wrote it and when.

How AI work gets in:
    1. An agent writes its usual file in names/TICKER/agents/ (it can write nowhere else).
    2. A new or changed agent file shows up as a DRAFT in the company's Drafts tray.
    3. Zain reads it and picks one of: Approve (copied into the report, into the section he picks),
       Edit (he changes the text, then approves his version), Send feedback (the agent revises it),
       or Not useful (it leaves the tray).
    Nothing enters the report without his approval. Approved text lives in names/TICKER/report/<section>.md.

Zain's own sections (Thesis, Why we differ, Signposts and exit rules) are his files, shown nicely set,
with an Edit button. Agents never write them.

The prompt box: Zain types what he wants; route() picks the agent by plain keyword rules (same answer
every time) and the result comes back as a draft, with 2 or 3 next steps.

Usage (for a quick look from Terminal):
    python3 tools/drafts.py names/ANT            # the drafts waiting for this name
    python3 tools/drafts.py route "who is short this and why"
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gatekeeper  # noqa: E402

LABELS = ["Variant", "Thematic", "Tactical"]
LABEL_HELP = {"Variant": "you see something the street doesn't",
              "Thematic": "riding a big trend; the best name for it",
              "Tactical": "a short-term setup, e.g. an earnings print"}

# Plain names for the agents. The app never shows the A-codes.
AGENT_NAME = {"A2": "Fact builder", "A3": "Street-vs-us analyst", "A4": "Management check", "A5": "Ways-to-express-it analyst",
              "A6": "Bear panel", "A8": "Post-mortem", "A9": "Signal hunter",
              "A13": "Limits-to-growth analyst", "A15": "Starter pack",
              "A16": "Valuation checker"}
ASKABLE = ["A2", "A3", "A4", "A13", "A9", "A6", "A5", "A8"]

# key, title, who writes it, Zain's file (if his), what fills it when empty, button label, agent for the button,
# request sent with that button.
SECTIONS = [
    {"key": "thesis", "title": "Thesis", "who": "zain", "file": "thesis.md",
     "empty": "Nothing here yet. In a few lines: what the market is missing, why, and what will show it.",
     "btn": "Write my thesis"},
    {"key": "street", "title": "What the street thinks", "who": "ai", "agent": "A3",
     "empty": "Fills when you ask for the street's view: what analysts expect, and what the price already assumes.",
     "btn": "Ask for the street's view",
     "request": "Lay out what the street thinks (bear, base and bull views with their key assumptions) and what the "
                "share price already assumes."},
    {"key": "differ", "title": "Why we differ", "who": "zain", "file": "notes/why_we_differ.md",
     "empty": "Only you write this part: where your view parts from the street's, and why you think you're right.",
     "btn": "Write my view"},
    {"key": "facts", "title": "Facts", "who": "ai", "agent": "A2",
     "empty": "Fills when the fact builder reads the filings and transcripts you added. Every fact has its quote "
              "and source.",
     "btn": "Ask for a starter fact base", "request": ""},
    {"key": "valuation", "title": "Valuation", "who": "ai", "agent": "A3",
     "empty": "Fills when you ask for a valuation draft: what growth the price assumes, and peer multiples.",
     "btn": "Ask for a valuation draft",
     "request": "Focus on valuation: the growth the current price assumes (reverse DCF) and how the multiples "
                "compare with peers."},
    {"key": "limits", "title": "Limits to growth", "who": "ai", "agent": "A13",
     "empty": "Fills when you ask what could stop this company growing: each limit becomes a KPI with today's number, "
              "the level where it starts to bite, and why it matters.",
     "btn": "Find the limits to growth", "request": ""},
    {"key": "management", "title": "Management track record", "who": "ai", "agent": "A4",
     "empty": "Fills when you ask whether management does what it says (needs 2+ earnings call transcripts).",
     "btn": "Check management's track record", "request": ""},
    {"key": "sentiment", "title": "Sentiment and positioning", "who": "auto",
     "empty": "Fills itself from the short-interest panel and options prices once they've been fetched.",
     "btn": ""},
    {"key": "signals", "title": "Signals and read-throughs", "who": "ai", "agent": "A9",
     "empty": "Fills when you ask the signal hunter for outside data that could move the story early.",
     "btn": "Find outside signals", "request": ""},
    {"key": "risks", "title": "Risks and bear case", "who": "ai", "agent": "A6",
     "empty": "Fills when the bear panel makes the strongest case against your thesis (needs your thesis first).",
     "btn": "Ask the bear panel", "request": ""},
    {"key": "expression", "title": "How to express it", "who": "ai", "agent": "A5",
     "empty": "Fills when you ask how to express the idea (stock, pair or options). Never sizes or times a trade.",
     "btn": "Compare ways to express it", "request": ""},
    {"key": "rules", "title": "Signposts and exit rules", "who": "zain", "file": "rules_sheet.md",
     "empty": "Your rules: each one is a number, a comparison, a value and a deadline.", "btn": "Write my rules"},
    {"key": "postmortem", "title": "Post-mortem", "who": "ai", "agent": "A8", "hide_empty": True,
     "empty": "Fills after a call closes.", "btn": ""},
    {"key": "log", "title": "Log", "who": "auto", "empty": "Nothing has happened here yet.", "btn": ""},
]
SECTION = {s["key"]: s for s in SECTIONS}
APPROVABLE = [s["key"] for s in SECTIONS if s["who"] == "ai"]

# Agent output file -> the section it goes into by default (Zain can pick another when he approves).
OUTPUT_SECTION = {"fact_base.md": "facts", "variant_note.md": "street", "credibility_card.md": "management",
                  "links.md": "signals", "bear_panel.md": "risks", "expression_note.md": "expression",
                  "post_mortem.md": "postmortem", "limits.md": "limits",
                  "starter_street.md": "street", "starter_valuation.md": "valuation", "starter_limits.md": "limits",
                  "starter_risks.md": "risks"}
OUTPUT_AGENT = {"fact_base.md": "A2", "variant_note.md": "A3", "credibility_card.md": "A4", "links.md": "A9",
                "bear_panel.md": "A6", "expression_note.md": "A5", "post_mortem.md": "A8",
                "limits.md": "A13", "starter_street.md": "A15", "starter_valuation.md": "A15",
                "starter_limits.md": "A15", "starter_risks.md": "A15"}

# Next steps after a draft from each agent: (button, agent, request). The first is the "logical next step".
NEXT = {
    "A2": [("Ask for the street's view", "A3", SECTION["street"]["request"]),
           ("Check management's track record", "A4", ""), ("Find outside signals", "A9", "")],
    "A3": [("Ask the bear panel to attack the gap", "A6", "Attack the gap between our view and the street's."),
           ("Compare ways to express it", "A5", ""), ("Find outside signals that would settle it", "A9", "")],
    "A4": [("Ask the bear panel", "A6", ""), ("Ask for the street's view", "A3", SECTION["street"]["request"])],
    "A9": [("Ask the bear panel", "A6", ""), ("Ask for the street's view", "A3", SECTION["street"]["request"])],
    "A6": [("Compare ways to express it", "A5", ""), ("Find signals that would prove the bears right", "A9",
                                                        "Find early signals that would prove the bear case right.")],
    "A5": [("Ask the bear panel to attack this expression", "A6", "Attack the chosen way to express the idea.")],
    "A8": [],
    "A15": [("Ask the bear panel to attack the bear case", "A6", ""), ("Find outside signals", "A9", "")],
    "A13": [("Find signals that track these limits early", "A9",
             "Find outside data that would show early whether the limits to growth are binding or loosening."),
            ("Ask the bear panel to attack the limits", "A6", "Attack the company from its limits to growth.")],
}
# "Talk it through" only when a draft could change the thesis or how the position is viewed, or spark an idea.
TALK_WORTHY = {"A3", "A6", "A9", "A8", "A13"}

# Prompt-box routing: first agent whose words appear wins. Plain keyword rules, same answer every time.
ROUTES = [
    ("A13", ["limit", "barrier", "ceiling", "constraint", "runway", "penetration", " tam ", "total addressable", "what stops", "cap on growth"]),
    ("A8", ["post-mortem", "post mortem", "what went wrong", "what went right", "lessons"]),
    ("A6", ["bear", "risk", "short case", "wrong", "attack", "kill", "downside", "what could go", "devil"]),
    ("A5", ["express", "pair trade", " pair ", "options", "hedge", "crowd", "trade structure", "structure the trade"]),
    ("A4", ["management", "guidance", "credib", "ceo", "cfo", "promise", "dodge", "evasive", "capital allocation"]),
    ("A9", ["signal", "alt data", "alternative data", "read-through", "read through", "supplier", "customer",
            "tracker", "hiring", "job posting", "web traffic", "prediction market", "early"]),
    ("A3", ["street", "consensus", "analyst", "estimate", "valuation", "value", "dcf", "multiple", "priced",
            "price in", "prices in", "cheap", "expensive", "target", "variant"]),
    ("A2", ["fact", "number", "filing", "10-k", "10-q", "8-k", "quote", "revenue", "margin", "backlog",
            "starter", "primer", "report", "what does"]),
]


def section_for(file: str) -> str:
    return OUTPUT_SECTION.get(file, "facts")


FILING_WORDS = [r"\b10-?k\b", r"\b10-?q\b", r"\b8-?k\b", r"\bs-?1(?:/a)?\b", r"\b424b\d?\b", r"\bf-?1\b",
                r"\b20-?f\b", r"\b6-?k\b", r"prospectus", r"\bproxy\b", r"\bdef 14a\b", r"footnote", r"\bexhibit\b",
                r"annual report", r"quarterly report", r"the filing", r"in the filings?\b", r"transcript"]


def route(text: str, name_dir: Path | None = None) -> tuple[str, str]:
    """(agent, why) for a request typed in the prompt box."""
    low = " " + (text or "").lower() + " "
    if re.search(r"\bwhy (?:did|is|has)\b.*\b(?:move|moved|fall|fell|drop|dropped|rise|rose|jump|jumped|rall|sink|sank|"
                 r"down|up)\b", low):
        return "A9", "you asked why the price moved, so the signal hunter looks for the news (it can search the web)"
    hit = next((w for w in FILING_WORDS if re.search(w, low)), None)
    if hit:
        return "A2", ("you named a filing, so the fact builder reads it and quotes it (it can do simple sums on what it "
                      "finds)")
    if re.search(r"\b(?:still on|still work|still valid|still hold|break(?:s)? the thesis|thesis (?:still|intact|broken)|"
                 r"change my view|am i wrong|is the (?:short|long|pair) (?:still|a lock|safe))", low):
        return "A6", ("a yes/no on the thesis, so the bear panel tests it; it reads what every other helper has said "
                      "and starts with a one-line verdict")
    for agent, words in ROUTES:
        hit = next((w for w in words if w in low), None)
        if hit:
            return agent, f'you mentioned "{hit}"'
    if name_dir is not None and not (name_dir / "agents" / "fact_base.md").exists():
        return "A2", "there's no fact base yet, so the fact builder starts"
    return "A9", "no clear match, so the signal hunter takes it (pick another if you meant something else)"


# ---------- files ----------

def report_dir(name_dir: Path) -> Path:
    return name_dir / "report"


def _state_path(name_dir: Path) -> Path:
    return report_dir(name_dir) / "state.json"


def load_state(name_dir: Path) -> dict:
    p = _state_path(name_dir)
    try:
        st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        st = {}
    st.setdefault("files", {})
    st.setdefault("label", "")
    return st


def _write(pod: Path, p: Path, text: str) -> None:
    """Write a report file and note it in the editor's save log, so a running agent's guard keeps it."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)
    log = pod / "runs" / "edits" / "saves.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "path": p.relative_to(pod).as_posix(),
                            "sha": hashlib.sha256(p.read_bytes()).hexdigest()}) + "\n")


def save_state(pod: Path, name_dir: Path, st: dict) -> None:
    _write(pod, _state_path(name_dir), json.dumps(st, indent=1, sort_keys=True))


def log_event(pod: Path, name_dir: Path, what: str, now: dt.datetime | None = None) -> None:
    p = report_dir(name_dir) / "log.jsonl"
    now = now or dt.datetime.now()
    old = p.read_text(encoding="utf-8") if p.exists() else ""
    _write(pod, p, old + json.dumps({"when": now.isoformat(timespec="minutes"), "what": what}) + "\n")


def log_entries(name_dir: Path, limit: int = 30) -> list[dict]:
    p = report_dir(name_dir) / "log.jsonl"
    out = []
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return list(reversed(out))[:limit]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


_PLUMB_LINE = re.compile(r"(?i)check_agent_output|agent_inputs\.py|agent_runner|\bcheck (?:prints |printed |says |)PASS\b|"
                         r"^\s*(?:check|pod check)\s*:\s*PASS\s*$|headless")
_PLUMB_PATH = re.compile(r"`?(?:names/[A-Z0-9.\-]+/)?(?:agents|desk)/inputs/[A-Za-z0-9_.\-]*[A-Za-z0-9]`?")
_CODE = re.compile(r"(?<!Series )(?<!Class )(?<!class )(?<!series )(?<!Round )\b(?:agent\s+)?A(1[0-7]|[0-9])\b(?!\.\d)")
_CODE_PAREN = re.compile(r"\s*\((?:agent\s+)?A(?:1[0-7]|[0-9])\)")
CHAT_NAME = {"A0": "Sparring partner", "A1": "Radar", "A7": "Coach", "A10": "Map coach", "A11": "Idea pitcher",
             "A12": "Document helper", "A14": "Behavioural sparring partner",
             "A17": "Theme writer"}


def deplumb(text: str) -> str:
    """Agent text for the screen, with the pod's plumbing taken out: agent codes become plain names
    ('A2' -> 'the fact builder'), reading-pack paths become 'its reading pack', and lines that only report a
    check passing are dropped. Display only: the agent's file is never changed, and this never runs on
    Zain's own files."""
    out = []
    for ln in (text or "").splitlines():
        if _PLUMB_LINE.search(ln) and not re.search(r"\[src:", ln):
            continue
        ln = _PLUMB_PATH.sub("its reading pack", ln)
        ln = _CODE_PAREN.sub("", ln)

        def name(m):
            code = "A" + m.group(1)
            who = AGENT_NAME.get(code) or CHAT_NAME.get(code)
            return f"the {who.lower()}" if who else m.group(0)
        if not ln.lstrip().startswith("|") or "agent" in ln.lower():
            ln = _CODE.sub(name, ln)
            ln = re.sub(r"^(\s*(?:[-*]\s+|\d+[.)]\s+)?)the ", lambda m: m.group(1) + "The ", ln)
        out.append(ln)
    return "\n".join(out)


_VERDICT = re.compile(r"(?im)^\s*(?:[-*]\s*)?\**(?:verdict|answer|bottom line)\**\s*:\s*\**\s*(.+?)\s*$")


def verdict_line(text: str, fallback: bool = False) -> str:
    """The one-line answer at the top of a draft ('Verdict: No. ...'). With fallback, the first plain sentence
    when there is no verdict line."""
    t = re.sub(r"(?s)<!--.*?-->", "", text or "")
    m = _VERDICT.search(t)
    if m:
        return deplumb(m.group(1).strip("* ")).strip()
    if not fallback:
        return ""
    for ln in t.splitlines():
        s = ln.strip()
        if s and not s.startswith(("#", "|", ">", "-", "*")) and not s.lower().startswith(("reasoning", "date", "as of")):
            first = re.split(r"(?<=[.!?])\s", s, maxsplit=1)[0]
            return deplumb(first)[:220]
    return ""


def history(name_dir: Path, file: str) -> list[Path]:
    """Earlier versions of one draft, newest first (saved by the runner each time a rerun replaced it)."""
    h = name_dir / "agents" / "history"
    return sorted(h.glob(f"{Path(file).stem}__*.md"), reverse=True) if h.exists() else []


def history_when(p: Path) -> str:
    m = re.search(r"__(\d{8})-(\d{6})_", p.name)
    if not m:
        return ""
    d = dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    return f"{d:%a} {d.day} {d:%b} {d:%H:%M}"


def agent_files(name_dir: Path) -> list[Path]:
    d = name_dir / "agents"
    return sorted(p for p in d.glob("*.md") if p.name in OUTPUT_AGENT) if d.exists() else []


def last_run_for(pod: Path, ticker: str, agent: str) -> dict | None:
    """The newest run record of this agent on this name (for the request and the check result)."""
    runs = pod / "runs"
    if not runs.exists():
        return None
    for d in sorted(runs.glob(f"*_{agent}_{ticker}"), reverse=True):
        try:
            return json.loads((d / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def pending(pod: Path, name_dir: Path) -> list[dict]:
    """Agent files that are new or changed since Zain last approved or set them aside: the Drafts tray."""
    st = load_state(name_dir)
    out = []
    for p in agent_files(name_dir):
        text = p.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            continue
        h = sha(text)
        seen = st["files"].get(p.name, {})
        if h in (seen.get("approved"), seen.get("dismissed")):
            continue
        agent = OUTPUT_AGENT[p.name]
        run = last_run_for(pod, name_dir.name, agent) or {}
        out.append({"file": p.name, "agent": agent, "who": AGENT_NAME[agent], "section": section_for(p.name), "dir": name_dir,
                    "when": dt.datetime.fromtimestamp(p.stat().st_mtime), "hash": h, "text": text,
                    "request": run.get("request", ""), "check": run.get("check", ""),
                    "problems": run.get("problems", []), "revision": bool(seen)})
    out.sort(key=lambda d: d["when"], reverse=True)
    return out


def approved(name_dir: Path, key: str) -> dict | None:
    """{'text', 'by', 'when'} for an approved AI section, or None."""
    p = report_dir(name_dir) / f"{key}.md"
    if not p.exists():
        return None
    raw = p.read_text(encoding="utf-8")
    m = re.match(r"<!-- telesto-report (\{.*?\}) -->\n?", raw)
    meta = json.loads(m.group(1)) if m else {}
    return {"text": raw[m.end():] if m else raw, "by": meta.get("by", ""), "when": meta.get("when", ""),
            "source": meta.get("source", "")}


class Refused(Exception):
    pass


def _agent_file(name_dir: Path, file: str) -> Path:
    if file not in OUTPUT_AGENT:
        raise Refused("not an agent draft")
    p = name_dir / "agents" / file
    if not p.exists():
        raise Refused("that draft is gone")
    return p


def approve(pod: Path, name_dir: Path, file: str, section: str = "", text: str | None = None,
            now: dt.datetime | None = None) -> dict:
    """Copy a draft into the report. text = Zain's edited version (saved exactly as he typed it)."""
    now = now or dt.datetime.now()
    p = _agent_file(name_dir, file)
    section = section or section_for(file)
    if section not in APPROVABLE:
        raise Refused("pick one of the report's AI sections")
    draft = p.read_text(encoding="utf-8", errors="replace")
    agent = OUTPUT_AGENT[file]
    edited = text is not None and text.replace("\r\n", "\n") != draft
    body = text.replace("\r\n", "\n") if edited else draft
    by = f"AI draft ({AGENT_NAME[agent]}), " + ("edited and approved by you" if edited else "approved by you")
    meta = {"by": by, "when": now.isoformat(timespec="minutes"), "source": f"agents/{file}", "draft": sha(draft)}
    _write(pod, report_dir(name_dir) / f"{section}.md", f"<!-- telesto-report {json.dumps(meta)} -->\n{body}")
    st = load_state(name_dir)
    st["files"][file] = {"approved": sha(draft), "when": meta["when"]}
    save_state(pod, name_dir, st)
    title = SECTION[section]["title"]
    log_event(pod, name_dir, f"{'Edited and approved' if edited else 'Approved'} the {AGENT_NAME[agent].lower()} "
              f"draft into {title}", now)
    return {"ok": True, "message": f"Added to {title}."}


def dismiss(pod: Path, name_dir: Path, file: str) -> dict:
    p = _agent_file(name_dir, file)
    st = load_state(name_dir)
    st["files"].setdefault(file, {})["dismissed"] = sha(p.read_text(encoding="utf-8", errors="replace"))
    save_state(pod, name_dir, st)
    log_event(pod, name_dir, f"Set aside the {AGENT_NAME[OUTPUT_AGENT[file]].lower()} draft (not useful)")
    return {"ok": True, "message": "Set aside. It comes back if the agent writes a new version."}


def feedback_request(file: str, feedback: str) -> str:
    return (f"Revise your last draft (agents/{file}) using Zain's feedback, and keep everything he didn't "
            f"question. His feedback: {feedback.strip()}")


def set_label(pod: Path, name_dir: Path, label: str) -> dict:
    if label and label not in LABELS:
        raise Refused("label must be Variant, Thematic or Tactical")
    st = load_state(name_dir)
    if st.get("label") == label:
        return {"ok": True, "message": "No change."}
    st["label"] = label
    save_state(pod, name_dir, st)
    log_event(pod, name_dir, f"Label set to {label}" if label else "Label cleared")
    return {"ok": True, "message": f"Labelled {label}." if label else "Label cleared."}


def zain_filled(name_dir: Path, rel: str) -> bool:
    p = name_dir / rel
    return p.exists() and gatekeeper.own_words(p) >= 5


# ---------- side-by-side review (what is in the report now vs the agent's draft) ----------

_NUM = re.compile(r"[-+]?\$?\d[\d,]*(?:\.\d+)?%?")
_STEP = re.compile(r"^\s*(\d+)[.)]\s+")


def _lines(text: str) -> list[str]:
    text = re.sub(r"(?s)<!--.*?-->", "", text or "")
    return [ln.rstrip() for ln in text.splitlines() if ln.strip()]


def _words_diff(a: str, b: str) -> tuple[str, str]:
    """Mark the words that changed between two versions of one line (numbers matter most)."""
    import difflib
    import html as _h
    wa, wb = re.split(r"(\s+)", a), re.split(r"(\s+)", b)
    sm = difflib.SequenceMatcher(a=wa, b=wb, autojunk=False)
    oa, ob = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        ta, tb = _h.escape("".join(wa[i1:i2])), _h.escape("".join(wb[j1:j2]))
        if op == "equal":
            oa.append(ta)
            ob.append(tb)
        else:
            if ta.strip():
                oa.append(f"<mark>{ta}</mark>")
            if tb.strip():
                ob.append(f"<mark>{tb}</mark>")
    return "".join(oa), "".join(ob)


def _line_html(raw: str, body: str, cls: str) -> str:
    s = raw.strip()
    kind = ""
    if s.startswith("|"):
        if re.fullmatch(r"\|?[\s:|-]+\|?", s):
            return ""   # the |---|---| line under a table header
        import dashboard
        cells = body.strip().strip("|").split("|")
        return (f"<div class='ln tr{(' ' + cls) if cls else ''}'>"
                + "".join(f"<span>{dashboard.tags_only(c.strip())}</span>" for c in cells) + "</div>")
    if s.startswith("#"):
        kind = " h"
        body = re.sub(r"^(#+\s*)", "", body)
    elif re.match(r"(?i)^\**reasoning:?\**\s*$", s) or _STEP.match(s) or s.lower().startswith("weakest link"):
        kind = " reason"
    elif s.startswith(("- ", "* ")):
        body = "&bull; " + re.sub(r"^\s*[-*]\s+", "", body)
    import dashboard
    return f"<div class='ln{kind}{(' ' + cls) if cls else ''}'>{dashboard.tags_only(body)}</div>"


def side_by_side(old: str, new: str) -> tuple[str, str]:
    """Two HTML columns: the report's current text and the draft. Removed lines are struck through on the left,
    added lines are tinted on the right, and inside a changed line the changed words (often numbers) are marked.
    Mechanical: the same two texts always give the same result."""
    import difflib
    import html as _h
    a, b = _lines(deplumb(old)), _lines(deplumb(new))
    if not a:
        right = "".join(_line_html(x, _h.escape(x), "") for x in b)
        return "<div class='empty'>Nothing in the report for this section yet.</div>", right
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    left, right = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            left += [_line_html(x, _h.escape(x), "") for x in a[i1:i2]]
            right += [_line_html(x, _h.escape(x), "") for x in b[j1:j2]]
        elif op == "replace":
            pairs = min(i2 - i1, j2 - j1)
            for k in range(pairs):
                la, lb = _words_diff(a[i1 + k], b[j1 + k])
                left.append(_line_html(a[i1 + k], la, "del"))
                right.append(_line_html(b[j1 + k], lb, "ins"))
            left += [_line_html(x, _h.escape(x), "del") for x in a[i1 + pairs:i2]]
            right += [_line_html(x, _h.escape(x), "ins") for x in b[j1 + pairs:j2]]
        elif op == "delete":
            left += [_line_html(x, _h.escape(x), "del") for x in a[i1:i2]]
        else:
            right += [_line_html(x, _h.escape(x), "ins") for x in b[j1:j2]]
    return "".join(left), "".join(right)


def changed_numbers(old: str, new: str) -> int:
    """How many numbers in the draft are not in the current text (a quick 'how much moved' count)."""
    before = set(_NUM.findall(old or ""))
    return sum(1 for x in set(_NUM.findall(new or "")) if x not in before and any(c.isdigit() for c in x))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="names/TICKER, or 'route'")
    ap.add_argument("text", nargs="?", default="")
    a = ap.parse_args(argv)
    if a.what == "route":
        agent, why = route(a.text)
        print(f"{AGENT_NAME[agent]}: {why}")
        return 0
    d = Path(a.what)
    pod = d.resolve().parent.parent
    for x in pending(pod, d):
        print(f"{x['file']}  ({x['who']}, {x['when']:%d %b %H:%M}) -> {SECTION[x['section']]['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
