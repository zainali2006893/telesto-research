"""Theme workspace: one research question across any tickers, including ones you don't follow. No AI, no trading.

The test drive asked "Is HBM cyclical?" and found no place to work on it: Micron couldn't be opened without adding
it to the book, and nothing carried from one tool to the next. A theme is a plain file YOU write in
desk/themes/ (agents never edit it):

    # Is HBM cyclical?
    Question: Is HBM demand a new steady market or a cycle that will turn like DRAM?
    Tickers: MU, SNDK, NVDA
    Series: twrev:2408, tracker:hf:downloads-llama
    Links: https://... (anything you want to keep)

    ## Notes
    Your thinking, in your words.

What the pod does with it (all mechanical):
    1. Each ticker joins the idea finder's universe, so its daily prices (Alpaca, read-only) and SEC numbers
       (XBRL, weekly) are fetched without adding it to your book or giving it a company page.
    2. The theme page shows, per ticker: last price, 1-month and 3-month moves against semis (SMH), sales growth
       on a year earlier and gross margin now against a year ago, each with where it came from.
    3. Each series shows its newest values from data/trackers/.
    4. Your theme files go into the reading packs of the sparring partner, the map coach, the idea pitcher and
       the document helper, so a question you raise in one conversation is there in the next.

Usage:
    python3 tools/themes.py                 # list themes and what the pod knows for each
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
TICK = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def folder(pod: Path) -> Path:
    return pod / "desk" / "themes"


def parse(text: str) -> dict:
    title = re.search(r"(?m)^#\s+(.+)$", text)
    field = lambda k: (re.search(rf"(?im)^{k}\s*:\s*(.*)$", text) or [None, ""])[1].strip()  # noqa: E731
    tickers = [t.strip().upper() for t in re.split(r"[,\s]+", field("Tickers")) if t.strip()]
    series = [s.strip() for s in field("Series").split(",") if s.strip()]
    notes = re.search(r"(?ms)^##\s+Notes\s*\n(.*?)(?=^##\s|\Z)", text)
    return {"title": title.group(1).strip() if title else "", "question": field("Question"),
            "tickers": [t for t in tickers if TICK.match(t)], "series": series,
            "links": field("Links"), "notes": notes.group(1).strip() if notes else ""}


def load(pod: Path) -> list[tuple[Path, dict]]:
    f = folder(pod)
    return [(p, parse(p.read_text(encoding="utf-8", errors="replace"))) for p in sorted(f.glob("*.md"))] if f.exists() else []


def tickers(pod: Path) -> list[str]:
    """Every ticker named in a theme (for the universe fetch)."""
    out: list[str] = []
    for _, th in load(pod):
        for t in th["tickers"]:
            if t not in out:
                out.append(t)
    return out


def _prices(pod: Path, t: str, as_of: dt.date) -> tuple[list, str]:
    import ideas
    for p, tag in ((pod / "data" / "prices" / f"{t}.csv", "data/prices"),
                   (pod / "data" / "universe" / "prices" / f"{t}.csv", "data/universe/prices")):
        if p.exists():
            return ideas._prices(p, as_of), f"{tag}/{t}.csv"
    return [], ""


def _ret(px: list, n: int) -> float | None:
    return (px[-1][1] / px[-1 - n][1] - 1) * 100 if len(px) > n and px[-1 - n][1] else None


def snapshot(pod: Path, t: str, as_of: dt.date) -> dict:
    px, src = _prices(pod, t, as_of)
    smh, _ = _prices(pod, "SMH", as_of)
    row = {"ticker": t, "price": px[-1][1] if px else None, "price_date": px[-1][0] if px else None, "price_src": src}
    for lab, n in (("m1", 21), ("m3", 63)):
        r, b = _ret(px, n), _ret(smh, n)
        row[lab] = r
        row[lab + "_vs"] = (r - b) if (r is not None and b is not None) else None
    row["fund"] = {}
    xf = pod / "data" / "universe" / "xbrl" / f"{t}.json"
    if xf.exists():
        try:
            import idea_screens
            row["fund"] = idea_screens.fundamentals(json.loads(xf.read_text(encoding="utf-8")), row["price"]) or {}
            row["fund_src"] = f"data/universe/xbrl/{t}.json"
        except Exception:
            row["fund"] = {}
    return row


def _p(v, unit="%", fmt="{:+.1f}") -> str:
    return "–" if v is None else fmt.format(v) + unit


def _mv(r, vs) -> str:
    if r is None:
        return "–"
    return _p(r) + (f" <span class='muted'>({_p(vs, ' pts')} vs SMH)</span>" if vs is not None else "")


def render(pod: Path, as_of: dt.date | None = None) -> str:
    as_of = as_of or dt.date.today()
    intro = ("<p class='small muted'>One research question across any tickers, including ones you don't follow. "
             "You write the question, tickers and notes; the pod fetches prices and SEC numbers for every ticker "
             "(without adding it to your book) and your themes travel with you into the sparring partner, map coach, "
             "idea pitcher and document helper.</p>")
    items = load(pod)
    if not items:
        return intro + ("<div class='empty'><span>No themes yet. Start one: a question, a few tickers, your notes."
                        "</span><button class='run' onclick=\"api('/api/theme/starter',{}).then(after)\">Start a theme"
                        "</button></div>")
    out = [intro, "<p><button class='run ghost' onclick=\"api('/api/theme/starter',{}).then(after)\">Start another "
                  "theme</button></p>"]
    try:
        import trackers
        series = trackers.load_all(pod, as_of)
    except Exception:
        series = {}
    for p, th in items:
        rel = p.relative_to(pod).as_posix()
        rows = []
        for t in th["tickers"]:
            s = snapshot(pod, t, as_of)
            f = s["fund"]
            last = "–" if s["price"] is None else f"{s['price']:,.2f}"
            gm = (f"{f['gm']:.0f}% (a year ago {f['gm_prev']:.0f}%)" if f.get("gm") is not None and f.get("gm_prev") is not None
                  else "–")
            rows.append(
                f"<tr><td><b>{e(t)}</b></td><td>{last}</td>"
                f"<td>{_mv(s['m1'], s['m1_vs'])}</td><td>{_mv(s['m3'], s['m3_vs'])}</td>"
                f"<td>{_p(f.get('rev_yoy'))}</td><td>{e(gm)}</td>"
                f"<td class='small muted'>{e(s['price_src'] or 'no prices yet')}"
                f"{'; ' + e(s['fund_src']) if s.get('fund_src') else '; SEC numbers come with the weekly fetch'}</td></tr>")
        table = ("<div class='scroll'><table><thead><tr><th>Ticker</th><th>Last</th><th>1 month</th><th>3 months</th>"
                 "<th>Sales growth (yr)</th><th>Gross margin</th><th>From</th></tr></thead><tbody>"
                 + "".join(rows) + "</tbody></table></div>") if rows else "<p class='small muted'>No tickers yet.</p>"
        ser = []
        for sname in th["series"]:
            key = sname[len("tracker:"):] if sname.startswith("tracker:") else sname
            pts = series.get(key) or []
            if pts:
                last = pts[-1]
                prev = f", before {pts[-2][1]:g} on {pts[-2][0]:%-d %b}" if len(pts) > 1 else ""
                ser.append(f"<li><b>{e(key)}</b>: {last[1]:g} {e(last[2] or '')} on {last[0]:%-d %b %Y}{e(prev)}</li>")
            else:
                ser.append(f"<li><b>{e(key)}</b>: <span class='muted'>no data yet (add it to trackers.json)</span></li>")
        notes = th["notes"]
        import dashboard
        out.append(
            f"<div class='sec'><div class='top'><b>{e(th['title'] or p.stem)}</b><span class='by'>Yours · "
            f"<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button> "
            f"<button class='run ghost' onclick=\"openChat('A0','')\">Talk it through</button></span></div>"
            + (f"<p class='claim' style='font-size:18px'>{e(th['question'])}</p>" if th["question"] else "")
            + table
            + (f"<div class='small' style='margin-top:8px'><b>Series</b><ul>{''.join(ser)}</ul></div>" if ser else "")
            + (f"<details><summary class='small'><b>Your notes</b></summary><div class='md'>{dashboard.md(notes)}</div></details>"
               if notes else "<p class='small muted'>No notes yet: write them under ## Notes with Edit.</p>")
            + "<p class='small muted'>Information only. Prices and SEC numbers refresh with the app's daily fetch; a "
              "ticker added today shows numbers after the next one.</p></div>")
    return "".join(out)


STARTER = """# A theme question (rename me)
Question: ?
Tickers: MU, NVDA
Series:
Links:

## Notes
Your thinking, in your words. The pod never writes here.
"""


def add_starter(pod: Path) -> dict:
    f = folder(pod)
    f.mkdir(parents=True, exist_ok=True)
    n = 1
    while (f / f"theme_{n}.md").exists():
        n += 1
    p = f / f"theme_{n}.md"
    p.write_text(STARTER, encoding="utf-8")
    return {"ok": True, "message": f"Added desk/themes/{p.name}. Press Edit to write your question, tickers and notes.",
            "path": f"desk/themes/{p.name}"}


def main(argv=None) -> int:
    for p, th in load(POD):
        print(f"{p.name}: {th['title']} | tickers {', '.join(th['tickers']) or '-'} | series {', '.join(th['series']) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
