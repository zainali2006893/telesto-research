"""Filer: labels each file you drop in inbox/, dates it, and stores it in the right raw folder.

No AI. It reads the file name and the start of the file and applies fixed rules:
    ticker  a ticker or company name from watchlist.csv (must match exactly one name)
    source  SEC, TRANSCRIPT, BBG (Bloomberg), CIQ (Capital IQ), RELEASE, XLOG
    type    e.g. 10Q, 10K, 8K, EX99 (press release), S1, FORM4, FORM144, 424B, 13G, EE, ANR, HDS, OMON, SPLC, SI, CALL, LETTER, SLIDES
    period  e.g. 2026Q3 or FY2026 from the name, or the SEC "period ended" date (2026-09-30)

It then moves the file to  names/TICKER/raw/<today>/TICKER_SOURCE_TYPE[_PERIOD]__<original name>
and locks it with raw_guard. Anything it can't identify stays in inbox/ with the reason printed.
Every filed file is recorded in filer_log.csv.

Usage:
    python tools/filer.py              # file everything in inbox/
    python tools/filer.py --dry-run    # show what it would do, move nothing
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import raw_guard  # noqa: E402
from rawtext import UnreadableFile, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent
SNIFF_CHARS = 5000

# Order matters: the first match wins ("EX-99" before "8-K", so a press-release exhibit is labelled EX99;
# "NT 10-Q" before "10-Q", so a late-filing notice isn't taken for the report itself).
SEC_FORMS = [("EX-99", "EX99"), ("NT 10-Q", "NT10Q"), ("NT 10-K", "NT10K"),
             ("10-Q", "10Q"), ("10-K", "10K"), ("8-K", "8K"), ("S-1", "S1"), ("S-8", "S8"), ("20-F", "20F"),
             ("6-K", "6K"), ("DEF 14A", "PROXY"), ("13F", "13F"), ("SC 13D", "13D"), ("SC 13G", "13G"),
             ("SCHEDULE 13D", "13D"), ("SCHEDULE 13G", "13G")]
BBG_CODES = ["EE", "ANR", "HDS", "OMON", "SPLC", "SI", "FA", "DES", "RV", "WACC"]


@dataclass
class Label:
    ticker: str | None = None
    source: str | None = None
    type: str | None = None
    period: str | None = None
    problem: str | None = None

    def tail(self, original: str) -> str:
        """The part of the original name kept after "__". The Collector's names repeat the ticker, form and
        period that the label already holds ("RDDT SEC FORM 4 period ... filed 2026-11-05 ACC.xml"), so only
        "filed_2026-11-05_ACC.xml" is kept. Any other file keeps its whole original name."""
        m = re.match(rf"{re.escape(self.ticker or '')} SEC .* (filed \d{{4}}-\d{{2}}-\d{{2}} .+)$", original)
        return m.group(1).replace(" ", "_") if m else original

    def filename(self, original: str) -> str:
        parts = [self.ticker, self.source, self.type] + ([self.period] if self.period else [])
        return "_".join(parts) + "__" + self.tail(original)


def load_watchlist(path: Path) -> dict[str, list[str]]:
    """ticker -> list of names to look for (ticker itself, company name, aliases separated by ;)."""
    out = {}
    if not path.exists():
        return out
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            t = (row.get("ticker") or "").strip().upper()
            if not t:
                continue
            names = [row.get("company", "")] + (row.get("aliases") or "").split(";")
            out[t] = [n.strip() for n in names if n.strip()]
    return out


def _tokens(name: str) -> set[str]:
    return {t for t in re.split(r"[^A-Za-z0-9]+", name.upper()) if t}


def find_ticker(fname: str, head: str, watch: dict[str, list[str]]) -> tuple[str | None, str | None]:
    toks = _tokens(Path(fname).stem)
    in_name = {t for t in watch if t in toks}
    in_name |= {t for t, names in watch.items()
                if any(re.search(r"(?i)(?<![a-z])" + re.escape(n) + r"(?![a-z])", fname) for n in names)}
    if len(in_name) == 1:
        return in_name.pop(), None
    if len(in_name) > 1:
        return None, f"file name matches more than one name: {', '.join(sorted(in_name))}"
    in_text = {t for t, names in watch.items()
               if any(re.search(r"(?i)\b" + re.escape(n) + r"\b", head) for n in names)
               or re.search(r"\((?:NASDAQ|NYSE|Ticker)?:?\s*" + re.escape(t) + r"\)", head)
               or re.search(r"\b" + re.escape(t) + r"\s+(?:US|UW|UN|UQ|UR)\s+Equity\b", head)}   # Bloomberg header
    if len(in_text) == 1:
        return in_text.pop(), None
    if len(in_text) > 1:
        return None, f"file text mentions more than one name: {', '.join(sorted(in_text))}; put the ticker in the file name"
    return None, "no watchlist ticker or company name found (add it to watchlist.csv, or put the ticker in the file name)"


def _name_codes(fname: str) -> set[str]:
    """File-name tokens, plus each token joined to the next one or two ('10','Q' -> '10Q')."""
    toks = [t for t in re.split(r"[^A-Za-z0-9]+", Path(fname).stem.upper()) if t]
    out = set(toks)
    for i in range(len(toks)):
        out.add("".join(toks[i:i + 2]))
        out.add("".join(toks[i:i + 3]))
    return out


def _from_name(fname: str) -> tuple[str, str] | None:
    lname = fname.lower().replace("_", " ").replace("-", " ")
    compact = re.sub(r"[^a-z0-9]", "", fname.lower())
    codes = _name_codes(fname)
    if "transcript" in compact or "earningscall" in compact:
        return "TRANSCRIPT", "CALL"
    if "bbg" in compact or "bloomberg" in compact:
        return "BBG", next((c for c in BBG_CODES if c in _tokens(fname)), "EXPORT")
    if "capiq" in compact or "capitaliq" in compact or "CIQ" in _tokens(fname):
        return "CIQ", "EXPORT"
    if "xlog" in compact:
        return "XLOG", "LOG"
    for form, code in SEC_FORMS:
        if re.sub(r"[^A-Z0-9]", "", form.upper()) in codes:
            return "SEC", code
    if "FORM4" in codes:
        return "SEC", "FORM4"
    if "FORM144" in codes:
        return "SEC", "FORM144"
    if any(re.fullmatch(r"424B\d", c) for c in codes):
        return "SEC", "424B"
    for word, code in [("shareholder letter", "LETTER"), ("letter to shareholders", "LETTER"),
                       ("presentation", "SLIDES"), ("slides", "SLIDES"), ("press release", "PR")]:
        if word in lname:
            return "RELEASE", code
    return None


def _from_text(head: str) -> tuple[str, str] | None:
    lhead = head.lower()
    hits = []  # (position in text, source, type): the earliest mention wins
    for form, code in SEC_FORMS + [("4", "FORM4"), ("144", "FORM144")]:
        m = re.search(r"\bform\s+" + re.escape(form.lower()) + r"(?![a-z0-9-])", lhead)
        if m:
            hits.append((m.start(), "SEC", code))
    for word, src, code in [("earnings call", "TRANSCRIPT", "CALL"), ("conference call", "TRANSCRIPT", "CALL"),
                            ("bloomberg", "BBG", "EXPORT"), ("capital iq", "CIQ", "EXPORT"),
                            ("shareholder letter", "RELEASE", "LETTER"), ("press release", "RELEASE", "PR")]:
        i = lhead.find(word)
        if i >= 0:
            hits.append((i, src, code))
    return min(hits)[1:] if hits else None


def find_source(fname: str, head: str) -> tuple[str | None, str | None]:
    """File name first (you named it on purpose), then the earliest clue in the text."""
    found = _from_name(fname) or _from_text(head)
    if found:
        return found
    return None, "can't tell the source (SEC, transcript, Bloomberg, Capital IQ, company release or X log)"


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], start=1)}


def find_period(fname: str, head: str) -> str | None:
    """A quarter label like 2026Q3 / FY2026, or an SEC 'period ended' date like 2026-09-30."""
    m = re.search(r"(?i)period (20\d\d-\d\d-\d\d)", fname)  # names written by the Collector
    if m:
        return m.group(1)
    m = re.search(r"(?i)(?:period|year|quarter) ended\s+([a-z]+)\s+(\d{1,2}),\s+(20\d\d)", head)
    if m and m.group(1).lower() in MONTHS and not re.search(r"(?i)Q[1-4]|FY", fname):
        return f"{m.group(3)}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    for text in (fname, head):
        m = re.search(r"(?i)(?<![A-Za-z0-9])(20\d\d)\s*[-_ ]?\s*Q([1-4])(?![A-Za-z0-9])", text)
        if m:
            return f"{m.group(1)}Q{m.group(2)}"
        m = re.search(r"(?i)(?<![A-Za-z0-9])Q([1-4])\s*[-_ ']?\s*(20\d\d|\d\d)(?![A-Za-z0-9])", text)
        if m:
            y = m.group(2)
            return f"{'20' + y if len(y) == 2 else y}Q{m.group(1)}"
        m = re.search(r"(?i)(?<![A-Za-z0-9])FY\s*[-_ ']?\s*(20\d\d|\d\d)(?![A-Za-z0-9])", text)
        if m:
            y = m.group(1)
            return f"FY{'20' + y if len(y) == 2 else y}"
    return None


def label(path: Path, watch: dict[str, list[str]]) -> Label:
    try:
        head = read_text(path)[:SNIFF_CHARS]
    except UnreadableFile:
        head = ""  # still try from the file name
    except Exception as e:  # a corrupt file
        return Label(problem=f"couldn't open the file ({e.__class__.__name__})")
    lab = Label()
    lab.ticker, prob_t = find_ticker(path.name, head, watch)
    lab.source, prob_s = find_source(path.name, head)
    lab.type = prob_s if lab.source else None
    lab.problem = prob_t or (None if lab.source else prob_s)
    lab.period = find_period(path.name, head)
    return lab


DROP = {"bloomberg": "BBG", "capiq": "CIQ"}     # inbox/bloomberg/ and inbox/capiq/: the drop folders
ESTIMATE = re.compile(r"(?i)consensus|estimate|\bBEst\b|\bEE\b|broker est|street est")


def drop_label(path: Path, source: str, watch: dict[str, list[str]]) -> Label:
    """A file in a drop folder is a Bloomberg or Capital IQ export whatever its name says. Consensus models are
    labelled so the Valuation table and the estimate trend find them (BBG_EE, CIQ_EST)."""
    lab = label(path, watch)
    if lab.ticker is None:
        return lab
    lab.source, lab.problem = source, None
    try:
        head = read_text(path)[:SNIFF_CHARS]
    except Exception:
        head = ""
    if ESTIMATE.search(path.name) or ESTIMATE.search(head):
        lab.type = "EE" if source == "BBG" else "EST"
    elif lab.type is None or lab.source != source:
        lab.type = next((c for c in BBG_CODES if c in _tokens(path.name)), "EXPORT") if source == "BBG" else "EXPORT"
    return lab


def inbox_files(pod: Path) -> list[tuple[Path, str | None]]:
    """(file, drop-folder source or None): loose files in inbox/ plus anything in inbox/bloomberg/ and inbox/capiq/."""
    inbox = pod / "inbox"
    out = [(x, None) for x in sorted(inbox.glob("*")) if x.is_file() and not x.name.startswith(".")]
    for sub, src in DROP.items():
        out += [(x, src) for x in sorted((inbox / sub).glob("*")) if x.is_file() and not x.name.startswith(".")]
    return out


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def file_inbox(pod: Path, day: dt.date | None = None, dry_run: bool = False) -> tuple[list, list]:
    day = day or dt.date.today()
    watch = load_watchlist(pod / "watchlist.csv")
    filed, rejected = [], []
    if not watch:
        return [], [("(all)", "watchlist.csv is missing or empty")]
    for p, drop in inbox_files(pod):
        lab = drop_label(p, drop, watch) if drop else label(p, watch)
        if lab.problem:
            rejected.append((p.name, lab.problem))
            continue
        name_dir = pod / "names" / lab.ticker
        if not name_dir.exists():
            rejected.append((p.name, f"names/{lab.ticker}/ doesn't exist yet; run: python3 tools/new_name.py {lab.ticker}"))
            continue
        dest = name_dir / "raw" / day.isoformat() / lab.filename(p.name)
        existing = [q for q in (name_dir / "raw").rglob("*") if q.is_file() and (q.name.endswith("__" + p.name) or q.name.endswith("__" + lab.tail(p.name)))]
        if any(_sha(q) == _sha(p) for q in existing):
            rejected.append((p.name, "an identical file is already filed for this name; delete it from inbox/"))
            continue
        if dest.exists():
            rejected.append((p.name, f"a different file with this name was already filed today: {dest.name}"))
            continue
        filed.append((p.name, dest.relative_to(pod).as_posix(), lab))
        if dry_run:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(dest))
        log = pod / "filer_log.csv"
        new = not log.exists()
        with open(log, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["filed_on", "original", "stored_as", "ticker", "source", "type", "period"])
            w.writerow([day.isoformat(), p.name, dest.relative_to(pod).as_posix(),
                        lab.ticker, lab.source, lab.type, lab.period or ""])
    if not dry_run:
        for t in sorted({lab.ticker for _, _, lab in filed}):
            raw_guard.lock(pod / "names" / t)
    return filed, rejected


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--date", help="arrival date to file under (default today)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    (pod / "inbox").mkdir(exist_ok=True)
    day = dt.date.fromisoformat(a.date) if a.date else None
    filed, rejected = file_inbox(pod, day, a.dry_run)
    verb = "Would file" if a.dry_run else "Filed"
    print(f"{verb} {len(filed)} file(s).")
    for orig, dest, lab in filed:
        print(f"  {orig}  ->  {dest}")
    if rejected:
        print(f"Left {len(rejected)} file(s) in inbox/:")
        for orig, why in rejected:
            print(f"  {orig}: {why}")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
