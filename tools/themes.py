"""Theme workspace: one research question across any tickers, including ones you don't follow. No AI, no trading.

The test drive asked "Is HBM cyclical?" and found no place to work on it: Micron couldn't be opened without adding
it to the book, and nothing carried from one tool to the next. A theme is a plain file YOU write in
desk/themes/ (agents never edit it):

    # Is HBM cyclical?
    Question: Is HBM demand a new steady market or a cycle that will turn like DRAM?
    Tickers: MU, SNDK, NVDA
    Series: twrev:2408, tracker:hf:downloads-llama
    Links: https://... (anything you want to keep)

    ## Indicators
    - kr_exports:chips:yoy_pct | up | Korea ships most of the world's memory; its customs numbers come first
    - dram:ddr5_16gb | up | Spot prices lead the contract prices memory makers are paid
    - twrev:2330:yoy_pct | up | TSMC's monthly sales are the earliest hard number on AI chip demand

    ## Notes
    Your thinking, in your words.

Indicators are the 3-5 numbers that would move first if your call is right. Each line is
    series | up or down (what your call needs) | why it matters, in your words
The series is any tracker series (data/trackers/, e.g. twrev:, kr_exports:, dram:, gpu:) or macro:SERIES
(FRED, data/macro/). The theme page shows the latest value, the change since the print before, whether that
change goes your way, when the next print is due, and flags a number that is late.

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


RENAME_ME = "(rename me)"
STARTER_QUESTIONS = ("?", "", "what would have to be true?")
STARTER_NOTE = "Your thinking, in your words. The pod never writes here."


def is_starter(th: dict) -> bool:
    """A file from 'Start a theme' / 'New call' that you haven't written in yet. Its placeholder tickers and
    indicators must never feed the tools (connections, competition, comps, charts), and its title never shows."""
    return bool(th.get("starter"))


def parse(text: str) -> dict:
    title = re.search(r"(?m)^#\s+(.+)$", text)
    field = lambda k: (re.search(rf"(?im)^{k}\s*:[ \t]*(.*)$", text) or [None, ""])[1].strip()  # noqa: E731
    tickers = [t.strip().upper() for t in re.split(r"[,\s]+", field("Tickers")) if t.strip()]
    series = [s.strip() for s in field("Series").split(",") if s.strip()]
    notes = re.search(r"(?ms)^##\s+Notes\s*\n(.*?)(?=^##\s|\Z)", text)
    raw_title = title.group(1).strip() if title else ""
    named = RENAME_ME not in raw_title
    q = field("Question")
    untouched = (q.strip().lower() in STARTER_QUESTIONS
                 and (notes.group(1).strip() if notes else "") in ("", STARTER_NOTE)
                 and field("Call").strip().lower() in ("", "your view in one or two sentences"))
    return {"title": raw_title if named else ("Untitled call" if field("Call") else "Untitled theme"),
            "starter": not named and untouched, "question": "" if q.strip() == "?" else q,
            "tickers": [t for t in tickers if TICK.match(t)], "series": series,
            "links": field("Links"), "notes": notes.group(1).strip() if notes else "",
            "indicators": indicators(text), "assumptions": assumptions(text)}


INDICATOR = re.compile(r"^\s*[-*]\s*([A-Za-z0-9_:.\-]+)\s*\|\s*(up|down)\s*(?:\|\s*(.*))?$", re.I)


def indicators(text: str) -> list[dict]:
    """Lines under '## Indicators': series | up/down | why."""
    sec = re.search(r"(?ms)^##\s+Indicators\s*\n(.*?)(?=^##\s|\Z)", text)
    out = []
    for line in (sec.group(1).splitlines() if sec else []):
        m = INDICATOR.match(line)
        if m:
            out.append({"series": m.group(1).lower(), "needs": m.group(2).lower(), "why": (m.group(3) or "").strip()})
    return out


# How often each kind of series prints, when the next one is due, and what to call it on screen.
def schedule(series: str) -> tuple[int | None, str]:
    """(days after which a number is late, plain words for when the next one comes)."""
    if series.startswith("twrev:"):
        return 45, "monthly, by the 10th"
    if series.startswith("kr_exports:"):
        return 50, "monthly, around the 15th"
    if series.startswith("seaj:"):
        return 50, "monthly, SEAJ express report late in the month"
    if series.startswith("dram:"):
        return 5, "every Taiwan trading day"
    if series.startswith(("gpu:", "or:", "hf:", "wiki:")):
        return 10, "with the daily tracker run"
    if series.startswith("macro:"):
        return None, "on FRED's schedule"
    return None, "when you or a tracker add it"


def next_due(series: str, as_of: dt.date) -> dt.date | None:
    day = {"twrev:": 10, "kr_exports:": 15}.get(next((k for k in ("twrev:", "kr_exports:") if series.startswith(k)), ""), None)
    if day:
        d = as_of.replace(day=day)
        if d < as_of:
            d = dt.date(as_of.year + (as_of.month == 12), as_of.month % 12 + 1, day)
        return d
    if series.startswith("dram:"):
        d = as_of + dt.timedelta(days=1)
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        return d
    return None


def label(series: str) -> str:
    parts = series.split(":")
    yoy = series.endswith(":yoy_pct")
    mom = series.endswith(":mom_pct")
    core = parts[1] if len(parts) > 1 else series
    base = {"twrev": f"Taiwan monthly sales, {core}", "kr_exports": f"Korea exports, {core}",
            "dram": f"DRAM spot price, {core.replace('_', ' ')}", "seaj": f"Japan chip-equipment billings, {core}",
            "macro": f"FRED {core.upper()}", "gpu": f"GPU rental, {core}"}.get(parts[0], series)
    return base + (", vs a year ago" if yoy else ", vs last month" if mom else "")


def _macro(pod: Path, sid: str, as_of: dt.date) -> list:
    import csv
    p = pod / "data" / "macro" / f"{sid.upper()}.csv"
    out = []
    if p.exists():
        for r in csv.DictReader(p.read_text(encoding="utf-8").splitlines()):
            try:
                d, v = dt.date.fromisoformat(r["date"][:10]), float(r["value"])
            except (KeyError, ValueError, TypeError):
                continue
            if d <= as_of:
                out.append((d, v, "", "", f"FRED {sid.upper()} (data/macro/{sid.upper()}.csv)"))
    return sorted(out, key=lambda x: x[0])


def reading(ind: dict, pts: list, as_of: dt.date) -> dict:
    """Latest point, change since the one before, whether it goes the way the call needs, and lateness."""
    late_after, cadence = schedule(ind["series"])
    r = {**ind, "label": label(ind["series"]), "cadence": cadence, "next": next_due(ind["series"], as_of),
         "last": None, "prev": None, "change": None, "unit_pts": False, "status": "no data", "late": False}
    if not pts:
        return r
    last = pts[-1]
    r["last"] = last
    r["late"] = bool(late_after and (as_of - last[0]).days > late_after)
    if len(pts) < 2:
        r["status"] = "one print so far"
        return r
    prev = pts[-2]
    r["prev"] = prev
    r["unit_pts"] = last[2] in ("pct", "prob", "index_0_100")
    if r["unit_pts"]:
        r["change"] = (last[1] - prev[1]) * (100 if last[2] == "prob" else 1)
    elif prev[1]:
        r["change"] = (last[1] / prev[1] - 1) * 100
    c = r["change"]
    if c is None:
        r["status"] = "no data"
    elif abs(c) < 0.5:
        r["status"] = "flat"
    else:
        r["status"] = "your way" if (c > 0) == (ind["needs"] == "up") else "against you"
    return r


def fmt_value(v: float, unit: str) -> str:
    if unit == "pct":
        return f"{v:+.1f}%"
    if unit == "prob":
        return f"{v * 100:.0f}%"
    if unit == "usd":
        for div, suf in ((1e9, "bn"), (1e6, "m")):
            if abs(v) >= div:
                return f"${v / div:,.1f}{suf}"
        return f"${v:,.2f}"
    if unit == "twd_thousand":
        return f"TWD {v / 1e6:,.1f}bn"
    return f"{v:,.4g}" + (f" {unit.replace('_', ' ')}" if unit else "")


def panel(pod: Path, inds: list[dict], as_of: dt.date, series: dict | None = None) -> str:
    if not inds:
        return ("<p class='small muted'>No leading indicators yet. Under <b>## Indicators</b> write 3-5 lines like "
                "<code>- kr_exports:chips:yoy_pct | up | why it matters</code>: the numbers that would move first if "
                "your call is right.</p>")
    if series is None:
        try:
            import trackers
            series = trackers.load_all(pod, as_of)
        except Exception:
            series = {}
    rs = []
    for ind in inds:
        s = ind["series"]
        pts = _macro(pod, s.split(":", 1)[1], as_of) if s.startswith("macro:") else series.get(s, [])
        rs.append(reading(ind, pts, as_of))
    n = lambda k: sum(1 for r in rs if r["status"] == k)  # noqa: E731
    summary = (f"{n('your way')} of {len(rs)} moving your way, {n('against you')} against you"
               + (f", {n('flat')} flat" if n("flat") else "")
               + (f", {len(rs) - n('your way') - n('against you') - n('flat')} without two prints yet"
                  if len(rs) - n("your way") - n("against you") - n("flat") else ""))
    pill = ("good" if n("against you") == 0 and n("your way") else "crit" if n("against you") > n("your way") else "warn")
    body = []
    for r in rs:
        last, prev = r["last"], r["prev"]
        val = "–" if not last else e(fmt_value(last[1], last[2] or "")) + f" <span class='muted'>on {last[0]:%-d %b %Y}</span>"
        chg = ("–" if r["change"] is None else f"{r['change']:+.1f}{' pts' if r['unit_pts'] else '%'}"
               + (f" <span class='muted'>since {prev[0]:%-d %b}</span>" if prev else ""))
        st = {"your way": "<span class='pill good'>Your way</span>", "against you": "<span class='pill crit'>Against you</span>",
              "flat": "<span class='pill'>Flat</span>"}.get(r["status"], f"<span class='muted'>{e(r['status'].capitalize())}</span>")
        due = (f"{r['next']:%-d %b}" if r["next"] else "") + f" <span class='muted'>({e(r['cadence'])})</span>"
        late = " <span class='pill warn'>Late</span>" if r["late"] else ""
        src = e(last[4]) if last else ""
        body.append(f"<tr><td><b>{e(r['label'])}</b><div class='small muted'>{e(r['why'])}</div></td>"
                    f"<td title='{src}'>{val}{late}</td><td>{chg}</td><td>{'Up' if r['needs'] == 'up' else 'Down'}</td>"
                    f"<td>{st}</td><td class='small'>{due}</td></tr>")
    return (f"<div class='indicators'><div class='small' style='margin:6px 0'><b>Leading indicators</b> · "
            f"<span class='pill {pill}'>{e(summary)}</span></div>"
            "<div class='scroll'><table><thead><tr><th>Indicator and why</th><th>Latest</th><th>Change</th>"
            "<th>Your call needs</th><th>Reading</th><th>Next print</th></tr></thead><tbody>" + "".join(body)
            + "</tbody></table></div><p class='small muted'>A reading compares the newest print with the one before. "
              "One print rarely settles anything: look for three in a row. Hover a value to see where it came from."
              "</p></div>")


def load(pod: Path, starters: bool = False) -> list[tuple[Path, dict]]:
    """Your theme and call files. Unwritten starters are left out unless starters=True (the page that lists them)."""
    f = folder(pod)
    if not f.exists():
        return []
    out = [(p, parse(p.read_text(encoding="utf-8", errors="replace"))) for p in sorted(f.glob("*.md"))]
    return out if starters else [(p, th) for p, th in out if not is_starter(th)]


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
            facts = json.loads(xf.read_text(encoding="utf-8"))
            row["fund"] = idea_screens.fundamentals(facts, row["price"]) or {}
            row["facts"] = facts
            row["fund_src"] = f"data/universe/xbrl/{t}.json"
        except Exception:
            row["fund"] = {}
    return row


# "What's priced": the sales growth today's price already assumes, from a plain reverse DCF on SEC numbers.
DEFAULTS = {"margin": 0.25, "discount": 0.10, "terminal": 0.03, "years": 5}
CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]
DEBT = ["LongTermDebt", "LongTermDebtNoncurrent", "DebtCurrent", "LongTermDebtCurrent"]


def assumptions(text: str) -> dict:
    """Optional theme lines: 'Margin target: 30%', 'Discount: 11%'. Anything else keeps the defaults."""
    out = dict(DEFAULTS)
    for key, name in (("margin", "Margin target"), ("discount", "Discount")):
        m = re.search(rf"(?im)^{name}\s*:\s*(-?[\d.]+)\s*%", text)
        if m:
            out[key] = float(m.group(1)) / 100
    return out


def net_debt(facts: dict) -> float | None:
    import xbrl
    cash = xbrl.instants(facts, CASH)
    if not cash:
        return None
    day = cash[-1][0]
    debt = sum(v for d, v, _ in xbrl.instants(facts, DEBT) if d == day)
    return debt - cash[-1][1]


def priced(f: dict, facts: dict | None, a: dict | None = None) -> dict:
    """{'implied': growth a year the price needs, 'now': sales growth now, 'gap', 'why'} or {'why': reason}."""
    import reverse_dcf
    a = a or DEFAULTS
    if not f.get("mcap") or not f.get("rev_ttm") or f["rev_ttm"] <= 0:
        return {"why": "needs a price and four quarters of sales"}
    nd = net_debt(facts or {}) if facts else None
    margin_now = (f["fcf_ttm"] / f["rev_ttm"]) if f.get("fcf_ttm") is not None else 0.0
    shares = f["shares"] / 1e6
    inp = reverse_dcf.Inputs(price=f["price"], shares=shares, net_debt=(nd or 0.0) / 1e6, revenue=f["rev_ttm"] / 1e6,
                             margin_now=margin_now, margin_target=a["margin"], years=a["years"],
                             discount=a["discount"], terminal_growth=a["terminal"])
    try:
        g = reverse_dcf.implied_growth(inp) * 100
    except ValueError as ex:
        return {"why": str(ex)}
    now = f.get("rev_yoy")
    return {"implied": g, "now": now, "gap": (g - now) if now is not None else None, "net_debt_known": nd is not None,
            "margin_now": margin_now * 100}


def priced_cell(r: dict, a: dict) -> str:
    if "implied" not in r:
        return f"<span class='muted small'>{e(r['why'])}</span>"
    tip = (f"Reverse DCF on SEC numbers: price x shares{' + net debt' if r['net_debt_known'] else ' (net debt not found)'}"
           f" = 5 years of sales growth at one steady rate, free cash flow margin moving from {r['margin_now']:.0f}% now "
           f"to {a['margin'] * 100:.0f}%, then 3% a year forever, discounted at {a['discount'] * 100:.0f}%.")
    gap = ""
    if r["gap"] is not None:
        word = "faster than" if r["gap"] > 5 else "slower than" if r["gap"] < -5 else "about the same as"
        gap = f"<div class='small muted'>{word} sales are growing now ({r['now']:+.0f}%)</div>"
    return f"<span title='{e(tip)}'><b>{r['implied']:+.0f}% a year</b></span>{gap}"


def _whats_new(pod: Path, key: str, th: dict, as_of: dt.date) -> str:
    """The same evidence stream the company pages show, for every ticker in the theme plus its indicators.
    Also saved to data/evidence/theme_<key>.md so the helpers read the same list."""
    try:
        import evidence_log
        items = evidence_log.stream(pod, th["tickers"], as_of, indicators=th["indicators"])
        evidence_log.save(pod, f"theme_{key}", items, f"What's new: {th['title'] or key}")
        return evidence_log.html_list(items)
    except Exception:   # never take the page down
        return ""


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
    every = load(pod, starters=True)
    items = [(p, th) for p, th in every if not is_starter(th)]
    waiting = [p for p, th in every if is_starter(th)]
    if not every:
        return intro + ("<div class='empty'><span>No themes yet. Start one: a question, a few tickers, your notes."
                        "</span><button class='run' onclick=\"api('/api/theme/starter',{}).then(after)\">Start a theme"
                        "</button></div>")
    out = [intro, "<p><button class='run ghost' onclick=\"api('/api/theme/starter',{}).then(after)\">Start another "
                  "theme</button></p>"]
    if waiting:
        out.append("<p class='small muted'>Not written yet: " + ", ".join(
            f"<button class='run ghost' onclick=\"editFile('{e(p.relative_to(pod).as_posix())}')\">{e(p.name)}</button>"
            for p in waiting) + " (left out of every tool until you write in it).</p>")
    try:
        import trackers
        series = trackers.load_all(pod, as_of)
    except Exception:
        series = {}
    for p, th in items:
        rel = p.relative_to(pod).as_posix()
        a = th.get("assumptions") or DEFAULTS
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
                f"<td>{priced_cell(priced(f, s.get('facts'), a), a)}</td>"
                f"<td class='small muted'>{e(s['price_src'] or 'no prices yet')}"
                f"{'; ' + e(s['fund_src']) if s.get('fund_src') else '; SEC numbers come with the weekly fetch'}</td></tr>")
        table = ("<div class='scroll'><table><thead><tr><th>Ticker</th><th>Last</th><th>1 month</th><th>3 months</th>"
                 "<th>Sales growth (yr)</th><th>Gross margin</th><th>What the price assumes</th><th>From</th></tr></thead><tbody>"
                 + "".join(rows) + "</tbody></table></div>"
                 + f"<p class='small muted'>What the price assumes = the yearly sales growth for 5 years that makes "
                   f"today's market value add up, if free cash flow margin reaches {a['margin'] * 100:.0f}% (change it "
                   f"with a line like <code>Margin target: 30%</code> in the theme). Hover for the working. The gap to "
                   f"today's growth is where a view can differ from the market.</p>") if rows else "<p class='small muted'>No tickers yet.</p>"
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
            f"<div class='sec' id='theme-{e(p.stem)}'><div class='top'><b>{e(th['title'] or p.stem)}</b><span class='by'>Yours · "
            f"<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button> "
            f"<button class='run ghost' onclick=\"openAsk('coach','')\">Talk it through</button></span></div>"
            + (f"<p class='claim' style='font-size:18px'>{e(th['question'])}</p>" if th["question"] else "")
            + _linked(pod, th["title"] or p.stem)
            + panel(pod, th["indicators"], as_of, series)
            + table
            + _competition(pod, p, as_of)
            + _whats_new(pod, p.stem, th, as_of)
            + (f"<div class='small' style='margin-top:8px'><b>Series</b><ul>{''.join(ser)}</ul></div>" if ser else "")
            + (f"<details><summary class='small'><b>Your notes</b></summary><div class='md'>{dashboard.md(notes)}</div></details>"
               if notes else "<p class='small muted'>No notes yet: write them under ## Notes with Edit.</p>")
            + "<p class='small muted'>Information only. Prices and SEC numbers refresh with the app's daily fetch; a "
              "ticker added today shows numbers after the next one.</p></div>")
    return "".join(out)


def _competition(pod: Path, path: Path, as_of: dt.date) -> str:
    """Share, pricing power, capacity and whether the prices add up (tools/competition.py). Never breaks the page."""
    try:
        import competition
        return competition.html_block(pod, path, as_of)
    except Exception:
        return ""


def _linked(pod: Path, title: str) -> str:
    try:
        import connections
        return connections.linked_line(pod, f"theme:{title}")
    except Exception:
        return ""


STARTER = """# A theme question (rename me)
Question: ?
Tickers: MU, NVDA
Series:
Links:

## Indicators
- twrev:2330:yoy_pct | up | replace with why this number would move first if you're right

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
