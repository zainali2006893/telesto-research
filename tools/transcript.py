"""Transcript tools (part of the Packet builder). No AI: fixed text rules only.

split    Splits an earnings call into prepared remarks and Q&A, turn by turn, by speaker.
         In Q&A, each turn is tagged as a question (analyst) or an answer (management).
         Writes a CSV: section, turn, speaker, role, kind, words, text.

compare  Compares two or more calls (oldest first) and shows:
           * how often each of YOUR terms was mentioned in each call (terms file, one per line),
             and which ones appeared or vanished
           * two-word phrases said 3+ times in the newest call but never in the one before, and the reverse
         This flags KPIs that appeared or quietly vanished. Judging WHY is your (or A4's) job.

Speaker lines it understands (one speaker per turn):
    Jane Example, CEO: text...            (name, optional role, colon)
    Jane Example -- Chief Executive Officer  (on its own line, text below)
    Jane Example                          (a short name-only line, then an optional role line, text below)
    Operator
The Q&A starts at a line like "Question-and-Answer Session", "Questions and Answers" or "Q&A".
Exports differ: run `split` on your first real Bloomberg or Capital IQ transcript and check the
speaker list it prints. If it looks wrong, that format needs a rule added.

Usage:
    python tools/transcript.py split names/CBRS/raw/2026-11-04/CBRS_TRANSCRIPT_CALL_2026Q3__x.txt
    python tools/transcript.py split FILE --out names/CBRS/packet/2026Q3_turns.csv
    python tools/transcript.py compare Q2.txt Q3.txt --terms names/CBRS/kpi_terms.txt
"""
from __future__ import annotations

import argparse
import collections
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawtext import read_text  # noqa: E402

QA_START = re.compile(r"(?i)^\s*(question[- ]and[- ]answer(?: session)?|questions? (?:and|&) answers?|q\s*&\s*a(?: session)?)\s*:?\s*$")
PREPARED_START = re.compile(r"(?i)^\s*(presentation|prepared remarks|management discussion section)\s*:?\s*$")
NAME = r"[A-Z][A-Za-z.'’-]+(?: [A-Z][A-Za-z.'’-]+| [A-Z]\.){0,4}"
INLINE = re.compile(r"^(?P<name>" + NAME + r"|Operator|Unidentified (?:Analyst|Participant))"
                    r"(?:\s*(?:,|--|-|–|—|\()\s*(?P<role>[^:]{2,100}?)\)?)?\s*:\s*(?P<text>.*)$")
DASH_LINE = re.compile(r"^(?P<name>" + NAME + r")\s*(?:--|–|—)\s*(?P<role>.{2,100})$")
NAME_ONLY = re.compile(r"^(?P<name>" + NAME + r"|Operator)$")
ROLE_WORDS = re.compile(r"(?i)\b(ceo|cfo|coo|cto|chief|officer|president|director|chair(?:man|woman)?|founder|"
                        r"vice|vp|head|treasurer|investor relations|ir\b|analyst|research|securities|capital|"
                        r"partners|bank|llc|inc\b|& co|division|management|executive|controller)")
ANALYST_WORDS = re.compile(r"(?i)\b(analyst|research|securities|capital|partners|bank|llc|& co|"
                           r"morgan|goldman|jpmorgan|citi|barclays|ubs|jefferies|bernstein|evercore|cowen|"
                           r"piper|needham|mizuho|wells fargo|rbc|bofa|merrill|deutsche|hsbc|nomura|macquarie)\b")
NOT_NAMES = {"Presentation", "Operator Instructions", "Disclaimer", "Contents", "Participants",
             "Company Participants", "Other Participants", "Corporate Participants", "Conference Call Participants"}
STOP = set("""a an the and or but of to in on at for with by from as is are was were be been being it its this that
these those we our you your they their i he she them us not no so if than then there here what which who whom how
why when where will would can could should may might do does did have has had just also very really more most
about into over under up down out new year quarter quarters think going know see well thank thanks question yes
okay ok right lot kind sort bit get got look looking one two first next last get going said say just like""".split())


@dataclass
class Turn:
    section: str
    speaker: str
    role: str
    text: str
    kind: str = ""

    @property
    def words(self) -> int:
        return len(self.text.split())


def split(text: str) -> list[Turn]:
    turns: list[Turn] = []
    section = "prepared"
    current: Turn | None = None
    pending_role_for: Turn | None = None
    lines = [ln.strip() for ln in text.replace("\r", "").split("\n")]

    def start(name: str, role: str, first_text: str = "") -> Turn:
        t = Turn(section, name.strip(), role.strip(), first_text.strip())
        turns.append(t)
        return t

    for i, line in enumerate(lines):
        if not line:
            continue
        if QA_START.match(line):
            section, current, pending_role_for = "qa", None, None
            continue
        if PREPARED_START.match(line) or line in NOT_NAMES:
            current, pending_role_for = None, None
            continue
        if pending_role_for is not None:
            pending_role_for.role = line
            pending_role_for = None
            continue
        m = INLINE.match(line)
        if m and (m.group("role") is None or ROLE_WORDS.search(m.group("role")) or len(m.group("name").split()) >= 2
                  or m.group("name").startswith(("Operator", "Unidentified"))):
            current = start(m.group("name"), m.group("role") or "", m.group("text"))
            pending_role_for = None
            continue
        m = DASH_LINE.match(line)
        if m:
            current = start(m.group("name"), m.group("role"))
            pending_role_for = None
            continue
        m = NAME_ONLY.match(line)
        nxt = next((ln for ln in lines[i + 1:] if ln), "")
        if m and (len(line.split()) >= 2 or line == "Operator") and len(line) <= 60 and line not in NOT_NAMES:
            current = start(m.group("name"), "")
            pending_role_for = current if line != "Operator" and ROLE_WORDS.search(nxt) and len(nxt) <= 100 else None
            continue
        if current is None:
            continue  # cover page text before the first speaker
        current.text = (current.text + " " + line).strip()

    # Tag Q&A turns as question (analyst) or answer (management).
    management = {t.speaker for t in turns if t.section == "prepared" and t.speaker != "Operator"}
    for t in turns:
        if t.speaker == "Operator":
            t.kind = "operator"
        elif t.section == "prepared":
            t.kind = "remarks"
        elif t.speaker in management or (t.role and not ANALYST_WORDS.search(t.role) and ROLE_WORDS.search(t.role)):
            t.kind = "answer"
        else:
            t.kind = "question"
    return [t for t in turns if t.text or t.speaker == "Operator"]


def write_csv(turns: list[Turn], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["section", "turn", "speaker", "role", "kind", "words", "text"])
        for n, t in enumerate(turns, start=1):
            w.writerow([t.section, n, t.speaker, t.role, t.kind, t.words, t.text])


def summary(turns: list[Turn]) -> str:
    by = collections.OrderedDict()
    for t in turns:
        s = by.setdefault(t.speaker, {"role": t.role, "turns": 0, "words": 0, "kinds": collections.Counter()})
        s["turns"] += 1
        s["words"] += t.words
        s["kinds"][t.kind] += 1
        s["role"] = s["role"] or t.role
    q = sum(1 for t in turns if t.kind == "question")
    lines = [f"{len(turns)} turns: {sum(1 for t in turns if t.section == 'prepared')} in prepared remarks,"
             f" {sum(1 for t in turns if t.section == 'qa')} in Q&A ({q} analyst questions).", "",
             "| Speaker | Role | Turns | Words | Kind |", "|---|---|---|---|---|"]
    for name, s in by.items():
        lines.append(f"| {name} | {s['role']} | {s['turns']} | {s['words']} | "
                     + ", ".join(f"{k} {v}" for k, v in s["kinds"].items()) + " |")
    return "\n".join(lines)


def spoken(text: str) -> str:
    """Only what people said: drops speaker names, roles and cover-page text."""
    turns = split(text)
    return "\n".join(t.text for t in turns) if turns else text


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z][a-z0-9'-]*", text.lower())


def phrases(text: str) -> collections.Counter:
    w = _words(text)
    return collections.Counter(f"{a} {b}" for a, b in zip(w, w[1:]) if a not in STOP and b not in STOP
                               and len(a) > 2 and len(b) > 2)


def term_count(text: str, term: str) -> int:
    return len(re.findall(r"(?i)(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", text))


def compare(texts: list[tuple[str, str]], terms: list[str], min_count: int = 3) -> str:
    """texts: [(label, full text)] oldest first."""
    labels = [lab for lab, _ in texts]
    lines = [f"# Call comparison: {' -> '.join(labels)}", ""]
    if terms:
        lines += ["## Your terms (mentions per call)", "",
                  "| Term | " + " | ".join(labels) + " | Change |", "|---" * (len(labels) + 2) + "|"]
        for term in terms:
            counts = [term_count(t, term) for _, t in texts]
            prev, last = (counts[-2] if len(counts) > 1 else 0), counts[-1]
            flag = "NEW" if prev == 0 and last > 0 else "VANISHED" if prev > 0 and last == 0 else ""
            lines.append(f"| {term} | " + " | ".join(map(str, counts)) + f" | {flag} |")
    if len(texts) >= 2:
        old, new = phrases(texts[-2][1]), phrases(texts[-1][1])
        appeared = sorted(((c, p) for p, c in new.items() if c >= min_count and old[p] == 0), reverse=True)
        vanished = sorted(((c, p) for p, c in old.items() if c >= min_count and new[p] == 0), reverse=True)
        lines += ["", f"## Phrases said {min_count}+ times in {labels[-1]} but never in {labels[-2]}", ""]
        lines += [f"- {p} ({c})" for c, p in appeared[:30]] or ["- none"]
        lines += ["", f"## Phrases said {min_count}+ times in {labels[-2]} but never in {labels[-1]}", ""]
        lines += [f"- {p} ({c})" for c, p in vanished[:30]] or ["- none"]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split")
    s.add_argument("file")
    s.add_argument("--out", help="CSV to write (default: print a summary only)")
    c = sub.add_parser("compare")
    c.add_argument("files", nargs="+", help="two or more transcripts, oldest first")
    c.add_argument("--terms", help="text file, one term per line (e.g. 'gross margin', 'backlog')")
    c.add_argument("--min-count", type=int, default=3)
    c.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd == "split":
        turns = split(read_text(a.file))
        print(summary(turns))
        if a.out:
            write_csv(turns, Path(a.out))
            print(f"\nSaved: {a.out}")
        return 0
    terms = []
    if a.terms:
        terms = [ln.strip() for ln in Path(a.terms).read_text(encoding="utf-8").splitlines()
                 if ln.strip() and not ln.startswith("#")]
    text = compare([(Path(f).stem, spoken(read_text(f))) for f in a.files], terms, a.min_count)
    print(text)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
