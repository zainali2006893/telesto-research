"""Set up the folder for a new name from the templates.

Usage:
    python tools/new_name.py CBRS
    python tools/new_name.py CBRS --sector semis_ai_infra
Creates names/CBRS/ with memo.md, rules_sheet.md, notes/first_read.md and a
raw/ folder with today's dated subfolder ready for files.
--sector (a folder in sectors/) also writes the sector into watchlist.csv and seeds
kpi_terms.txt with the pack's KPI terms (core + sector). Without it the name gets core only
(and core's KPI terms).
Never overwrites a folder that already exists.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sector_pack  # noqa: E402

POD = Path(__file__).resolve().parent.parent


def create(ticker: str, names_dir: Path | None = None, sector: str | None = None, pod: Path | None = None) -> Path:
    ticker = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.\-]{1,12}", ticker):
        raise SystemExit(f"'{ticker}' doesn't look like a ticker")
    pod = pod or POD
    names_dir = names_dir or pod / "names"
    dest = names_dir / ticker
    if dest.exists():
        raise SystemExit(f"{dest} already exists; not touching it")
    has_packs = (pod / "sectors" / "core" / "pack.json").exists()
    pack = sector_pack.load(sector, pod) if has_packs else None  # an unknown sector fails before anything is made
    shutil.copytree(POD / "templates" / "name_folder", dest)
    for p in dest.rglob("*.md"):
        p.write_text(p.read_text(encoding="utf-8").replace("TICKER", ticker), encoding="utf-8")
    (dest / "raw" / dt.date.today().isoformat()).mkdir()
    (dest / "check_reports").mkdir()
    if pack is not None:
        (dest / "kpi_terms.txt").write_text("\n".join(pack["kpi_terms"]) + "\n", encoding="utf-8")
    if sector is not None:
        sector_pack.set_sector(ticker, "" if sector == "core" else sector, pod)
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("--sector", help="sector pack in sectors/ (e.g. semis_ai_infra, or core)")
    a = ap.parse_args(argv)
    dest = create(a.ticker, sector=a.sector)
    print(f"Created {dest}")
    if a.sector:
        print(f"Sector pack: {a.sector} (written to watchlist.csv; kpi_terms.txt seeded from the pack: edit freely)")
    else:
        print("No --sector given: the name gets the core pack only. Set the 'sector' column in watchlist.csv to change that.")
    print("Next: write notes/first_read.md, then drop raw files into raw/<today>/ and run raw_guard.py lock.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
