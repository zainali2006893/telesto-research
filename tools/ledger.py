"""Evidence ledger: one store of facts that every page and every helper reads first. Plain Python, no AI.

Why it exists (research thread, 2026-12-08): facts lived in a separate file per helper (fact base, metrics.csv,
read-throughs, report sections), so each helper re-read the raw filings every run and a finding in one place
was unknown in the next. The ledger keeps ONE row per fact:

    ticker, topic, claim, value, unit, period, exact quote, source file (inside names/<T>/raw/), location,
    the date it became public (the raw folder's date), who added it, and a STATUS.

The status is the admission gate. A 2026 study of shared agent memory found that once a false claim gets into
a store that several helpers read, later readers repeat it almost every time; what kept false claims out was
admitting only claims with fresh support from a primary source. So:

    checked     the exact quote was found in the raw file it names, and the value's numbers are in the quote
    calculated  worked out from checked numbers ([calc] in the helper's draft); shown, labelled as a calculation
    unchecked   the quote or the file could not be found. Kept for the record, NEVER given to a helper as a fact
    conflict    two checked facts give different values for the same thing (same company, topic, unit, period)

How a row is checked, step by step:
    1. the source must be a file under names/<T>/raw/<date>/ (anything else stays unchecked)
    2. the quote, with quotes/dashes/spaces evened out, must appear word for word in that file's text
    3. every number in the value must appear in the quote (so "38.4%" needs "38.4" in the quote)
Weakest link: a quote can be real and still be read wrongly (the right sentence, the wrong conclusion). The
ledger proves the words exist, not that the claim drawn from them is right.

Where facts come from today: each name's helper fact base (agents/fact_base.md) and its metrics.csv. Approved
report sections and XBRL numbers can be added the same way later.

Point in time: a fact is "known" from the date of the raw folder its source sits in. Asking with as_of hides
anything published later.

Licensed data (house rule 8): rows sourced from Bloomberg or Capital IQ files are kept (the ledger is private)
but flagged, and `markdown(..., public=True)` leaves them out.

The store is a single SQLite file, data/facts/ledger.db (SQLite is a database in one file, built into Python).
It is rebuilt from the files each time, so deleting it loses nothing.

Usage:
    python3 tools/ledger.py build               # rebuild from every name's files (daily.sh runs this)
    python3 tools/ledger.py show TICKER         # checked facts for one company
    python3 tools/ledger.py search WORDS        # find facts whose claim or quote has these words
    python3 tools/ledger.py stats               # how many facts, by status
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
USABLE = ("checked", "calculated", "conflict")
LICENSED = re.compile(r"(?i)\b(BBG|CIQ|bloomberg|capital\s*iq|capiq|factset|refinitiv)\b|_(BBG|CIQ)_|_EE_|[_-]consensus")
SRC = re.compile(r"\[src:\s*([^\]]+)\]")
NUM = re.compile(r"-?\d[\d,]*\.?\d*")

SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id TEXT PRIMARY KEY, ticker TEXT, topic TEXT, claim TEXT, value TEXT, unit TEXT, period TEXT,
    quote TEXT, source TEXT, location TEXT, date_public TEXT, added_by TEXT, status TEXT, why TEXT,
    licensed INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS facts_ticker ON facts(ticker);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def db_path(pod: Path) -> Path:
    return pod / "data" / "facts" / "ledger.db"


def connect(pod: Path) -> sqlite3.Connection:
    p = db_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


# ---------- reading the files facts come from ----------

def _cells(line: str) -> list[str]:
    line = line.strip()
    if not line.startswith("|"):
        return []
    return [c.strip() for c in line.strip("|").split("|")]


def _strip_tags(s: str) -> str:
    return re.sub(r"\s*\[(src|calc|skip|mine|macro|tracker|mark)[^\]]*\]", "", s).strip()


def _unquote(s: str) -> str:
    s = _strip_tags(s).strip()
    if len(s) >= 2 and s[0] in "\"“'" and s[-1] in "\"”'":
        s = s[1:-1]
    return s.strip()


def from_fact_base(path: Path, ticker: str) -> list[dict]:
    """Rows of a helper fact base table (| # | Topic | Claim | Value | Unit | Period | Exact quote | Source | Location |)."""
    if not path.exists():
        return []
    rows, header = [], None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        cells = _cells(line)
        if not cells:
            header = None if not line.strip() else header
            continue
        low = [c.lower() for c in cells]
        if "claim" in low and ("exact quote" in low or "quote" in low):
            header = low
            continue
        if header is None or set(line.replace("|", "").strip()) <= set("-: "):
            continue
        r = dict(zip(header, cells))
        source = _strip_tags(r.get("source", ""))
        if not source:
            m = SRC.search(r.get("exact quote", r.get("quote", "")))
            source = m.group(1).strip() if m else ""
        value_raw = r.get("value", "")
        rows.append({
            "ticker": ticker, "topic": r.get("topic", ""), "claim": r.get("claim", ""),
            "value": _strip_tags(value_raw), "unit": r.get("unit", ""), "period": r.get("period", ""),
            "quote": _unquote(r.get("exact quote", r.get("quote", ""))), "source": source,
            "location": r.get("location", ""), "added_by": "fact builder",
            "calc": "[calc" in value_raw,
        })
    return rows


def from_metrics(path: Path, ticker: str) -> list[dict]:
    """metrics.csv rows (date,metric,value,source). The quote is the value itself, checked in the named raw file."""
    if not path.exists():
        return []
    out = []
    try:   # rows tools/metrics_check.py found in their filing carry that file and quote (data/facts/metrics_check.json)
        import metrics_check
        found = metrics_check.lookup(path.parents[2], ticker)
    except Exception:
        found = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            src = (r.get("source") or "").strip()
            src = src.split(" (")[0].strip()
            row = {
                "ticker": ticker, "topic": (r.get("metric") or "").strip(), "claim": (r.get("metric") or "").strip(),
                "value": (r.get("value") or "").strip(), "unit": "", "period": (r.get("date") or "").strip(),
                "quote": "", "source": src, "location": "", "added_by": "metrics.csv", "calc": False,
            }
            hit = found.get(((r.get("date") or "").strip(), row["topic"], row["value"]))
            if hit and str(hit.get("status", "")).startswith("checked") and hit.get("file"):
                row.update(source=hit["file"], quote=hit["quote"], location="found by metrics_check",
                           calc=hit["status"] != "checked")
            out.append(row)
    return out


# ---------- the admission gate ----------

class _Texts:
    """Normalised raw-file text, read once per build."""

    def __init__(self):
        self.cache: dict[Path, str] = {}

    def get(self, p: Path) -> str:
        if p not in self.cache:
            import rawtext
            try:
                self.cache[p] = rawtext.normalise(rawtext.read_text(p))
            except Exception:
                self.cache[p] = ""
        return self.cache[p]


def resolve(name_dir: Path, source: str) -> tuple[Path | None, str]:
    """A source like '2026-11-04/FILE.txt' or 'raw/2026-11-04/FILE.txt' -> (path, folder date) inside raw/."""
    s = source.strip().strip("`")
    s = re.sub(r"^(names/[^/]+/)?raw/", "", s)
    p = name_dir / "raw" / s
    if s and p.is_file() and re.match(r"\d{4}-\d{2}-\d{2}/", s):
        return p, s[:10]
    return None, ""


def numbers(value: str) -> list[str]:
    return [n.replace(",", "").rstrip(".") for n in NUM.findall(value or "") if n.strip("-,.")]


def check(fact: dict, name_dir: Path, texts: _Texts) -> tuple[str, str, str]:
    """(status, why, date_public) for one fact, following the three steps in the module notes."""
    path, day = resolve(name_dir, fact["source"])
    if path is None:
        return "unchecked", "source is not a file in this company's raw/ folder", ""
    text = texts.get(path)
    if not text:
        return "unchecked", "the source file could not be read", day
    import rawtext
    quote = rawtext.normalise(fact.get("quote") or "")
    nums = numbers(fact.get("value", ""))
    flat = text.replace(",", "")
    if quote:
        if quote not in text:
            return "unchecked", "the exact quote is not in the source file", day
        q = quote.replace(",", "")
        missing = [n for n in nums if n not in q]
        if missing and not fact.get("calc"):
            return "unchecked", f"value {', '.join(missing)} is not in the quote", day
    else:
        if not nums:
            return "unchecked", "no quote and no number to look for", day
        missing = [n for n in nums if n not in flat]
        if missing:
            return "unchecked", f"value {', '.join(missing)} is not in the source file", day
    if fact.get("calc"):
        return "calculated", "worked out from checked numbers in the quote's source", day
    return "checked", "quote and numbers found in the source file", day


def fact_id(f: dict) -> str:
    key = "|".join(str(f.get(k, "")) for k in ("ticker", "source", "quote", "value", "claim", "period"))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _same_thing(f: dict) -> tuple:
    norm = lambda s: re.sub(r"[^a-z0-9%]+", " ", (s or "").lower()).strip()
    return (f["ticker"], norm(f["topic"]), norm(f["unit"]), norm(f["period"]))


STOP = set("a an the of in on at to for and or by as with its it is was were be from that this than per each "
           "all any more less total year quarter month months three six nine twelve ended end".split())
SAME_MEASURE = 0.5   # share of meaningful words two claims must share to count as the same measure


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z0-9\-]+", (s or "").lower()) if w not in STOP and len(w) > 2}


def same_measure(a: dict, b: dict) -> bool:
    """Do two facts measure the same thing? Their claims must share at least half their meaningful words.
    Topic alone is too broad: 'capital spending' holds capex, leases and commitments side by side."""
    wa, wb = _words(a.get("claim", "")), _words(b.get("claim", ""))
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= SAME_MEASURE


def _mark_conflicts(rows: list[dict]) -> None:
    """Two checked facts that measure the same thing (company, topic, unit, period and most of the claim's words) from
    DIFFERENT files, whose single numbers differ by more than 1%. Two different numbers found word for word in one
    filing are two different measures, never a conflict (2026-12-08: all 37 first-build conflicts were that)."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        if r["status"] == "checked" and r["topic"] and r["period"]:
            groups.setdefault(_same_thing(r), []).append(r)
    for g in groups.values():
        vals = []
        for r in g:
            ns = numbers(r["value"])
            if len(ns) == 1:
                try:
                    vals.append((float(ns[0]), r))
                except ValueError:
                    pass
        for i, (a, ra) in enumerate(vals):
            for b, rb in vals[i + 1:]:
                if ra["source"] == rb["source"] or not same_measure(ra, rb):
                    continue
                if max(abs(a), abs(b)) and abs(a - b) / max(abs(a), abs(b)) > 0.01:
                    for r, other in ((ra, rb), (rb, ra)):
                        r["status"] = "conflict"
                        r["why"] = f"another checked source gives {other['value']} ({other['source']})"


# ---------- build and read ----------

def names(pod: Path) -> list[Path]:
    root = pod / "names"
    return sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith(".")) if root.exists() else []


def build(pod: Path = POD) -> dict:
    """Rebuild the ledger from every name's files. Same files in, same ledger out."""
    texts = _Texts()
    rows: list[dict] = []
    for nd in names(pod):
        t = nd.name.upper()
        found = from_fact_base(nd / "agents" / "fact_base.md", t) + from_metrics(nd / "metrics.csv", t)
        for f in found:
            f["status"], f["why"], f["date_public"] = check(f, nd, texts)
            f["licensed"] = 1 if LICENSED.search(f["source"]) else 0
            f["id"] = fact_id(f)
            rows.append(f)
    _mark_conflicts(rows)
    con = connect(pod)
    with con:
        con.execute("DELETE FROM facts")
        seen = set()
        for f in rows:
            if f["id"] in seen:
                continue
            seen.add(f["id"])
            con.execute("INSERT INTO facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        tuple(f[k] for k in ("id", "ticker", "topic", "claim", "value", "unit", "period", "quote",
                                             "source", "location", "date_public", "added_by", "status", "why",
                                             "licensed")))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('built', ?)", (dt.datetime.now().isoformat(timespec="seconds"),))
    con.close()
    return stats(pod)


def facts(pod: Path = POD, ticker: str | None = None, text: str | None = None, as_of: dt.date | None = None,
          status: tuple = USABLE, limit: int = 200) -> list[dict]:
    """Facts that pass the gate (checked, calculated, conflict), newest first. Never the unchecked ones unless asked."""
    if not db_path(pod).exists():
        return []
    con = connect(pod)
    q, args = "SELECT * FROM facts WHERE status IN (%s)" % ",".join("?" * len(status)), list(status)
    if ticker:
        q += " AND ticker = ?"
        args.append(ticker.upper())
    if as_of:
        q += " AND date_public <= ?"
        args.append(as_of.isoformat())
    for w in (text or "").split():
        q += " AND (claim LIKE ? OR quote LIKE ? OR topic LIKE ?)"
        args += [f"%{w}%"] * 3
    q += " ORDER BY date_public DESC, ticker, topic LIMIT ?"
    args.append(limit)
    out = [dict(r) for r in con.execute(q, args)]
    con.close()
    return out


def stats(pod: Path = POD) -> dict:
    if not db_path(pod).exists():
        return {"total": 0}
    con = connect(pod)
    out = {"total": con.execute("SELECT COUNT(*) FROM facts").fetchone()[0]}
    for s, n in con.execute("SELECT status, COUNT(*) FROM facts GROUP BY status"):
        out[s] = n
    out["names"] = con.execute("SELECT COUNT(DISTINCT ticker) FROM facts").fetchone()[0]
    con.close()
    return out


def markdown(rows: list[dict], title: str, public: bool = False) -> str:
    """The ledger slice a helper reads first. Each row cites its own raw file, so it can be cited as it stands."""
    if public:
        rows = [r for r in rows if not r["licensed"]]
    lines = [f"# {title}", "",
             "Facts already checked word for word against the raw files (the ledger). Use them first and cite each "
             "with the [src: ...] it carries. 'calculated' rows are worked out from checked numbers; 'conflict' rows "
             "disagree with another checked source: say so rather than pick one.", "",
             "| Status | Topic | Claim | Value | Unit | Period | Exact quote | Public on |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        cell = lambda s: (s or "").replace("|", "/").replace("\n", " ")
        quote = f"\"{cell(r['quote'])}\"" if r["quote"] else "(number in file)"
        lines.append(f"| {r['status']} | {cell(r['topic'])} | {cell(r['claim'])} | {cell(r['value'])} "
                     f"[src: {r['source']}] | {cell(r['unit'])} | {cell(r['period'])} | {quote} | {r['date_public']} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in ("build", "show", "search", "stats"):
        print(__doc__)
        return 1
    if args[0] == "build":
        s = build(POD)
        print(f"Ledger rebuilt: {s.get('total', 0)} facts across {s.get('names', 0)} names "
              f"({s.get('checked', 0)} checked, {s.get('calculated', 0)} calculated, {s.get('conflict', 0)} in "
              f"conflict, {s.get('unchecked', 0)} unchecked and kept out of helper packs)")
        return 0
    if args[0] == "stats":
        print(stats(POD))
        return 0
    if args[0] == "show" and len(args) > 1:
        print(markdown(facts(POD, ticker=args[1]), f"Ledger: {args[1].upper()}"))
        return 0
    if args[0] == "search" and len(args) > 1:
        print(markdown(facts(POD, text=" ".join(args[1:])), "Ledger search: " + " ".join(args[1:])))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
