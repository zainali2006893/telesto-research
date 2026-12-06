"""Checker: confirms every quote and number in a memo against the raw files.

No AI, no judgement: plain text matching. Same memo + same raw files = same answer.

How you tag a memo (the Checker reads these tags):
    [src: 2026-11-04/CBRS_10Q_Q3.txt]  this sentence's numbers/quotes come from that raw file
                                       (path inside the name's raw/ folder; a bare
                                       file name works if it is unique). Several: [src: a; b]
    [mine]   my own number (an estimate, a target). Not checked, but listed.
    [calc]   worked out from sourced numbers (a growth rate, a ratio). Not checked, but listed.
    [skip]   not data (a model name like "Opus 5.5", "Form 4"). Not checked, but listed.

A tag covers the sentence it sits in (or the table cell it sits in).

What fails the memo:
    * a quote (3+ words inside "double quotes") that is not in the raw files word for word
    * a number in a [src] sentence that is not in the cited file exactly as written
    * a number in a sentence with no tag at all (cite or drop)
    * a raw file that was edited after it was locked (see raw_guard.py)

What is ignored automatically: headings, dates, years, quarter labels (Q3, FY27),
names with digits in them (H100, 10-K), and bare whole numbers under 10
(like "3 catalysts"). Use --strict to check small numbers too.

Exact text means exact: "38%" in the memo will not match "38.0%" in the filing,
and the Checker cannot tell $m from $bn. Write numbers the way the source does.

Usage:
    python tools/check_memo.py names/CBRS/memo.md
    python tools/check_memo.py names/CBRS/memo.md --save     # also saves the report
Exit code 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawtext import TABLE_TYPES, UnreadableFile, normalise, raw_files, read_text  # noqa: E402
import raw_guard  # noqa: E402

TAG = re.compile(r"\[(src|mine|calc|skip)(?:\s*:\s*([^\]]*))?\]", re.I)
QUOTE = re.compile(r'"([^"]+)"|“([^”]+)”')
MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
         r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
DATES = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+" + MONTH + r"\.?(?:,?\s+\d{4})?\b"),
    re.compile(r"\b" + MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b"),
    re.compile(r"\b" + MONTH + r"\.?\s+\d{4}\b"),
    re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"),
]
NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.,/])"            # not glued to a word, like H100 or Q3
    r"(?P<sign>[-−])?(?P<cur>[$£€])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<suf>%|x\b|bn\b|tn\b|mn\b|m\b|b\b|k\b|MW\b|GW\b|pp\b|bps\b|bp\b)?"
    r"(?![A-Za-z0-9]|-[A-Za-z]|[.,]\d)"  # not 10-K, not 1st, not part of a longer number
)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass
class Finding:
    line: int
    kind: str      # quote / number
    text: str
    status: str    # ok / FAIL / mine / calc / skip / warn
    note: str = ""


@dataclass
class Report:
    memo: Path
    findings: list[Finding] = field(default_factory=list)
    raw_problems: dict = field(default_factory=dict)

    @property
    def failures(self) -> list[Finding]:
        return [f for f in self.findings if f.status == "FAIL"]

    @property
    def passed(self) -> bool:
        return not self.failures and not self.raw_problems.get("changed") and not self.raw_problems.get("missing")


OTHER_NAME = re.compile(r"^([A-Z0-9][A-Z0-9.\-]{0,11}):(\d{4}-\d{2}-\d{2}/.+)$")


class RawLibrary:
    """Loads raw files once and finds text in them."""

    def __init__(self, raw_dir: Path):
        self.raw_dir = raw_dir
        self.files = raw_files(raw_dir) if raw_dir.exists() else []
        self._cache: dict[Path, str] = {}
        self.unreadable: list[str] = []

    def text(self, p: Path) -> str:
        if p not in self._cache:
            try:
                text = read_text(p)
                if p.suffix.lower() in TABLE_TYPES:
                    # A CSV row can be quoted as shown in the table view ("a | b") or exactly as
                    # the line sits in the file ("a,b"): accept both.
                    text += "\n" + p.read_text(encoding="utf-8-sig", errors="replace")
                self._cache[p] = normalise(text)
            except UnreadableFile as e:
                self.unreadable.append(str(e))
                self._cache[p] = ""
        return self._cache[p]

    def resolve(self, ref: str) -> Path | None:
        ref = ref.strip()
        m = OTHER_NAME.match(ref)
        if m:   # another name's raw file, e.g. a read-through: [src: NVDA:2026-11-20/NVDA_SEC_10Q_2026Q3.txt]
            other = self.raw_dir.parent.parent / m.group(1) / "raw"
            direct = other / m.group(2)
            if ".." not in Path(m.group(2)).parts and direct.is_file():
                return direct
            hits = [p for p in (raw_files(other) if other.is_dir() else []) if p.name == Path(m.group(2)).name]
            return hits[0] if len(hits) == 1 else None
        direct = self.raw_dir / ref
        if direct.is_file():
            return direct
        hits = [p for p in self.files if p.name == Path(ref).name]
        return hits[0] if len(hits) == 1 else None

    def rel(self, p: Path) -> str:
        try:
            return p.relative_to(self.raw_dir).as_posix()
        except ValueError:   # another name's raw file
            parts = p.parts
            i = len(parts) - 1 - parts[::-1].index("raw") if "raw" in parts else len(parts) - 1
            return f"{parts[i - 1]}:" + "/".join(parts[i + 1:])


def number_variants(num: str) -> list[str]:
    """'1,234.5' -> ['1,234.5', '1234.5']; '1234' -> ['1234', '1,234']."""
    out = [num]
    plain = num.replace(",", "")
    if plain != num:
        out.append(plain)
    else:
        whole, _, dec = plain.partition(".")
        if len(whole) > 3:
            out.append(f"{int(whole):,}" + (f".{dec}" if dec else ""))
    return out


def number_in(text: str, num: str) -> bool:
    for v in number_variants(num):
        if re.search(r"(?<![\d.,])" + re.escape(v) + r"(?![\d]|[.,]\d)", text):
            return True
    return False


def quote_in(text: str, quote: str) -> bool:
    """Every piece of the quote (split at '...') appears, in order."""
    pieces = [normalise(p) for p in re.split(r"\.\.\.|…", quote) if normalise(p)]
    pos = 0
    for piece in pieces:
        i = text.find(piece, pos)
        if i < 0:
            return False
        pos = i + len(piece)
    return True


def strip_dates(text: str) -> str:
    for d in DATES:
        text = d.sub(" ", text)
    return text


def extract_numbers(text: str, strict: bool) -> list[str]:
    nums = []
    for m in NUMBER.finditer(strip_dates(text)):
        num, cur, suf = m.group("num"), m.group("cur"), m.group("suf")
        has_unit = bool(cur or suf or "." in num or "," in num)
        if not has_unit and re.fullmatch(r"(19|20)\d\d", num):
            continue  # a year
        if not strict and not has_unit and int(num) < 10:
            continue  # small count, e.g. "3 catalysts"
        nums.append(m.group(0))
    return nums


def units_of(memo_text: str):
    """Yield (line_number, text_unit). A unit is a sentence, or one table cell."""
    text = re.sub(r"(?s)<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), memo_text)
    text = re.sub(r"(?ms)^```.*?^```", lambda m: "\n" * m.group(0).count("\n"), text)
    for n, line in enumerate(text.splitlines(), start=1):
        s = line.strip()
        if not s or s.startswith("#") or re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        if s.startswith("|"):
            for cell in s.strip("|").split("|"):
                if cell.strip():
                    yield n, cell.strip()
            continue
        s = LIST_MARKER.sub("", s)
        pieces = SENTENCE_END.split(s)
        merged: list[str] = []
        for p in pieces:
            if merged and not TAG.sub("", p).strip():
                merged[-1] += " " + p  # a tag on its own belongs to the sentence before
            else:
                merged.append(p)
        for p in merged:
            yield n, p


def check(memo_path: str | Path, raw_dir: str | Path | None = None,
          min_quote_words: int = 3, strict: bool = False) -> Report:
    memo_path = Path(memo_path)
    raw_dir = Path(raw_dir) if raw_dir else memo_path.parent / "raw"
    lib = RawLibrary(raw_dir)
    report = Report(memo=memo_path)
    if (raw_dir.parent / "raw_manifest.json").exists():
        report.raw_problems = raw_guard.verify(raw_dir.parent)

    for line, unit in units_of(memo_path.read_text(encoding="utf-8")):
        tags = TAG.findall(unit)
        body = TAG.sub(" ", unit)
        kinds = {t[0].lower() for t in tags}
        exempt = next((k for k in ("mine", "calc", "skip") if k in kinds), None)
        sources, missing_src = [], []
        for kind, arg in tags:
            if kind.lower() == "src":
                for ref in (arg or "").split(";"):
                    if not ref.strip():
                        continue
                    p = lib.resolve(ref)
                    (sources.append(p) if p else missing_src.append(ref.strip()))
        for ref in missing_src:
            report.findings.append(Finding(line, "source", ref, "FAIL",
                                           "cited file not found in raw/ (or the name matches more than one file)"))

        # Quotes
        for m in QUOTE.finditer(body):
            q = m.group(1) or m.group(2)
            if len(q.split()) < min_quote_words:
                continue
            search = sources or lib.files
            where = [p for p in search if quote_in(lib.text(p), q)]
            if where:
                report.findings.append(Finding(line, "quote", q, "ok", "found in " + lib.rel(where[0])))
            elif sources:
                report.findings.append(Finding(line, "quote", q, "FAIL", "not word-for-word in the cited file"))
            else:
                report.findings.append(Finding(line, "quote", q, "FAIL", "not word-for-word in any raw file"))
        body_wo_quotes = QUOTE.sub(" ", body)

        # Numbers
        for num_text in extract_numbers(body_wo_quotes, strict):
            core = NUMBER.search(num_text).group("num")
            if sources:
                hit = [p for p in sources if number_in(lib.text(p), core)]
                if hit:
                    report.findings.append(Finding(line, "number", num_text, "ok", "found in " + lib.rel(hit[0])))
                elif exempt:
                    report.findings.append(Finding(line, "number", num_text, exempt,
                                                   "not in the cited file; sentence is also tagged [" + exempt + "]"))
                else:
                    report.findings.append(Finding(line, "number", num_text, "FAIL",
                                                   "not in the cited file exactly as written"))
            elif exempt:
                report.findings.append(Finding(line, "number", num_text, exempt))
            elif missing_src:
                pass  # already failed on the missing source
            else:
                report.findings.append(Finding(line, "number", num_text, "FAIL",
                                               "no source tag in this sentence (cite or drop)"))
    report.unreadable = sorted(set(lib.unreadable))
    return report


def render(report: Report) -> str:
    f = report.findings
    count = lambda s: sum(1 for x in f if x.status == s)  # noqa: E731
    lines = [
        f"# Check report: {report.memo.name}",
        f"Run: {dt.datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"**Result: {'PASS' if report.passed else 'FAIL'}**",
        "",
        f"- Checked against raw and matched: {count('ok')}",
        f"- Failed: {count('FAIL')}",
        f"- Your own numbers [mine]: {count('mine')}, worked out [calc]: {count('calc')}, skipped [skip]: {count('skip')}",
    ]
    rp = report.raw_problems
    if rp.get("changed") or rp.get("missing"):
        lines += ["", "## Raw files edited after locking (this alone fails the memo)"]
        lines += [f"- changed: {r}" for r in rp.get("changed", [])]
        lines += [f"- missing: {r}" for r in rp.get("missing", [])]
    if rp.get("unlocked"):
        lines += ["", f"Note: {len(rp['unlocked'])} raw file(s) not locked yet (run raw_guard.py lock)."]
    if getattr(report, "unreadable", None):
        lines += ["", "## Raw files that could not be read"] + [f"- {u}" for u in report.unreadable]
    if report.failures:
        lines += ["", "## Failures (fix or drop each one)", "", "| Line | What | Text | Problem |", "|---|---|---|---|"]
        for x in report.failures:
            lines.append(f"| {x.line} | {x.kind} | {x.text.replace('|', '/')} | {x.note} |")
    exempt = [x for x in f if x.status in ("mine", "calc", "skip")]
    if exempt:
        lines += ["", "## Not checked against raw (your tags)", "", "| Line | Tag | Text | Note |", "|---|---|---|---|"]
        for x in exempt:
            lines.append(f"| {x.line} | {x.status} | {x.text.replace('|', '/')} | {x.note} |")
    ok = [x for x in f if x.status == "ok"]
    if ok:
        lines += ["", "## Matched", "", "| Line | What | Text | Where |", "|---|---|---|---|"]
        for x in ok:
            lines.append(f"| {x.line} | {x.kind} | {x.text.replace('|', '/')} | {x.note} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("memo")
    ap.add_argument("--raw", help="raw folder (default: raw/ next to the memo)")
    ap.add_argument("--min-quote-words", type=int, default=3)
    ap.add_argument("--strict", action="store_true", help="also check whole numbers under 10")
    ap.add_argument("--save", action="store_true", help="save the report in check_reports/ next to the memo")
    a = ap.parse_args(argv)
    report = check(a.memo, a.raw, a.min_quote_words, a.strict)
    text = render(report)
    print(text)
    if a.save:
        out_dir = Path(a.memo).parent / "check_reports"
        out_dir.mkdir(exist_ok=True)
        out = out_dir / f"{dt.date.today().isoformat()}_{Path(a.memo).stem}_check.md"
        out.write_text(text, encoding="utf-8")
        print(f"Saved: {out}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
