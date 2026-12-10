"""Agent inputs: builds the ONLY file an agent is allowed to read, after asking the Gatekeeper.

No AI. Each agent (A0 to A10) has a fixed list of inputs from the spec. This tool:
  1. asks the Gatekeeper whether the agent's step may start, and stops if it is BLOCKED;
  2. copies the allowed files (and nothing else) into one bundle, file by file, with headers;
  3. lists what it left out on purpose (e.g. the bear panel never sees your notes).

The agent skill then reads only the bundle. That is how "only its own inputs" is enforced
in practice: the agent is told to read one file, and that file was built by a script.

Per-name agents write the bundle to   names/TICKER/agents/inputs/<AGENT>.md
Desk agents (A0, A1) write it to      desk/inputs/<AGENT>.md

--as-of DATE keeps only raw folders and data dated on or before DATE (point in time).

Every bundle also carries the sector packs (sectors/core + the name's pack from the "sector" column
of watchlist.csv). Desk agents get core plus every pack used in the watchlist. A glob starting with
"LATEST:" keeps only the newest matching file (e.g. the latest tracker digest).

Usage:
    python tools/agent_inputs.py A6 names/CBRS
    python tools/agent_inputs.py A2 names/CBRS --also names/MSFT     # add a customer's raw filings
    python tools/agent_inputs.py A1                                  # desk agent: no name needed
    python tools/agent_inputs.py --list                              # what each agent may read
Exit code 0 = bundle built, 1 = blocked or missing something.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fnmatch
import hashlib
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gatekeeper  # noqa: E402
import rules_sheet as rs  # noqa: E402
import sector_pack  # noqa: E402
from rawtext import UnreadableFile, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent
MAX_FILE_CHARS = 60_000  # a very long file is cut, with a note saying so


@dataclass
class Spec:
    name: str
    step: str | None             # Gatekeeper step that must be allowed (None = no per-name step)
    reads: list[str]             # globs, relative to the name folder (or the pod for desk agents)
    pod_reads: list[str] = field(default_factory=list)   # globs relative to the pod folder
    never: list[str] = field(default_factory=list)       # said out loud in the bundle
    writes: str = ""
    desk: bool = False


SPECS: dict[str, Spec] = {
    "A0": Spec("Sparring partner", None, [],
               ["desk/worldview.md", "desk/bottleneck_map.md", "desk/supply_chain_map.md", "desk/calendar.csv",
                "desk/sparring/*.md", "names/*/rules_sheet.md", "names/*/agents/post_mortem.md",
                "LATEST:data/trackers/digest_*.md", "data/read_throughs/digest.md", "desk/themes/*.md",
                "data/competition/digest.md"],
               ["names/*/notes/", "names/*/memo.md (it argues with you, not your memo)"],
               "desk/sparring/YYYY-MM-DD.md", desk=True),
    "A1": Spec("Radar and hedges", None, [],
               ["desk/worldview.md", "desk/bottleneck_map.md", "desk/supply_chain_map.md", "desk/calendar.csv",
                "desk/x_log.csv", "desk/x_accounts.csv", "data/screen/*digest*.md", "LATEST:data/trackers/digest_*.md",
                "desk/private_marks.csv", "names/*/rules_sheet.md", "names/*/agents/links.md",
                "data/read_throughs/digest.md", "data/competition/digest.md"],
               ["names/*/notes/", "names/*/memo.md", "names/*/estimates.csv"],
               "desk/radar/YYYY-MM-DD.md", desk=True),
    "A2": Spec("Fact builder", "facts", ["raw/**/*", "packet/risk_factor_diff.md"], [],
               ["notes/ (your first read)", "thesis.md", "estimates.csv", "memo.md", "other agents' notes"],
               "agents/fact_base.md"),
    "A3": Spec("Variant analyst", "variant",
               ["packet/packet.md", "agents/fact_base.md", "estimates.csv", "reverse_dcf.json"], [],
               ["notes/", "memo.md", "agents/bear_panel.md"], "agents/variant_note.md"),
    "A4": Spec("Credibility analyst", "fact_base",
               ["raw/**/*TRANSCRIPT*", "raw/**/*CALL*", "raw/**/*_SEC_10Q*", "raw/**/*_SEC_10K*",
                "raw/**/*_SEC_8K*", "raw/**/*_SEC_EX99*", "raw/**/*_SEC_6K*", "raw/**/*_SEC_20F*",
                "raw/**/*_SEC_S1*", "raw/**/*_SEC_424B*", "raw/**/*_SEC_PROXY*", "guidance.csv",
                "packet/guidance_check.md", "packet/guidance_draft.csv", "packet/actuals_xbrl.csv",
                "packet/transcripts/*.csv", "packet/changes.md"], [],
               ["notes/", "thesis.md", "estimates.csv", "memo.md", "notes/credibility_mine.md (until you have written it)"],
               "agents/credibility_card.md"),
    "A5": Spec("Expression analyst", "variant",
               ["agents/variant_note.md", "rules_sheet.md", "raw/**/*CIQ*", "raw/**/*BBG*", "packet/packet.md"], [],
               ["notes/", "memo.md", "estimates.csv (the variant note already carries what it needs)"],
               "agents/expression_note.md"),
    "A6": Spec("Bear panel", "bear_panel", ["thesis.md", "agents/fact_base.md", "packet/short_panel.md"],
               ["data/macro/*.csv"],
               ["notes/ (your first read)", "estimates.csv", "agents/variant_note.md", "memo.md",
                "agents/coach_notes.md", "other personas' output"],
               "agents/bear_panel.md"),
    "A7": Spec("Synthesis coach", "memo", ["notes/**/*.md", "thesis.md", "memo.md", "agents/coach_notes.md"], [],
               ["raw/ (it coaches the writing, it does not do research)", "agents/variant_note.md"],
               "agents/coach_notes.md"),
    "A8": Spec("Post-mortem", None, ["memo.md", "rules_sheet.md", "check_reports/*.md", "notes/journal.md"],
               ["calls/call_log.csv", "data/prices/{T}.csv", "data/prices/SPY.csv", "alerts/*.md"],
               ["notes/ written after the call closed"], "agents/post_mortem.md"),
    "A9": Spec("Link hunter", "fact_base", ["thesis.md", "rules_sheet.md", "agents/links.md", "trackers/*.csv",
                                           "agents/read_throughs.md"],
               ["desk/worldview.md", "desk/bottleneck_map.md", "desk/supply_chain_map.md", "data/macro/*.csv",
                "LATEST:data/trackers/digest_*.md", "desk/private_marks.csv"],
               ["agents/fact_base.md (A9 must not leak hypotheses into it, and does not need it)", "memo.md"],
               "agents/links.md"),
    "A10": Spec("Map coach", None, [],
                ["desk/supply_chain_map.md", "desk/bottleneck_map.md", "desk/worldview.md",
                 "data/read_throughs/map_gaps.md", "data/read_throughs/digest.md", "names/*/rules_sheet.md",
                 "names/*/thesis.md", "names/*/agents/links.md", "LATEST:data/trackers/digest_*.md",
                 "desk/map_coach/*.md", "desk/themes/*.md"],
                ["names/*/notes/", "names/*/memo.md", "names/*/estimates.csv",
                 "names/*/raw/ (it asks questions; a fact comes from the digest or a web page it cites)"],
                "desk/map_coach/YYYY-MM-DD.md", desk=True),
    "A11": Spec("Idea pitcher", None, [],
                ["LATEST:desk/ideas/candidates_*.md", "desk/ideas/brief.md", "desk/ideas/log.csv", "desk/worldview.md",
                 "desk/bottleneck_map.md", "desk/supply_chain_map.md", "LATEST:desk/radar/*.md",
                 "names/*/rules_sheet.md", "desk/themes/*.md", "data/competition/digest.md"],
                ["names/*/notes/", "names/*/memo.md", "names/*/estimates.csv"],
                "desk/ideas/YYYY-MM-DD.md", desk=True),
    "A17": Spec("Theme writer", None, [],
                ["desk/worldview.md", "desk/bottleneck_map.md", "desk/supply_chain_map.md", "desk/themes/*.md",
                 "desk/ideas/brief.md", "LATEST:desk/radar/*.md", "names/*/rules_sheet.md",
                 "data/competition/digest.md", "LATEST:data/trackers/digest_*.md", "data/read_throughs/digest.md",
                 "desk/ideas/themes/*.md"],
                ["names/*/notes/", "names/*/memo.md", "names/*/estimates.csv"],
                "desk/ideas/themes/YYYY-MM-DD.md", desk=True),
    "A12": Spec("Document helper", None, [],
                ["desk/supply_chain_map.md", "desk/bottleneck_map.md", "desk/worldview.md",
                 "data/read_throughs/digest.md", "data/read_throughs/map_gaps.md", "names/*/rules_sheet.md",
                 "LATEST:data/trackers/digest_*.md", "desk/themes/*.md"],
                ["names/*/notes/", "names/*/memo.md", "names/*/estimates.csv"],
                "desk/doc_drafts/YYYY-MM-DD.md", desk=True),
    "A13": Spec("Limits-to-growth analyst", None,
                ["agents/fact_base.md", "agents/variant_note.md", "metrics.csv", "raw/**/*TRANSCRIPT*", "raw/**/*CALL*"],
                [], ["notes/", "thesis.md (it finds the limits from the company's facts, not from your view)",
                     "memo.md", "estimates.csv", "all but the newest call transcripts"],
                "agents/limits.md"),
    "A16": Spec("Valuation checker", None,
                ["valuation.md", "metrics.csv", "raw/**/*TRANSCRIPT*", "raw/**/*CALL*"], [],
                ["notes/", "thesis.md (it checks assumptions against facts, not against your view)", "memo.md",
                 "estimates.csv", "all but the newest call transcripts"],
                "agents/valuation_proposals.md"),
    "A15": Spec("Starter pack", None,
                ["raw/**/*_SEC_10Q*", "raw/**/*_SEC_10K*", "raw/**/*_SEC_20F*", "raw/**/*_SEC_S1*", "raw/**/*_SEC_424B*",
                 "raw/**/*_SEC_EX99*", "raw/**/*_SEC_8K*", "raw/**/*TRANSCRIPT*", "raw/**/*CALL*", "raw/**/*BBG*",
                 "raw/**/*CIQ*", "metrics.csv", "packet/packet.md", "packet/changes.md", "reverse_dcf.json"], [],
                ["notes/", "thesis.md", "notes/why_we_differ.md (your view stays yours)", "memo.md", "estimates.csv",
                 "older filings (only the newest of each kind)"],
                "agents/starter_pack.md"),
    "A14": Spec("Behavioural sparring partner", None,
                ["thesis.md", "notes/why_we_differ.md", "rules_sheet.md", "report/*.md", "agents/lens_debate.md"],
                ["skills/a14-investor-lens/principles.md"],
                ["raw/ (it debates the thesis; it does not research)", "memo.md", "estimates.csv",
                 "your other notes and journal"],
                "agents/lens_debate.md"),
}

# The playbook's worked examples (tools/playbook_examples.md) go only to agents that form judgements,
# so the always-on playbook stays short and general (Zain + Gemini review, 2026-12-10).
EXAMPLE_AGENTS = {"A0", "A1", "A3", "A6", "A9", "A11", "A13", "A14", "A15", "A17"}
for _a in EXAMPLE_AGENTS:
    if _a in SPECS and "tools/playbook_examples.md" not in SPECS[_a].pod_reads:
        SPECS[_a].pod_reads.append("tools/playbook_examples.md")

DATE_DIR = re.compile(r"(?:^|/)(\d{4}-\d{2}-\d{2})(?:/|$)")
SKIP_PARTS = {"inputs", "check_reports_old"}


def _dated(rel: str) -> dt.date | None:
    m = DATE_DIR.search(rel) or re.search(r"(\d{4}-\d{2}-\d{2})", Path(rel).name)
    try:
        return dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def _filter_rows_as_of(text: str, as_of: dt.date) -> str:
    """For CSVs with a 'date' (or open_date) column, drop rows after as_of."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return text
    head = [h.strip().lower() for h in rows[0]]
    col = next((head.index(c) for c in ("date", "open_date", "given_on") if c in head), None)
    if col is None:
        return text
    keep = [rows[0]]
    for r in rows[1:]:
        try:
            if dt.date.fromisoformat(r[col].strip()[:10]) <= as_of:
                keep.append(r)
        except (ValueError, IndexError):
            keep.append(r)
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(keep)
    return out.getvalue()


def collect(base: Path, globs: list[str], as_of: dt.date | None, ticker: str = "") -> list[Path]:
    found: list[Path] = []
    for g in globs:
        g = g.replace("{T}", ticker)
        latest = g.startswith("LATEST:")
        g = g[len("LATEST:"):] if latest else g
        matches = sorted(base.glob(g))
        if latest:
            matches = [p for p in matches if not (as_of and _dated(p.relative_to(base).as_posix())
                                                  and _dated(p.relative_to(base).as_posix()) > as_of)][-1:]
        for p in matches:
            if not p.is_file() or p.name.startswith(".") or p.name == ".gitkeep":
                continue
            rel = p.relative_to(base).as_posix()
            if any(part in SKIP_PARTS for part in Path(rel).parts):
                continue
            if "/notes/" in "/" + rel and "notes" not in g:
                continue
            if as_of and _dated(rel) and _dated(rel) > as_of:
                continue
            if p not in found:
                found.append(p)
    return found


# Only lines that can't be data: a bare number may be a table cell (PDF tables come out one cell per line).
PAGE_JUNK = re.compile(r"^(?:table of contents|page \d{1,4}(?: of \d{1,4})?)$", re.I)


def slim(text: str) -> str:
    """Pre-parse a filing for the bundle: same words, less padding. Collapses runs of spaces and blank lines and
    drops "Page N of M" and repeated "Table of Contents" lines. Quotes still match raw/ (the Checker
    compares with spaces collapsed)."""
    out, blank = [], False
    for line in text.splitlines():
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if not line or PAGE_JUNK.match(line):
            if not blank and out:
                out.append("")
            blank = True
            continue
        out.append(line)
        blank = False
    return "\n".join(out).strip()


def _recent_rows(text: str, days: int) -> str:
    """For a dated CSV (date column), keep only the last `days` days before its newest row. Undated CSVs are
    left alone. A note at the end says how many older rows were left out."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return text
    head = [h.strip().lower() for h in rows[0]]
    col = next((head.index(c) for c in ("date", "as_of", "period_end") if c in head), None)
    if col is None:
        return text
    def day(r):
        try:
            return dt.date.fromisoformat(r[col].strip()[:10])
        except (ValueError, IndexError):
            return None
    dates = [d for d in (day(r) for r in rows[1:]) if d]
    if not dates:
        return text
    start = max(dates) - dt.timedelta(days=days)
    keep = [rows[0]] + [r for r in rows[1:] if (day(r) or start) >= start]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(keep)
    dropped = len(rows) - len(keep)
    return out.getvalue() + (f"(older rows left out to keep the bundle small: {dropped}; this file covers "
                             f"{start} to {max(dates)})\n" if dropped else "")


# Big filings (prospectus, 10-K, 10-Q) are far longer than one file's share of a bundle. Cutting them at the
# start kept only the summary (the test drive: the 424B4 lost its income statement). Instead the pod keeps the
# opening pages, then the parts that carry the numbers and the parts about Zain's focus terms, in filing order.
BIG_KINDS = {"10K", "10Q", "20F", "40F", "S1", "F1", "424B"}
BIG_FILE_CHARS = 150_000
HEAD_CHARS = 15_000
MUST = ["statements of operations", "statement of operations", "income statement", "statements of income",
        "results of operations", "summary consolidated financial", "selected consolidated financial",
        "consolidated balance sheet", "statements of cash flows", "liquidity and capital resources",
        "gross margin", "gross profit", "operating income", "operating loss", "loss from operations",
        "income from operations", "cost of revenue", "total revenue", "net loss", "net income",
        "adjusted operating", "non-gaap", "remaining performance obligation", "backlog",
        "lock-up", "lock up", "shares eligible for future sale", "underwriting", "use of proceeds",
        "capitalization", "dilution", "principal stockholders", "commitments", "purchase obligations",
        "segment", "customer concentration", "significant customers"]


def smart_cut(text: str, limit: int, focus: list[str] | None = None) -> tuple[str, int]:
    """Keep the opening, then the highest-scoring blocks (numbers + key headings + focus terms) up to limit,
    in their original order, with a marker where text was skipped. Returns (text, characters skipped).
    Mechanical: the same file and terms always give the same cut."""
    if len(text) <= limit:
        return text, 0
    head = text[:HEAD_CHARS]
    rest = text[HEAD_CHARS:]
    blocks, cur = [], []
    size = 0
    for ln in rest.splitlines(keepends=True):
        cur.append(ln)
        size += len(ln)
        if (not ln.strip() and size > 1200) or size > 4000:
            blocks.append("".join(cur))
            cur, size = [], 0
    if cur:
        blocks.append("".join(cur))
    terms = [t.lower() for t in (focus or []) if len(t) >= 3]
    scored = []
    for i, b in enumerate(blocks):
        low = b.lower()
        sc = sum(3 for m in MUST if m in low) + sum(4 for t in terms if t in low)
        nums = len(re.findall(r"\$?\(?\d[\d,]*(?:\.\d+)?\)?\s*(?:%|million|billion)?", b))
        sc += min(nums / 25.0, 4.0)
        scored.append((sc, i))
    budget = limit - HEAD_CHARS
    keep = set()
    for sc, i in sorted(scored, key=lambda x: (-x[0], x[1])):
        if sc <= 0.5:
            break
        if len(blocks[i]) <= budget:
            keep.add(i)
            budget -= len(blocks[i])
    out, skipped, gap = [head], 0, 0
    for i, b in enumerate(blocks):
        if i in keep:
            if gap:
                out.append(f"\n(... {gap:,} characters skipped here: no financial tables or focus terms ...)\n")
                skipped += gap
                gap = 0
            out.append(b)
        else:
            gap += len(b)
    if gap:
        out.append(f"\n(... {gap:,} characters skipped to the end ...)\n")
        skipped += gap
    return "".join(out), skipped


def focus_terms(name_dir: Path | None, request: str = "") -> list[str]:
    """What the fact builder should cover first: the metric names in Zain's rules sheet (precise rules, not his
    view), his KPI terms and the words of his request. Used to choose which parts of a long filing to keep."""
    terms: list[str] = []
    if name_dir is not None:
        sp = name_dir / "rules_sheet.md"
        if sp.exists():
            for r in rs.parse(sp).rules:
                if r.metric not in ("drawdown from entry", "gain from entry", "days held", "price"):
                    terms.append(rs.norm_metric(r.metric_text))
        for kp in ("kpi_terms.txt",):
            f = name_dir / kp
            if f.exists():
                terms += [x.strip() for x in f.read_text(encoding="utf-8", errors="replace").replace(",", "\n").splitlines()
                          if x.strip() and not x.startswith("#")]
    if request:
        stop = {"what", "does", "with", "that", "this", "from", "have", "about", "their", "there", "check", "please",
                "which", "would", "could", "should", "into", "than", "then", "they", "them", "were", "your"}
        terms += [w for w in re.findall(r"[a-z][a-z\-]{3,}", request.lower()) if w not in stop]
    seen, out = set(), []
    for t in terms:
        t = re.sub(r"\b(q[1-4]|fy)[\s-]*\d{2,4}\b", "", t).strip()   # 'q4 26 revenue' -> 'revenue'
        t = " ".join(t.split())
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out[:40]


def price_block(pod: Path, name_dir: Path, as_of: dt.date | None, days: int = 15) -> str:
    """Last few daily closes and % moves for the name, its pair leg, semis (SMH) and the market (SPY, QQQ), so an
    agent asked 'why did it move' knows what else moved that day (the test drive's answer missed GOOG's rise)."""
    t = name_dir.name.upper()
    others = []
    sp = name_dir / "rules_sheet.md"
    if sp.exists():
        leg = (rs.parse(sp).get("pair other leg") or "").strip().upper().split()
        if leg and leg[0] not in ("-", "NONE"):
            others.append(leg[0])
    tickers = [t] + others + ["SMH", "SPY", "QQQ"]
    out = []
    for x in tickers:
        f = pod / "data" / "prices" / f"{x}.csv"
        if not f.exists():
            continue
        rows = []
        with open(f, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                try:
                    d = dt.date.fromisoformat((r.get("date") or "")[:10])
                    c = float(r.get("close") or "")
                except ValueError:
                    continue
                if as_of is None or d <= as_of:
                    rows.append((d, c))
        rows.sort()
        rows = rows[-(days + 1):]
        if len(rows) < 2:
            continue
        cells = [f"{d.isoformat()} {c:g} ({(c / rows[i][1] - 1) * 100:+.1f}%)" for i, (d, c) in enumerate(rows[1:])]
        out.append(f"- {x}: " + "; ".join(cells))
    if not out:
        return ""
    return ("Daily closes, oldest first, with the % change on the day before. A day's move in the name means more "
            "when you know what semis and the market did that day.\n\n" + "\n".join(out) + "\n")


def _read(p: Path, as_of: dt.date | None, window_days: int | None = None, limit: int = 0,
          focus: list[str] | None = None) -> str:
    limit = limit or MAX_FILE_CHARS
    if p.suffix.lower() == ".csv":
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        if as_of:
            text = _filter_rows_as_of(text, as_of)
        if window_days:
            text = _recent_rows(text, window_days)
    else:
        try:
            text = slim(read_text(p))
        except UnreadableFile as e:
            return f"(could not read: {e})"
    if len(text) > limit and raw_kind(p) in BIG_KINDS and p.suffix.lower() != ".csv":
        full = len(text)
        text, gone = smart_cut(text, max(limit, BIG_FILE_CHARS), focus)
        if gone:
            text += (f"\n\n(SHORTENED: this filing is {full:,} characters. The pod kept the opening pages, the financial "
                     "statements and tables, and the parts that mention your focus terms; the skipped parts are marked. "
                     "Do not open the file: say in Gaps if something you need may be in a skipped part)")
        return text
    if len(text) > limit:
        text = (text[:limit] + f"\n\n(CUT: file is {len(text):,} characters; the rest is left out on "
                "purpose. Do not open the file: work with what is here and say in Gaps what may be missing)")
    return text


def closed_call(name_dir: Path, pod: Path) -> tuple[bool, str]:
    """A8 may start only when the name's call has closed."""
    sheet = name_dir / "rules_sheet.md"
    if sheet.exists() and rs.parse(sheet).get("status").lower() == "closed":
        return True, "rules sheet status is Closed"
    log = pod / "calls" / "call_log.csv"
    if log.exists():
        with open(log, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("ticker", "").upper() == name_dir.name.upper() and row.get("close_date", "").strip():
                    return True, f"call {row.get('call_id')} closed {row.get('close_date')}"
    return False, "no closed call for this name (set status Closed or fill close_date in calls/call_log.csv)"


def allowed(agent: str, name_dir: Path | None, pod: Path) -> tuple[bool, str]:
    spec = SPECS[agent]
    if spec.desk:
        return True, "desk agent (no per-name gate)"
    if name_dir is None or not name_dir.exists():
        return False, "give the name folder, e.g. names/CBRS"
    res = gatekeeper.evaluate(name_dir)
    if spec.step == "facts":   # facts only (A2): may run before your first read
        return res["facts"]
    if not res["fact_base"][0]:
        return False, res["fact_base"][1]
    if agent == "A8":
        return closed_call(name_dir, pod)
    if agent == "A5" and not (name_dir / "agents" / "variant_note.md").exists():
        return False, "A5 needs agents/variant_note.md (run A3 first)"
    if agent == "A16" and not (name_dir / "valuation.md").exists():
        return False, "write your valuation assumptions first (Valuation section: Start my valuation)"
    if agent == "A7":
        # Before drafting: needs the bear panel answered. After drafting: memo must exist.
        ok, why = res["memo"]
        return ok, why
    if spec.step is None:   # A13 limits, A14 lens: no gate step, any name with a folder
        return True, "no gate step for this agent"
    ok, why = res[spec.step]
    return ok, why


def sources(agent: str, name_dir: Path | None, pod: Path = POD) -> list[Path]:
    """Every file that feeds this agent's bundle (no reading, no gate): used to tell whether anything changed
    since the last run. The agent's own output and the bundles themselves are left out."""
    spec = SPECS[agent.upper()]
    ticker = name_dir.name if name_dir else ""
    files: list[Path] = []
    if name_dir is not None and not spec.desk:
        # packet/changes.md is rebuilt from raw/ just before the run, so raw/ already stands for it here
        files += [p for p in collect(name_dir, spec.reads, None, ticker) if p.name != "changes.md"]
    files += collect(pod, spec.pod_reads, None, ticker)
    packs = ["core"] + ([sector_pack.sector_of(ticker, pod) or ""] if ticker else sector_pack.sectors_in_watchlist(pod))
    for x in packs:
        if x and (pod / "sectors" / x).is_dir():
            files += sorted(p for p in (pod / "sectors" / x).rglob("*") if p.is_file())
    own = spec.writes.replace("YYYY-MM-DD", "*")
    base = pod if spec.desk else name_dir
    out = []
    for p in files:
        try:
            rel = p.relative_to(base).as_posix() if base else ""
        except ValueError:
            rel = ""
        if rel and fnmatch.fnmatch(rel, own):
            continue
        if p not in out:
            out.append(p)
    return out


# ---------- A2: a lean bundle (the fact builder used to page through every raw file, turn after turn) ----------
# Filing kinds A2 skips: insider and ownership forms (the short panel covers them) and registration boilerplate.
A2_SKIP = {"3", "4", "5", "144", "S8", "SC13G", "SC13D", "13G", "13D", "25", "FWP", "D"}
# How many of each kind A2 reads, newest first. Kinds not listed (your Bloomberg/Capital IQ exports, other
# sources) are all kept.
A2_KEEP = {"10K": 1, "20F": 1, "40F": 1, "10Q": 2, "6K": 4, "8K": 4, "EX99": 4, "TRANSCRIPT": 2, "CALL": 2,
           "S1": 1, "F1": 1, "424B": 1, "PROXY": 1, "DEF14A": 1}
A2_MAX_CHARS = 320_000   # about 80k tokens: the whole bundle fits in a few reads


def raw_kind(path: Path) -> str:
    """'GOOG_SEC_10Q_2026Q3__x.htm' -> '10Q'; 'GOOG_TRANSCRIPT_2026Q3.pdf' -> 'TRANSCRIPT'; '424B4' -> '424B'."""
    parts = path.name.split("__", 1)[0].split("_")
    if len(parts) < 2:
        return "OTHER"
    if parts[1].upper() == "SEC" and len(parts) >= 3:
        k = parts[2].upper().replace("-", "")
        return "424B" if k.startswith("424B") else k
    return parts[1].upper()


def _select(raw: list[tuple[str, Path]], skip: set, caps: dict, who: str) -> tuple[list, list]:
    """Newest first: drop skipped kinds, keep at most caps[kind] of each kind. Returns (keep, left_out)."""
    newest = sorted(raw, key=lambda x: (_dated(x[0]) or dt.date.min, x[1].name), reverse=True)
    keep, left, seen = [], [], {}
    for lbl, p in newest:
        k = raw_kind(p)
        if k in skip:
            left.append((lbl, f"Form {k}: insider/ownership or boilerplate (the short panel covers these)"))
            continue
        seen[k] = seen.get(k, 0) + 1
        cap = caps.get(k)
        if cap is not None and seen[k] > cap:
            left.append((lbl, f"older {k} ({who} reads the newest {cap})" if cap else f"{k}: {who} does not need it"))
            continue
        keep.append((lbl, p))
    return keep, left


def _size_cap(files: list[tuple[str, Path]], max_chars: int, left: list) -> list:
    total, final = 0, []
    for lbl, p in files:
        size = p.stat().st_size if p.suffix.lower() not in (".pdf", ".xlsx", ".xlsm") else 60_000
        size = min(size, BIG_FILE_CHARS if raw_kind(p) in BIG_KINDS else MAX_FILE_CHARS)
        if final and total + size > max_chars:
            left.append((lbl, "over the bundle size cap (newest files went first)"))
            continue
        total += size
        final.append((lbl, p))
    return final


def a2_plan(name_dir: Path, files: list[tuple[str, Path]], full: bool = False) -> dict:
    """Which raw files go into A2's bundle. Returns keep (label, path), left_out [(label, why)], previous
    fact base (or None) and how many raw files are new since it."""
    raw = [(lbl, p) for lbl, p in files if "/raw/" in "/" + lbl]
    rest = [(lbl, p) for lbl, p in files if "/raw/" not in "/" + lbl]
    keep, left = _select(raw, A2_SKIP, A2_KEEP, "A2")
    prev = name_dir / "agents" / "fact_base.md"
    prev_text = prev.read_text(encoding="utf-8", errors="replace") if prev.exists() and not full else ""
    previous = prev if "| Exact quote" in prev_text or "|exact quote" in prev_text.lower() else None
    new = keep
    if previous is not None:
        done_list = name_dir / "agents" / "inputs" / "A2_read.txt"   # files a passing A2 run already read
        covered = prev_text + "\n" + (done_list.read_text(encoding="utf-8", errors="replace") if done_list.exists() else "")
        new = [(lbl, p) for lbl, p in keep if p.name not in covered]
        left += [(lbl, "already read for the earlier fact base") for lbl, p in keep if p.name in covered]
    final = _size_cap(new, A2_MAX_CHARS, left)
    return {"keep": final + rest, "left_out": left, "previous": previous, "new": len(final)}


# ---------- A4: the credibility analyst needs what management SAID (calls, press releases) and what HAPPENED
# (the XBRL actuals in packet/). Old 10-Qs and 10-Ks repeat the actuals, so only the newest of each goes in.
A4_KEEP = {"TRANSCRIPT": 8, "CALL": 8, "EX99": 8, "8K": 2, "6K": 8, "10Q": 1, "10K": 1, "20F": 1, "40F": 1,
           "S1": 1, "F1": 1, "424B": 1, "PROXY": 0, "DEF14A": 0}
A15_KEEP = {"TRANSCRIPT": 2, "CALL": 2, "EX99": 2, "8K": 1, "6K": 2, "10Q": 1, "10K": 1, "20F": 1, "40F": 1,
            "S1": 1, "F1": 1, "424B": 1, "BBG": 2, "CIQ": 2}
A15_MAX_CHARS = 320_000  # about 80k tokens: the starter pack is one lean pass
A13_CALLS = 2         # newest call transcripts the limits analyst reads
A4_MAX_CHARS = 400_000   # about 100k tokens (it was over 450k on a name with 8 calls and 2 years of filings)

# Dated tables (macro series, alternative data, Bloomberg/Capital IQ exports) are cut to their most recent rows
# for the agents that only need the recent trend. A2 and A4 keep whole files: they check numbers against raw.
CSV_WINDOW_DAYS = {"A5": 730, "A6": 730, "A9": 730}
LEDGER_AGENTS = ("A0", "A3", "A4", "A5", "A6", "A7", "A9", "A13", "A14", "A15", "A16")   # read checked facts first
CONNECTION_AGENTS = ("A0", "A1", "A9", "A10", "A17")   # read the connections engine's findings as leads
LEDGER_ROWS = 150


def a4_plan(files: list[tuple[str, Path]]) -> dict:
    raw = [(lbl, p) for lbl, p in files if "/raw/" in "/" + lbl]
    rest = [(lbl, p) for lbl, p in files if "/raw/" not in "/" + lbl]
    keep, left = _select(raw, A2_SKIP, A4_KEEP, "A4")
    # What management said comes first (calls, press releases), then the newest results filings, then the rest.
    order = {"TRANSCRIPT": 0, "CALL": 0, "EX99": 0, "6K": 0, "10Q": 1, "10K": 1, "20F": 1, "40F": 1}
    keep.sort(key=lambda x: (order.get(raw_kind(x[1]), 2), -(_dated(x[0]) or dt.date.min).toordinal()))
    keep = _size_cap(keep, A4_MAX_CHARS, left)
    kept_stems = {p.stem for _, p in keep}
    out = []
    for lbl, p in rest:
        if "/packet/transcripts/" in "/" + lbl:   # the same call split by speaker: the raw transcript is enough
            left.append((lbl, "same call as the raw transcript" if p.stem in kept_stems
                         else "split copy of an older call that is left out"))
            continue
        out.append((lbl, p))
    return {"keep": keep + out, "left_out": left, "previous": None, "new": len(keep)}


def build(agent: str, name_dir: Path | None = None, pod: Path = POD, as_of: dt.date | None = None,
          also: list[Path] | None = None, full: bool = False, request: str = "") -> tuple[bool, str, Path | None]:
    """Returns (ok, message, bundle path)."""
    agent = agent.upper()
    if agent not in SPECS:
        return False, f"unknown agent {agent}; use one of {', '.join(SPECS)}", None
    spec = SPECS[agent]
    ok, why = allowed(agent, name_dir, pod)
    if not ok:
        return False, f"BLOCKED: {agent} {spec.name} may not start: {why}", None

    ticker = name_dir.name if name_dir else ""
    if agent in ("A4", "A15") and name_dir is not None and as_of is None:
        try:   # the mechanical "what changed" list (calls, reports, footnotes, insiders) they explain
            import changes
            changes.build(name_dir, pod)
        except Exception:   # never block a run on it
            pass
    files: list[tuple[str, Path]] = []
    if name_dir is not None and not spec.desk:
        files += [(f"{ticker}/" + p.relative_to(name_dir).as_posix(), p)
                  for p in collect(name_dir, spec.reads, as_of, ticker)]
    files += [(p.relative_to(pod).as_posix(), p) for p in collect(pod, spec.pod_reads, as_of, ticker)]
    if agent == "A2":
        for extra in also or []:
            files += [(f"{extra.name}/" + p.relative_to(extra).as_posix(), p)
                      for p in collect(extra, ["raw/**/*"], as_of)]

    plan = None
    if agent == "A2" and name_dir is not None:
        # A question for the fact builder ("check the lock-up in the 424B4") may be about a file it read before:
        # then it rereads everything it keeps, not only new files.
        plan = a2_plan(name_dir, files, full=full or as_of is not None or bool(request.strip()))
        files = plan["keep"]
        pending = name_dir / "agents" / "inputs" / "A2_pending.txt"   # becomes A2_read.txt once the run passes
        pending.parent.mkdir(parents=True, exist_ok=True)
        pending.write_text("\n".join(p.name for lbl, p in files if "/raw/" in "/" + lbl) + "\n", encoding="utf-8")
        if plan["previous"] is not None:
            files = [(f"{ticker}/agents/fact_base.md (your earlier fact base: keep its rows, add the new files)",
                      plan["previous"])] + files

    if agent == "A4" and name_dir is not None:
        plan = a4_plan(files)
        files = plan["keep"]

    if agent == "A15" and name_dir is not None:   # one lean pass: newest filing of each kind, 2 newest calls
        raw = [x for x in files if "/raw/" in "/" + x[0]]
        rest = [x for x in files if "/raw/" not in "/" + x[0]]
        keep, left = _select(raw, A2_SKIP, A15_KEEP, "A15")
        keep.sort(key=lambda x: -(_dated(x[0]) or dt.date.min).toordinal())
        files = _size_cap(keep, A15_MAX_CHARS, left) + rest

    if agent in ("A13", "A16") and name_dir is not None:   # lean: only the newest calls (what management says limits growth)
        calls = sorted([x for x in files if "/raw/" in "/" + x[0]], key=lambda x: _dated(x[0]) or dt.date.min, reverse=True)
        files = [x for x in files if "/raw/" not in "/" + x[0]] + calls[:A13_CALLS]

    pack_text, pack_label = "", ""
    if not (pod / "sectors" / "core" / "pack.json").exists():
        pass
    elif spec.desk:
        packs = [sector_pack.load(None, pod)] + [sector_pack.load(x, pod) for x in sector_pack.sectors_in_watchlist(pod)
                                                 if (pod / "sectors" / x / "pack.json").exists()]
        seen, md = [], []
        for m in packs:
            for name, text in m["md"]:
                if name not in seen:
                    seen.append(name)
                    md.append((name, text))
        pack_text = sector_pack.bundle_text({"packs": seen, "md": md})
        pack_label = "sectors/" + " + ".join(seen)
    else:
        merged = sector_pack.for_ticker(ticker, pod)
        pack_text = sector_pack.bundle_text(merged)
        pack_label = "sectors/" + " + ".join(merged["packs"])

    if spec.desk:
        out = pod / "desk" / "inputs" / f"{agent}.md"
        writes = spec.writes
    else:
        out = name_dir / "agents" / "inputs" / f"{agent}.md"
        writes = f"{ticker}/{spec.writes}"
    out.parent.mkdir(parents=True, exist_ok=True)

    when = as_of.isoformat() if as_of else "today (everything on file)"
    lines = [f"# Inputs for {agent} {spec.name}" + (f": {ticker}" if ticker else ""), "",
             f"Built {dt.datetime.now():%Y-%m-%d %H:%M} by tools/agent_inputs.py. Point in time: {when}.",
             f"Gatekeeper: allowed ({why}).", f"Write your output to: {writes}", "",
             "Read ONLY what is in this file. Everything you need is here; anything else is off limits.", "",
             "## Deliberately left out", ""]
    lines += [f"- {n}" for n in spec.never] or ["- nothing"]
    if plan is not None and agent == "A4":
        lines += ["", "## Left out to keep this bundle small", "",
                  "Newest calls and press releases went first. Ask Zain if one of these matters:", ""]
        lines += [f"- {lbl}: {why}" for lbl, why in plan["left_out"][:80]] or ["- nothing"]
    elif plan is not None:
        lines += ["", f"## Update or first run: {'UPDATE (' + str(plan['new']) + ' new file(s))' if plan['previous'] else 'FIRST RUN'}",
                  "", "Left out to keep this bundle small (ask Zain for a full rebuild if one of these matters):", ""]
        lines += [f"- {lbl}: {why}" for lbl, why in plan["left_out"][:80]] or ["- nothing"]
        if len(plan["left_out"]) > 80:
            lines.append(f"- ... and {len(plan['left_out']) - 80} more")
    focus = focus_terms(name_dir, request) if (name_dir is not None and not spec.desk) else []
    if focus and agent in ("A2", "A4", "A15", "A3", "A13"):
        lines += ["", "## Cover these first", "",
                  "The metrics in Zain's rules sheet, his KPI terms and the words of his request. Find the filing "
                  "numbers that bear on each (with the exact quote); if a filing has none, list it under Gaps. "
                  "This is a reading order, not a view:", ""]
        lines += [f"- {t}" for t in focus]
    memo_text = ""
    if name_dir is not None and not spec.desk and as_of is None and agent not in ("A2",):
        try:
            import desk_memory
            memo_text = desk_memory.render(name_dir, pod, exclude_agent=agent)
        except Exception:
            memo_text = ""
    lines += ["", "## Files included", ""]
    lines += [f"- {label}" for label, _ in files] or ["- (none found: say so and stop)"]
    if name_dir is not None and agent in ("A9", "A6", "A5", "A3"):
        px = price_block(pod, name_dir, as_of)
        if px:
            lines += [f"- {ticker}/recent prices (daily closes from data/prices/; cite as [src: data/prices/TICKER.csv])"]
            lines += ["", f"===== FILE: {ticker}/recent prices =====", px.rstrip(), f"===== END: {ticker}/recent prices ====="]
    ev_text = ""
    if name_dir is not None and not spec.desk and agent in ("A0", "A9", "A6", "A5", "A15", "A4", "A7", "A14", "A16"):
        try:
            import evidence_log
            import themes as themes_mod
            inds = [i for _, th in themes_mod.load(pod) if ticker in th["tickers"] for i in th["indicators"]]
            items = evidence_log.stream(pod, [ticker], as_of, indicators=inds)
            ev_text = evidence_log.markdown(items, f"What's new: {ticker}") if items else ""
        except Exception:
            ev_text = ""
    led_text = ""
    if name_dir is not None and not spec.desk and agent in LEDGER_AGENTS:
        try:
            import ledger
            rows = ledger.facts(pod, ticker=ticker, as_of=as_of, limit=LEDGER_ROWS)
            led_text = ledger.markdown(rows, f"Checked facts: {ticker}") if rows else ""
        except Exception:
            led_text = ""
    if name_dir is not None and agent in ("A16", "A6"):
        try:
            import credit
            cr_text = credit.markdown(credit.analyse(pod, name_dir, as_of))
        except Exception as ex:   # never block a run on it
            cr_text = f"Not worked out: {ex}"
        lines += [f"- {ticker}/credit (worked out by Python from SEC numbers and prices; quotes carry their [src: ...])"]
        lines += ["", f"===== FILE: {ticker}/credit =====", cr_text.rstrip(), f"===== END: {ticker}/credit ====="]
    if name_dir is not None and agent == "A16":
        try:
            import pie
            import valuation
            pie_text = pie.markdown(pie.analyse(pod, name_dir, as_of, valuation.yours(name_dir)), ticker)
        except Exception as ex:   # never block a run on it
            pie_text = f"Not worked out: {ex}"
        lines += [f"- {ticker}/what the price assumes (worked out by Python from today's price: cite as [calc])"]
        lines += ["", f"===== FILE: {ticker}/what the price assumes =====", pie_text.rstrip(),
                  f"===== END: {ticker}/what the price assumes ====="]
    if led_text:
        lines += [f"- {ticker}/checked facts (the evidence ledger: quotes already found word for word in raw/; "
                  "cite each with the [src: ...] it carries)"]
        lines += ["", f"===== FILE: {ticker}/checked facts =====", led_text.rstrip(),
                  f"===== END: {ticker}/checked facts ====="]
    if ev_text:
        lines += [f"- {ticker}/what's new (dated stream of new files, read-throughs, big moves, tracker and indicator "
                  "moves: leads to check against the sources it names)"]
        lines += ["", f"===== FILE: {ticker}/what's new =====", ev_text.rstrip(), f"===== END: {ticker}/what's new ====="]
    conn_text = ""
    if agent in CONNECTION_AGENTS and as_of is None:
        try:
            import connections
            res = connections.latest(pod)
            if res and ticker and not spec.desk:
                res = dict(res, found=[x for x in res["found"] if ticker in x["path"]])
            conn_text = connections.markdown(res, limit=12) if res and res["found"] else ""
        except Exception:
            conn_text = ""
    if agent == "A17" and as_of is None:   # the theme writer may only chart what the pod has on file
        try:
            import theme_pieces
            ser = theme_pieces.series_markdown(pod)
        except Exception:
            ser = ""
        if ser:
            lines += ["- series you may chart (refs for your Chart: lines; the app draws them from data on file)"]
            lines += ["", "===== FILE: series you may chart =====", ser.rstrip(), "===== END: series you may chart ====="]
    if conn_text:
        lines += ["- connections (links between your themes, map and filings: leads to look at, NEVER a source)"]
        lines += ["", "===== FILE: connections =====", conn_text.rstrip(), "===== END: connections ====="]
    if memo_text:
        lines += [f"- {ticker}/desk memory (what the other helpers have said: leads to check, NEVER a source)"]
        lines += ["", f"===== FILE: {ticker}/desk memory =====", memo_text.rstrip(), f"===== END: {ticker}/desk memory ====="]
    if pack_text:
        lines += [f"- {pack_label} (sector briefing: background for your questions, never a cited fact)"]
        lines += ["", f"===== FILE: {pack_label} =====", pack_text.rstrip(), f"===== END: {pack_label} ====="]
    seen_text: dict[str, str] = {}
    for label, p in files:
        text = _read(p, as_of, CSV_WINDOW_DAYS.get(agent), focus=focus).rstrip()
        if p.name == "fact_base.md":   # each source once (the Source column): about a third smaller
            import fact_table
            text = fact_table.compact(text)
        key = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
        if key in seen_text and len(text) > 40 and not text.startswith("(could not read"):   # the same filing filed twice: include it once
            text = f"(same text as {seen_text[key]}: not repeated)"
        else:
            seen_text.setdefault(key, label)
        lines += ["", f"===== FILE: {label} =====", text, f"===== END: {label} ====="]
    lines = with_index(lines)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    msg = f"{agent} {spec.name}: {len(files)} file(s) bundled into {out}"
    if plan is not None and agent == "A4":
        msg += f" ({len(plan['left_out'])} left out)"
    elif plan is not None:
        msg += f" ({plan['new']} new raw file(s); {len(plan['left_out'])} left out)"
    if not files:
        msg += " (WARNING: nothing to read)"
    return True, msg, out


FILE_MARK = re.compile(r"^===== FILE: (.+) =====$")
SECTION = re.compile(r"^\s*(?:#{1,4}\s+.{3,80}|PART [IVX]+\b.{0,60}|Item \d{1,2}[A-C]?\.\s?.{0,70}|"
                     r"(?:CONDENSED )?CONSOLIDATED (?:STATEMENTS? OF \w[\w ,']{3,50}|BALANCE SHEETS?)|"
                     r"(?:Results of Operations|Liquidity and Capital Resources|Risk Factors|Prepared Remarks|"
                     r"Questions? and Answers?|Question-and-Answer Session|Guidance|Outlook)\b.{0,40})\s*$")
INDEX_PER_FILE = 14
INDEX_MAX = 160


def with_index(lines: list[str]) -> list[str]:
    """Put a table of contents near the top: the line where each file starts, and inside each file the line of
    each part, item, statement or call section. Helpers read the part they need with one ranged read instead of
    searching the whole bundle over and over (searches were most of a fact-builder run's turns)."""
    lines = "\n".join(lines).split("\n")   # some entries hold a whole file
    try:
        at = lines.index("## Deliberately left out")
    except ValueError:
        return lines
    entries: list[tuple[int, str, int]] = []   # (line index, text, depth)
    current, n_in = None, 0
    for i, ln in enumerate(lines):
        m = FILE_MARK.match(ln)
        if m:
            current, n_in = m.group(1), 0
            entries.append((i, m.group(1), 0))
            continue
        if current is None or ln.startswith("===== END:") or n_in >= INDEX_PER_FILE:
            continue
        if len(ln) <= 110 and SECTION.match(ln):
            entries.append((i, ln.strip().lstrip("#").strip(), 1))
            n_in += 1
    if not entries:
        return lines
    entries = entries[:INDEX_MAX]
    head = ["## Where things are in this file", "",
            "Line numbers in this file. Read a part with one ranged read (offset = the line number) instead of "
            "searching the whole file again.", ""]
    size = len(head) + len(entries) + 1
    body = [("- " if d == 0 else "  - ") + f"line {i + 1 + size}: {t}" for i, t, d in entries]
    return lines[:at] + head + body + [""] + lines[at:]


def render_list() -> str:
    lines = ["| Agent | Gate | Reads | Never sees | Writes |", "|---|---|---|---|---|"]
    for k, s in SPECS.items():
        gate = s.step or ("closed call" if k == "A8" else "none (desk)")
        reads = ", ".join(s.reads + s.pod_reads)
        lines.append(f"| {k} {s.name} | {gate} | {reads} | {'; '.join(s.never)} | {s.writes} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("agent", nargs="?")
    ap.add_argument("name_dir", nargs="?")
    ap.add_argument("--as-of", help="YYYY-MM-DD: only what was known on that date")
    ap.add_argument("--also", action="append", default=[], help="A2 only: another name's folder (customer/supplier)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--full", action="store_true", help="A2 only: rebuild from every kept raw file, ignoring the earlier fact base")
    a = ap.parse_args(argv)
    if a.list or not a.agent:
        print(render_list())
        return 0
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else None
    ok, msg, _ = build(a.agent, Path(a.name_dir) if a.name_dir else None, POD, as_of, [Path(x) for x in a.also],
                       full=a.full)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
