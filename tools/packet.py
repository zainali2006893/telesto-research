"""Packet builder: one-stop summary for a name, assembled from the other tools. No AI.

Builds names/TICKER/packet/ with:
    packet.md                   the summary (below)
    guidance_check.md (+ csvs)  the guidance ledger from tools/guidance.py (built today only)
    short_panel.md              the short-side panel from tools/short_panel.py
    transcripts/<call>.csv      every transcript split into turns (prepared vs Q&A, by speaker)
    risk_factor_diff.md         what changed in risk factors between the two latest 10-Q/10-K filings

packet.md contains:
    status and Gatekeeper table · price and returns vs benchmarks · reported numbers over time
    (from metrics.csv, each with its source) · your estimates · guidance accuracy · earnings card
    scores · each call's shape (turns, analyst questions, words) · KPI terms by call
    (if kpi_terms.txt exists) · an inventory of every raw file by date

Every figure in the packet comes from a dated raw file or a file you keep, and says which.

Usage:
    python tools/packet.py names/CBRS
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import earnings  # noqa: E402
import filing_diff  # noqa: E402
import gatekeeper  # noqa: E402
import guidance  # noqa: E402
import monitor  # noqa: E402
import rules_sheet as rs  # noqa: E402
import sector_pack  # noqa: E402
import short_panel  # noqa: E402
import transcript as tr  # noqa: E402
from rawtext import UnreadableFile, raw_files, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent


def _kind(p: Path) -> str:
    """Source/type from the Filer's naming (TICKER_SOURCE_TYPE_...), else a guess from the name."""
    m = re.match(r"^[A-Z0-9.\-]+_([A-Z]+)_([A-Z0-9]+)", p.name)
    if m:
        return f"{m.group(1)} {m.group(2)}"
    low = p.name.lower()
    if "transcript" in low:
        return "TRANSCRIPT CALL"
    for code in ("10q", "10k", "10-q", "10-k"):
        if code in low:
            return "SEC " + code.replace("-", "").upper()
    return "?"


def returns(prices: list[tuple[dt.date, float]], days: int) -> float | None:
    if not prices:
        return None
    end_d, end_p = prices[-1]
    start = [p for d, p in prices if d <= end_d - dt.timedelta(days=days)]
    return (end_p / start[-1] - 1) * 100 if start else None


def benchmarks_for(ticker: str, pod: Path) -> list[str]:
    """SPY and QQQ, plus the name's sector-pack ETFs (e.g. SMH only for semis names)."""
    if (pod / "sectors" / "core" / "pack.json").exists():
        try:
            return sector_pack.for_ticker(ticker, pod)["benchmarks"]
        except SystemExit:
            pass
    return ["SPY", "QQQ"]


def build(name_dir: str | Path, pod: Path | None = None, as_of: dt.date | None = None) -> Path:
    d = Path(name_dir)
    pod = pod or d.parent.parent
    as_of = as_of or dt.date.today()
    ticker = d.name
    out_dir = d / "packet"
    (out_dir / "transcripts").mkdir(parents=True, exist_ok=True)
    L = [f"# {ticker} packet", f"Built {as_of.isoformat()} from dated raw files and your own files. No AI.", ""]

    # Status and gates
    sheet = rs.parse(d / "rules_sheet.md") if (d / "rules_sheet.md").exists() else None
    if sheet:
        L += [f"Status: **{sheet.get('status') or '?'}** · direction {sheet.get('direction') or '?'}"
              f" · style {sheet.get('style') or '?'} · entry {sheet.get('entry date') or '-'}"
              f" at {sheet.get('entry price') or '-'} · target {sheet.get('target price') or '-'}", ""]
    L += gatekeeper.render(d, gatekeeper.evaluate(d)).splitlines()[2:] + [""]

    # Prices
    L += ["## Price and returns", ""]
    rows = []
    for sym in [ticker] + benchmarks_for(ticker, pod):
        pr = monitor.load_prices(pod / "data" / "prices" / f"{sym}.csv", as_of)
        if pr:
            r = [returns(pr, n) for n in (30, 91, 365)]
            rows.append(f"| {sym} | {pr[-1][1]:g} ({pr[-1][0].isoformat()}) | "
                        + " | ".join("" if x is None else f"{x:+.1f}%" for x in r) + " |")
    L += (["| Ticker | Last close | 1m | 3m | 12m |", "|---|---|---|---|---|"] + rows) if rows else \
         [f"No prices yet (data/prices/{ticker}.csv)."]
    L.append("")

    # Reported numbers over time
    L += ["## Reported numbers (metrics.csv)", ""]
    mpath = d / "metrics.csv"
    if mpath.exists():
        recs = [r for r in csv.DictReader(open(mpath, newline="", encoding="utf-8-sig"))
                if (r.get("date") or "")[:10] <= as_of.isoformat()]
        dates = sorted({r["date"][:10] for r in recs})[-10:]
        metrics = list(dict.fromkeys(r["metric"] for r in recs))
        grid = {(r["metric"], r["date"][:10]): r["value"] for r in recs}
        L += ["| Metric | " + " | ".join(dates) + " |", "|---" * (len(dates) + 1) + "|"]
        for m in metrics:
            L.append(f"| {m} | " + " | ".join(grid.get((m, x), "") for x in dates) + " |")
        L += ["", "Sources: " + "; ".join(sorted({f"{r['date'][:10]} {r.get('source', '')}" for r in recs})[-10:])]
    else:
        L.append("No metrics.csv yet.")
    L.append("")

    # Your estimates
    est = d / "estimates.csv"
    if est.exists():
        erows = list(csv.DictReader(open(est, newline="", encoding="utf-8-sig")))
        if erows:
            L += ["## Your estimates", "", "| Metric | Period | Value | Reasoning |", "|---|---|---|---|"]
            L += [f"| {r.get('metric')} | {r.get('period')} | {r.get('value')} | {r.get('reasoning', '')} |" for r in erows]
            L.append("")

    # Guidance and earnings cards
    for g in sorted(d.glob("guidance*.csv")):
        L += earnings.guidance(g).replace("# Guidance accuracy", "## Guidance accuracy").splitlines() + [""]
    if as_of >= dt.date.today():  # the ledger reads everything on file, so only for a packet built today
        check = guidance.build(d, pod)
        L += ["## Guidance ledger (press releases + SEC XBRL)", ""]
        L += [x for x in check.splitlines()[4:] if x.startswith("- ")][:3]
        L += ["", "Full ledger, draft rows and the cite-or-drop check: packet/guidance_check.md", ""]
    (out_dir / "short_panel.md").write_text(short_panel.render(d, pod, as_of), encoding="utf-8")
    L += ["Short-side panel (short interest, insider selling, lock-ups, red flags): packet/short_panel.md", ""]
    for card in sorted((d / "earnings_cards").glob("*.md")) if (d / "earnings_cards").exists() else []:
        if card.stem.endswith("_score"):
            continue
        L += earnings.score_card(card, as_of=as_of).replace("# Earnings card score", "## Earnings card")\
            .replace("# Earnings card:", "## Earnings card:").splitlines() + [""]

    # Transcripts
    files = raw_files(d / "raw") if (d / "raw").exists() else []
    calls = [p for p in files if _kind(p).startswith("TRANSCRIPT")]
    if calls:
        L += ["## Earnings calls", "", "| Call | Turns | Prepared words | Analyst questions | Mgmt answer words | Split file |",
              "|---|---|---|---|---|---|"]
        spoken = []
        for p in calls:
            try:
                turns = tr.split(read_text(p))
            except UnreadableFile:
                continue
            out = out_dir / "transcripts" / (p.stem + ".csv")
            tr.write_csv(turns, out)
            prep = sum(t.words for t in turns if t.section == "prepared")
            qs = sum(1 for t in turns if t.kind == "question")
            ans = sum(t.words for t in turns if t.kind == "answer")
            L.append(f"| {p.parent.name}/{p.name} | {len(turns)} | {prep} | {qs} | {ans} | transcripts/{out.name} |")
            spoken.append((p.stem, "\n".join(t.text for t in turns)))
        terms_file = d / "kpi_terms.txt"
        if terms_file.exists() and spoken:
            terms = [x.strip() for x in terms_file.read_text().splitlines() if x.strip() and not x.startswith("#")]
            cmp_text = tr.compare(spoken, terms).replace("\n## ", "\n#### ").replace("# Call comparison", "### KPI terms by call")
            L += [""] + cmp_text.splitlines()
        L.append("")

    # Risk factor diff between the two latest periodic filings
    periodic = [p for p in files if _kind(p) in ("SEC 10Q", "SEC 10K")]
    if len(periodic) >= 2:
        old, new = periodic[-2], periodic[-1]
        try:
            res = filing_diff.diff(
                filing_diff.section(read_text(old), filing_diff.RISK_START, filing_diff.RISK_END),
                filing_diff.section(read_text(new), filing_diff.RISK_START, filing_diff.RISK_END))
            (out_dir / "risk_factor_diff.md").write_text(filing_diff.render(res, old.name, new.name))
            L += ["## Risk factors: what changed", "",
                  f"{old.name} -> {new.name}: added {len(res['added'])}, removed {len(res['removed'])},"
                  f" changed {len(res['changed'])}. Full diff: risk_factor_diff.md", ""]
            L += [f"- ADDED: {s}" for s in res["added"]] + [f"- REMOVED: {s}" for s in res["removed"]]
            L += [f"- CHANGED: {m}" for _, _, m in res["changed"]] + [""]
        except SystemExit:
            L += ["## Risk factors", "", "Couldn't find an 'Item 1A. Risk Factors' section in the latest filings.", ""]

    # Inventory
    L += ["## Raw file inventory", "", "| Arrived | Kind | File |", "|---|---|---|"]
    L += [f"| {p.parent.name} | {_kind(p)} | {p.name} |" for p in files]
    (out_dir / "packet.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return out_dir / "packet.md"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", help="pod folder (default: two levels up from the name)")
    ap.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    a = ap.parse_args(argv)
    out = build(a.name_dir, Path(a.pod) if a.pod else None,
                dt.date.fromisoformat(a.as_of) if a.as_of else None)
    print(f"Built {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
