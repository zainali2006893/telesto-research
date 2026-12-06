"""Guidance ledger: what management guided, in their exact words, against what they then reported. No AI.

The mechanical half of the credibility agent (A4). Free sources only:
    guidance   the "Outlook" lines of each earnings press release (8-K or 6-K exhibit EX-99.x) in raw/.
               The Collector saves these exhibits; the Filer labels them EX99.
    actuals    the SEC's XBRL company facts (data/sec/xbrl/TICKER/DATE.json, from `collector.py xbrl`):
               the GAAP numbers each company tagged in its 10-Q and 10-K, dated the day they were filed.

Running it on a name writes four files in names/TICKER/packet/:
    actuals_xbrl.csv     reported quarters (revenue, gross profit, operating income, net income, diluted EPS)
                         plus gross and operating margin [calc]. Q4 is derived as full year minus Q1-Q3.
    guidance_found.csv   every guidance line found, word for word, with the range read from it, the period,
                         the metric and the basis (GAAP or adjusted) guessed from the words. A draft: check it.
    guidance_draft.csv   the same rows in guidance.csv's format, with the GAAP actual filled in where the
                         XBRL facts have that quarter. Adjusted ("non-GAAP", "core") guidance is left
                         "pending": XBRL only has GAAP numbers, so the actual comes from the next press release.
    guidance_check.md    the check of names/TICKER/guidance.csv (below) and the draft's summary.

The check (cite or drop): every row of guidance.csv that has a `quote` must show those exact words in the raw
file named in `source`, and its low/high numbers must appear in the quote. A row with no quote is flagged.
A GAAP actual that disagrees with the XBRL number for that quarter is flagged.

guidance.csv columns (the first seven are what `earnings.py guidance` already scores):
    period,metric,given_on,low,high,actual,source,basis,quote,actual_source

Guesses this tool makes, and says it makes:
    - a period with no "fiscal" in it (e.g. "fourth quarter 2026") is read as that calendar year's fiscal year;
      for a company whose year doesn't end in December, check the period column.
    - lines are taken as guidance when they hold a number and either sit under an "Outlook"/"Guidance"
      heading or use words like "expects" or "outlook".

Usage:
    python tools/guidance.py names/CBRS          # build the four files for one name
    python tools/guidance.py all                 # every name in names/
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_sheet as rs  # noqa: E402
from rawtext import UnreadableFile, normalise, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent

CONCEPTS = {  # metric -> XBRL us-gaap concepts, first found wins (companies pick different tags)
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "gross profit": ["GrossProfit"],
    "operating income": ["OperatingIncomeLoss"],
    "net income": ["NetIncomeLoss"],
    "diluted eps": ["EarningsPerShareDiluted"],
}
ACTUAL_FIELDS = ["date", "period_end", "period_start", "fiscal", "metric", "value", "unit", "how", "source"]
FOUND_FIELDS = ["given_on", "period", "metric", "basis", "low", "high", "unit", "quote", "source"]
LEDGER_FIELDS = ["period", "metric", "given_on", "low", "high", "actual", "source", "basis", "quote", "actual_source"]


# ---------------------------------------------------------------- actuals from XBRL

def latest_facts(pod: Path, ticker: str) -> Path | None:
    files = sorted((pod / "data" / "sec" / "xbrl" / ticker.upper()).glob("*.json"))
    return files[-1] if files else None


def _days(a: str, b: str) -> int:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def actuals(facts_path: Path, pod: Path = POD) -> list[dict]:
    """Quarterly actuals, each dated the day it was first filed (point in time)."""
    data = json.loads(facts_path.read_text(encoding="utf-8"))
    gaap = (data.get("facts") or {}).get("us-gaap") or {}
    rel = facts_path.relative_to(pod).as_posix() if facts_path.is_relative_to(pod) else facts_path.name
    rows: list[dict] = []
    for metric, names in CONCEPTS.items():
        concept = next((n for n in names if n in gaap), None)
        if not concept:
            continue
        units = gaap[concept].get("units") or {}
        unit = "USD/shares" if "USD/shares" in units else "USD" if "USD" in units else next(iter(units), None)
        if not unit:
            continue
        first: dict[tuple[str, str], dict] = {}   # (start, end) -> earliest-filed entry
        for e in units[unit]:
            if not e.get("start") or not e.get("end") or e.get("val") is None:
                continue
            key = (e["start"], e["end"])
            if key not in first or e.get("filed", "9") < first[key].get("filed", "9"):
                first[key] = e
        quarters = {k: e for k, e in first.items() if 80 <= _days(*k) <= 100}
        years = {k: e for k, e in first.items() if 350 <= _days(*k) <= 380}
        for (start, end), e in quarters.items():
            rows.append({"date": e.get("filed", ""), "period_end": end, "period_start": start,
                         "fiscal": f"FY{e.get('fy', '')} {e.get('fp', '')}".strip(), "metric": metric,
                         "value": e["val"], "unit": unit, "how": "reported",
                         "source": f"{rel} {concept} {e.get('form', '')} {e.get('accn', '')}".strip()})
        for (start, end), e in years.items():
            rows.append({"date": e.get("filed", ""), "period_end": end, "period_start": start,
                         "fiscal": f"FY{e.get('fy', '')}", "metric": metric, "value": e["val"], "unit": unit,
                         "how": "reported full year",
                         "source": f"{rel} {concept} {e.get('form', '')} {e.get('accn', '')}".strip()})
            if any(k[1] == end for k in quarters):
                continue  # the company tagged Q4 itself
            inside = [q for k, q in quarters.items() if k[0] >= start and k[1] <= end]
            if len(inside) != 3 or unit == "USD/shares":   # EPS doesn't add up across quarters
                continue
            q4_start = max(k[1] for k in quarters if k[0] >= start and k[1] <= end)
            q4_start = (dt.date.fromisoformat(q4_start) + dt.timedelta(days=1)).isoformat()
            rows.append({"date": e.get("filed", ""), "period_end": end, "period_start": q4_start,
                         "fiscal": f"FY{e.get('fy', '')} Q4", "metric": metric,
                         "value": e["val"] - sum(q["val"] for q in inside), "unit": unit,
                         "how": "derived Q4 = full year minus Q1-Q3 [calc]",
                         "source": f"{rel} {concept} {e.get('form', '')} {e.get('accn', '')}".strip()})
    # margins [calc] where revenue and the profit line share a quarter
    by = {(r["fiscal"], r["metric"]): r for r in rows}
    for (end, metric), r in list(by.items()):
        if metric not in ("gross profit", "operating income"):
            continue
        rev = by.get((end, "revenue"))
        if rev and rev["value"]:
            name = "gross margin" if metric == "gross profit" else "operating margin"
            rows.append({**r, "metric": name, "value": round(r["value"] / rev["value"] * 100, 2), "unit": "%",
                         "how": f"{metric} / revenue [calc]", "date": max(r["date"], rev["date"])})
    rows.sort(key=lambda r: (r["period_end"], r["metric"]))
    return rows


# ---------------------------------------------------------------- guidance lines in press releases

ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4,
       "q1": 1, "q2": 2, "q3": 3, "q4": 4}
PERIOD_RES = [
    re.compile(r"(?i)\b(first|second|third|fourth|q[1-4])\s+(?:fiscal\s+)?quarter\s+(?:of\s+)?(fiscal\s+(?:year\s+)?)?(20\d\d)\b"),
    re.compile(r"(?i)\b(q[1-4])\s+(fiscal\s+|fy\s*)?(20\d\d)\b"),
    re.compile(r"(?i)\b(first|second|third|fourth)\s+quarter\s+of\s+(fiscal\s+(?:year\s+)?)(20\d\d)\b"),
]
YEAR_RE = re.compile(r"(?i)\b(?:full[\s-]+year|fiscal\s+year|fiscal|fy)\s*(20\d\d)\b|\b(20\d\d)\s+(?:full[\s-]+year|outlook)")
CUE = re.compile(r"(?i)\b(outlook|guidance|expects?|expected|anticipates?|forecasts?|projects?|plus or minus)\b")
HEADING = re.compile(r"(?i)\b(outlook|guidance)\b")
NUM = r"\(?-?\$?\d[\d,]*(?:\.\d+)?(?:%(?=\)))?\)?"   # "(1%)" is minus 1%
SCALE = r"(?:\s*(billion|million|bn|m|%|percent|cents))?"
RANGE = re.compile(NUM + SCALE + r"\s*(?:to|-|–|—|and)\s*" + NUM + SCALE, re.I)
PLUSMINUS = re.compile(r"(" + NUM + r")" + SCALE + r",?\s*plus or minus\s*(" + NUM + r")\s*(%|percent)", re.I)
POINT = re.compile(r"(?i)\b(?:approximately|about|around|of|be)\s+(" + NUM + r")" + SCALE)
METRICS = [("gross margin", r"gross margin"), ("operating margin", r"operating margin"),
           ("operating expenses", r"operating expenses|opex"), ("diluted eps", r"\beps\b|earnings per share"),
           ("capex", r"capital expenditures?|capex"), ("tax rate", r"tax rate"),
           ("revenue", r"revenue|sales")]


def _num(text: str) -> float | None:
    t = text.replace("$", "").replace(",", "").strip()
    neg = t.startswith("(") or t.startswith("-")
    t = t.strip("()-%")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def _scale(word: str | None) -> tuple[float, str]:
    w = (word or "").lower()
    if w in ("billion", "bn"):
        return 1000.0, "$m"
    if w in ("million", "m"):
        return 1.0, "$m"
    if w in ("%", "percent"):
        return 1.0, "%"
    if w == "cents":
        return 0.01, "$"
    return 1.0, ""


def read_range(line: str) -> tuple[float, float, str] | None:
    """(low, high, unit) from a guidance line; unit '$m', '%', '$' or ''. None if no number range."""
    m = PLUSMINUS.search(line)
    if m:
        mid, pct = _num(m.group(1)), _num(m.group(3))
        mult, unit = _scale(m.group(2))
        if mid is not None and pct is not None:
            mid *= mult
            return round(mid * (1 - pct / 100), 4), round(mid * (1 + pct / 100), 4), unit
    m = RANGE.search(line)
    if m:
        txt = m.group(0)
        parts = re.findall(NUM + SCALE, txt, re.I)
        nums = re.findall(NUM, txt)
        if len(nums) >= 2:
            lo, hi = _num(nums[0]), _num(nums[1])
            words = re.findall(r"(?i)billion|million|bn|%|percent|cents", txt)
            mult, unit = _scale(words[-1] if words else None)
            if lo is not None and hi is not None and parts:
                return min(lo, hi) * mult, max(lo, hi) * mult, unit
    m = POINT.search(line)
    if m:
        v = _num(m.group(1))
        mult, unit = _scale(m.group(2))
        if v is not None and (unit or "$" in m.group(1)):
            return v * mult, v * mult, unit or "$"
    return None


def read_period(text: str) -> str | None:
    """'Q4 2026' style label: quarter + fiscal year as written. 'FY2026' for a full year."""
    for rx in PERIOD_RES:
        m = rx.search(text)
        if m:
            q = ORD.get(m.group(1).lower())
            if q:
                return f"FY{m.group(3)} Q{q}"
    m = YEAR_RE.search(text)
    if m:
        return f"FY{m.group(1) or m.group(2)}"
    return None


def read_metric(line: str) -> str | None:
    low = line.lower()
    return next((name for name, rx in METRICS if re.search(rx, low)), None)


def read_basis(text: str) -> str:
    low = text.lower()
    if re.search(r"non-gaap|non gaap|adjusted|\bcore\b|ex-items|excluding", low):
        return "adjusted"
    if re.search(r"\bgaap\b", low):
        return "GAAP"
    return "unclear"


def _given_on(p: Path) -> str:
    m = re.search(r"filed[ _](20\d\d-\d\d-\d\d)", p.name) or re.search(r"(20\d\d-\d\d-\d\d)", p.parent.name)
    return m.group(1) if m else ""


def press_releases(name_dir: Path) -> list[Path]:
    raw = name_dir / "raw"
    if not raw.exists():
        return []
    return sorted(p for p in raw.rglob("*") if p.is_file() and not p.name.startswith(".")
                  and re.search(r"_SEC_EX99|EX-99", p.name, re.I))


def find_guidance(name_dir: Path) -> list[dict]:
    out: list[dict] = []
    for p in press_releases(name_dir):
        try:
            text = read_text(p)
        except (UnreadableFile, OSError):
            continue
        rel = p.relative_to(name_dir).as_posix()
        lines = [normalise(x) for x in text.splitlines()]
        lines = [x for x in lines if x]
        section_left, ctx_period, ctx_basis = 0, None, ""
        for line in lines:
            short = len(line) <= 140
            if short and HEADING.search(line):
                section_left = 25
                ctx_period = read_period(line) or ctx_period
                ctx_basis = line
            elif short and read_period(line) and not read_range(line):
                ctx_period = read_period(line)
            in_section = section_left > 0
            section_left = max(0, section_left - 1)
            for sentence in re.split(r"(?<=[.;])\s+(?=[A-Z])", line):
                rng = read_range(sentence)
                metric = read_metric(sentence)
                if not rng or not metric or not (in_section or CUE.search(sentence)):
                    continue
                if re.search(r"(?i)\b(compared|versus|vs\.?|up|down|increase[ds]?|grew)\b.*\b(year|quarter)\b", sentence) \
                        and not CUE.search(sentence):
                    continue  # a reported result, not guidance
                lo, hi, unit = rng
                out.append({"given_on": _given_on(p), "period": read_period(sentence) or ctx_period or "",
                            "metric": metric, "basis": read_basis(sentence + " " + ctx_basis),
                            "low": f"{lo:g}", "high": f"{hi:g}", "unit": unit, "quote": sentence, "source": rel})
    return out


# ---------------------------------------------------------------- draft ledger, check

def _ledger_metric(metric: str, unit: str) -> str:
    return f"{metric} $m" if unit == "$m" else metric


def _actual_for(row: dict, acts: list[dict]) -> dict | None:
    if row["basis"] != "GAAP" or not row["period"]:
        return None
    name = row["metric"]
    hits = [a for a in acts if a["metric"] == name and a["fiscal"] == row["period"]]
    return hits[0] if hits else None


def _in_millions(a: dict) -> float:
    return a["value"] / 1e6 if a["unit"] == "USD" else a["value"]


def draft(found: list[dict], acts: list[dict]) -> list[dict]:
    rows = []
    for f in found:
        a = _actual_for(f, acts)
        actual, actual_src = "", ""
        if a:
            actual = f"{_in_millions(a):g}" if f["unit"] == "$m" else f"{a['value']:g}"
            actual_src = f"xbrl {a['fiscal']} {a['metric']}, filed {a['date']} ({a['how']}): {a['source']}"
        elif f["basis"] == "adjusted":
            actual_src = "pending: adjusted figure, take it from the next press release (XBRL has GAAP only)"
        elif f["basis"] == "unclear":
            actual_src = "pending: basis unclear, check the release"
        rows.append({"period": f["period"], "metric": _ledger_metric(f["metric"], f["unit"]),
                     "given_on": f["given_on"], "low": f["low"], "high": f["high"], "actual": actual,
                     "source": f["source"], "basis": f["basis"], "quote": f["quote"], "actual_source": actual_src})
    return rows


def check_ledger(path: Path, name_dir: Path, acts: list[dict]) -> list[str]:
    """Cite or drop for guidance.csv. Returns problems (empty = PASS)."""
    problems = []
    if not path.exists():
        return problems
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for i, r in enumerate(rows, start=2):
        where = f"guidance.csv line {i} ({r.get('period', '')} {r.get('metric', '')})"
        quote = normalise(r.get("quote") or "")
        src = (r.get("source") or "").strip()
        if not quote:
            problems.append(f"{where}: no quote (cite or drop: add management's exact words and the raw file)")
            continue
        p = name_dir / src
        if not src or not p.exists() or "raw/" not in p.as_posix():
            problems.append(f"{where}: source '{src}' is not a file in raw/")
            continue
        try:
            text = normalise(read_text(p))
        except UnreadableFile as e:
            problems.append(f"{where}: can't read {src} ({e})")
            continue
        if quote not in text:
            problems.append(f"{where}: quote not found word for word in {src}")
        for col in ("low", "high"):
            v = rs.to_number(r.get(col, ""))
            if v is None:
                continue
            nums = [_num(x) for x in re.findall(NUM, quote)]
            candidates = {round(n * m, 4) for n in nums if n is not None for m in (1, 1000, 0.01)}
            pm = read_range(quote)
            if pm:
                candidates |= {round(pm[0], 4), round(pm[1], 4)}
            if round(v, 4) not in candidates:
                problems.append(f"{where}: {col} {r.get(col)} does not appear in the quote")
        if (r.get("basis") or "").strip().upper() == "GAAP" and rs.to_number(r.get("actual", "")) is not None:
            metric = re.sub(r"\s*\$m$", "", (r.get("metric") or "").strip().lower())
            a = _actual_for({"basis": "GAAP", "period": r.get("period", ""), "metric": metric}, acts)
            if a:
                want = _in_millions(a) if (r.get("metric") or "").endswith("$m") else a["value"]
                got = rs.to_number(r["actual"])
                if abs(got - want) > max(0.06, abs(want) * 0.001):
                    problems.append(f"{where}: actual {r['actual']} but the SEC's XBRL says {want:g} for {a['fiscal']}")
    return problems


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _no_facts_hint(pod: Path) -> str:
    import collector
    if not collector.sec_contact(collector.load_config(pod)):
        return " (none yet: the SEC contact isn't set. Run ./pod setup sec, then bash daily.sh)"
    return " (none yet: run `python3 tools/collector.py xbrl`; foreign filers on 6-K/20-F have few)"


def _no_releases_hint(name_dir: Path) -> str:
    """Why there are no press releases: a fresh listing (only its IPO papers so far) vs. history not fetched."""
    raw = name_dir / "raw"
    names = [p.name for p in raw.rglob("*") if p.is_file()] if raw.exists() else []
    has = lambda pat: any(re.search(pat, n) for n in names)  # noqa: E731
    if has(r"_SEC_(424B|S1|F1)") and not has(r"_SEC_(8K|6K|10Q|10K|20F)"):
        return (" (new listing: only its IPO filings so far. The ledger fills itself after its first earnings"
                " release; nothing to fetch)")
    return " (fetch ~8 quarters once: python3 tools/collector.py sec --days 800 --forms 8-K,6-K,10-Q,10-K,20-F, then ./pod file)"


def build(name_dir: Path, pod: Path = POD) -> str:
    """Writes the four packet files and returns the check report (markdown)."""
    ticker = name_dir.name.upper()
    out = name_dir / "packet"
    facts = latest_facts(pod, ticker)
    acts = actuals(facts, pod) if facts else []
    _write_csv(out / "actuals_xbrl.csv", ACTUAL_FIELDS, acts)
    found = find_guidance(name_dir)
    _write_csv(out / "guidance_found.csv", FOUND_FIELDS, found)
    rows = draft(found, acts)
    _write_csv(out / "guidance_draft.csv", LEDGER_FIELDS, rows)
    problems = check_ledger(name_dir / "guidance.csv", name_dir, acts)
    L = [f"# Guidance ledger: {ticker}", "",
         f"Built {dt.date.today().isoformat()} by tools/guidance.py (no AI). Drafts are guesses read from the words: check each row.", "",
         f"- XBRL actuals: {len(acts)} rows" + (f" from {facts.relative_to(pod).as_posix() if facts.is_relative_to(pod) else facts.name}"
                                                if facts else _no_facts_hint(pod)),
         f"- Press releases read: {len(press_releases(name_dir))}; guidance lines found: {len(found)}"
         + ("" if press_releases(name_dir) else _no_releases_hint(name_dir)),
         f"- Draft rows with a GAAP actual filled in: {sum(1 for r in rows if r['actual'])}; "
         f"adjusted rows pending: {sum(1 for r in rows if r['basis'] == 'adjusted')}", ""]
    if (name_dir / "guidance.csv").exists():
        L += ["## Check of guidance.csv (cite or drop)", ""]
        L += [f"- {p}" for p in problems] or ["PASS: every row has its exact words in raw/, and GAAP actuals match the SEC."]
    else:
        L += ["No guidance.csv yet. Copy the rows you accept from packet/guidance_draft.csv into guidance.csv."]
    if found:
        L += ["", "## Guidance lines found (word for word)", "", "| Given on | Period | Metric | Basis | Range | Quote | Source |",
              "|---|---|---|---|---|---|---|"]
        for f in found:
            rng = f["low"] if f["low"] == f["high"] else f"{f['low']} to {f['high']}"
            L.append(f"| {f['given_on']} | {f['period']} | {f['metric']} | {f['basis']} | {rng} {f['unit']} | "
                     f"\"{f['quote'].replace('|', '/')}\" | {f['source']} |")
    text = "\n".join(L) + "\n"
    (out / "guidance_check.md").write_text(text, encoding="utf-8")
    return text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="names/TICKER, or 'all'")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    dirs = sorted(d for d in (pod / "names").iterdir() if d.is_dir()) if a.target == "all" else [Path(a.target)]
    bad = 0
    for d in dirs:
        text = build(d, pod)
        if a.target == "all":
            first = text.splitlines()
            print(f"{d.name}: " + "; ".join(x[2:] for x in first if x.startswith("- XBRL") or x.startswith("- Press")))
        else:
            print(text)
        bad += "## Check of guidance.csv" in text and "PASS:" not in text
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
