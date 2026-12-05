"""Your numbers vs the Street, period by period, and who was closer once the print is in. No AI.

Reads three files from a name folder:
    estimates.csv      YOUR numbers: metric,period,value,reasoning
    consensus          the Street's numbers, from either
                         names/TICKER/consensus.csv   metric,period,value,source[,as_of]   (long form), or
                         the newest *BBG*EE* / *CIQ*EST* / *consensus* CSV in raw/ (a wide export:
                         first column the metric, one column per period, e.g. "metric,FY2027,FY2028")
    metrics.csv        what was reported. A row counts as the actual for a period when it has a `period`
                         column, or when the metric name carries the period (e.g. "Q3-26 revenue $m").

Metric names are matched loosely (case, brackets, $m / % / units ignored): "Revenue ($m)" = "revenue $m".
Periods are matched loosely too: Q3-26, 3Q26, 2026Q3 and "Q3 2026" are all 2026Q3; FY27 and FY2027 are FY2027.

For each metric and period: your number, the Street's, the gap, and (once reported) the actual and who was
closer. The widest gap is marked: that's your biggest variant view. Information only, never trade advice.

Usage:
    python3 tools/variant_table.py names/CBRS
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_sheet as rs  # noqa: E402
from rawtext import UnreadableFile, read_text  # noqa: E402

UNIT_WORDS = {"m", "mn", "mm", "bn", "b", "k", "usd", "pct", "percent", "millions", "million", "billions", "billion"}
PERIOD_RES = [
    (re.compile(r"(?i)\b(?:FY)\s*'?(\d{4}|\d{2})\b"), "FY"),
    (re.compile(r"(?i)\b([1-4])Q\s*'?(\d{4}|\d{2})\b"), "QN"),        # 3Q26
    (re.compile(r"(?i)\bQ([1-4])[\s\-_/']*(\d{4}|\d{2})\b"), "QN"),   # Q3-26, Q3 2026
    (re.compile(r"(?i)\b(\d{4})\s*Q([1-4])\b"), "YQ"),                # 2026Q3
    (re.compile(r"(?i)\b(?:CY)?(20\d{2})\b"), "Y"),                   # 2027 -> FY2027 (calendar year)
]


def _year(y: str) -> int:
    n = int(y)
    return n + 2000 if n < 100 else n


def norm_period(text: str) -> tuple[str | None, str]:
    """(normalised period, text with the period removed)."""
    for rx, kind in PERIOD_RES:
        m = rx.search(text or "")
        if not m:
            continue
        if kind == "FY":
            p = f"FY{_year(m.group(1))}"
        elif kind == "QN":
            p = f"{_year(m.group(2))}Q{m.group(1)}"
        elif kind == "YQ":
            p = f"{m.group(1)}Q{m.group(2)}"
        else:
            p = f"FY{m.group(1)}"
        return p, (text[:m.start()] + " " + text[m.end():]).strip()
    return None, text


def norm_metric(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", (text or "").lower().replace("%", " pct "))
    return " ".join(w for w in words if w not in UNIT_WORDS)


def _rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def load_estimates(d: Path) -> dict[tuple[str, str], tuple[float, str]]:
    out = {}
    for r in _rows(d / "estimates.csv"):
        per, _ = norm_period(r.get("period", ""))
        v = rs.to_number(r.get("value", ""))
        if per and v is not None and r.get("metric"):
            out[(norm_metric(r["metric"]), per)] = (v, r["metric"])
    return out


def consensus_file(d: Path) -> Path | None:
    if (d / "consensus.csv").exists():
        return d / "consensus.csv"
    cands = [p for p in (d / "raw").rglob("*") if p.is_file() and p.suffix.lower() in (".csv", ".xlsx")
             and re.search(r"(?i)BBG_EE|BBG.*\bEE\b|CIQ.*EST|consensus", p.name)] if (d / "raw").exists() else []
    return max(cands, key=lambda p: (p.parent.name, p.name)) if cands else None


def load_consensus(d: Path) -> tuple[dict[tuple[str, str], float], str]:
    p = consensus_file(d)
    if p is None:
        return {}, ""
    out: dict[tuple[str, str], float] = {}
    if p.name == "consensus.csv":
        for r in _rows(p):
            per, _ = norm_period(r.get("period", ""))
            v = rs.to_number(r.get("value", ""))
            if per and v is not None and r.get("metric"):
                out[(norm_metric(r["metric"]), per)] = v
        return out, p.relative_to(d).as_posix()
    try:
        text = read_text(p)
    except (UnreadableFile, OSError):
        return {}, ""
    rows = [ln.split(" | ") for ln in text.splitlines()]   # rawtext joins table cells with " | " (csv and xlsx alike)
    header = None
    for row in rows:
        cells = [c.strip() for c in row]
        if not cells or not any(cells):
            continue
        pers = [norm_period(c)[0] for c in cells[1:]]
        if header is None:
            if any(pers):
                header = pers
            continue
        name = norm_metric(cells[0])
        if not name or name == "note":
            continue
        for per, c in zip(header, cells[1:]):
            v = rs.to_number(c)
            if per and v is not None:
                out[(name, per)] = v
    return out, p.relative_to(d).as_posix()


def load_actuals(d: Path, as_of: dt.date) -> dict[tuple[str, str], tuple[float, dt.date]]:
    out = {}
    for r in _rows(d / "metrics.csv"):
        try:
            day = dt.date.fromisoformat(r.get("date", "")[:10])
        except ValueError:
            continue
        v = rs.to_number(r.get("value", ""))
        if v is None or day > as_of:
            continue
        per, rest = (norm_period(r["period"])[0], r.get("metric", "")) if r.get("period") else norm_period(r.get("metric", ""))
        if per:
            out[(norm_metric(rest), per)] = (v, day)
    return out


def table(name_dir: str | Path, as_of: dt.date | None = None) -> dict:
    d = Path(name_dir)
    as_of = as_of or dt.date.today()
    mine = load_estimates(d)
    street, src = load_consensus(d)
    actual = load_actuals(d, as_of)
    rows = []
    for (m, per), (v, label) in sorted(mine.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        s = street.get((m, per))
        gap = (v - s) / abs(s) * 100 if s not in (None, 0) else None
        a = actual.get((m, per))
        closer = ""
        if a and s is not None:
            de, ds = abs(v - a[0]), abs(s - a[0])
            closer = "you" if de < ds else "Street" if ds < de else "tie"
        rows.append({"metric": label, "period": per, "yours": v, "street": s, "gap_pct": gap,
                     "actual": a[0] if a else None, "reported": a[1].isoformat() if a else "", "closer": closer})
    gaps = [r for r in rows if r["gap_pct"] is not None and r["actual"] is None]
    widest = max(gaps, key=lambda r: abs(r["gap_pct"]), default=None)
    for r in rows:
        r["widest"] = r is widest
    scored = [r for r in rows if r["closer"] in ("you", "Street")]
    return {"rows": rows, "source": src, "scored": len(scored),
            "you_closer": sum(r["closer"] == "you" for r in scored)}


def render(t: dict) -> str:
    if not t["rows"]:
        return "No numbers to compare yet: estimates.csv needs metric,period,value rows.\n"
    out = [f"Street numbers from: {t['source'] or 'none found (add consensus.csv or a BBG EE export to raw/)'}", "",
           "| Metric | Period | Yours | Street | Gap | Actual | Closer |", "|---|---|---|---|---|---|---|"]
    for r in t["rows"]:
        gap = f"{r['gap_pct']:+.1f}%" if r["gap_pct"] is not None else ""
        out.append(f"| {r['metric']}{' (widest gap)' if r['widest'] else ''} | {r['period']} | {r['yours']:g} | "
                   f"{'' if r['street'] is None else format(r['street'], 'g')} | {gap} | "
                   f"{'' if r['actual'] is None else format(r['actual'], 'g')} | {r['closer']} |")
    if t["scored"]:
        out += ["", f"Scored so far: you were closer {t['you_closer']} of {t['scored']} time(s)."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    print(render(table(a.name_dir, dt.date.fromisoformat(a.as_of) if a.as_of else None)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
