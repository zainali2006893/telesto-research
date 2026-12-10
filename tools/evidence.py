"""Original evidence: put two or three free series on one chart, with an honest note on what the link is worth.
Plain Python, no AI, no trading.

One chart that joins free sources nobody else has lined up can say more than pages of summary, but only if the
link makes sense. So every exhibit must say, in words, why the series should be linked, how strong the link is
and where it breaks. Without those three notes the pod refuses to draw the chart.

An exhibit is a text file in desk/evidence/ (you can start from a starter and change anything):

    # TSMC monthly sales vs NVIDIA's share price
    Series: tracker:twrev:2330:yoy_pct | TSMC monthly sales, % vs a year ago
    Series: price:NVDA | NVIDIA share price
    Why linked: ...      (the mechanism, step by step)
    How strong: ...      (how much of one really flows into the other)
    Limits: ...          (where the link breaks)

Series can be  tracker:<series>  price:<TICKER>  macro:<FRED id>  metric:<TICKER>:<metric name>  ledger:capex_yoy  ledger:revenue_yoy.
Each is reduced to one value per month (the last one). Python adds what it can measure: how many months overlap,
the correlation of month-to-month changes, and whether one series tends to move a month or more before the other.
Licensed data (Bloomberg, Capital IQ) is refused, because exhibits are meant to be shareable.
"""
from __future__ import annotations

import datetime as dt
import html
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import trackers  # noqa: E402

e = html.escape
NOTES = ("why linked", "how strong", "limits")
LICENSED = re.compile(r"(?i)\b(bbg|bloomberg|ciq|capiq|capital iq)\b")
MIN_POINTS = 12


def parse(text: str) -> dict:
    x = {"title": "", "series": [], "notes": {}}
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("# ") and not x["title"]:
            x["title"] = s[2:].strip()
            continue
        m = re.match(r"(?i)^series\s*:\s*([^|]+?)\s*(?:\|\s*(.+))?$", s)
        if m:
            x["series"].append((m.group(1).strip(), (m.group(2) or m.group(1)).strip()))
            continue
        m = re.match(r"(?i)^(why linked|how strong|limits)\s*:\s*(.+)$", s)
        if m:
            x["notes"][m.group(1).lower()] = m.group(2).strip()
    return x


def monthly(points: list[tuple[dt.date, float]]) -> dict[str, float]:
    out = {}
    for d, v in sorted(points):
        out[f"{d.year}-{d.month:02d}"] = v
    return out


def load_series(pod: Path, ref: str, as_of: dt.date) -> list[tuple[dt.date, float]]:
    if ref.startswith("tracker:"):
        return [(p[0], p[1]) for p in trackers.load_all(pod, as_of).get(ref[8:], [])]
    if ref.startswith("price:"):
        t = ref[6:].upper()
        px = book_risk.load_prices(pod, t, as_of)
        if not px:   # names you don't follow yet: the idea finder's daily universe prices
            uni = pod / "data" / "universe" / "prices" / f"{t}.csv"
            if uni.exists():
                import ideas
                return ideas._prices(uni, as_of)
        return sorted(px.items())
    if ref.startswith("macro:"):
        import themes
        return [(p[0], p[1]) for p in themes._macro(pod, ref[6:], as_of)]
    if ref.startswith("metric:"):
        _, t, name = ref.split(":", 2)
        import baskets
        return baskets._history(pod, t.upper(), as_of).get(name.strip().lower(), [])
    if ref.startswith("ledger:"):
        import capex_ledger
        key = ref[7:]
        out = []
        for r in capex_ledger.ledger(pod)["rows"]:
            if r.get(key) is not None:
                y, q = int(r["quarter"][:4]), int(r["quarter"][-1])
                out.append((dt.date(y, q * 3, 28), r[key]))
        return out
    return []


def _changes(m: dict[str, float], months: list[str]) -> list[float | None]:
    out = []
    for a, b in zip(months, months[1:]):
        out.append((m[b] - m[a]) / abs(m[a]) if a in m and b in m and m[a] else None)
    return out


def _corr(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else None


def stats(a: dict[str, float], b: dict[str, float]) -> dict:
    """Overlap, correlation of monthly changes, and the lag (in months, -3..3) where it is strongest."""
    months = sorted(set(a) | set(b))
    ca, cb = _changes(a, months), _changes(b, months)
    best = None
    for lag in range(-3, 4):   # lag > 0: the first series moves first
        pairs = [(ca[i], cb[i + lag]) for i in range(len(ca)) if 0 <= i + lag < len(cb)
                 and ca[i] is not None and cb[i + lag] is not None]
        c = _corr([p[0] for p in pairs], [p[1] for p in pairs])
        if c is not None and (best is None or abs(c) > abs(best[1])):
            best = (lag, c, len(pairs))
    overlap = len(set(a) & set(b))
    same = [(x, y) for x, y in zip(ca, cb) if x is not None and y is not None]
    c0 = _corr([p[0] for p in same], [p[1] for p in same])
    return {"overlap": overlap, "corr": c0, "n": len(same), "best": best}


def strength_words(st: dict) -> list[str]:
    out = []
    if st["n"] < MIN_POINTS:
        out.append(f"Only {st['n']} months of overlapping changes: too few to say anything about how closely they move.")
        return out
    c = st["corr"]
    word = "weak" if c is None or abs(c) < 0.3 else ("moderate" if abs(c) < 0.6 else "strong")
    out.append(f"Over {st['n']} months, their month-to-month changes have a {word} correlation "
               f"({c:+.2f}; 1 would mean they always move together)." if c is not None else
               "The changes don't line up well enough to measure.")
    if st["best"] and st["best"][0] != 0 and abs(st["best"][1]) - abs(c or 0) >= 0.15:
        lag, bc, n = st["best"]
        out.append(f"The link is tighter ({bc:+.2f}, {n} months) when the {'first' if lag > 0 else 'second'} series "
                   f"is taken {abs(lag)} month(s) earlier: it may move first.")
    out.append("Correlation shows that two series moved together, not that one causes the other.")
    return out


def chart_svg(series: list[tuple[str, dict[str, float]]], w: int = 760, h: int = 260) -> str:
    months = sorted(set().union(*[set(m) for _, m in series]))
    if len(months) < 2:
        return ""
    pad, cls = 44, ["series", "series bench1", "series bench2"]
    X = lambda i: pad + i * (w - 2 * pad) / (len(months) - 1)  # noqa: E731
    lines, keys = [], []
    for k, (label, m) in enumerate(series):
        vals = [m[x] for x in months if x in m]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        hi = hi if hi > lo else lo + 1
        Y = lambda v: h - 34 - (v - lo) / (hi - lo) * (h - 74)  # noqa: E731
        pts = " ".join(f"{X(i):.1f},{Y(m[x]):.1f}" for i, x in enumerate(months) if x in m)
        lines.append(f"<polyline class='{cls[k % 3]}' points='{pts}'/>")
        keys.append(f"<text class='label{' strong' if k == 0 else ''}' x='{pad}' y='{14 + 14 * k}'>"
                    f"{['solid', 'dashed', 'dotted'][k % 3]}: {e(label)} ({lo:,.3g} to {hi:,.3g})</text>")
    ticks = "".join(f"<text class='axis' x='{X(i):.1f}' y='{h - 10}' text-anchor='middle'>{x}</text>"
                    for i, x in enumerate(months) if i % max(1, len(months) // 6) == 0 or i == len(months) - 1)
    return (f"<svg class='chart' viewBox='0 0 {w} {h}' role='img' aria-label='Evidence chart'>{''.join(lines)}"
            f"{ticks}{''.join(keys)}</svg><p class='small muted'>Each line is drawn on its own scale (its low to high "
            "range is in the key), so the shapes can be compared even when the units differ.</p>")


def build(pod: Path, p: Path, as_of: dt.date) -> dict:
    x = parse(p.read_text(encoding="utf-8", errors="replace"))
    res = {"file": p, "title": x["title"] or p.stem, "notes": x["notes"], "problems": [], "series": [], "stats": None}
    missing = [n for n in NOTES if not x["notes"].get(n)]
    if missing:
        res["problems"].append("Write " + ", ".join(f"“{n.capitalize()}:”" for n in missing) + " first. An exhibit "
                               "has to say why the series are linked, how strong the link is and its limits before "
                               "the pod draws it.")
    if len(x["series"]) < 2 or len(x["series"]) > 3:
        res["problems"].append("An exhibit takes two or three series.")
    for ref, label in x["series"]:
        if LICENSED.search(ref) or LICENSED.search(label):
            res["problems"].append(f"{ref}: licensed data can't go in a shareable exhibit.")
            continue
        m = monthly(load_series(pod, ref, as_of))
        if not m:
            res["problems"].append(f"No data yet for {ref}.")
        res["series"].append((label, m))
    if not res["problems"] and len(res["series"]) >= 2:
        res["stats"] = stats(res["series"][0][1], res["series"][1][1])
    return res


def exhibits(pod: Path) -> list[Path]:
    d = pod / "desk" / "evidence"
    return sorted(d.glob("*.md")) if d.exists() else []


def render(pod: Path, as_of: dt.date | None = None) -> str:
    as_of = as_of or dt.date.today()
    intro = ("<p class='small muted'>Two or three free series on one chart, each with a note on why they should be "
             "linked, how strong the link is and where it breaks. The pod measures what it can (overlap, correlation, "
             "which moves first) and refuses to draw an exhibit without the three notes.</p>")
    files = exhibits(pod)
    if not files:
        return intro + ("<div class='empty'><span>No exhibits yet. Two starters are ready: Taiwan supplier sales vs "
                        "NVIDIA, and buyers' capex vs suppliers' revenue. Change anything in them.</span><button "
                        "class='run' onclick=\"api('/api/evidence/starter',{}).then(after)\">Add the starters</button></div>")
    out = [intro]
    for p in files:
        r = build(pod, p, as_of)
        rel = p.relative_to(pod).as_posix()
        head = (f"<div class='top'><b>{e(r['title'])}</b><span class='by'><button class='run ghost' "
                f"onclick=\"editFile('{e(rel)}')\">Edit</button></span></div>")
        if r["problems"]:
            out.append(f"<div class='sec'>{head}<ul class='small warn'>{''.join(f'<li>{e(x)}</li>' for x in r['problems'])}"
                       "</ul></div>")
            continue
        notes = "".join(f"<p><b>{e(n.capitalize())}:</b> {e(r['notes'][n])}</p>" for n in NOTES)
        measured = "".join(f"<li>{e(s)}</li>" for s in strength_words(r["stats"]))
        out.append(f"<div class='sec'>{head}{chart_svg(r['series'])}{notes}<p><b>What the pod measured</b></p>"
                   f"<ul class='small'>{measured}</ul></div>")
    return "".join(out)


STARTERS = {
    "taiwan_sales_vs_nvda.md": """# TSMC monthly sales vs NVIDIA's share price
Starter exhibit: written by Claude as a starting point. Check every note and change anything.

Series: tracker:twrev:2330:yoy_pct | TSMC monthly sales, % vs a year ago
Series: price:NVDA | NVIDIA share price
Why linked: TSMC makes NVIDIA's chips. A wafer TSMC sells this month becomes an NVIDIA chip about one to three months later, so TSMC's monthly sales give an early read on how many chips NVIDIA can ship, weeks before NVIDIA reports.
How strong: Partial. NVIDIA is one of TSMC's largest customers but far from all of its sales; Apple, AMD, Qualcomm and others are in the same number. A jump in TSMC sales can come from a phone launch.
Limits: Monthly sales are lumpy (wafer shipments bunch up), they're in Taiwan dollars, and NVIDIA's price moves on expectations far ahead of shipments. Treat a long divergence as a question to ask, not an answer.
""",
    "capex_vs_supplier_revenue.md": """# Buyers' capex vs suppliers' revenue
Starter exhibit: written by Claude as a starting point. Check every note and change anything.

Series: ledger:capex_yoy | Big buyers' capex, % vs a year ago
Series: ledger:revenue_yoy | AI suppliers' revenue, % vs a year ago
Why linked: The big cloud companies' capital spending pays for servers, chips and networking; that money is the suppliers' revenue. Over a few quarters the two should grow at similar rates.
How strong: Strong in direction, loose in timing and size: the buyers also spend on land, buildings and power, and the suppliers sell to other customers too.
Limits: Only quarterly points (few of them), fiscal quarters matched by their middle month, and supplier revenue is total revenue, not just data-centre sales. A gap for one quarter means little; a gap for several quarters is worth a question.
""",
}


def add_starters(pod: Path) -> dict:
    d = pod / "desk" / "evidence"
    d.mkdir(parents=True, exist_ok=True)
    added = []
    for n, text in STARTERS.items():
        if not (d / n).exists():
            (d / n).write_text(text, encoding="utf-8")
            added.append(n)
    return {"ok": True, "message": f"Added {len(added)} starter exhibit(s) to desk/evidence/. Check the notes: they "
            "are a starting point, not your view." if added else "The starters are already there."}
