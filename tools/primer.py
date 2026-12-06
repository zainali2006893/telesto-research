"""State of the stack packet: everything on file for ONE layer of your supply-chain map, in one place, for your
own Substack primer. No AI. It gathers; it writes none of the primer (house rule 4).

For the layer you pick (the "## " headings of desk/supply_chain_map.md, numbered from 1) it lists:
  1. the companies on it, with the links, bottlenecks, hooks and "Why" lines you wrote
  2. where the money comes from and goes: the layers its customers and suppliers sit in (from your links)
  3. the latest sourced numbers per company (metrics.csv, tagged), and your own estimates (tagged [mine])
  4. the unit-economics hooks you wrote that are tracker series, with the latest value and 30/90-day change
  5. the read-throughs that reached these companies in the last 90 days (facts only)
  6. empty slots for the three parts that are yours: the dollar-flow map, the unit-economics comparison and
     the 90-day bottleneck matrix (who captures the rent, who gets squeezed)
Bloomberg and Capital IQ numbers are left out (house rule 8) and listed at the end.

Output: desk/primers/YYYY-MM-DD_layer<N>.md (private; desk/ is never in git).

Usage:
    python3 tools/primer.py --layer 2 [--as-of DATE]
    ./pod primer --layer 2
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read_throughs  # noqa: E402
import supply_map  # noqa: E402
import trackers  # noqa: E402

POD = Path(__file__).resolve().parent.parent
LICENSED = read_throughs.LICENSED


class NoLayer(Exception):
    pass


def _rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def latest_metrics(name_dir: Path, as_of: dt.date) -> tuple[list[str], list[str]]:
    """(lines, left out): newest value of each metric on or before as_of, with its source tag."""
    best: dict[str, dict] = {}
    left = []
    for r in _rows(name_dir / "metrics.csv"):
        if not r.get("date") or r["date"][:10] > as_of.isoformat():
            continue
        if LICENSED.search(r.get("source", "")):
            left.append(f"{name_dir.name} {r.get('metric', '')} ({r.get('source', '')[:60]})")
            continue
        if r.get("metric") and (r["metric"] not in best or r["date"] >= best[r["metric"]]["date"]):
            best[r["metric"]] = r
    t = name_dir.name
    lines = [f"- {m}: {r['value']} (public {r['date'][:10]}) {read_throughs._src_tag(t, r.get('source', ''), name_dir)}"
             for m, r in sorted(best.items())]
    return lines, left


def your_estimates(name_dir: Path) -> list[str]:
    return [f"- {r.get('metric', '')} {r.get('period', '')}: {r.get('value', '')} [mine]"
            for r in _rows(name_dir / "estimates.csv") if r.get("metric") and r.get("value")]


def hook_lines(hooks: list[str], pts: dict, as_of: dt.date) -> list[str]:
    out = []
    for h in hooks:
        m = re.match(r"(?i)tracker:\s*(\S+)", h)
        if not m:
            continue
        s = m.group(1).lower()
        series = pts.get(s)
        if not series:
            out.append(f"- {h}: no data in data/trackers/ yet")
            continue
        d, v = series[-1][0], series[-1][1]
        ch = []
        for days in (30, 90):
            old, c = trackers.change(series, days)
            if c is not None:
                ch.append(f"{c:+.1f}{' pts' if series[-1][2] in ('prob', 'pct', 'index_0_100') else '%'} over {days}d")
        out.append(f"- {h}: {v:g} [tracker: {s} {d.isoformat()}]" + (f" ({', '.join(ch)})" if ch else ""))
    return out


def build(pod: Path, layer: int, as_of: dt.date, out_dir: Path | None = None) -> Path:
    m = supply_map.load(pod)
    if not m.get("exists"):
        raise NoLayer("No supply-chain map yet: write desk/supply_chain_map.md first (Desk tab).")
    if not 1 <= layer <= len(m["layers"]):
        raise NoLayer(f"Pick a layer from 1 to {len(m['layers'])}: " + "; ".join(
            f"{i} {x}" for i, x in enumerate(m["layers"], 1)))
    name = m["layers"][layer - 1]
    nodes = [n for n in m["nodes"].values() if n.layer == name]
    if not nodes:
        raise NoLayer(f"Nobody is on layer {layer} ({name}) yet: add ### TICKER blocks under it in your map.")
    layer_of = {t: n.layer for t, n in m["nodes"].items()}
    pts = trackers.load_all(pod, as_of)
    lines = [f"# State of the stack packet: {name} ({as_of.isoformat()})", "",
             "Gathered by tools/primer.py from your supply-chain map and the data on file. No sentences are written for",
             "you: the three slots at the end are yours. Every number keeps its tag; [mine] is your own estimate.", "",
             f"Map dated {m['date'] or 'not dated'}. Companies on this layer: {', '.join(n.ticker for n in nodes)}.", "",
             "## 1. The companies and your links", ""]
    for n in nodes:
        lines += [f"### {n.ticker}", f"- Suppliers: {', '.join(n.suppliers) or '(none written)'}",
                  f"- Customers: {', '.join(n.customers) or '(none written)'}",
                  f"- Peers: {', '.join(n.peers) or '(none written)'}",
                  f"- Shared bottlenecks: {', '.join(n.bottlenecks) or '(none written)'}",
                  f"- Unit-economics hooks: {', '.join(n.hooks) or '(none written)'}"]
        if n.why:
            lines.append(f"- Your why: {n.why}")
        lines.append("")
    lines += ["## 2. Where the money comes from and goes (your links, by layer)", ""]
    for n in nodes:
        up: dict[str, list[str]] = {}
        down: dict[str, list[str]] = {}
        for ln in supply_map.links(m, n.ticker):
            where = layer_of.get(ln.other) or "not placed"
            if ln.relation == "supplier":
                up.setdefault(where, []).append(ln.other)
            elif ln.relation == "customer":
                down.setdefault(where, []).append(ln.other)
        fmt = lambda d: "; ".join(f"{k}: {', '.join(v)}" for k, v in sorted(d.items())) or "(none written)"  # noqa: E731
        lines += [f"- {n.ticker} is paid by: {fmt(down)}", f"- {n.ticker} pays: {fmt(up)}"]
    lines += ["", "## 3. Latest numbers on file", ""]
    left_out = []
    for n in nodes:
        d = pod / "names" / n.ticker
        lines.append(f"### {n.ticker}")
        if not d.is_dir():
            lines += ["- no names/ folder, so no numbers on file", ""]
            continue
        got, left = latest_metrics(d, as_of)
        left_out += left
        lines += got or ["- metrics.csv has no rows yet"]
        est = your_estimates(d)
        if est:
            lines += ["- Your estimates:"] + ["  " + x for x in est]
        lines.append("")
    lines += ["## 4. Unit-economics hooks with data", ""]
    hooks = [x for n in nodes for x in hook_lines(n.hooks, pts, as_of)]
    lines += hooks or ["- none of the hooks you wrote is a tracker series (write them as tracker:<series>)"]
    lines += ["", "## 5. Read-throughs in the last 90 days (facts only)", ""]
    cut = (as_of - dt.timedelta(days=90)).isoformat()
    tick = {n.ticker for n in nodes}
    seen = set()
    for r in read_throughs.load_index(pod):
        if r["date"] < cut or r["date"] > as_of.isoformat() or (r["source"] not in tick and r["target"] not in tick):
            continue
        key = (r["id"], r["target"])
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"- {r['date']} · {r['source']} -> {r['target']}: {r['headline']} ({r['relation']})")
    if not seen:
        lines.append("- none")
    lines += ["", "## 6. Yours to write", "",
              "### Dollar-flow map: where the money is moving across the stack", "", "[your words]", "",
              "### Unit-economics comparison: margins, capex intensity, backlog turns across peers", "", "[your words]", "",
              "### 90-day bottleneck matrix: who captures the rent, who gets squeezed", "", "[your words]", "",
              "## Left out (licensed data, house rule 8)", ""] + ([f"- {x}" for x in left_out] or ["- nothing"])
    out = (out_dir or pod / "desk" / "primers") / f"{as_of.isoformat()}_layer{layer}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layer", type=int, default=0)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    try:
        out = build(Path(a.pod), a.layer, as_of)
    except NoLayer as ex:
        print(ex)
        return 1
    print(f"Saved {out}. The write-up is yours.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
