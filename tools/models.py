"""Consensus model next to your model, kept over time. OPTIONAL. No AI, no trading.

Why: a record of what the Street's model said and what yours said, on the same lines and periods, so you can
see the gap today and how both moved since. Nothing here is required: the Valuation section shows an empty
state until you add a file.

Where the numbers come from:
    Consensus   every consensus export you dropped in, each one dated by the raw/ folder it was filed into
                (raw/YYYY-MM-DD/...consensus... or ...BBG_EE... or ...CIQ...EST..., CSV or Excel), plus
                names/TICKER/consensus.csv if you keep one by hand (metric,period,value[,source,as_of]).
                A wide export works: first column the line name, one column per period (FY2027, Q3-26, ...).
                It is licensed data (house rule 8): it stays on your Mac and is never published.
    Your model  names/TICKER/estimates.csv (metric,period,value,reasoning), your own numbers. Each time you save
                it from the app a dated copy goes to names/TICKER/models/ours_YYYY-MM-DD.csv, so your past
                numbers stay on record. Agents never write either (they are guarded like your other files).

Line names and periods are matched loosely (tools/variant_table.py): "Revenue ($m)" = "revenue $m",
FY27 = FY2027, Q3-26 = 2026Q3.

Usage:
    python3 tools/models.py names/CBRS          # the side-by-side table and how both moved
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import rules_sheet as rs  # noqa: E402
import variant_table as vt  # noqa: E402
from rawtext import UnreadableFile, read_text  # noqa: E402

e = html.escape
CONSENSUS_RE = re.compile(r"(?i)BBG_EE|BBG.*\bEE\b|CIQ.*EST|consensus")


def _day(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def consensus_files(d: Path, as_of: dt.date | None = None) -> list[tuple[dt.date, Path]]:
    """Every consensus export for this name, oldest first, dated by the day it arrived."""
    out = []
    raw = d / "raw"
    if raw.exists():
        for p in raw.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".csv", ".xlsx") and CONSENSUS_RE.search(p.name):
                day = _day(p.relative_to(raw).parts[0]) if len(p.relative_to(raw).parts) > 1 else None
                if day and (as_of is None or day <= as_of):
                    out.append((day, p))
    hand = d / "consensus.csv"
    if hand.exists():
        days = [x for x in (_day(r.get("as_of", "")) for r in vt._rows(hand)) if x]
        day = max(days) if days else dt.date.fromtimestamp(hand.stat().st_mtime)
        if as_of is None or day <= as_of:
            out.append((day, hand))
    return sorted(out, key=lambda x: (x[0], x[1].name))


def parse_long(p: Path) -> dict[tuple[str, str], tuple[float, str]]:
    out = {}
    for r in vt._rows(p):
        per, _ = vt.norm_period(r.get("period", ""))
        v = rs.to_number(r.get("value", ""))
        if per and v is not None and r.get("metric"):
            out[(vt.norm_metric(r["metric"]), per)] = (v, r["metric"])
    return out


def parse_wide(p: Path) -> dict[tuple[str, str], tuple[float, str]]:
    """A wide export (CSV or Excel): line names down the first column, one column per period."""
    try:
        text = read_text(p)
    except (UnreadableFile, OSError):
        return {}
    out: dict[tuple[str, str], tuple[float, str]] = {}
    header = None
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(" | ")]
        if len(cells) == 1 and "," in cells[0]:
            cells = [c.strip() for c in next(csv.reader([cells[0]]))]
        if not any(cells):
            continue
        pers = [vt.norm_period(c)[0] for c in cells[1:]]
        if header is None:
            if any(pers):
                header = pers
            continue
        name = vt.norm_metric(cells[0])
        if not name or name == "note":
            continue
        for per, c in zip(header, cells[1:]):
            v = rs.to_number(c)
            if per and v is not None:
                out[(name, per)] = (v, cells[0])
    return out


def parse(p: Path) -> dict[tuple[str, str], tuple[float, str]]:
    if p.name == "consensus.csv" or "period" in (p.read_text(encoding="utf-8-sig", errors="replace")[:300].lower()
                                                if p.suffix.lower() == ".csv" else ""):
        got = parse_long(p)
        if got:
            return got
    return parse_wide(p)


def ours_files(d: Path, as_of: dt.date | None = None) -> list[tuple[dt.date, Path]]:
    folder = d / "models"
    out = []
    if folder.exists():
        for p in folder.glob("ours_*.csv"):
            day = _day(p.stem[5:])
            if day and (as_of is None or day <= as_of):
                out.append((day, p))
    return sorted(out)


def snapshot_ours(name_dir: Path, today: dt.date | None = None) -> Path | None:
    """A dated copy of estimates.csv (your own numbers, byte for byte). One per day: a later save that day replaces it."""
    src = name_dir / "estimates.csv"
    if not src.exists():
        return None
    today = today or dt.date.today()
    dest = name_dir / "models" / f"ours_{today.isoformat()}.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    return dest


def compare(name_dir: str | Path, as_of: dt.date | None = None) -> dict:
    d = Path(name_dir)
    as_of = as_of or dt.date.today()
    cons_files = consensus_files(d, as_of)
    cons = parse(cons_files[-1][1]) if cons_files else {}
    ours = parse_long(d / "estimates.csv")
    keys = sorted(set(cons) | set(ours), key=lambda k: (k[0], k[1]))
    rows = []
    for k in keys:
        c, o = cons.get(k), ours.get(k)
        gap = (o[0] - c[0]) / abs(c[0]) * 100 if c and o and c[0] else None
        rows.append({"metric": (o or c)[1], "period": k[1], "consensus": c[0] if c else None,
                     "ours": o[0] if o else None, "gap_pct": gap})
    big = max((r for r in rows if r["gap_pct"] is not None), key=lambda r: abs(r["gap_pct"]), default=None)
    for r in rows:
        r["widest"] = r is big
    moves = []
    if len(cons_files) >= 2:
        first = parse(cons_files[0][1])
        for k, (v, label) in cons.items():
            if k in first and first[k][0] and first[k][0] != v:
                moves.append({"who": "Consensus", "metric": label, "period": k[1], "from": first[k][0], "to": v,
                              "since": cons_files[0][0], "pct": (v - first[k][0]) / abs(first[k][0]) * 100})
    snaps = ours_files(d, as_of)
    if snaps:
        first = parse_long(snaps[0][1])
        for k, (v, label) in ours.items():
            if k in first and first[k][0] and first[k][0] != v:
                moves.append({"who": "You", "metric": label, "period": k[1], "from": first[k][0], "to": v,
                              "since": snaps[0][0], "pct": (v - first[k][0]) / abs(first[k][0]) * 100})
    moves.sort(key=lambda m: -abs(m["pct"]))
    return {"rows": rows, "consensus_from": cons_files[-1] if cons_files else None,
            "consensus_count": len(cons_files), "ours_count": len(snaps), "moves": moves[:10],
            "has_ours": bool(ours)}


def _n(v: float | None) -> str:
    if v is None:
        return "<span class='muted'>–</span>"
    return f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"


def render(name_dir: Path, as_of: dt.date | None = None, ticker: str = "") -> str:
    """The 'Consensus model vs your model' block for the Valuation section. Information only."""
    c = compare(name_dir, as_of)
    t = e(ticker or Path(name_dir).name)
    add = (f"<label class='run ghost' style='cursor:pointer'>Add a consensus model<input type='file' accept='.csv,.xlsx' "
           f"hidden onchange=\"addModel(this,'{t}')\"></label>")
    mine = f"<button class='run ghost' onclick=\"openEstimates('{t}')\">Edit my model</button>"
    if not c["rows"]:
        return ("<div class='subpanel'><div class='subhead'>Consensus model and your model</div>"
                "<div class='empty'><span>Optional. Keep the Street's model on record next to yours: export the "
                "consensus model from Bloomberg (CSV or Excel, line names down the side, periods across the top) and "
                "add it here. Each file is dated and locked, so you can see later how both moved.</span>"
                f"<div>{add}{mine}</div></div></div>")
    src = c["consensus_from"]
    when = f"{src[0]:%-d %b %Y}" if src else ""
    rows = []
    for r in c["rows"]:
        gap = ("" if r["gap_pct"] is None else
               f"<span class='{'good' if r['gap_pct'] >= 0 else 'crit'}'>{r['gap_pct']:+.1f}%</span>")
        tag = " <span class='stag warn'>widest gap</span>" if r["widest"] else ""
        rows.append(f"<tr{' class=big' if r['widest'] else ''}><td>{e(r['metric'])}{tag}</td><td>{e(r['period'])}</td>"
                    f"<td class='n'>{_n(r['consensus'])}</td><td class='n ours'>{_n(r['ours'])}</td>"
                    f"<td class='n gap'>{gap}</td></tr>")
    moves = ""
    if c["moves"]:
        items = "".join(f"<li><b>{e(m['who'])}</b> · {e(m['metric'])} {e(m['period'])}: {_n(m['from'])} → {_n(m['to'])} "
                        f"<span class='{'good' if m['pct'] >= 0 else 'crit'}'>({m['pct']:+.1f}%)</span> "
                        f"<span class='muted'>since {m['since']:%-d %b}</span></li>" for m in c["moves"])
        moves = (f"<details style='margin-top:10px'><summary class='small'>How the numbers moved "
                 f"({c['consensus_count']} consensus file(s), {c['ours_count']} saved version(s) of yours)</summary>"
                 f"<ul class='small'>{items}</ul></details>")
    note = (f"Consensus from <span title='{e(src[1].name)}'>{e(dashboard.export_name(src[1].name))}</span> ({when}). Licensed data: it stays on this Mac. "
            if src else "No consensus file yet. ") + ("Your column is your estimates.csv." if c["has_ours"] else
                                                       "Your column fills from your estimates.")
    return (f"<div class='subpanel'><div class='row' style='align-items:baseline'><div class='subhead'>Consensus model and "
            f"your model</div><div>{add}{mine}</div></div><div class='scroll'><table class='model'><thead><tr><th>Line</th>"
            f"<th>Period</th><th class='n'>Consensus{(' · ' + when) if when else ''}</th><th class='n'>Yours</th>"
            f"<th class='n'>You vs consensus</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            f"<p class='small muted'>{note}</p>{moves}</div>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    a = ap.parse_args(argv)
    c = compare(Path(a.name_dir))
    if not c["rows"]:
        print("No consensus file and no estimates yet (this is optional).")
        return 0
    print(f"{'line':28} {'period':8} {'consensus':>12} {'yours':>12} {'gap':>8}")
    for r in c["rows"]:
        gap = f"{r['gap_pct']:+.1f}%" if r["gap_pct"] is not None else ""
        cv = "" if r["consensus"] is None else f"{r['consensus']:g}"
        ov = "" if r["ours"] is None else f"{r['ours']:g}"
        print(f"{r['metric'][:28]:28} {r['period']:8} {cv:>12} {ov:>12} {gap:>8}")
    for m in c["moves"]:
        print(f"{m['who']}: {m['metric']} {m['period']} {m['from']:g} -> {m['to']:g} ({m['pct']:+.1f}%) since {m['since']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
