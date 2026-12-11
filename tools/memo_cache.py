"""In-memory cache for slow, pure page pieces (Python only, no AI).

The app redraws every tab on each refresh. Some pieces (the agent-output checker, credit, SEC XBRL reads) take
a second or more on a real pod but only change when their input files change. `cached` keeps the last answer
and reuses it while the files it depends on (their size and modified time) are the same. Nothing is written
to disk; a restart starts clean.

`disk_cached` (2026-12-11 speed pass) also keeps JSON-able answers in runs/cache/memo.json, so the first draw
after the app opens reuses them too. An answer counts only while its input files AND the pod's code (every
tools/*.py file's size and modified time: a `git pull` changes them) are the same as when it was worked out.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable

_STORE: dict = {}
MAX = 512


def signature(paths: Iterable[Path], dirs: Iterable[Path] = ()) -> tuple:
    """Size and modified time of each file, plus each folder and the folders directly inside it
    (a new raw/<date>/ folder or a new file in one changes these)."""
    out = []
    for p in paths:
        try:
            st = p.stat()
            out.append((str(p), st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((str(p), None, None))
    for d in dirs:
        try:
            out.append((str(d), d.stat().st_mtime_ns))
            for c in sorted(d.iterdir()):
                if c.is_dir():
                    out.append((str(c), c.stat().st_mtime_ns))
        except OSError:
            out.append((str(d), None))
    return tuple(out)


def cached(key: tuple, sig: tuple, fn: Callable[[], Any]) -> Any:
    hit = _STORE.get(key)
    if hit is not None and hit[0] == sig:
        return hit[1]
    val = fn()
    if len(_STORE) >= MAX:
        _STORE.clear()
    _STORE[key] = (sig, val)
    return val


def clear() -> None:
    flush()
    _STORE.clear()
    _DISK.clear()


_DISK: dict = {}          # pod folder -> {"path", "data", "dirty", "saved"}
DISK_MAX = 20_000         # entries kept on disk (one per agent file checked, one per raw file searched)
SAVE_EVERY = 2.0          # seconds between saves while answers are being worked out; the rest is saved at exit


def _save(d: dict) -> None:
    import json
    try:
        d["path"].parent.mkdir(parents=True, exist_ok=True)
        tmp = d["path"].with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d["data"]), encoding="utf-8")
        tmp.replace(d["path"])
        d["dirty"], d["saved"] = False, time.time()
    except OSError:
        pass


def flush() -> None:
    """Save every cache with unsaved answers (runs at exit; the app's next miss saves too)."""
    for d in list(_DISK.values()):
        if d.get("dirty"):
            _save(d)


import atexit  # noqa: E402
import time  # noqa: E402
atexit.register(flush)
_CODE: dict = {}          # tools folder -> code signature (worked out once per process)


def code_signature(tools: Path) -> str:
    key = str(tools)
    if key not in _CODE:
        h = []
        for f in sorted(tools.glob("*.py")):
            try:
                st = f.stat()
                h.append(f"{f.name}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                pass
        import hashlib
        _CODE[key] = hashlib.sha1("|".join(h).encode()).hexdigest()[:16]
    return _CODE[key]


def _disk(pod: Path) -> dict:
    key = str(pod)
    if key not in _DISK:
        path = pod / "runs" / "cache" / "memo.json"
        try:
            import json
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        _DISK[key] = {"path": path, "data": data, "dirty": False, "saved": 0.0}
    return _DISK[key]


def disk_cached(pod: Path, key: tuple, sig: tuple, fn: Callable[[], Any]) -> Any:
    """Like `cached`, and also kept on disk (the answer must be JSON: lists, dicts, text, numbers)."""
    import json
    full = (tuple(sig), code_signature(Path(__file__).resolve().parent))
    hit = _STORE.get(key)
    if hit is not None and hit[0] == full:
        return hit[1]
    d = _disk(pod)
    k = json.dumps(list(key), default=str)
    want = json.loads(json.dumps(full, default=str))
    got = d["data"].get(k)
    if isinstance(got, dict) and got.get("sig") == want:
        val = got.get("val")
    else:
        val = fn()
        try:
            d["data"][k] = {"sig": want, "val": json.loads(json.dumps(val))}
            if len(d["data"]) > DISK_MAX:
                d["data"].clear()
                d["data"][k] = {"sig": want, "val": json.loads(json.dumps(val))}
            d["dirty"] = True
            if time.time() - d.get("saved", 0) > SAVE_EVERY:   # many misses in a row (a first build): save in batches
                _save(d)
        except (TypeError, ValueError):
            pass
    if len(_STORE) >= MAX:
        _STORE.clear()
    _STORE[key] = (full, val)
    return val


def price_rows(path: Path) -> list:
    """All (date, close) rows of a date,close price file, oldest first, read once while the file is unchanged.
    The app's pages read the same price files many times per draw (book risk, drills, ideas, charts, baskets:
    114k CSV rows per redraw on a real pod). Callers get a fresh list and filter by their own date."""
    import csv
    import datetime as dt

    def read():
        rows = []
        try:
            with open(path, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    try:
                        rows.append((dt.date.fromisoformat(r["date"][:10]), float(r["close"])))
                    except (KeyError, ValueError, TypeError):
                        continue
        except OSError:
            return []
        rows.sort(key=lambda x: x[0])   # by date; same-day rows keep file order (the last one wins in a dict)
        return rows
    return list(cached(("price_rows", str(path)), signature([path]), read))
