"""What changed: call against call, filing against filing, footnotes, and insider trades. Plain Python, no AI.

Builds names/TICKER/packet/changes.md, which the management check (A4) reads and explains. Everything here is
mechanical and the same every time; the judgement about what it means is A4's (as a draft) and yours.

    calls        the two newest earnings calls side by side: your KPI words and the sector pack's (mentions per
                 call, NEW or VANISHED), and phrases said 3+ times in one call but never in the other
    metrics      table lines (a label followed by numbers) in the older 10-Q/10-K that are gone from the newer
                 one, and new ones: management sometimes stops reporting a number just before it turns bad
    definitions  sentences that define a term ("we define ...", "... is defined as ...") that changed or vanished
    footnotes    from the tagged SEC numbers: inventory days, stock pay as a share of revenue, diluted share count
                 growth, purchase commitments; plus sentences about useful lives (depreciation) that changed
    insiders     Form 4 and Form 144: planned (10b5-1) sales are counted but not flagged; clustered open-market
                 buys, a first sale by a top executive outside a plan, and big planned-sale notices are flagged
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filing_diff  # noqa: E402
import sector_pack  # noqa: E402
import short_panel  # noqa: E402
import transcript as tr  # noqa: E402
import xbrl  # noqa: E402
from rawtext import UnreadableFile, read_text  # noqa: E402

POD = Path(__file__).resolve().parent.parent
ROW = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 ,&'()/\-]{3,70}?)[\s:|$]*[\(\$]?-?\d[\d,.]*")
DEFINE = re.compile(r"(?i)\b(we define|is defined as|are defined as|we refer to|which we call|non-gaap)\b")
USEFUL = re.compile(r"(?i)useful li(fe|ves)")
MIN_SALE = 250_000          # a discretionary sale below this ($) is too small to flag
TOP = re.compile(r"(?i)\b(chief executive|ceo|chief financial|cfo|president|chief operating|coo)\b")


def _date_of(p: Path) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", p.parent.name)
    return m.group(1) if m else ""


def _raw(name_dir: Path, pat: str) -> list[Path]:
    raw = name_dir / "raw"
    if not raw.exists():
        return []
    return sorted((p for p in raw.rglob("*") if p.is_file() and re.search(pat, p.name, re.I)),
                  key=lambda p: (_date_of(p), p.name))


def _text(p: Path) -> str:
    try:
        return read_text(p)
    except (UnreadableFile, OSError):
        return ""


def calls(name_dir: Path, pod: Path) -> list[str]:
    files = _raw(name_dir, r"transcript|(?:^|_)call(?:_|\b)")
    if len(files) < 2:
        return [f"Fewer than two call transcripts ({len(files)}), so there is nothing to compare yet."]
    a, b = files[-2], files[-1]
    terms = []
    kt = name_dir / "kpi_terms.txt"
    if kt.exists():
        terms += [x.strip() for x in kt.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    try:
        terms += [x for x in sector_pack.for_ticker(name_dir.name, pod).get("kpi_terms", []) if x not in terms]
    except (Exception, SystemExit):   # no pack on disk: your own terms only
        pass
    body = tr.compare([(f"{a.parent.name} call", tr.spoken(_text(a))), (f"{b.parent.name} call", tr.spoken(_text(b)))],
                      terms[:40])
    body = body.replace("# Call comparison", "### Call comparison", 1).replace("\n## ", "\n#### ")
    return [f"Older call: [src: {a.parent.name}/{a.name}]", f"Newer call: [src: {b.parent.name}/{b.name}]", "", body]


def row_labels(text: str) -> set[str]:
    out = set()
    for line in text.splitlines():
        m = ROW.match(line)
        if m:
            lab = re.sub(r"\s+", " ", m.group(1)).strip(" ,:|$(").lower()
            if 4 <= len(lab) <= 70 and not lab.startswith(("page", "table of", "item ")):
                out.add(lab)
    return out


def filings(name_dir: Path) -> tuple[list[str], list[str]]:
    files = _raw(name_dir, r"_SEC_(10-?Q|10-?K|20-?F)")
    if len(files) < 2:
        return ([f"Fewer than two quarterly or annual reports ({len(files)}), so nothing to compare yet."], [])
    a, b = files[-2], files[-1]
    ta, tb = _text(a), _text(b)
    la, lb = row_labels(ta), row_labels(tb)
    gone, new = sorted(la - lb), sorted(lb - la)
    src = f"[src: {a.parent.name}/{a.name}] vs [src: {b.parent.name}/{b.name}]"
    met = [f"Compared {src}.", "", f"#### Table lines in the older report that are gone from the newer one ({len(gone)})"]
    met += [f"- {x}" for x in gone[:25]] or ["- none"]
    met += ["", f"#### New table lines ({len(new)})"] + ([f"- {x}" for x in new[:25]] or ["- none"])
    sa = [s for s in filing_diff.sentences(ta) if DEFINE.search(s) or USEFUL.search(s)]
    sb = [s for s in filing_diff.sentences(tb) if DEFINE.search(s) or USEFUL.search(s)]
    d = filing_diff.diff(" ".join(sa), " ".join(sb))
    defs = []
    for k, label in (("changed", "Changed"), ("removed", "Gone"), ("added", "New")):
        for x in (d.get(k) or [])[:8]:
            line = x if isinstance(x, str) else " → ".join(str(y) for y in x[:2]) if isinstance(x, (list, tuple)) else str(x)
            defs.append(f"- {label}: {line[:400]}")
    return met, defs or ["- no definition or useful-life sentences changed"]


def _ratio_series(facts: dict) -> list[str]:
    out = []
    inv = xbrl.instants(facts, ["InventoryNet"])
    cogs = {e: v for s, e, v, _, _ in xbrl.quarterly(facts, ["CostOfRevenue", "CostOfGoodsAndServicesSold"])}
    dio = [(d, v / (cogs[d] / 91)) for d, v, _ in inv if cogs.get(d)]
    if len(dio) >= 2:
        (d0, a), (d1, b) = dio[-2], dio[-1]
        flag = " FLAG: up more than 20%" if b > a * 1.2 else ""
        out.append(f"- Inventory days (inventory / cost of sales per day): {a:.0f} at {d0} → {b:.0f} at {d1}{flag} [calc]")
    rev = {e: v for s, e, v, _, _ in xbrl.quarterly(facts, ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"])}
    sbc = [(e, v) for s, e, v, _, _ in xbrl.quarterly(facts, ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"])]
    pct = [(e, v / rev[e] * 100) for e, v in sbc if rev.get(e)]
    if len(pct) >= 2:
        out.append(f"- Stock pay as % of revenue: {pct[-2][1]:.1f}% ({pct[-2][0]}) → {pct[-1][1]:.1f}% ({pct[-1][0]}) [calc]")
    sh = [(e, v) for s, e, v, _, _ in xbrl.quarterly(facts, ["WeightedAverageNumberOfDilutedSharesOutstanding"])]
    if len(sh) >= 5 and sh[-5][1]:
        g = (sh[-1][1] / sh[-5][1] - 1) * 100
        out.append(f"- Diluted shares, year on year: {g:+.1f}% (to {sh[-1][0]}){' FLAG: dilution above 5%' if g > 5 else ''} [calc]")
    po = xbrl.instants(facts, ["UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "PurchaseObligation"])
    if len(po) >= 2:
        (d0, a, _), (d1, b, _) = po[-2], po[-1]
        out.append(f"- Purchase commitments (promises to buy, not on the balance sheet): ${a / 1e9:,.2f}bn at {d0} → "
                   f"${b / 1e9:,.2f}bn at {d1} [calc]")
    return out


def footnotes(name_dir: Path, pod: Path) -> list[str]:
    facts = xbrl.load(pod, name_dir.name)
    if not facts:
        return ["- No SEC tagged numbers saved for this name yet (daily.sh fetches them)."]
    return _ratio_series(facts) or ["- The tagged numbers don't cover inventory, stock pay, share count or commitments."]


def insiders(name_dir: Path, as_of: dt.date) -> list[dict]:
    """Insider flags with numbered reasoning. Planned (10b5-1) sales are counted, never flagged."""
    trades = []
    for p in _raw(name_dir, r"_SEC_FORM\s?4"):
        trades += short_panel.form4_trades(p)
    flags = []
    cut = (as_of - dt.timedelta(days=90)).isoformat()
    buys = [t for t in trades if t["code"] == "P" and t["date"] >= cut]
    planned = [t for t in trades if t["code"] == "S" and t["plan"] and t["date"] >= cut]
    for t in buys:
        near = {x["who"] for x in buys if abs((dt.date.fromisoformat(x["date"]) - dt.date.fromisoformat(t["date"])).days) <= 30}
        if len(near) >= 2:
            flags.append({"title": f"Cluster of open-market buys: {len(near)} insiders within 30 days", "steps": [
                f"{', '.join(sorted(near))} bought shares in the market within 30 days of each other (Form 4, code P).",
                "Insiders buy with their own money for one reason; several at once is rarer than a lone buy.",
                "Weakest link: small buys can be for show; check the size against each person's pay."]})
            break
    for t in [x for x in trades if x["code"] == "S" and not x["plan"] and x["date"] >= cut and TOP.search(x["role"] or "")
              and (x["price"] is None or x["shares"] * x["price"] >= MIN_SALE)]:
        earlier = [x for x in trades if x["who"] == t["who"] and x["code"] == "S" and x["date"] < t["date"]
                   and x["date"] >= (dt.date.fromisoformat(t["date"]) - dt.timedelta(days=365)).isoformat()]
        if not earlier:
            flags.append({"title": f"First sale in a year by {t['who']} ({t['role']}), outside a trading plan", "steps": [
                f"{t['who']} sold {t['shares']:,.0f} shares on {t['date']} and the Form 4 does not tick the 10b5-1 box.",
                "A top executive's first discretionary sale in a year is more telling than a scheduled one.",
                "Weakest link: taxes, a house or diversification explain most sales; the pod only sees the forms on file."]})
    big = []
    for p in _raw(name_dir, r"_SEC_FORM\s?144"):
        n = short_panel.form144_notice(p)
        if n and (n.get("value") or 0) >= 10e6 and (n.get("sale_date") or "") >= cut[:10]:
            big.append(n)
    for n in big[:2]:
        flags.append({"title": f"Large planned sale notice: ${n['value'] / 1e6:,.0f}m by {n['who'] or 'an insider'}", "steps": [
            f"A Form 144 says {n['who'] or 'an insider'} plans to sell about ${n['value'] / 1e6:,.0f}m of stock around "
            f"{n['sale_date']}.",
            "Big holders selling after a lock-up or a run-up add supply the market has to absorb.",
            "Weakest link: a Form 144 is a notice, not a sale; some are never used."]})
    flags.append({"title": None, "count_planned": len(planned)})
    return flags


def build(name_dir: Path, pod: Path = POD, as_of: dt.date | None = None) -> Path:
    as_of = as_of or dt.date.today()
    met, defs = filings(name_dir)
    ins = insiders(name_dir, as_of)
    planned = ins.pop()["count_planned"]
    L = [f"# What changed: {name_dir.name} (mechanical)", "",
         "Built by tools/changes.py from raw/ and the SEC's tagged numbers. Facts and counts only: what they mean "
         "is for the management check and for you.", "",
         "## Call against call", *calls(name_dir, pod), "",
         "## Numbers that appeared or disappeared in the reports", *met, "",
         "## Definitions and useful lives that changed", *defs, "",
         "## Footnote numbers", *footnotes(name_dir, pod), "",
         "## Insider trades (last 90 days)", f"- Planned (10b5-1) sales counted but not flagged: {planned}"]
    for f in ins:
        L += [f"- **{f['title']}**", "  Reasoning:"] + [f"  {i}. {s}" for i, s in enumerate(f["steps"], 1)]
    if not ins:
        L.append("- No insider flags.")
    out = name_dir / "packet" / "changes.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="names/TICKER or all")
    a = ap.parse_args(argv)
    dirs = sorted(p for p in (POD / "names").glob("*") if p.is_dir()) if a.target == "all" else [Path(a.target)]
    for d in dirs:
        try:
            print(build(d))
        except Exception as ex:   # one odd folder must not stop the rest
            print(f"{d.name}: skipped ({ex})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
