"""Idea finder: cheap screens first, then the pitch writer (A11) on the best 1 to 3, and the idea log.
No AI in this file. Never a buy or sell list: these are things to look at.

Step 1, screens (free, mechanical, same answer every time) -> desk/ideas/candidates_YYYY-MM-DD.md
    Every name you hold, follow (a company folder), have as a pair leg or chose "Look closer" on is LEFT OUT
    (idea_screens.excluded). The idea finder only brings you names you don't have.
    style screens   growth, value, quality, short and special-situation screens on SEC numbers for the sector
                    packs' universe lists, plus names on your maps you don't follow (tools/idea_screens.py)
    sell-off        a 20-day fall of 20% or more, or 5-day of 10% or more (price files, and ret_1m in your
                    latest screen export in data/screen/)
    split from semis  a stock that moved 15+ points away from SMH over about a month
    cheap multiple  price-to-book under 1, or EV/sales a standard deviation or more under its own 5-year average
                    (latest screen export; P/B columns: pb, p_b, price_to_book, p/b)
    Taiwan sales    a Taiwan company in a sector pack's tw_revenue list whose sales growth sped up 10+ points
    read-through    two or more read-throughs reached a name in the last 7 days (supply-chain map)
    radar card      the cards in the latest weekly radar (normal ideas)
    A stock that passes two different screens ranks higher. The candidates file has a table against the
    universe median and numbered reasoning for each screen that fired.
Step 2, pitches: the pitch writer reads the candidates and writes desk/ideas/YYYY-MM-DD.md (1 to 3 pitches).
Step 3, the log: desk/ideas/log.csv, one row per pitch, with the price on the pitch date (from data/prices) and
    Zain's choice: Look closer (a company page is set up), Pass, Later. Passes are tracked: how they did since.

Usage:
    python3 tools/ideas.py screen           # write today's candidates
    python3 tools/ideas.py log              # add new pitches to the log, show it
    python3 tools/ideas.py fetch            # daily closes for the universe (Alpaca, read-only)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import read_throughs  # noqa: E402
import theme  # noqa: E402

e = html.escape
POD = Path(__file__).resolve().parent.parent
SKIP = {"SPY", "QQQ", "SMH", "IWM", "DIA"}
MAX_CANDIDATES = 15
LOG_FIELDS = ["date", "ticker", "side", "price_then", "status", "decided", "file", "idea", "screen"]
STATUSES = {"new": "New", "look": "Looking closer", "pass": "Passed", "later": "Later"}
PB_COLS = ("pb", "p_b", "price_to_book", "p/b", "price/book")


def ideas_dir(pod: Path) -> Path:
    return pod / "desk" / "ideas"


BRIEF_MAX = 1200   # characters


def brief_path(pod: Path) -> Path:
    return ideas_dir(pod) / "brief.md"


def read_brief(pod: Path) -> str:
    """Zain's optional line on what kind of ideas he wants. Empty = the default mix of screens."""
    try:
        return brief_path(pod).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_brief(pod: Path, text: str) -> dict:
    """Saves exactly what Zain typed (his words; agents only read it). Blank clears it back to the default."""
    text = (text or "").strip()
    if len(text) > BRIEF_MAX:
        return {"ok": False, "message": f"Keep it under {BRIEF_MAX} characters."}
    p = brief_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + ("\n" if text else ""), encoding="utf-8")
    return {"ok": True, "message": "Saved. The next pitches lean that way." if text else
            "Cleared. The pitch writer goes back to the default mix."}


def _prices(p: Path, as_of: dt.date) -> list[tuple[dt.date, float]]:
    out = []
    with open(p, newline="") as f:
        for r in csv.DictReader(f):
            try:
                d, c = dt.date.fromisoformat(r["date"][:10]), float(r["close"])
            except (KeyError, ValueError, TypeError):
                continue
            if d <= as_of:
                out.append((d, c))
    return sorted(out)


def _ret(px: list[tuple[dt.date, float]], days: int) -> float | None:
    if len(px) < 2:
        return None
    end_d, end_c = px[-1]
    start = [c for d, c in px if d <= end_d - dt.timedelta(days=days)]
    return (end_c / start[-1] - 1) * 100 if start else None


def _num(v) -> float | None:
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def latest_export(pod: Path) -> Path | None:
    files = sorted(p for p in (pod / "data" / "screen").glob("*.csv")) if (pod / "data" / "screen").exists() else []
    return files[-1] if files else None


def universe(pod: Path) -> list[str]:
    """Every sector pack's universe list, minus names already on your board and the benchmarks."""
    import sector_pack
    out: list[str] = []
    try:
        for name in sector_pack.available(pod):
            for t in sector_pack.read_pack(name, pod).get("universe", []):
                if t.upper() not in out:
                    out.append(t.upper())
    except (Exception, SystemExit):
        return []
    try:   # tickers in your theme workspaces get prices and SEC numbers too, without a company page
        import themes
        out += [t for t in themes.tickers(pod) if t not in out]
    except Exception:
        pass
    try:   # names in the theme writer's baskets (tools/theme_pieces.py), so the basket tracker has prices
        import theme_pieces
        out += [t for t in theme_pieces.basket_tickers(pod) if t not in out]
    except Exception:
        pass
    try:   # peers named on your valuation files' Peers: lines (tools/comps.py)
        import comps
        out += [t for t in comps.all_peer_tickers(pod) if t not in out]
    except Exception:
        pass
    ours = {p.name.upper() for p in (pod / "names").glob("*") if p.is_dir()} if (pod / "names").exists() else set()
    return [t for t in out if t not in ours and t not in SKIP]


def universe_dir(pod: Path) -> Path:
    return pod / "data" / "universe" / "prices"


def refresh_universe(pod: Path, keys: dict | None = None, get=None, now: dt.datetime | None = None,
                     force: bool = False) -> str:
    """Daily closes for the universe (Alpaca market data, read-only, the same GET as your own prices). Once a day."""
    import alpaca_keys
    import market
    now = now or dt.datetime.now().astimezone()
    mark = pod / "data" / "universe" / "last_fetch.txt"
    if not force and mark.exists() and mark.read_text().strip() == now.date().isoformat():
        return "already fetched today"
    keys = alpaca_keys.load(pod) if keys is None else keys
    if not alpaca_keys.have(keys):
        return "Alpaca isn't linked, so only your own names are screened"
    syms = universe(pod)
    n = 0
    for i in range(0, len(syms), 50):
        n += sum(market.fetch_bars(pod, syms[i:i + 50], keys, get or market.http_get, now, universe_dir(pod)).values())
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(now.date().isoformat())
    return f"{n} new bars for {len(syms)} universe stocks"


def _price_files(pod: Path) -> list[tuple[Path, str]]:
    """(price file, where it came from): your own names first, then the universe (skipping duplicates)."""
    out, seen = [], set()
    for folder, tag in ((pod / "data" / "prices", "data/prices"), (universe_dir(pod), "data/universe/prices")):
        for p in sorted(folder.glob("*.csv")) if folder.exists() else []:
            if p.stem.upper() not in seen:
                seen.add(p.stem.upper())
                out.append((p, tag))
    return out


def _tw_screen(pod: Path, as_of: dt.date) -> list[tuple[str, str, float]]:
    """(label, why, score) for Taiwan companies whose year-on-year sales growth sped up 10+ points."""
    import sector_pack
    import trackers
    try:
        companies = sector_pack.tw_revenue_companies(pod)
        series = trackers.load_all(pod, as_of)
    except (Exception, SystemExit):
        return []
    out = []
    for c in companies:
        pts = series.get(f"twrev:{c.get('code')}") or []
        by_month = {(d.year, d.month): v for d, v, *_ in pts}
        yoy = []
        for (y, m), v in sorted(by_month.items()):
            prev = by_month.get((y - 1, m))
            if prev:
                yoy.append(((y, m), (v / prev - 1) * 100))
        if len(yoy) < 7:
            continue
        last = yoy[-1][1]
        avg = sum(x for _, x in yoy[-7:-1]) / 6
        if last - avg >= 10:
            us = ", ".join(c.get("tickers") or [])
            lab = (c.get("tickers") or [c.get("name") or c.get("code")])[0]
            out.append((lab, f"{c.get('name')} ({c.get('code')}.TW) sales up {last:.0f}% on a year ago in "
                        f"{yoy[-1][0][0]}-{yoy[-1][0][1]:02d}, against {avg:.0f}% on average over the 6 months before "
                        f"[tracker: twrev:{c.get('code')}] [calc]" + (f"; US-listed: {us}" if us else ""), (last - avg) / 10))
    return out


def screen_full(pod: Path, as_of: dt.date) -> tuple[list[dict], dict, dict, set[str]]:
    """(ranked candidates, universe medians, numbers per ticker, tickers left out). Names you hold or follow are
    left out of every screen, so the pitch writer never sees them."""
    import idea_screens
    out: dict[str, dict] = {}
    skip = idea_screens.excluded(pod, as_of)

    def add(t, screen_, why, score, steps=None):
        t = t.upper()
        if not t or t in SKIP or t in skip:
            return
        c = out.setdefault(t, {"ticker": t, "screens": [], "why": [], "steps": [], "score": 0.0, "side": "either"})
        if screen_ not in c["screens"]:
            c["screens"].append(screen_)
        c["why"].append(why)
        if steps:
            c["steps"].append((screen_, steps))
        c["score"] += score
    bench = {}
    for folder in (pod / "data" / "prices", universe_dir(pod)):
        if (folder / "SMH.csv").exists():
            bench = dict(_prices(folder / "SMH.csv", as_of))
            break
    smh = sorted(bench.items())
    s20 = _ret(smh, 28)
    for p, tag in _price_files(pod):
        px = _prices(p, as_of)
        r5, r20 = _ret(px, 7), _ret(px, 28)
        if r20 is not None and r20 <= -20:
            add(p.stem, "sell-off", f"down {r20:.1f}% in about 20 trading days [calc: {tag}/{p.name}]", -r20 / 10)
        elif r5 is not None and r5 <= -10:
            add(p.stem, "sell-off", f"down {r5:.1f}% in about 5 trading days [calc: {tag}/{p.name}]", -r5 / 5)
        if r20 is not None and s20 is not None and p.stem.upper() not in SKIP and abs(r20 - s20) >= 15:
            add(p.stem, "split from semis", f"{r20:+.1f}% in about a month against {s20:+.1f}% for SMH, a gap of "
                f"{r20 - s20:+.1f} points [calc: {tag}/{p.name}]", abs(r20 - s20) / 15,
                [f"The stock moved {r20:+.1f}% in about a month while SMH moved {s20:+.1f}% [calc: {tag}/{p.name}].",
                 "A stock that breaks away from its sector is reacting to something of its own: news, a print, or "
                 "a forced seller.",
                 "Whether that is an opportunity depends on the cause, which the screens can't see.",
                 "Weakest link: some stocks barely track semis at all, so a gap can be normal for them."])
    for lab, why, sc in _tw_screen(pod, as_of):
        add(lab, "Taiwan sales", why, sc)
    ex = latest_export(pod)
    if ex:
        with open(ex, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                row = {k.strip().lower(): v for k, v in r.items() if k}
                t = (row.get("ticker") or "").split()[0] if row.get("ticker") else ""
                src = f"[src: data/screen/{ex.name}]"
                m1 = _num(row.get("ret_1m"))
                if m1 is not None and m1 <= -20:
                    add(t, "sell-off", f"down {m1:.1f}% over the last month {src}", -m1 / 10)
                pb = next((_num(row[k]) for k in PB_COLS if row.get(k) not in (None, "")), None)
                if pb is not None and 0 < pb < 1:
                    add(t, "cheap multiple", f"price-to-book {pb:.2f} (under 1: priced below its accounting value) {src}",
                        (1 - pb) * 4)
                ev, avg, sd = _num(row.get("ev_sales")), _num(row.get("ev_sales_5y_avg")), _num(row.get("ev_sales_5y_std"))
                if ev is not None and avg is not None and sd:
                    z = (ev - avg) / sd
                    if z <= -1:
                        add(t, "cheap multiple", f"EV/sales {ev:.1f} against a 5-year average of {avg:.1f} "
                            f"({z:.1f} standard deviations below) {src} [calc]", -z)
    since = (as_of - dt.timedelta(days=7)).isoformat()
    counts: dict[str, list[dict]] = {}
    for r in read_throughs.load_index(pod):
        if r["date"] >= since:
            counts.setdefault(r["target"], []).append(r)
    for t, rows in counts.items():
        if len(rows) >= 2:
            add(t, "read-through", f"{len(rows)} read-throughs in 7 days, e.g. {rows[0]['source']}: "
                f"{rows[0]['headline'][:120]} [src: data/read_throughs]", len(rows) / 2)
    radar = dashboard.dated_files(pod / "desk" / "radar", as_of)
    if radar:
        d, p = radar[0]
        for t, sec in re.findall(r"(?ms)^## (Card[^\n]*)\n(.*?)(?=^## |\Z)", dashboard.read(p)):
            m = re.search(r"(?im)^\s*\**Ticker\**\s*:\s*([A-Z0-9.\-]+)", sec)
            idea = re.search(r"(?im)^\s*\**Idea\**\s*:\s*(.+)$", sec)
            if m:
                add(m.group(1), "radar card", f"weekly radar {d}: {idea.group(1)[:140] if idea else t} "
                    f"[src: desk/radar/{p.name}]", 1.0)
    cands, pr, all_m = idea_screens.run(pod, as_of)
    for c in cands:
        for h in c["hits"]:
            add(c["ticker"], idea_screens.LABEL[h["style"]], h["why"], h["score"], h["steps"])
        if c["ticker"] in out:
            out[c["ticker"]]["side"] = c["side"]
    for c in out.values():   # intersections first: two different screens agreeing beat one screen shouting
        if len([x for x in c["screens"] if x != idea_screens.LABEL["thematic"]]) >= 2:
            c["score"] += 1.5
    ranked = sorted(out.values(), key=lambda c: (-c["score"], c["ticker"]))
    return ranked[:MAX_CANDIDATES], pr, all_m, skip


def screen(pod: Path, as_of: dt.date) -> list[dict]:
    """Every candidate with the screens that found it and the numbers behind them."""
    return screen_full(pod, as_of)[0]


def candidates_md(cands: list[dict], as_of: dt.date, pr: dict | None = None, all_m: dict | None = None,
                  skip: set[str] | None = None) -> str:
    import idea_screens
    lines = [f"# Idea candidates {as_of.isoformat()} (mechanical screens, no AI)", "",
             "How these were found: quantitative screens by style (growth, value, quality, short, special situation) "
             "on SEC numbers, price screens (sell-offs, splits from semis), Taiwan monthly sales, the weekly radar, and "
             "names on your own maps that you don't follow yet. Ranked by how strongly they fired; a stock passing two "
             "different screens ranks higher. Things to look at, not a buy or sell list.", ""]
    if skip:
        lines += [f"Left out because you already hold or follow them (never pitch these): {', '.join(sorted(skip))}.", ""]
    if cands and all_m is not None:
        lines += ["## Against the universe", ""] + idea_screens.table_md(cands[:10], pr or {}, all_m) + [""]
    lines.append("## Shortlist, in the order to look at them")
    for i, c in enumerate(cands, 1):
        lines += ["", f"### {i}. {c['ticker']}: {', '.join(c['screens'])}"
                  + (f" (looks like a {c['side']} idea)" if c.get("side") in ("long", "short") else "")]
        lines += [f"- {w}" for w in c["why"]]
        for name, steps in c.get("steps", []):
            lines.append(f"Reasoning ({name}):")
            lines += [f"{n}. {x}" for n, x in enumerate(steps, 1)]
        nr = (all_m or {}).get(c["ticker"], {}).get("next_report")
        if nr:
            lines.append(f"- Likely next report: around {nr} (last quarterly filing + 91 days) [calc]")
    if not cands:
        lines.append("\nNo candidates today: nothing outside your book passed a screen.")
    return "\n".join(lines) + "\n"


def save_candidates(pod: Path, as_of: dt.date) -> tuple[Path, int]:
    c, pr, all_m, skip = screen_full(pod, as_of)
    p = ideas_dir(pod) / f"candidates_{as_of.isoformat()}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(candidates_md(c, as_of, pr, all_m, skip), encoding="utf-8")
    return p, len(c)


# ---------- pitches and the log ----------

def pitch_files(pod: Path) -> list[Path]:
    d = ideas_dir(pod)
    return sorted((p for p in d.glob("20*.md") if re.match(r"^\d{4}-\d{2}-\d{2}\.md$", p.name)), reverse=True) \
        if d.exists() else []


SCREEN_NAMES = ["growth", "value", "quality", "short", "special situation", "on your map", "sell-off",
                "split from semis", "cheap multiple", "taiwan sales", "read-through", "radar card"]


def screen_names(text: str) -> str:
    """The screens a pitch names in its Screen: line, as a ';' list (for the hit-rate table)."""
    low = (text or "").lower()
    return ";".join(n for n in SCREEN_NAMES if n in low)


def hit_rates(pod: Path, rows: list[dict], as_of: dt.date) -> list[tuple[str, int, float | None, int]]:
    """(screen, pitches, average move since in the pitch's direction, how many are up) per screen."""
    out = []
    for n in SCREEN_NAMES:
        mine = [r for r in rows if n in (r.get("screen") or "").split(";")]
        if not mine:
            continue
        moves = [m for m in (since_move(pod, r, as_of) for r in mine) if m is not None]
        out.append((n, len(mine), sum(moves) / len(moves) if moves else None, sum(m > 0 for m in moves)))
    return out


def parse_pitches(text: str) -> list[dict]:
    out = []
    for title, sec in re.findall(r"(?ms)^## (Pitch[^\n]*)\n(.*?)(?=^## |\Z)", text):
        m = re.match(r"(?i)pitch\s*\d+\s*:\s*([A-Z0-9.\-]+)", title.strip())
        if not m:
            continue
        f = lambda k: (re.search(rf"(?im)^\s*\**{re.escape(k)}\**\s*:\s*(.+)$", sec) or [None, ""])[1].strip()  # noqa: E731
        out.append({"ticker": m.group(1).upper(), "side": f("Side").split()[0].title() if f("Side") else "",
                    "idea": f("The idea in one line"), "screen": screen_names(f("Screen")),
                    "text": f"## {title}\n{sec}".strip()})
    return out


def load_log(pod: Path) -> list[dict]:
    p = ideas_dir(pod) / "log.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_log(pod: Path, rows: list[dict]) -> None:
    p = ideas_dir(pod) / "log.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name("log.csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in LOG_FIELDS})
    tmp.replace(p)


def close_on(pod: Path, t: str, day: dt.date) -> float | None:
    p = pod / "data" / "prices" / f"{t}.csv"
    if not p.exists():
        p = universe_dir(pod) / f"{t}.csv"
    if not p.exists():
        return None
    px = _prices(p, day)
    return px[-1][1] if px else None


def sync_log(pod: Path) -> list[dict]:
    """Add every pitch not yet in the log, with the close on its pitch date (mechanical, never the agent's)."""
    rows = load_log(pod)
    have = {(r["date"], r["ticker"]) for r in rows}
    added = False
    for p in pitch_files(pod):
        day = dt.date.fromisoformat(p.stem)
        for x in parse_pitches(p.read_text(encoding="utf-8", errors="replace")):
            if (p.stem, x["ticker"]) in have:
                continue
            px = close_on(pod, x["ticker"], day)
            keep = ideas_dir(pod) / "pitches" / f"{p.stem}_{x['ticker']}.md"   # a copy, in case a later run that day
            keep.parent.mkdir(parents=True, exist_ok=True)                    # rewrites the day's file
            keep.write_text(x["text"] + "\n", encoding="utf-8")
            rows.append({"date": p.stem, "ticker": x["ticker"], "side": x["side"],
                         "price_then": f"{px:g}" if px else "", "status": "new", "decided": "",
                         "file": f"desk/ideas/{p.name}", "idea": x["idea"][:200], "screen": x["screen"]})
            added = True
    if added:
        rows.sort(key=lambda r: (r["date"], r["ticker"]), reverse=True)
        save_log(pod, rows)
    return rows


def decide(pod: Path, date: str, ticker: str, status: str, today: dt.date | None = None) -> dict:
    if status not in ("look", "pass", "later"):
        return {"ok": False, "message": "Pick Look closer, Pass or Later."}
    rows = sync_log(pod)
    row = next((r for r in rows if r["date"] == date and r["ticker"] == ticker.upper()), None)
    if row is None:
        return {"ok": False, "message": "That pitch isn't in the log."}
    row["status"], row["decided"] = status, (today or dt.date.today()).isoformat()
    save_log(pod, rows)
    return {"ok": True, "message": f"{ticker}: {STATUSES[status]}.", "row": row}


def since_move(pod: Path, row: dict, as_of: dt.date) -> float | None:
    """How the idea did since the pitch, in the pitch's direction (a short that fell counts as a gain)."""
    then = _num(row.get("price_then"))
    now = close_on(pod, row["ticker"], as_of)
    if not then or not now:
        return None
    r = (now / then - 1) * 100
    return -r if row.get("side", "").lower() == "short" else r


# ---------- the Ideas tab ----------

CSS = """
.ibrief{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:flex-end}.ibrief label{flex:1 1 100%}
.ibrief textarea{flex:1;min-width:240px;font:14px/1.5 Inter,system-ui,sans-serif;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);resize:vertical}
.tbrief label{display:block;margin-bottom:8px}.tbrief label .muted{display:block;margin-top:2px;font-weight:400}
.tbrief textarea{display:block;width:100%;box-sizing:border-box;min-height:72px;font:14px/1.5 Inter,system-ui,sans-serif;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);resize:vertical}
.tbrief .tacts{display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap}
.tbrief details{margin-top:10px}
.idea{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin-bottom:12px}
.idea .top{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:baseline}
.idea .tk{font:600 20px/1.2 var(--serif)}.idea details .md{background:var(--card2);border-radius:8px;padding:10px 14px;margin-top:6px}
"""


def run_state(pod: Path) -> str:
    """One line on the pitch writer's latest run: working, failed (with why), or what it said when it found nothing."""
    try:
        import agent_runner
        runs = [r for r in agent_runner.list_runs(pod, 60) if r.get("agent") == "A11"]
    except Exception:
        runs = []
    if not runs:
        return ""
    r = runs[0]
    when = (r.get("ended") or r.get("started") or "")[:16].replace("T", " ")
    st = r.get("status")
    if st == "running":
        return (f"<div class='card'><b>The pitch writer is working</b> <span class='small muted'>(started "
                f"{e((r.get('started') or '')[11:16])}). Pitches appear here when it is done; the page refreshes "
                "itself.</span></div>")
    if st not in ("finished", "skipped") or r.get("check") not in ("PASS", ""):
        why = r.get("message") or "; ".join(r.get("problems") or [])[:300] or "no reason recorded"
        return (f"<div class='card'><b class='crit'>The last pitch run did not finish</b> <span class='small muted'>"
                f"({e(when)})</span><p class='small'>{e(why)}</p><p class='small muted'>Press Find today’s ideas to try "
                "again. The details are in Workshop, under runs.</p></div>")
    f = ideas_dir(pod) / f"{(r.get('started') or '')[:10]}.md"
    if f.exists():
        text = f.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?ms)^## No pitch today.*?(?=^## |\Z)", text)
        if m:
            return (f"<div class='card'><b>Last run: no pitch</b> <span class='small muted'>({e(when)})</span>"
                    f"<details><summary>Why the pitch writer passed on every candidate</summary>"
                    f"{dashboard.md(m.group(0).split(chr(10), 1)[-1], compact_tags=True)}</details></div>")
    return ""


def render(pod: Path, as_of: dt.date, have: bool) -> str:
    rows = sync_log(pod)
    texts: dict[tuple[str, str], str] = {}
    for p in sorted((ideas_dir(pod) / "pitches").glob("*.md")) if (ideas_dir(pod) / "pitches").exists() else []:
        d, _, t = p.stem.partition("_")
        texts[(d, t)] = p.read_text(encoding="utf-8", errors="replace")
    cand = sorted(ideas_dir(pod).glob("candidates_*.md")) if ideas_dir(pod).exists() else []
    today_done = any(p.stem == as_of.isoformat() for p in pitch_files(pod))
    brief = read_brief(pod)
    out = [theme.page_head("Ideas · pitches and theme pieces", "Idea log", "Company pitches and theme pieces, including the ones you passed on."),
           "<div class='card ibrief'><label for='idea_brief'><b>What kind of ideas do you want?</b> "
           "<span class='muted small'>Optional. Leave it empty for the default mix.</span></label>"
           f"<textarea id='idea_brief' rows='2' maxlength='{BRIEF_MAX}' placeholder='For example: shorts among "
           f"AI hardware suppliers, or Asian memory names priced for a downturn'>{e(brief)}</textarea>"
           "<button class='run ghost' onclick='saveBrief()'>Save</button></div>",
           f"<div class='card'><button class='run' onclick='findIdeas()'{'' if have else ' disabled'}>"
           f"{'Find more ideas now' if today_done else 'Find today’s ideas'}</button> "
           "<button class='run ghost' onclick='runScreens()'>Run the free screens only</button>"
           + "<details class='small muted' style='margin-top:8px'><summary>How it works</summary>Free screens on SEC "
             "numbers find candidates (growth, value, quality, short, special situations, sell-offs, names on your maps). "
             f"Your own names are left out. The pitch writer uses your Claude plan once per click and writes the best "
             f"1 to 3. Screened: {len(universe(pod))} stocks you don't follow yet.</details>"
           + (f"<details style='margin-top:8px'><summary>Latest screen results ({e(cand[-1].stem.split('_')[-1])})"
              f"</summary>{dashboard.md(cand[-1].read_text(encoding='utf-8', errors='replace').split(chr(10), 1)[-1], compact_tags=True)}"
              "</details>" if cand else "") + "</div>", run_state(pod)]
    new = [r for r in rows if r["status"] in ("new", "later")]
    if not rows:
        out.append("<p class='muted'>No pitches yet. Press the button above.</p>")
    for r in new + [r for r in rows if r["status"] == "look"]:
        key = (r["date"], r["ticker"])
        btns = (f"<button class='run' onclick=\"ideaAct('{e(r['date'])}','{e(r['ticker'])}','look')\">Look closer</button>"
                f"<button class='run ghost' onclick=\"ideaAct('{e(r['date'])}','{e(r['ticker'])}','pass')\">Pass</button>"
                f"<button class='run ghost' onclick=\"ideaAct('{e(r['date'])}','{e(r['ticker'])}','later')\">Later</button>"
                if r["status"] != "look" else f"<a class='run' style='text-decoration:none' href='#name-{e(r['ticker'])}'>"
                "Open company page</a>")
        move = since_move(pod, r, as_of)
        out.append(f"<div class='idea'><div class='top'><div><span class='tk'>{e(r['ticker'])}</span> "
                   f"<span class='pill'>{e(r['side'] or '?')}</span> <span class='small muted'>{e(r['date'])} · price then "
                   f"{e(r['price_then'] or 'not in the price files')}"
                   + (f" · since: <b class='{'good' if move >= 0 else 'crit'}'>{move:+.1f}%</b>" if move is not None else "")
                   + f"</span></div><span class='pill'>{STATUSES[r['status']]}</span></div>"
                   f"<p>{e(r['idea'])}</p>"
                   f"<details><summary>Read pitch</summary><div class='md'>{dashboard.md(texts.get(key, 'Pitch file missing.'))}"
                   f"</div></details><div>{btns}</div></div>")
    try:   # research and theme pieces, with charts (theme writer A17)
        import theme_pieces
        out.append(theme_pieces.render(pod, as_of, have))
    except Exception as ex:   # a bad piece must never take the Ideas tab down
        out.append(f"<p class='small muted'>Theme pieces could not be shown: {e(str(ex))}</p>")
    hr = hit_rates(pod, rows, as_of)
    if hr:
        trs = "".join(f"<tr><td>{e(n)}</td><td class='n'>{k}</td><td class='n {'' if a is None else 'good' if a >= 0 else 'crit'}'>"
                      f"{'-' if a is None else f'{a:+.1f}%'}</td><td class='n'>{up}</td></tr>" for n, k, a, up in hr)
        out.append("<details><summary>How each screen has done</summary><p class='purpose'>Every pitch since it was "
                   "made, in the pitch's direction, grouped by the screens it came from. It tells you which screens "
                   "are worth your time; a handful of pitches proves little.</p><table><thead><tr><th>Screen</th>"
                   f"<th class='n'>Pitches</th><th class='n'>Average since</th><th class='n'>Up</th></tr></thead>"
                   f"<tbody>{trs}</tbody></table></details>")
    passed = [r for r in rows if r["status"] == "pass"]
    if passed:
        trs = []
        for r in passed[:30]:
            m = since_move(pod, r, as_of)
            trs.append(f"<tr><td>{e(r['date'])}</td><td><b>{e(r['ticker'])}</b> {e(r['side'])}</td>"
                       f"<td>{e(r['price_then'])}</td><td class='{'' if m is None else 'good' if m >= 0 else 'crit'}'>"
                       f"{'-' if m is None else f'{m:+.1f}%'}</td><td class='small muted'>{e(r['idea'][:120])}</td></tr>")
        out.append("<h2>Ideas you passed on: how they did since</h2><p class='purpose'>In the pitch's direction: a short "
                   "that fell shows as a gain. A run of big numbers here means the passes are costing you.</p>"
                   "<div class='scroll'><table><thead><tr><th>Pitched</th><th>Idea</th><th>Price then</th><th>Since</th>"
                   f"<th></th></tr></thead><tbody>{''.join(trs)}</tbody></table></div>")
    return "".join(out)


JS = r"""
function ideaAct(d,t,s,el){ el=el||(window.event&&window.event.target); if(s!=='later'&&window.deskGone&&el&&el.closest('.ditem')) deskGone(el);
  api('/api/idea',{date:d,ticker:t,status:s}).then(function(j){ after(j); if(j.ok&&s==='look') setTimeout(function(){location.hash='#name-'+t;},700); }); }
function saveBrief(){ var b=document.getElementById('idea_brief'); api('/api/ideas/brief',{text:b?b.value:''}).then(function(j){ toast(j.message); if(j.ok) b.blur(); }); }
function findIdeas(){ api('/api/ideas/find',{}).then(after); }
function runScreens(){ api('/api/ideas/screen',{}).then(after); }
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["screen", "log", "fetch"])
    ap.add_argument("--as-of", default="")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    if a.what == "fetch":
        print(refresh_universe(POD, force=True))
        return 0
    if a.what == "screen":
        p, n = save_candidates(POD, as_of)
        print(f"{n} candidate(s) -> {p.relative_to(POD)}")
    else:
        for r in sync_log(POD):
            print(f"{r['date']} {r['ticker']:<8} {r['side']:<5} {STATUSES.get(r['status'], r['status']):<15} {r['idea'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
