"""Evidence log: one dated stream of everything new about a ticker or a theme, from every part of the pod. No AI.

The test drive found the facts for one question spread over five places (Morning, header, Sentiment, Calendar,
Book). This module is the one engine underneath: it gathers, for any set of tickers,

    new files         a filing, call or press release that arrived in names/<T>/raw/<date>/
    read-throughs     news from a linked company on your supply-chain map (data/read_throughs/index.csv)
    big moves         a day the share price moved 5% or more (data/prices or data/universe/prices)
    tracker moves     a big move in a tracker series linked to the ticker (trackers.flags)
    indicators        for a theme: each leading indicator's newest print, your way or against you

and sorts them newest first, each with its date, what it is, and where it came from. The theme page and the
company page show the same stream, and data/evidence/<key>.md is written for the helpers' reading packs, so
every page and every helper starts from the same list.

Point in time: nothing dated after as_of is shown. It is information only; it never judges a thesis.

Usage:
    python3 tools/evidence_log.py TICKER [TICKER ...]   # print the stream
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
BIG_MOVE = 5.0       # % in one day
DAYS = 45            # how far back the stream looks


def _item(day: dt.date, kind: str, tickers: list[str], text: str, source: str, tone: str = "") -> dict:
    return {"date": day, "kind": kind, "tickers": tickers, "text": text, "source": source, "tone": tone}


def new_files(pod: Path, t: str, start: dt.date, as_of: dt.date) -> list[dict]:
    import read_throughs
    out = []
    raw = pod / "names" / t / "raw"
    for d in sorted(raw.glob("*")) if raw.exists() else []:
        try:
            day = dt.date.fromisoformat(d.name)
        except ValueError:
            continue
        if not start <= day <= as_of:
            continue
        kinds: dict[str, int] = {}
        for f in sorted(d.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                k = read_throughs.file_kind(f.name, t)
                kinds[k] = kinds.get(k, 0) + 1
        if kinds:
            what = ", ".join(f"{k}" + (f" x{n}" if n > 1 else "") for k, n in kinds.items())
            out.append(_item(day, "New file", [t], f"{t}: {what} arrived", f"names/{t}/raw/{d.name}/"))
    return out


def read_through_items(pod: Path, tickers: set[str], start: dt.date, as_of: dt.date) -> list[dict]:
    import read_throughs
    out = []
    for r in read_throughs.load_index(pod):
        try:
            day = dt.date.fromisoformat(r["date"][:10])
        except (KeyError, ValueError, TypeError):
            continue
        if r.get("target") in tickers and start <= day <= as_of:
            out.append(_item(day, "Read-through", [r["target"]],
                             f"{r['target']} from {r['source']} ({r.get('relation', '')}): {r.get('headline', '')}",
                             "data/read_throughs/index.csv"))
    return out


def _closes(pod: Path, t: str, as_of: dt.date) -> tuple[list[tuple[dt.date, float]], str]:
    for p, rel in ((pod / "data" / "prices" / f"{t}.csv", f"data/prices/{t}.csv"),
                   (pod / "data" / "universe" / "prices" / f"{t}.csv", f"data/universe/prices/{t}.csv")):
        if p.exists():
            out = []
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    try:
                        d, c = dt.date.fromisoformat(r["date"][:10]), float(r["close"])
                    except (KeyError, ValueError, TypeError):
                        continue
                    if d <= as_of:
                        out.append((d, c))
            return sorted(out), rel
    return [], ""


def big_moves(pod: Path, t: str, start: dt.date, as_of: dt.date) -> list[dict]:
    px, rel = _closes(pod, t, as_of)
    out = []
    for (d0, c0), (d1, c1) in zip(px, px[1:]):
        if d1 >= start and c0:
            ch = (c1 / c0 - 1) * 100
            if abs(ch) >= BIG_MOVE:
                out.append(_item(d1, "Big move", [t], f"{t} {ch:+.1f}% in a day (close {c1:,.2f})", rel))
    return out


def tracker_items(pod: Path, tickers: set[str], start: dt.date, as_of: dt.date) -> list[dict]:
    try:
        import trackers
        series = trackers.load_all(pod, as_of)
    except Exception:
        return []
    out = []
    for name, pts in series.items():
        if not pts or pts[-1][0] < start:
            continue
        linked = [x.strip().upper() for x in (pts[-1][3] or "").replace(";", ",").split(",") if x.strip()]
        hit = [x for x in linked if x in tickers]
        if not hit:
            continue
        for line in trackers.flags(name, pts, as_of):
            out.append(_item(pts[-1][0], "Tracker", hit, line, pts[-1][4] or f"data/trackers ({name})"))
    return out


def indicator_items(pod: Path, inds: list[dict], as_of: dt.date) -> list[dict]:
    import themes
    try:
        import trackers
        series = trackers.load_all(pod, as_of)
    except Exception:
        series = {}
    out = []
    for ind in inds:
        s = ind["series"]
        pts = themes._macro(pod, s.split(":", 1)[1], as_of) if s.startswith("macro:") else series.get(s, [])
        r = themes.reading(ind, pts, as_of)
        if r["last"] is None or r["status"] not in ("your way", "against you", "flat"):
            continue
        last = r["last"]
        word = {"your way": "moving your way", "against you": "moving against you", "flat": "flat"}[r["status"]]
        chg = f"{r['change']:+.1f}{' pts' if r['unit_pts'] else '%'}"
        out.append(_item(last[0], "Indicator", [], f"{r['label']}: {themes.fmt_value(last[1], last[2] or '')} "
                         f"({chg}), {word}", last[4] or s, tone=r["status"]))
    return out


def stream(pod: Path, tickers: list[str], as_of: dt.date | None = None, days: int = DAYS,
           indicators: list[dict] | None = None) -> list[dict]:
    as_of = as_of or dt.date.today()
    start = as_of - dt.timedelta(days=days)
    ts = [t.upper() for t in tickers]
    items: list[dict] = []
    for t in ts:
        items += new_files(pod, t, start, as_of)
        items += big_moves(pod, t, start, as_of)
    items += read_through_items(pod, set(ts), start, as_of)
    shown = {i["series"] for i in indicators or []}       # an indicator already reports its own series
    items += [x for x in tracker_items(pod, set(ts), start, as_of) if not any(x["text"].startswith(k + ":") for k in shown)]
    items += indicator_items(pod, indicators or [], as_of)
    items.sort(key=lambda x: (x["date"], x["kind"], x["text"]), reverse=True)
    return items


def html_list(items: list[dict], show: int = 6, title: str = "What's new") -> str:
    if not items:
        return (f"<div class='small' style='margin-top:10px'><b>{e(title)}</b> <span class='muted'>· nothing new in the "
                f"last {DAYS} days</span></div>")

    def li(x):
        tone = {"your way": " good", "against you": " crit"}.get(x["tone"], "")
        return (f"<li><span class='muted'>{x['date']:%-d %b}</span> <span class='pill{tone}'>{e(x['kind'])}</span> "
                f"{e(x['text'])} <span class='small muted' title='{e(x['source'])}'>· source</span></li>")
    head, rest = items[:show], items[show:]
    more = (f"<details class='desk-more'><summary class='small'>More ({len(rest)})</summary><ul class='evlist'>"
            + "".join(li(x) for x in rest) + "</ul></details>") if rest else ""
    return (f"<div class='evidence small' style='margin-top:10px'><b>{e(title)}</b> <span class='muted'>· last {DAYS} "
            f"days, newest first, from every part of the app</span><ul class='evlist'>{''.join(li(x) for x in head)}</ul>"
            f"{more}</div>")


def markdown(items: list[dict], title: str) -> str:
    lines = [f"# {title}", "", "Newest first. Leads to check, never evidence on their own: open the source before "
             "using a number.", ""]
    lines += [f"- {x['date'].isoformat()} · {x['kind']} · {x['text']} [src: {x['source']}]" for x in items]
    return "\n".join(lines) + "\n"


def save(pod: Path, key: str, items: list[dict], title: str) -> Path:
    p = pod / "data" / "evidence" / f"{key}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    text = markdown(items, title)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 1
    print(markdown(stream(POD, args), "What's new: " + ", ".join(a.upper() for a in args)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
