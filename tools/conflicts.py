"""Numbers that disagree: a mechanical check across the helpers' drafts, the approved report and your calendar.
Plain Python, no AI. It only flags; it never changes a file (your calendar is yours to fix).

The test drive found three kinds of slip that nobody caught:
    1. the same number told two ways: lock-up slices of 6% in one run of the bear panel and 1.8% in the next
    2. a date that disagrees with your calendar: the prospectus gives 2 Feb for a lock-up release, the calendar
       says 26 Feb
    3. a number read backwards: a NEGATIVE implied borrow cost described as "costly to borrow"

What it compares (for one company):
    every helper's latest draft, the version it replaced (agents/history/), approved report sections, and the
    rows of desk/calendar.csv for the company.

How "the same thing" is matched, step by step:
    a. each sentence keeps its content words (4+ letters, common words dropped) and its numbers by kind
       (percentages, dates)
    b. two sentences from DIFFERENT places that share at least 3 content words, and at least a third of all
       their words, are about the same thing
    c. if they both give percentages and none of one sentence's percentages is within 5% of the other's,
       it is flagged
    d. a date in the calendar for an event (lock-up, index inclusion) that no helper's date for the same kind
       of event matches, while one of theirs falls within 60 days, is flagged
Weakest link: matching by shared words can pair two sentences about different things, and miss a pair written
in different words. Read each flag as "look at these two lines", not as proof that one is wrong.

Usage:
    python3 tools/conflicts.py names/ANT
"""
from __future__ import annotations

import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drafts  # noqa: E402

POD = Path(__file__).resolve().parent.parent
STOP = set("""about above after again against along also among another because been before being below between both
could does doing down during each either every from further have having here into itself just more most much must
only other ours over same should since some such than that their theirs them then there these they this those
through under until upon very were what when where which while whom will with within without would your yours
company shares share stock year years quarter quarters percent per cent total first last next says said draft
weakest link reasoning step steps based roughly about around""".split())
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"], 1)}
EVENTS = {"lock-up": ("lock-up", "lockup", "lock up", "unlock", "lock-ups"),
          "index inclusion": ("index inclusion", "nasdaq-100", "nasdaq 100", "s&p 500 inclusion", "added to the index")}
_TAG = re.compile(r"\[(?:src|calc|tracker|macro|mark|skip|mine):?[^\]]*\]", re.I)
_PCT = re.compile(r"(?<![\w.])([-−]?\d+(?:\.\d+)?)\s*%")
_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(20\d\d))?",
                  re.I)
_MDY = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?\b",
                  re.I)
COSTLY = re.compile(r"(?i)costly|expensive|high borrow|hard to borrow|hard-to-borrow|tight|crowded|squeez")


def words(s: str) -> set[str]:
    s = _TAG.sub(" ", s.lower())
    return {w for w in re.findall(r"[a-z][a-z\-]{3,}", s) if w not in STOP}


def pcts(s: str) -> list[float]:
    return [float(x.replace("−", "-")) for x in _PCT.findall(_TAG.sub(" ", s))]


def dates(s: str, near: dt.date) -> list[dt.date]:
    """Every date in a sentence; a date without a year gets the year that puts it closest to `near`."""
    out = []
    s = _TAG.sub(" ", s)

    def mk(y, m, d):
        try:
            if y:
                return dt.date(int(y), m, int(d))
            cands = [dt.date(near.year + k, m, int(d)) for k in (-1, 0, 1)]
            return min(cands, key=lambda x: abs((x - near).days))
        except ValueError:
            return None
    for y, m, d in _ISO.findall(s):
        x = mk(y, int(m), d)
        if x:
            out.append(x)
    for d, mon, y in _DMY.findall(s):
        x = mk(y, MONTHS[mon[:3].lower()], d)
        if x:
            out.append(x)
    for mon, d, y in _MDY.findall(s):
        x = mk(y, MONTHS[mon[:3].lower()], d)
        if x:
            out.append(x)
    return sorted(set(out))


def sentences(text: str) -> list[str]:
    out = []
    for ln in drafts.deplumb(text).splitlines():
        s = ln.strip().lstrip("-*>").strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("|"):
            s = " · ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
            if not s.strip(" ·-:"):
                continue
            out.append(s)
            continue
        out += [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s) if x.strip()]
    return out


def sources(name_dir: Path, pod: Path) -> list[tuple[str, str]]:
    """(label, text) for everything compared."""
    out = []
    for p in drafts.agent_files(name_dir):
        who = drafts.AGENT_NAME[drafts.OUTPUT_AGENT[p.name]]
        out.append((f"the {who.lower()}'s latest draft", p.read_text(encoding="utf-8", errors="replace")))
        hist = drafts.history(name_dir, p.name)
        if hist:
            out.append((f"the {who.lower()}'s run of {drafts.history_when(hist[0])}",
                        hist[0].read_text(encoding="utf-8", errors="replace")))
    rep = name_dir / "report"
    for p in sorted(rep.glob("*.md")) if rep.exists() else []:
        if p.stem in drafts.SECTION:
            out.append((f"the approved report ({drafts.SECTION[p.stem]['title']})",
                        re.sub(r"<!-- telesto-report .*? -->\n?", "", p.read_text(encoding="utf-8", errors="replace"))))
    return out


def calendar_rows(pod: Path, t: str) -> list[tuple[dt.date, str]]:
    p = pod / "desk" / "calendar.csv"
    if not p.exists():
        return []
    out = []
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r.get("ticker") or "").strip().upper() != t:
                continue
            try:
                out.append((dt.date.fromisoformat((r.get("date") or "")[:10]),
                            f"{r.get('event', '')} {r.get('what_it_tests', '')}"))
            except ValueError:
                continue
    return out


def _short(s: str, n: int = 150) -> str:
    s = " ".join(_TAG.sub("", s).split())
    return s if len(s) <= n else s[:n - 3] + "..."


def find(name_dir: Path, pod: Path = POD, as_of: dt.date | None = None, limit: int = 8) -> list[dict]:
    """[{kind, say, a, b}] most telling first. kind: number | date | sign."""
    as_of = as_of or dt.date.today()
    t = name_dir.name.upper()
    srcs = sources(name_dir, pod)
    sents = [(lbl, s, words(s), pcts(s)) for lbl, text in srcs for s in sentences(text)]
    found: list[tuple[float, dict]] = []

    # 1. the same thing, different percentages, in two places
    seen = set()
    withp = [x for x in sents if x[3] and len(x[2]) >= 3]
    for i, (la, sa, wa, pa) in enumerate(withp):
        for lb, sb, wb, pb in withp[i + 1:]:
            if la == lb:
                continue
            shared = wa & wb
            if len(shared) < 3:
                continue
            jac = len(shared) / len(wa | wb)
            if jac < 0.34:
                continue
            if any(abs(x - y) <= max(0.05 * max(abs(x), abs(y)), 0.05) for x in pa for y in pb):
                continue
            key = (min(sa, sb), max(sa, sb))
            if key in seen:
                continue
            seen.add(key)
            say = (f"{', '.join(f'{x:g}%' for x in pa)} in {la} (\"{_short(sa)}\") but "
                   f"{', '.join(f'{x:g}%' for x in pb)} in {lb} (\"{_short(sb)}\"). Same topic "
                   f"({', '.join(sorted(shared)[:4])}); check which one the filing supports.")
            found.append((jac + 1, {"kind": "number", "say": say, "a": la, "b": lb}))

    # 2. a calendar date that no helper's date for the same kind of event matches
    for day, ev in calendar_rows(pod, t):
        low = ev.lower()
        for kind, keys in EVENTS.items():
            if not any(k in low for k in keys):
                continue
            theirs = []
            for lbl, s, _, _ in sents:
                if any(k in s.lower() for k in keys):
                    theirs += [(d, lbl) for d in dates(s, day)]
            if not theirs or any(d == day for d, _ in theirs):
                continue
            near = sorted({(d, lbl) for d, lbl in theirs if abs((d - day).days) <= 60})
            if not near:
                continue
            by = {}
            for d, lbl in near:
                by.setdefault(lbl, []).append(d)
            told = "; ".join(f"{lbl} gives {', '.join(f'{d.day} {d:%b}' for d in ds)}" for lbl, ds in by.items())
            say = (f"Your calendar has {t} {kind} on {day.day} {day:%b %Y} (desk/calendar.csv, \"{_short(ev, 80)}\"), "
                   f"but {told}. Check the prospectus; the calendar is yours to change.")
            found.append((3.0, {"kind": "date", "say": say, "a": "your calendar", "b": next(iter(by))}))

    # 3. a negative borrow cost described as costly
    for lbl, s, _, p in sents:
        if "borrow" in s.lower() and any(x < 0 for x in p) and COSTLY.search(s):
            say = (f"{lbl} reads a NEGATIVE borrow cost as costly or tight (\"{_short(s)}\"). A negative implied "
                   "borrow means easy to borrow: the options show no cost at all.")
            found.append((2.5, {"kind": "sign", "say": say, "a": lbl, "b": ""}))

    found.sort(key=lambda x: -x[0])
    return [x[1] for x in found[:limit]]


def html_block(cs: list[dict]) -> str:
    import html
    if not cs:
        return ""
    items = "".join(f"<li>{html.escape(c['say'])}</li>" for c in cs)
    return (f"<details class='banner conflicts'><summary><b>{len(cs)} number{'s' if len(cs) != 1 else ''} that "
            f"disagree</b> across the drafts, the report and your calendar. Look before you rely on them.</summary>"
            f"<ol>{items}</ol><p class='small muted'>Found mechanically by matching sentences on the same topic. "
            "Weakest link: shared words can pair two different things, so read each as 'compare these two lines'. "
            "Nothing was changed.</p></details>")


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return 1
    cs = find(Path(argv[0]))
    if not cs:
        print("No numbers that disagree.")
    for i, c in enumerate(cs, 1):
        print(f"{i}. [{c['kind']}] {c['say']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
