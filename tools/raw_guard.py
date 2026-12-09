"""Raw guard: proves the raw inputs for a name were never edited.

House rule: raw files are dated the day they arrive and never changed.
This tool takes a fingerprint (SHA-256 hash) of every raw file and keeps it
in <name>/raw_manifest.json. If a file is later changed, its fingerprint no
longer matches and the guard says so.

Usage:
    python tools/raw_guard.py lock   names/CBRS   # fingerprint new files, make them read-only
    python tools/raw_guard.py verify names/CBRS   # check nothing changed
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

DATED = re.compile(r"^\d{4}-\d{2}-\d{2}$")


_SEEN: dict = {}


def sha256(path: Path) -> str:
    """Fingerprint of a file. Inside one long-running process (the app redraws every tab on each refresh) a file
    whose size, modified time and inode are unchanged is not re-read; a fresh `raw_guard.py verify` always re-reads."""
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        key = None
    if key and key in _SEEN:
        return _SEEN[key]
    h = _sha256(path)
    if key:
        _SEEN[key] = h
    return h


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest_path(name_dir: Path) -> Path:
    return name_dir / "raw_manifest.json"


def _load(name_dir: Path) -> dict:
    p = _manifest_path(name_dir)
    return json.loads(p.read_text()) if p.exists() else {}


def _raw_files(name_dir: Path) -> dict[str, Path]:
    raw = name_dir / "raw"
    if not raw.exists():
        return {}
    return {
        p.relative_to(raw).as_posix(): p
        for p in sorted(raw.rglob("*"))
        if p.is_file() and not p.name.startswith(".") and p.name != "README.md"
    }


def verify(name_dir: str | Path) -> dict[str, list[str]]:
    """Return problems found: changed, missing, unlocked (new, not yet fingerprinted), undated."""
    name_dir = Path(name_dir)
    manifest = _load(name_dir)
    files = _raw_files(name_dir)
    out = {"changed": [], "missing": [], "unlocked": [], "undated": []}
    for rel, entry in manifest.items():
        if rel not in files:
            out["missing"].append(rel)
        elif sha256(files[rel]) != entry["sha256"]:
            out["changed"].append(rel)
    for rel in files:
        if rel not in manifest:
            out["unlocked"].append(rel)
        if not DATED.match(rel.split("/")[0]) or "/" not in rel:
            out["undated"].append(rel)
    return out


def lock(name_dir: str | Path) -> list[str]:
    """Fingerprint any new raw files and make them read-only. Never re-fingerprints a changed file."""
    name_dir = Path(name_dir)
    problems = verify(name_dir)
    if problems["changed"] or problems["missing"]:
        raise SystemExit(
            "Refusing to lock: raw files were changed or deleted since they were locked:\n  "
            + "\n  ".join(problems["changed"] + problems["missing"])
        )
    manifest = _load(name_dir)
    files = _raw_files(name_dir)
    added = []
    today = dt.date.today().isoformat()
    for rel in problems["unlocked"]:
        p = files[rel]
        manifest[rel] = {"sha256": sha256(p), "locked_on": today}
        os.chmod(p, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # read-only
        added.append(rel)
    _manifest_path(name_dir).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return added


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["lock", "verify"])
    ap.add_argument("name_dir", help="the name's folder, e.g. names/CBRS")
    a = ap.parse_args(argv)
    if a.action == "lock":
        added = lock(a.name_dir)
        print(f"Locked {len(added)} new file(s).")
        for r in added:
            print("  +", r)
    probs = verify(a.name_dir)
    if probs["undated"]:
        print("WARNING: these raw files are not inside a dated folder (raw/YYYY-MM-DD/):")
        for r in probs["undated"]:
            print("  ", r)
    bad = probs["changed"] + probs["missing"]
    if bad:
        print("FAIL: raw files changed or deleted after locking:")
        for r in probs["changed"]:
            print("   changed:", r)
        for r in probs["missing"]:
            print("   missing:", r)
        return 1
    if probs["unlocked"] and a.action == "verify":
        print(f"Note: {len(probs['unlocked'])} raw file(s) not locked yet. Run: raw_guard.py lock {a.name_dir}")
    print("OK: every locked raw file is unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
