"""Check the seeded numbers in metrics.csv against the filings now in raw/. No AI, same answer every time.

Why (objectives research, 2026-12-09): every row in names/*/metrics.csv was typed in from a web page on 5 Dec with
the note "check vs filing in raw/". The check was never done, so the evidence ledger marks all of them unchecked and
no helper can see them. The filings they came from have since landed in raw/. This finds each number in its filing.

For each row:
  1. Find the raw file. A row whose source names an SEC filing (an EDGAR link with an accession number) is matched to
     the raw file with that accession number; a press-release exhibit (EX-99) wins over the 8-K cover page. Other rows
     (company websites, summaries) are looked for in every text file of that company.
  2. Find the number, written the way filings write it: "210.8", "$210.8 million", the same number in thousands
     ("210,812" for $210.8m), a loss in brackets ("(224.1)"), "17" for "17.0".
  3. Accept it only with one of the metric's words nearby (within NEAR characters), so "56.0" in a footnote about
     something else doesn't count.

Statuses: checked (found as written), checked in other units (found in thousands or with brackets: the ledger calls
these "calculated"), not found (the file is there but the number isn't near the words), no raw file.
Nothing in metrics.csv or raw/ is changed. Results: data/facts/metrics_check.json, which the ledger reads.

    python3 tools/metrics_check.py all [--save]
    python3 tools/metrics_check.py names/CBRS
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rawtext  # noqa: E402

POD = Path(__file__).resolve().parent.parent
OUT = Path("data") / "facts" / "metrics_check.json"
NEAR = 250
TEXT_EXT = {".htm", ".html", ".txt", ".xml", ".md"}
STOP = {"q1", "q2", "q3", "q4", "fy", "gaap", "non", "core", "m", "bn", "and", "of", "the", "incl", "to", "per",
        "low", "high", "guide", "ttm", "9m", "after", "offering", "summary", "by", "sold", "company", "mostly",
        "current", "total", "weighted", "other", "end", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
        "oct", "nov", "dec", "than", "more", "approx", "including"}
MIN_DIGITS = 2          # a number like "4" is found almost anywhere: such rows are left for you
ACC_URL = re.compile(r"/(\d{10})(\d{2})(\d{6})/")
ACC_DASH = re.compile(r"(\d{10})-(\d{2})-(\d{6})")


def accession(source: str) -> str | None:
    m = ACC_URL.search(source or "") or ACC_DASH.search(source or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def keywords(metric: str) -> list[str]:
    words = re.findall(r"[a-z]{3,}", metric.lower())
    out = [w for w in words if w not in STOP]
    return out or words


def _digits(n: float, d: int) -> str:
    return str(int(round(abs(n) * 10 ** d)))


def _commas(s: str) -> str:
    out = []
    for i, ch in enumerate(reversed(s)):
        if i and i % 3 == 0:
            out.append(",")
        out.append(ch)
    return "".join(reversed(out))


SCALED = re.compile(r"(\$\s*(m|bn)\b|\bm\b|\bbn\b|million|billion)", re.I)


def forms(value: str, metric: str = "") -> list[tuple[str, str]]:
    """(regex, how) for every way a filing might print this number. `how` is 'as written' or 'other units'.
    Thousands and full-unit forms are only tried for amounts in millions or billions (never for %, $ per share)."""
    scaled = bool(SCALED.search(metric)) and "%" not in value
    v = (value or "").strip().replace("$", "").replace("%", "").replace(",", "")
    try:
        n = float(v)
    except ValueError:
        return []
    neg = n < 0
    a = v.lstrip("-+")
    d = len(a.split(".")[1]) if "." in a else 0
    pats: list[tuple[str, str]] = []
    plain = [a]
    if d and set(a.split(".")[1]) == {"0"}:
        plain.append(a.split(".")[0])
    if "." not in a and len(a) > 3:
        plain.append(_commas(a))
    elif "." in a and len(a.split(".")[0]) > 3:
        plain.append(_commas(a.split(".")[0]) + "." + a.split(".")[1])
    for p in plain:
        how = "other units" if neg else "as written"
        pats.append((re.escape(p), how))
    if scaled and d <= 3 and abs(n) >= 0.1:
        # the same number one unit down (millions -> thousands, billions -> millions) and two down (full units)
        for extra in (3, 6):
            s = _digits(n, d) + "X" * (extra - d)
            pats.append((_commas(s).replace("X", r"\d"), "other units"))
    return pats


def _bounded(p: str) -> re.Pattern:
    return re.compile(r"(?<![\d.,])" + p + r"(?![\d]|\.\d|,\d)")


def text_files(name_dir: Path) -> list[Path]:
    raw = name_dir / "raw"
    return sorted((p for p in raw.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_EXT
                   and re.match(r"\d{4}-\d{2}-\d{2}$", p.parent.name)), key=lambda p: p.as_posix())


def candidates(name_dir: Path, source: str, day: str = "") -> list[Path]:
    files = text_files(name_dir)
    acc = accession(source)
    if acc:
        hit = [p for p in files if acc in p.name]
        if hit:   # the press-release exhibit first, then the cover page
            return sorted(hit, key=lambda p: (0 if re.search(r"EX-?99|_EX99_", p.name) else 1, p.name))
    # no SEC link (or that filing isn't on file): look in this company's text filings, the ones dated nearest the
    # row's date first, earnings releases before other kinds
    return sorted(files, key=lambda p: (_distance(p, day), 0 if re.search(r"EX99|8K|6K|10Q|10K|20F", p.name) else 1,
                                        p.name))


FILE_DAY = re.compile(r"_(\d{4}-\d{2}-\d{2})__")


def _distance(p: Path, day: str) -> int:
    import datetime as dt
    m = FILE_DAY.search(p.name)
    try:
        return abs((dt.date.fromisoformat(m.group(1)) - dt.date.fromisoformat(day)).days) if m and day else 10 ** 6
    except ValueError:
        return 10 ** 6


def _snippet(text: str, start: int, end: int) -> str:
    a = max(0, start - 140)
    b = min(len(text), end + 60)
    while a > 0 and not text[a - 1].isspace() and start - a < 200:
        a -= 1
    while b < len(text) and not text[b].isspace() and b - end < 120:
        b += 1
    return text[a:b].strip()


class Texts:
    def __init__(self):
        self.cache: dict[Path, str] = {}

    def get(self, p: Path) -> str:
        if p not in self.cache:
            try:
                self.cache[p] = rawtext.normalise(rawtext.read_text(p))
            except Exception:
                self.cache[p] = ""
        return self.cache[p]


def check_row(name_dir: Path, row: dict, texts: Texts) -> dict:
    metric, value, source = (row.get("metric") or "").strip(), (row.get("value") or "").strip(), (row.get("source") or "")
    out = {"date": (row.get("date") or "").strip(), "metric": metric, "value": value, "status": "not found",
           "file": "", "quote": "", "how": "", "why": ""}
    pats = forms(value, metric)
    if not pats:
        out["why"] = "the value is not a number"
        return out
    if len(re.sub(r"\D", "", value).lstrip("0")) < MIN_DIGITS:
        out.update(status="too short to check", why="a one-digit number turns up almost anywhere: check it by hand")
        return out
    files = candidates(name_dir, source, out["date"])
    if not files:
        out.update(status="no raw file", why="no text filing for this company in raw/")
        return out
    kws = keywords(metric)
    for f in files:
        text = texts.get(f)
        if not text:
            continue
        low = text.lower()
        for p, how in pats:
            for m in _bounded(p).finditer(text):
                win = low[max(0, m.start() - NEAR): m.end() + NEAR]
                if any(k in win for k in kws):
                    rel = f.relative_to(name_dir / "raw").as_posix()
                    out.update(status="checked" if how == "as written" else "checked in other units", file=rel,
                               quote=_snippet(text, m.start(), m.end()), how=how,
                               why=f"found near '{next(k for k in kws if k in win)}'")
                    return out
    acc = accession(source)
    out["why"] = ("the filing is on file but this number isn't near the metric's words" if acc and
                  any(acc in f.name for f in files) else "not found in this company's text filings")
    return out


def check_name(name_dir: Path, texts: Texts | None = None) -> list[dict]:
    p = name_dir / "metrics.csv"
    if not p.exists():
        return []
    texts = texts or Texts()
    with open(p, newline="", encoding="utf-8") as f:
        return [check_row(name_dir, r, texts) for r in csv.DictReader(f)]


def run(pod: Path = POD, tickers: list[str] | None = None) -> dict:
    texts = Texts()
    out = {}
    for nd in sorted(p for p in (pod / "names").glob("*") if p.is_dir() and (p / "metrics.csv").exists()):
        if tickers and nd.name.upper() not in tickers:
            continue
        out[nd.name.upper()] = check_name(nd, texts)
    return out


def save(pod: Path, results: dict) -> Path:
    p = pod / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    old = load(pod)
    old.update(results)
    p.write_text(json.dumps(old, indent=1))
    return p


def load(pod: Path) -> dict:
    try:
        return json.loads((pod / OUT).read_text())
    except (OSError, ValueError):
        return {}


def lookup(pod: Path, ticker: str) -> dict:
    """(date, metric, value) -> result, for the ledger."""
    return {(r["date"], r["metric"], r["value"]): r for r in load(pod).get(ticker.upper(), [])}


def summary(results: dict) -> str:
    lines = []
    for t, rows in results.items():
        c = {}
        for r in rows:
            c[r["status"]] = c.get(r["status"], 0) + 1
        lines.append(f"{t}: " + ", ".join(f"{v} {k}" for k, v in sorted(c.items())))
        for r in rows:
            if not r["status"].startswith("checked"):
                lines.append(f"   - {r['metric']} = {r['value']}: {r['status']} ({r['why']})")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="all, or names/TICKER")
    ap.add_argument("--save", action="store_true", help="write data/facts/metrics_check.json for the ledger")
    a = ap.parse_args(argv)
    tick = None if a.target == "all" else [Path(a.target).name.upper()]
    res = run(POD, tick)
    if a.save:
        save(POD, res)
    print(summary(res) or "No metrics.csv files found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
