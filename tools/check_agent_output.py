"""Output checker for agent documents. No AI: fixed rules, same answer every time.

Every agent document must pass this before you rely on it. It checks:

  all agents   no trade instructions ("buy now", "place an order", "size the position"...): house rule 12
  A2 A3 A4 A5  cite or drop: every number and quote is run through the Checker (check_memo.py)
  A6 A8 A9     against the name's raw/ files. Macro numbers may be tagged
               [macro: SERIES YYYY-MM-DD]; they are checked against data/macro/SERIES.csv.
               Alternative data may be tagged [tracker: SERIES YYYY-MM-DD] (checked against
               data/trackers/*.csv) and private valuations [mark: COMPANY YYYY-MM-DD] (checked
               against desk/private_marks.csv).
  A2           the fact table has every required column, and every row has an exact quote and a source
  A6           five persona sections, each with Argument, Evidence, Source, Falsification test,
               Probability (a %), and a Rebuttal line left for you
  A7           the "Questions" section is questions only; and (with --memo) your memo does not
               contain any 10-word run copied from the coach notes (agents never write your words)
  A1           at most 5 radar cards, each with the required fields (incl. Loser check), a Loser hunt and a hedge note
  A8           exactly one cause tag from the fixed list
  A9           every link (and read-through) says proven or hypothesis; every hypothesis has a test; a
               read-through's Signal keeps its tag from the read-through log
  A10          map coach log: questions only where it asks, every fetched fact linked or tagged, no map entries
               written for you, and no 10-word run of it inside your map, worldview or bottleneck map
  A13          limits to growth: 1-6 '## Limit N:' blocks, each with Metric, Bites at (a level or 'set by you'),
               Applies to, Why it matters, a tagged Now number, and its own Reasoning steps
  A16          valuation proposals: 0-3 '## Proposal N: <assumption>' blocks (or '## No change'), each with
               Change (old = what Zain's file says now), Fact (quote + source tag), Arithmetic ([calc]), Reasoning
  A14          behavioural sparring partner log: Questions asked / Principles used / Open for you; never
               names the investor behind the rulebook; quotes only word for word from the principles file

Usage:
    python tools/check_agent_output.py A2 names/CBRS/agents/fact_base.md
    python tools/check_agent_output.py A7 names/CBRS/agents/coach_notes.md --memo names/CBRS/memo.md
    python tools/check_agent_output.py A6 names/CBRS/agents/inputs/A6_part.md --raw names/CBRS/raw --partial
Exit code 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_memo  # noqa: E402
import fact_table  # noqa: E402
import limits  # noqa: E402
from rawtext import normalise  # noqa: E402

POD = Path(__file__).resolve().parent.parent

TRADE_TALK = [
    r"\byou should (?:buy|sell|short|cover|add|trim)\b",
    r"\b(?:buy|sell|short|cover) (?:it )?(?:now|today|here|at the open|at the close)\b",
    r"\bplace (?:an? )?(?:order|trade)\b",
    r"\b(?:limit|market|stop) order\b",
    r"\bsize (?:the|your|this) (?:position|trade)\b",
    r"\bput \d+(?:\.\d+)?% of (?:the|your) (?:book|portfolio)\b",
    r"\bI recommend (?:buying|selling|shorting|covering)\b",
    r"\b(?:enter|exit) (?:the position )?(?:now|at \$)",
]

PERSONAS = 5
BEAR_FIELDS = ["Argument", "Evidence", "Source", "Falsification test", "Probability", "Rebuttal"]
FACT_COLUMNS = ["claim", "value", "unit", "period", "exact quote", "source", "location"]
CAUSES = ["wrong facts", "wrong variant", "wrong timing", "wrong expression", "bad luck"]
CARD_FIELDS = ["Ticker", "Direction", "Idea", "Trigger", "Worldview belief", "Next catalyst", "Loser check"]
GRADES = ["clarity of the call", "strength of the variant", "evidence", "falsifiability",
          "catalyst timing", "stranger test"]
MACRO_TAG = re.compile(r"\[macro:\s*([A-Za-z0-9_\-]+)\s+(\d{4}-\d{2}-\d{2})\s*\]")
CITED = {"A2", "A3", "A4", "A5", "A6", "A8", "A9", "A15", "A16"}
# Agents that form a judgement must show how they got there: a "Reasoning:" line followed by numbered steps.
REASONED = {"A1", "A3", "A4", "A5", "A6", "A8", "A9", "A11", "A12", "A13", "A15", "A16", "A17"}
MIN_STEPS = 3


def strip_comments(text: str) -> str:
    return re.sub(r"(?s)<!--.*?-->", " ", text)


# Writing tics Zain dislikes (2026-12-07): stock AI phrasing that sounds clever and says little.
# Checked on the agent's own words only: quoted text ("...", “...”, > quote lines) is skipped, so a quote from a
# filing or a call can still say anything.
AI_TICS = [
    (r"\b(?:it|this|that|the [a-z]+)(?:'s|’s| is) not (?:just |only |merely |about )?[^.;:!?\n\d]{1,60}?[,;:—–-]+\s*(?:it|this|that)(?:'s|’s| is)\b",
     "\"it's not X, it's Y\""),
    (r"\b(?:isn't|isn’t) (?:just |only |merely |about )?[^.;:!?\n\d]{1,60}?[,;:—–-]+\s*(?:it|this|that)(?:'s|’s| is)\b",
     "\"it isn't X, it's Y\""),
    (r"\b(?:is|isn't|isn’t|is not|was not|wasn't) (?:not )?the (?:real |only |right )?question\b", "\"X isn't the question, Y is\""),
    (r"\bthe (?:real )?question (?:isn't|isn’t|is not)\b", "\"the question isn't X\""),
    (r"\bnot just\b[^.;:!?\n]{1,60}\bbut\b", "\"not just X but Y\""),
    (r"\bhere(?:'s|’s) the (?:thing|kicker|catch)\b", "\"here's the thing\""),
    (r"\blet(?:'s|’s) (?:dive|unpack|break (?:it|this) down)\b", "\"let's dive in\""),
    (r"\bdelv(?:e|es|ing)\b", "\"delve\""),
    (r"\bmake no mistake\b", "\"make no mistake\""),
    (r"\bat the end of the day\b", "\"at the end of the day\""),
    (r"\bgame[- ]changer\b", "\"game-changer\""),
    (r"\bin today(?:'s|’s) [a-z -]*(?:world|landscape|market)\b", "\"in today's ... world\""),
    (r"\b(?:it(?:'s|’s|\s+is) )?worth noting that\b", "\"it's worth noting that\""),
    (r"\bthe real story\b", "\"the real story\""),
    (r"\b(?:rich |complex )?tapestry\b", "\"tapestry\""),
]
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”")


def ai_tics(text: str) -> list[str]:
    """Stock AI phrasing (house style): say the point straight instead."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(">"):
            continue
        own = _QUOTED.sub(" ", line)
        for pat, name in AI_TICS:
            m = re.search(pat, own, re.I)
            if m:
                out.append(f"line {i}: writing tic {name} ('{m.group(0)[:60]}'): say the point straight "
                           "(house style, no stock AI phrasing)")
                break
    return out


def trade_talk(text: str) -> list[str]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for pat in TRADE_TALK:
            m = re.search(pat, line, re.I)
            if m:
                out.append(f"line {i}: trade instruction '{m.group(0)}' (house rule 12: never suggest trades)")
    return out


def check_macro_tags(text: str, pod: Path) -> tuple[str, list[str]]:
    """Check [macro: SERIES DATE] numbers against data/macro/SERIES.csv, then hide them from the Checker."""
    problems = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for m in MACRO_TAG.finditer(line):
            series, date = m.group(1), m.group(2)
            f = pod / "data" / "macro" / f"{series}.csv"
            if not f.exists():
                problems.append(f"line {i+1}: macro series {series} not found in data/macro/")
                continue
            with open(f, newline="", encoding="utf-8-sig") as fh:
                value = next((r.get("value", "") for r in csv.DictReader(fh) if r.get("date") == date), None)
            if value is None:
                problems.append(f"line {i+1}: {series} has no value on {date}")
            elif value.strip() not in line:
                problems.append(f"line {i+1}: {series} on {date} is {value.strip()}, not written exactly in this line")
        lines[i] = MACRO_TAG.sub("[skip]", line)
    return "\n".join(lines), problems


TRACKER_TAG = re.compile(r"\[tracker:\s*(.+?)\s+(\d{4}-\d{2}-\d{2})\s*\]")
MARK_TAG = re.compile(r"\[mark:\s*(.+?)\s+(\d{4}-\d{2}-\d{2})\s*\]")
NUM = re.compile(r"-?\d[\d,]*\.?\d*(?:e[+-]?\d+)?", re.I)


def _number_in_line(value: str, line: str, also_pct: bool = False) -> bool:
    if value in line:
        return True
    try:
        v = float(value)
    except ValueError:
        return False
    targets = [v] + ([v * 100] if also_pct else [])
    for m in NUM.finditer(line):
        try:
            x = float(m.group(0).replace(",", ""))
        except ValueError:
            continue
        if any(abs(x - t) <= 1e-9 * max(1.0, abs(t)) for t in targets):
            return True
    return False


def check_tracker_tags(text: str, pod: Path) -> tuple[str, list[str]]:
    """Check [tracker: SERIES DATE] and [mark: COMPANY DATE] numbers, then hide them from the Checker."""
    problems = []
    series_vals: dict[tuple[str, str], tuple[str, str]] = {}
    for f in sorted((pod / "data" / "trackers").glob("*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                series_vals[(r.get("series", "").lower(), r.get("date", "")[:10])] = (r.get("value", ""), r.get("unit", ""))
    marks: dict[tuple[str, str], list[str]] = {}
    mf = pod / "desk" / "private_marks.csv"
    if mf.exists():
        with open(mf, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                marks.setdefault((r.get("company", "").strip().lower(), r.get("date", "")[:10]), []).extend(
                    v for v in (r.get("valuation_usd_bn"), r.get("amount_usd_bn"), r.get("price_per_share")) if v)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for m in TRACKER_TAG.finditer(line):
            key = (m.group(1).strip().lower(), m.group(2))
            if key not in series_vals:
                problems.append(f"line {i+1}: tracker series {m.group(1)} has no value on {m.group(2)} in data/trackers/")
            elif not _number_in_line(series_vals[key][0], line, series_vals[key][1] == "prob"):
                problems.append(f"line {i+1}: {m.group(1)} on {m.group(2)} is {series_vals[key][0]}, not written in this line")
        for m in MARK_TAG.finditer(line):
            key = (m.group(1).strip().lower(), m.group(2))
            if key not in marks:
                problems.append(f"line {i+1}: no private mark for {m.group(1)} on {m.group(2)} in desk/private_marks.csv")
            elif not any(_number_in_line(v, line) for v in marks[key]):
                problems.append(f"line {i+1}: the {m.group(1)} mark on {m.group(2)} is {', '.join(marks[key])}, not written in this line")
        lines[i] = MARK_TAG.sub("[skip]", TRACKER_TAG.sub("[skip]", line))
    return "\n".join(lines), problems


def run_checker(path: Path, text: str, raw_dir: Path) -> list[str]:
    # The cleaned copy goes in the system temp folder, never beside the agent's file in the company folder.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="telesto_check_") as d:
        tmp = Path(d) / path.name
        tmp.write_text(text, encoding="utf-8")
        report = check_memo.check(tmp, raw_dir)
    out = [f"line {f.line}: {f.kind} '{f.text}': {f.note}" for f in report.failures]
    for kind in ("changed", "missing"):
        if report.raw_problems.get(kind):
            out.append(f"raw files {kind} since they were locked: " + ", ".join(report.raw_problems[kind]))
    return out


def table_rows(text: str) -> tuple[list[str], list[list[str]]]:
    rows = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
    if len(rows) < 2:
        return [], []
    cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows]
    head = [c.lower() for c in cells[0]]
    body = [c for c in cells[1:] if not all(re.fullmatch(r":?-+:?", x or "-") for x in c)]
    return head, body


def check_fact_base(text: str) -> list[str]:
    head, body = table_rows(text)
    if not head:
        return ["no fact table found"]
    missing = [c for c in FACT_COLUMNS if c not in head]
    if missing:
        return [f"fact table is missing column(s): {', '.join(missing)}"]
    q, s = head.index("exact quote"), head.index("source")
    out = []
    for n, row in enumerate(body, 1):
        if len(row) < len(head):
            out.append(f"fact row {n}: has {len(row)} cells, needs {len(head)}")
            continue
        if not re.search(r'"[^"]{3,}"|“[^”]{3,}”', row[q]):
            out.append(f"fact row {n}: no exact quote in double quotes (cite or drop)")
        if not row[s] or not re.search(r"\[src:", row[q]):
            out.append(f"fact row {n}: the Source column is blank")
    if not body:
        out.append("fact table has no rows")
    return out


def sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?m)^##\s+(.+)$", text)
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def field_value(sec: str, name: str) -> str | None:
    m = re.search(rf"(?im)^\s*\**{re.escape(name)}\**\s*:[ \t]*(.*)$", sec)
    return m.group(1).strip() if m else None


def check_bear_panel(text: str, partial: bool = False) -> list[str]:
    secs = sections(text)
    out = []
    if partial and not secs:
        out.append("no persona section (## ...) found")
    elif not partial and len(secs) != PERSONAS:
        out.append(f"needs exactly {PERSONAS} persona sections (## ...), found {len(secs)}")
    for title, sec in secs:
        for f in BEAR_FIELDS:
            v = field_value(sec, f)
            if v is None:
                out.append(f"'{title}': missing '{f}:'")
            elif f != "Rebuttal" and not v:
                out.append(f"'{title}': '{f}:' is empty")
        p = field_value(sec, "Probability") or ""
        m = re.search(r"(\d{1,3})\s*%", p)
        if p and (not m or not 0 <= int(m.group(1)) <= 100):
            out.append(f"'{title}': Probability must be a % between 0 and 100")
    return out


def check_coach(text: str, memo: Path | None) -> list[str]:
    out = []
    secs = dict((t.lower(), s) for t, s in sections(text))
    qsec = next((s for t, s in secs.items() if t.startswith("questions")), None)
    if qsec is not None:
        for line in qsec.splitlines():
            s = line.strip()
            if re.match(r"^(?:[-*]|\d+[.)])\s+", s):
                item = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", s)
                if not item.rstrip().endswith("?"):
                    out.append(f"Questions section has a non-question: '{item[:60]}'")
    gsec = next((s for t, s in secs.items() if t.startswith("grades")), None)
    if gsec is not None:
        low = gsec.lower()
        for g in GRADES:
            if g not in low:
                out.append(f"Grades section is missing '{g}'")
        if len(re.findall(r"(?im)^\s*[-*|]?.*\bfix\b\s*:", gsec)) < len(GRADES):
            out.append("each of the six grades needs one 'Fix:'")
    if qsec is None and gsec is None:
        out.append("needs a '## Questions' or a '## Grades' section")
    if memo and memo.exists():
        out += copied_runs(text, memo.read_text(encoding="utf-8"))
    return out


def copied_runs(agent_text: str, memo_text: str, n: int = 10, what: str = "memo",
                source: str = "the coach notes") -> list[str]:
    """Any n-word run that appears in both the agent's notes and the memo = agent words in your memo."""
    def words(t):
        return re.findall(r"[a-z0-9']+", normalise(strip_comments(t)).lower())
    a, m = words(agent_text), words(memo_text)
    grams = {tuple(a[i:i + n]) for i in range(len(a) - n + 1)}
    hits = []
    for i in range(len(m) - n + 1):
        g = tuple(m[i:i + n])
        if g in grams:
            hits.append(" ".join(g))
    if hits:
        return [f"{what} contains {len(hits)} {n}-word run(s) copied from {source}, e.g. '{hits[0]}' "
                f"(house rule 4: the {what} must be your words)"]
    return []


def check_radar(text: str) -> list[str]:
    cards = [(t, s) for t, s in sections(text) if t.lower().startswith("card")]
    out = []
    if len(cards) > 5:
        out.append(f"{len(cards)} radar cards; the limit is 5")
    for t, s in cards:
        for f in CARD_FIELDS:
            if not field_value(s, f):
                out.append(f"'{t}': missing '{f}:'")
    if not any(t.lower().startswith("hedge") for t, _ in sections(text)):
        out.append("no '## Hedge note' section")
    hunts = [s for t, s in sections(text) if t.lower().startswith("loser hunt")]
    if not hunts:
        out.append("no '## Loser hunt' section (for every theme: who loses to the winners?)")
    else:
        themes = len(re.findall(r"^\s*[-*]?\s*Theme:", hunts[0], re.M | re.I))
        losers = len(re.findall(r"^\s*[-*]?\s*Short candidates?:", hunts[0], re.M | re.I))
        if themes == 0:
            out.append("'Loser hunt' lists no 'Theme:' lines")
        elif losers < themes:
            out.append(f"'Loser hunt' has {themes} theme(s) but only {losers} 'Short candidates:' line(s); "
                       "every theme needs one (or 'none found, because ...')")
    return out


PITCH_FIELDS = ["Side", "Screen", "The idea in one line", "Why it looks mispriced", "What the market may be missing",
                "What would prove us wrong", "Next catalyst", "Against peers", "Key risks", "Next research steps"]


def check_pitches(text: str, pod: Path | None = None) -> list[str]:
    """A11: 1 to 3 pitches, each with every field, or a reasoned 'No pitch today'. Never a name Zain already holds
    or follows (Zain, 2026-12-07)."""
    secs = sections(text)
    pitches = [(t, s) for t, s in secs if t.lower().startswith("pitch")]
    none = [s for t, s in secs if t.lower().startswith("no pitch")]
    out = []
    if not pitches and not none:
        out.append("no '## Pitch N: TICKER' sections (or a '## No pitch today' with its reasons)")
    if len(pitches) > 3:
        out.append(f"{len(pitches)} pitches; the limit is 3 (fewer strong ones beat many weak ones)")
    for t, s in pitches:
        if not re.match(r"(?i)pitch \d+\s*:\s*\S", t):
            out.append(f"'{t}': title must be 'Pitch N: TICKER'")
        for f in PITCH_FIELDS:
            if not field_value(s, f):
                out.append(f"'{t}': missing '{f}:'")
        m = re.match(r"(?i)pitch \d+\s*:\s*([A-Z0-9.\-]+)", t)
        if m and pod is not None:
            try:
                import idea_screens
                if m.group(1).upper() in idea_screens.excluded(pod):
                    out.append(f"'{t}': {m.group(1).upper()} is already in your book or on your board; pitch only "
                               "names Zain doesn't hold or follow")
            except Exception:
                pass
        side = (field_value(s, "Side") or "").strip().lower()
        if side and side.split()[0] not in ("long", "short"):
            out.append(f"'{t}': Side must be Long or Short")
    return out


DOC_TARGETS = ("desk/supply_chain_map.md", "desk/bottleneck_map.md", "desk/worldview.md")


def check_doc_draft(text: str) -> list[str]:
    """A12: names the document it drafts for, has a '## Draft' section, and every bullet fact is cited."""
    out = []
    m = re.search(r"(?im)^For:\s*(\S+)", text)
    if not m or m.group(1) not in DOC_TARGETS:
        out.append(f"first lines need 'For: <one of {', '.join(DOC_TARGETS)}>'")
    draft = [s for t, s in sections(text) if t.lower().startswith("draft")]
    if not draft:
        out.append("no '## Draft' section")
    else:
        for line in draft[0].splitlines():
            ln = line.strip()
            if ln.startswith(("-", "*")) and len(ln) > 3 and "[your view]" not in ln and not re.search(r"\[(src|web|calc|tracker|macro)", ln):
                out.append(f"uncited fact in the draft: '{ln[:80]}' (cite or drop)")
    return out


NAMED_INVESTOR = re.compile(r"(?i)\bpasquet\b|\balix\b")
LENS_HEADINGS = ["Questions asked", "Principles used", "Open for you"]
PRINCIPLES = Path("skills") / "a14-investor-lens" / "principles.md"


def check_lens(text: str, pod: Path = POD) -> list[str]:
    """A14: the debate log has its three sections, never names the investor behind the rulebook (Zain, 2026-12-07),
    and never puts words in anyone's mouth: a quote on a line that cites the rulebook or a speaker must appear word
    for word in the principles file."""
    out = []
    heads = [t.lower() for t, _ in sections(text)]
    for h in LENS_HEADINGS:
        if not any(x.startswith(h.lower()) for x in heads):
            out.append(f"no '## {h}' section")
    src = ""
    for base in (pod, POD):
        if (base / PRINCIPLES).exists():
            src = (base / PRINCIPLES).read_text(encoding="utf-8")
            break
    norm = lambda s: re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", s.lower())).strip()
    hay = norm(src)
    for i, line in enumerate(text.splitlines(), 1):
        if NAMED_INVESTOR.search(line):
            out.append(f"line {i}: names the investor behind the rulebook (never name him)")
        if not re.search(r"(?i)rulebook|pasquet|alix|\b(?:says|said|put it|puts it|in his words)\b", line):
            continue
        for q in re.findall(r"[\"“]([^\"”]{12,})[\"”]", line):
            if norm(q) not in hay:
                out.append(f"line {i}: quote that isn't word for word in the rulebook: '{q[:60]}'")
    return out


def check_post_mortem(text: str) -> list[str]:
    v = (field_value(text, "Cause") or "").lower()
    found = [c for c in CAUSES if c in v]
    if len(found) != 1:
        return [f"'Cause:' must name exactly one of: {', '.join(CAUSES)}"]
    return []


RT_FIELDS = ["Signal", "Mechanism", "Direction", "Horizon", "Assumption tested", "Strength", "Status"]


def check_links(text: str) -> list[str]:
    out = []
    secs = [(t, s) for t, s in sections(text) if t.lower().startswith("link")]
    rts = [(t, s) for t, s in sections(text) if t.lower().startswith("read-through")]
    if not secs and not rts:
        return ["no '## Link ...' or '## Read-through ...' sections"]
    for t, s in rts:
        for f in RT_FIELDS:
            if not field_value(s, f):
                out.append(f"'{t}': missing '{f}:'")
        sig = field_value(s, "Signal") or ""
        if sig and not re.search(r"\[(src|tracker|macro|mark):", sig):
            out.append(f"'{t}': Signal must carry its tag from the read-through log ([src: ...] or [tracker: ...])")
        st = (field_value(s, "Status") or "").lower()
        if st and st not in ("proven", "hypothesis"):
            out.append(f"'{t}': Status must be 'proven' or 'hypothesis'")
        if st == "hypothesis" and not field_value(s, "Test"):
            out.append(f"'{t}': a hypothesis needs a 'Test:' that would confirm it")
    for t, s in secs:
        for f in ["Mechanism", "Evidence", "Direction", "Strength", "Series to track", "Status"]:
            if not field_value(s, f):
                out.append(f"'{t}': missing '{f}:'")
        st = (field_value(s, "Status") or "").lower()
        if st and st not in ("proven", "hypothesis"):
            out.append(f"'{t}': Status must be 'proven' or 'hypothesis'")
        if st == "hypothesis" and not field_value(s, "Test"):
            out.append(f"'{t}': a hypothesis needs a 'Test:' that would confirm it")
    return out


YOUR_DESK_WORDS = {"desk/supply_chain_map.md": "supply-chain map", "desk/worldview.md": "worldview",
                   "desk/bottleneck_map.md": "bottleneck map"}
MAP_FIELD_LINE = re.compile(r"(?im)^\s*[-*]?\s*\**(suppliers|customers|peers|shared bottlenecks|unit-economics hooks)\**\s*:\s*\S")


def check_map_coach(text: str, pod: Path) -> list[str]:
    """A10: questions only where it asks; every fact it fetched has a link or a tag; no map written for you;
    and none of its words have ended up in your map, worldview or bottleneck map."""
    out = []
    secs = dict((t.lower(), s) for t, s in sections(text))
    asked = [s for t, s in secs.items() if t.startswith("questions") or t.startswith("open for you")]
    if not asked:
        out.append("needs a '## Questions asked' section")
    for sec in asked:
        for line in sec.splitlines():
            st = line.strip()
            if re.match(r"^(?:[-*]|\d+[.)])\s+", st):
                item = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", st)
                if not item.rstrip().endswith("?"):
                    out.append(f"questions section has a non-question: '{item[:60]}'")
    facts = next((s for t, s in secs.items() if t.startswith("facts")), "")
    for line in facts.splitlines():
        st = line.strip()
        if re.match(r"^(?:[-*]|\d+[.)])\s+", st) and not re.search(r"https?://|\[(src|tracker|macro|mark):", st) \
                and "none" not in st.lower():
            out.append(f"fact without a link or tag (cite or drop): '{st[:60]}'")
    if MAP_FIELD_LINE.search(text) or re.search(r"(?m)^###\s+[A-Z]", text):
        out.append("looks like map entries (### TICKER / Suppliers: ...): the coach asks, it never writes your map")
    for rel, what in YOUR_DESK_WORDS.items():
        f = pod / rel
        if f.exists():
            out += copied_runs(text, f.read_text(encoding="utf-8"), what=what, source="the map coach log")
    return out


REASONING_LINE = re.compile(r"(?im)^\s*(?:#{1,6}\s*)?\**reasoning\**\s*:?\s*\**\s*$|^\s*\**reasoning\**\s*:")
STEP_LINE = re.compile(r"^\s*\d{1,2}[.)]\s+\S")


def reasoning_steps(text: str) -> list[int]:
    """Step counts of every Reasoning block: the 'Reasoning:' line, then numbered lines (1. ... 2. ...)."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if not REASONING_LINE.match(line):
            continue
        n = 0
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                continue
            if STEP_LINE.match(nxt):
                n += 1
                continue
            if n and re.match(r"^\s{2,}\S", nxt):   # a step that wraps onto the next line
                continue
            break
        out.append(n)
    return out


def check_reasoning(agent: str, text: str, partial: bool = False) -> list[str]:
    """Zain's most important rule for agents: show the full chain of reasoning, step by step."""
    if agent == "A6":
        units = [(t, sec) for t, sec in sections(text)]
    elif agent == "A1":
        units = [(t, sec) for t, sec in sections(text) if t.lower().startswith("card")]
    elif agent == "A11":
        units = [(t, sec) for t, sec in sections(text) if t.lower().startswith(("pitch", "no pitch"))]
    elif agent == "A9":
        units = [(t, sec) for t, sec in sections(text) if t.lower().startswith(("link", "read-through"))]
    elif agent == "A13":
        units = [(t, sec) for t, sec in sections(text) if t.lower().startswith("limit")]
    elif agent == "A16":
        units = [(t, sec) for t, sec in sections(text) if t.lower().startswith("proposal")]
    elif agent == "A17":
        import theme_pieces
        units = [(t, sec) for t, sec in sections(text) if t in theme_pieces.REASONED]
    elif agent == "A15":
        units = []
        for n, title, body in starter_parts(text):
            if n == 3:
                units += [(f"Part 3 {t}", sec) for t, sec in sections(body) if t.lower().startswith("limit")]
            else:
                units.append((f"Part {n}: {title}", body.split("## Open questions")[0]))
    else:
        units = [("the output", text)]
    out = []
    for title, sec in units:
        steps = reasoning_steps(sec)
        if not steps:
            out.append(f"'{title}': no 'Reasoning:' block (show the chain of reasoning as numbered steps)")
        elif max(steps) < MIN_STEPS:
            out.append(f"'{title}': 'Reasoning:' has {max(steps)} numbered step(s); show at least {MIN_STEPS}")
    return out


def starter_parts(text: str) -> list[tuple[int, str, str]]:
    parts = re.split(r"(?m)^# Part (\d)\s*:\s*([^\n]*)\n", text)
    return [(int(parts[i]), parts[i + 1].strip(), parts[i + 2]) for i in range(1, len(parts) - 2, 3)]


def check_starter(text: str) -> list[str]:
    """The starter pack: four '# Part N:' headings in order; Part 3 in the limits format."""
    got = starter_parts(text)
    nums = [n for n, _, _ in got]
    if nums != [1, 2, 3, 4]:
        return [f"needs '# Part 1:' to '# Part 4:' in order (found {nums or 'none'})"]
    out = []
    lim = got[2][2]
    if lim.strip():
        out += [f"Part 3: {p}" for p in limits.check(lim)]
    return out


_AGENT_SRC = re.compile(r"\[(?:src|mark)\s*:[^\]]*(?:agents/(?!read_throughs)|desk memory|desk_memory|"
                        r"radar/|sparring/|doc_drafts/|ideas/\d|links\.md|bear_panel\.md|variant_note\.md|"
                        r"fact_base\.md|limits\.md|starter_|credibility_card\.md|expression_note\.md)[^\]]*\]", re.I)


def agent_as_source(text: str) -> list[str]:
    """Another helper's draft is a lead, never evidence (the test drive: the radar cited the signal hunter's
    hypotheses file). Read-throughs are fine: they are mechanical facts from linked companies' filings."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _AGENT_SRC.search(line)
        if m:
            out.append(f"line {i}: {m.group(0)} cites another helper's draft as a source. Drafts are leads to check: "
                       "cite the filing or data they came from, or drop the claim")
    return out


def verdict_problem(text: str) -> list[str]:
    """When Zain asked a question, the answer starts with a one-line verdict (Yes / No / Unclear + why)."""
    head = "\n".join(strip_comments(text).splitlines()[:15])
    if re.search(r"(?im)^\s*(?:[-*]\s*)?\**(?:verdict|answer)\**\s*:", head):
        return []
    return ["no one-line verdict at the top: when Zain asks something, start with 'Verdict: Yes / No / Unclear, "
            "because ...' in the first lines, then the reasoning"]


def check(agent: str, path: Path, raw_dir: Path | None = None, memo: Path | None = None,
          pod: Path = POD, partial: bool = False) -> list[str]:
    agent = agent.upper()
    text = strip_comments(path.read_text(encoding="utf-8"))
    if agent == "A2":   # the Source column is enough: tags are filled in from it for the checks (file unchanged)
        text = fact_table.expand(text)
    problems = ai_tics(text) + agent_as_source(text)   # trade recommendations allowed (Zain, 2026-12-10)
    if agent == "A2":
        problems += check_fact_base(text)
    elif agent == "A6":
        problems += check_bear_panel(text, partial)
    elif agent == "A7":
        problems += check_coach(text, memo)
    elif agent == "A1":
        problems += check_radar(text)
    elif agent == "A8":
        problems += check_post_mortem(text)
    elif agent == "A9":
        problems += check_links(text)
    elif agent == "A10":
        problems += check_map_coach(text, pod)
    elif agent == "A11":
        problems += check_pitches(text, pod)
    elif agent == "A12":
        problems += check_doc_draft(text)
    elif agent == "A13":
        problems += limits.check(text)
    elif agent == "A14":
        problems += check_lens(text, pod)
    elif agent == "A15":
        problems += check_starter(text)
    elif agent == "A17":
        import theme_pieces
        problems += theme_pieces.check(text, pod)
    elif agent == "A16":
        import valuation_proposals
        problems += valuation_proposals.check(text, path.parent.parent if path.parent.name == "agents" else None)
    if agent in REASONED:
        problems += check_reasoning(agent, text, partial)
    if agent in CITED:
        if agent != "A3":
            for i, line in enumerate(text.splitlines(), 1):
                if re.search(r"\[mine\]", line, re.I) and not re.match(r"(?i)\s*\**rebuttal", line):
                    problems.append(f"line {i}: [mine] is for your numbers only; agents use [src], [calc], [skip], [macro], [tracker] or [mark]")
        if agent == "A16":  # the Change line's old number is Zain's own file; the new one is shown under Arithmetic
            text = re.sub(r"(?im)^(\s*(?:[-*]\s*)?\**change\**\s*:.*)$", r"\1 [skip]", text)
        if agent == "A6":  # a persona's probability is its own judgement, not data
            text = re.sub(r"(?im)^(\s*\**probability\**\s*:.*)$", r"\1 [skip]", text)
        if raw_dir is None:
            raw_dir = path.parent.parent / "raw"
        cleaned, macro_problems = check_macro_tags(text, pod)
        problems += macro_problems
        cleaned, tracker_problems = check_tracker_tags(cleaned, pod)
        problems += tracker_problems
        problems += run_checker(path, cleaned, raw_dir)
    return problems


HINTS = [  # (words in the problem, what to do), so one edit fixes every problem of a kind
    ("not word-for-word", "quote not found in its file: copy it again character for character, or delete the row"),
    ("not in the cited file", "number not in its file as written: copy it exactly as the file prints it, or delete it"),
    ("no source tag", "a number with no source: add the source (or [calc] with the sum shown), or delete it"),
    ("no exact quote", "put the quote in \"double quotes\", copied character for character"),
    ("Source column", "fill in the Source column (DATE/FILE) on those rows"),
    ("cells", "a row has the wrong number of | cells: a | inside a quote splits it; write it as /"),
    ("Reasoning", "every judgement needs Reasoning: with 3+ numbered steps, the last one naming the weakest link"),
    ("house style", "say the point straight (see the banned phrases in the rules)"),
    ("trade instruction", "remove trade or order wording: the pod never suggests trades"),
]


def summary(problems: list[str]) -> str:
    """One line per kind of problem with how to fix it: fix them all in one edit, then check once more."""
    kinds = []
    for words, hint in HINTS:
        n = sum(1 for p in problems if words.lower() in p.lower())
        if n:
            kinds.append(f"  * {n} x {hint}")
    head = (f"Fix all {len(problems)} in one edit, then run this check once more "
            "(each extra check re-reads everything and costs a full turn).")
    return "\n".join([head] + kinds)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent")
    ap.add_argument("file")
    ap.add_argument("--raw", help="raw folder (default: the name's raw/ next to agents/)")
    ap.add_argument("--memo", help="A7: your memo, to check no coach words were copied into it")
    ap.add_argument("--partial", action="store_true", help="A6: check a single persona section (skip the count of five)")
    a = ap.parse_args(argv)
    problems = check(a.agent, Path(a.file), Path(a.raw) if a.raw else None, Path(a.memo) if a.memo else None,
                     partial=a.partial)
    if problems:
        print(f"FAIL: {a.file} ({len(problems)} problem(s))")
        for p in problems:
            print(f"  - {p}")
        print(summary(problems))
        return 1
    print(f"PASS: {a.file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
