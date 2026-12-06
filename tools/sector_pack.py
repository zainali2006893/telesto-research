"""Sector packs: which sector briefing each name gets, and the settings tools read from it. No AI.

The pod knows nothing about any sector. Sector knowledge lives in sectors/<pack>/:
    pack.md    the briefing agents read (questions, data sources, base rates, valuation fit)
    pack.json  the bits tools use: benchmarks, kpi_terms, fact_topics, metrics, trackers, valuation

Every name gets the core pack. A name's own pack comes from the "sector" column of watchlist.csv
(blank = core only). Lists in a pack are added to core's lists, never replacing them.

Usage:
    python tools/sector_pack.py list              # packs on disk
    python tools/sector_pack.py show CBRS         # what CBRS gets (merged core + its pack)
    python tools/sector_pack.py check             # every pack is well formed (PASS / FAIL)
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
LIST_KEYS = ["benchmarks", "kpi_terms", "fact_topics", "metrics", "trackers"]
REQUIRED = ["name", "title", "extends"] + LIST_KEYS + ["valuation", "valuation_note"]
PACK_MD_SECTIONS = ["## 1.", "## 2.", "## 3.", "## 4."]


def packs_dir(pod: Path = POD) -> Path:
    return pod / "sectors"


def available(pod: Path = POD) -> list[str]:
    d = packs_dir(pod)
    return sorted(p.name for p in d.iterdir() if (p / "pack.json").exists() and not p.name.startswith("_")) \
        if d.exists() else []


def read_pack(name: str, pod: Path = POD) -> dict:
    p = packs_dir(pod) / name / "pack.json"
    if not p.exists():
        raise SystemExit(f"No sector pack '{name}'. Packs on disk: {', '.join(available(pod)) or 'none'}")
    data = json.loads(p.read_text(encoding="utf-8"))
    data["_md"] = (p.parent / "pack.md").read_text(encoding="utf-8") if (p.parent / "pack.md").exists() else ""
    return data


def _merge_list(a: list, b: list) -> list:
    out = list(a)
    for x in b:
        if x not in out:
            out.append(x)
    return out


def load(name: str | None, pod: Path = POD) -> dict:
    """Core merged with the named pack. name None / '' / 'core' gives core alone."""
    core = read_pack("core", pod)
    merged = {k: v for k, v in core.items()}
    merged["packs"] = ["core"]
    merged["md"] = [("core", core["_md"])]
    if name and name != "core":
        pack = read_pack(name, pod)
        for k in LIST_KEYS:
            merged[k] = _merge_list(merged.get(k, []), pack.get(k, []))
        for k in ("name", "title", "valuation", "valuation_note"):
            if pack.get(k):
                merged[k] = pack[k]
        merged["packs"].append(name)
        merged["md"].append((name, pack["_md"]))
    return merged


def sector_of(ticker: str, pod: Path = POD) -> str:
    """The sector column for this ticker in watchlist.csv ('' if none)."""
    wl = pod / "watchlist.csv"
    if not wl.exists():
        return ""
    with open(wl, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if (row.get("ticker") or "").strip().upper() == ticker.upper():
                return (row.get("sector") or "").strip()
    return ""


def for_ticker(ticker: str, pod: Path = POD) -> dict:
    return load(sector_of(ticker, pod) or None, pod)


def sectors_in_watchlist(pod: Path = POD) -> list[str]:
    wl = pod / "watchlist.csv"
    out = []
    if wl.exists():
        with open(wl, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                s = (row.get("sector") or "").strip()
                if s and s not in out:
                    out.append(s)
    return out


def all_benchmarks(pod: Path = POD) -> list[str]:
    """Core benchmarks plus those of every pack used in the watchlist."""
    out = list(load(None, pod)["benchmarks"])
    for s in sectors_in_watchlist(pod):
        try:
            out = _merge_list(out, read_pack(s, pod)["benchmarks"])
        except SystemExit:
            continue
    return out


def tw_revenue_companies(pod: Path = POD) -> list[dict]:
    """Taiwan revenue companies from the packs of every sector on the watchlist (deduplicated by code)."""
    out, seen = [], set()
    for s in ["core"] + sectors_in_watchlist(pod):
        try:
            entries = read_pack(s, pod).get("tw_revenue") or []
        except SystemExit:
            continue
        for e in entries:
            if isinstance(e, dict) and str(e.get("code", "")).strip() and str(e["code"]) not in seen:
                seen.add(str(e["code"]))
                out.append(e)
    return out


def bundle_text(merged: dict) -> str:
    """The text agents read: core briefing then the sector briefing."""
    parts = [f"Sector packs for this name: {' + '.join(merged['packs'])}.", ""]
    for name, md in merged["md"]:
        parts += [f"--- pack: {name} ---", md.rstrip(), ""]
    return "\n".join(parts)


def set_sector(ticker: str, sector: str, pod: Path = POD) -> str:
    """Write the sector into watchlist.csv (adds the column, or a row for a new ticker)."""
    if sector and sector != "core":
        read_pack(sector, pod)  # fails loudly if unknown
    wl = pod / "watchlist.csv"
    rows, head = [], ["ticker", "company", "aliases", "theme", "core", "sector"]
    if wl.exists():
        with open(wl, newline="", encoding="utf-8-sig") as f:
            r = csv.DictReader(f)
            head = list(r.fieldnames or head)
            rows = list(r)
    if "sector" not in head:
        head.append("sector")
    found = False
    for row in rows:
        if (row.get("ticker") or "").strip().upper() == ticker.upper():
            row["sector"] = sector
            found = True
    if not found:
        rows.append({"ticker": ticker.upper(), "sector": sector})
    with open(wl, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=head, lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") or "" for k in head})
    return "updated" if found else "added"


def check(pod: Path = POD) -> list[str]:
    problems = []
    for d in sorted(packs_dir(pod).iterdir()):
        if not d.is_dir():
            continue
        pj, pm = d / "pack.json", d / "pack.md"
        if not pj.exists() or not pm.exists():
            problems.append(f"{d.name}: needs both pack.json and pack.md")
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{d.name}/pack.json is not valid JSON: {e}")
            continue
        for k in REQUIRED:
            if k not in data:
                problems.append(f"{d.name}/pack.json: missing key '{k}'")
        for k in LIST_KEYS:
            if k in data and not isinstance(data[k], list):
                problems.append(f"{d.name}/pack.json: '{k}' must be a list")
        if d.name.startswith("_"):
            continue  # the blank template is allowed to be blank
        if data.get("name") != d.name:
            problems.append(f"{d.name}/pack.json: name should be '{d.name}'")
        if d.name != "core" and data.get("extends") != "core":
            problems.append(f"{d.name}/pack.json: extends should be 'core'")
        for m in data.get("metrics", []):
            if not isinstance(m, dict) or not m.get("metric") or not m.get("why"):
                problems.append(f"{d.name}/pack.json: each metric needs 'metric' and 'why'")
        md = pm.read_text(encoding="utf-8")
        for s in PACK_MD_SECTIONS:
            if s not in md:
                problems.append(f"{d.name}/pack.md: missing section starting '{s}'")
        # Base rates must carry a source: every filled table row in the base-rate section needs a link or a citation
        if "Base rates" in md:
            sect = md.split("Base rates", 1)[1].split("\n## ", 1)[0]
            for line in sect.splitlines():
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if line.startswith("|") and len(cells) >= 3 and not set(cells[0]) <= set("-: ") \
                        and cells[0].lower() != "base rate" and cells[1] and not cells[2]:
                    problems.append(f"{d.name}/pack.md: base rate with no source: {cells[0][:60]}")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "show", "check"])
    ap.add_argument("ticker", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for name in available():
            print(f"{name:20} {read_pack(name)['title']}")
        return 0
    if a.cmd == "show":
        if not a.ticker:
            ap.error("show needs a ticker")
        m = for_ticker(a.ticker)
        print(f"{a.ticker.upper()}: packs {' + '.join(m['packs'])}")
        for k in LIST_KEYS:
            vals = [x["metric"] if isinstance(x, dict) else x for x in m[k]]
            print(f"  {k}: {', '.join(vals)}")
        print(f"  valuation: {m['valuation']} ({m['valuation_note']})")
        return 0
    probs = check()
    print("PASS: every sector pack is well formed" if not probs else "FAIL\n" + "\n".join(f"- {p}" for p in probs))
    return 0 if not probs else 1


if __name__ == "__main__":
    sys.exit(main())
