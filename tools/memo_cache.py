"""In-memory cache for slow, pure page pieces (Python only, no AI).

The app redraws every tab on each refresh. Some pieces (the agent-output checker, credit, SEC XBRL reads) take
a second or more on a real pod but only change when their input files change. `cached` keeps the last answer
and reuses it while the files it depends on (their size and modified time) are the same. Nothing is written
to disk; a restart starts clean.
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
    _STORE.clear()
