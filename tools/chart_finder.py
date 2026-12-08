"""Chart finder: graphs the data the pod already has each night and looks for anything odd. Plain Python, no AI.

Zain (2026-12-08): "the work should come to you", including charts that could support a thesis or spark an
idea. Hedge-fund analysts graph data that looks unimportant because a picture shows a break, an outlier or two
lines parting long before a summary does. This does that on a schedule and puts the best three on Morning.

The six kinds of pattern (from Microsoft Research's QuickInsights, the engine behind Power BI's automatic
insights):
    turn         a series that has moved one way for a while just moved hard the other way
    outlier      the latest change is far outside the series' usual changes
    split        two linked series that usually move together just moved apart
    lead         one series' change has come before another's in the past, and still does in recent data
    stands out   one company in a group (e.g. Taiwan monthly sales) moved far more than its peers
    season       a month that rose (or fell) in each of the last two years did the opposite this year

Guardrails (Campbell Harvey's backtesting protocol, Duke): graph enough series and some will line up by chance.
    1. Mechanism first: pairs are only tested when something links them: an indicator in one of your theme files,
       the tickers a tracker names, or a link on your supply-chain map. Never everything against everything.
    2. Count the tries: every chart says how many tests ran that night ("1 of 140").
    3. A higher bar: a pattern must be 3 or more standard deviations out (the usual bar is 2).
    4. Hold some back: a lead is found on the older two-thirds of the history and must still point the same way
       on the newest third.
    5. Dated as published: tracker and price rows carry the day the number became public; nothing later is used.
    6. Every chart is labelled "pattern, not proof" and carries numbered reasoning ending with its weakest link.

Score = how unusual (standard deviations, capped) x how relevant to you (an indicator on one of your themes 1.0,
a name you hold 0.9, a name you follow 0.8, a supply-map link 0.6, anything else 0.3). Pins and dismissals from
Morning shift each kind's weight a little (pinned kinds up, dismissed kinds down).

Information only: it never says buy or sell, and it never writes into your files.

Usage:
    python3 tools/chart_finder.py run [--as-of DATE]     # find, score, save data/overnight/charts_DATE.json
    python3 tools/chart_finder.py show                   # print the latest findings
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import json
import math
import re
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
Z_BAR = 3.0          # standard deviations a pattern must clear
MIN_POINTS = 8       # fewest monthly points a series needs before it is tested
TOP = 3              # charts shown on Morning
KINDS = ("turn", "outlier", "split", "lead", "stands out", "season")


# ---------- series ----------

def monthly(pts: list[tuple[dt.date, float]]) -> list[tuple[str, float]]:
    """Last value in each calendar month, oldest first."""
    by: dict[str, float] = {}
    for d, v in sorted(pts):
        by[f"{d:%Y-%m}"] = v
    return sorted(by.items())


def unit(vals: list[float]) -> str:
    return "%" if vals and all(v > 0 for v in vals) else ""


def changes(vals: list[float]) -> list[float]:
    """Percent changes when every value is positive, else plain differences."""
    if all(v > 0 for v in vals):
        return [(b / a - 1) * 100 for a, b in zip(vals, vals[1:])]
    return [b - a for a, b in zip(vals, vals[1:])]


def _prices(pod: Path, t: str, as_of: dt.date) -> list[tuple[dt.date, float]]:
    p = pod / "data" / "prices" / f"{t}.csv"
    out = []
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    d, c = dt.date.fromisoformat(r["date"][:10]), float(r["close"])
                except (KeyError, ValueError, TypeError):
                    continue
                if d <= as_of:
                    out.append((d, c))
    return out


def _num(s: str) -> float | None:
    m = re.search(r"-?\d[\d,]*\.?\d*", s or "")
    try:
        return float(m.group(0).replace(",", "")) if m else None
    except ValueError:
        return None


def load_series(pod: Path, as_of: dt.date) -> dict[str, dict]:
    """name -> {pts: [(date, value)], label, tickers, source}. Trackers, share prices and company metrics."""
    out: dict[str, dict] = {}
    try:
        import trackers
        for name, pts in trackers.load_all(pod, as_of).items():
            tick = [x.strip().upper() for x in (pts[-1][3] or "").replace(";", ",").split(",") if x.strip()]
            try:
                import themes
                lab = themes.label(name)
            except Exception:
                lab = name
            out[name] = {"pts": [(p[0], p[1]) for p in pts], "label": lab, "tickers": tick,
                         "source": pts[-1][4] or f"data/trackers ({name})"}
    except Exception:
        pass
    for p in sorted((pod / "data" / "prices").glob("*.csv")) if (pod / "data" / "prices").exists() else []:
        t = p.stem.upper()
        px = _prices(pod, t, as_of)
        if px:
            out[f"price:{t}"] = {"pts": px, "label": f"{t} share price", "tickers": [t], "source": f"data/prices/{t}.csv"}
    for nd in sorted((pod / "names").glob("*")) if (pod / "names").exists() else []:
        mp = nd / "metrics.csv"
        if not mp.exists():
            continue
        by: dict[str, list] = {}
        with open(mp, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                v = _num(r.get("value", ""))
                try:
                    d = dt.date.fromisoformat((r.get("date") or "")[:10])
                except ValueError:
                    continue
                if v is not None and d <= as_of:
                    by.setdefault((r.get("metric") or "").strip(), []).append((d, v))
        for m, pts in by.items():
            out[f"metric:{nd.name}:{m}"] = {"pts": pts, "label": f"{nd.name} {m}", "tickers": [nd.name],
                                             "source": f"names/{nd.name}/metrics.csv"}
    return out


# ---------- what links to what (mechanism first) ----------

def _watch(pod: Path) -> tuple[set, set]:
    held: set = set()
    try:
        import positions
        held = {t.upper() for t in positions.load_latest(pod, dt.date.today())[1]}
    except Exception:
        pass
    follow = {d.name.upper() for d in (pod / "names").glob("*") if d.is_dir()} if (pod / "names").exists() else set()
    return held, follow


def relevance(pod: Path) -> tuple[dict, list[tuple[str, str, str]]]:
    """(series or ticker -> (weight, why), linked pairs [(a, b, why)])."""
    rel: dict[str, tuple[float, str]] = {}
    pairs: list[tuple[str, str, str]] = []

    def bump(key, w, why):
        if w > rel.get(key, (0, ""))[0]:
            rel[key] = (w, why)
    held, follow = _watch(pod)
    for t in follow:
        bump(t, 0.8, f"you follow {t}")
    for t in held:
        bump(t, 0.9, f"you hold {t}")
    try:
        import themes
        for path, th in themes.load(pod):
            title = th.get("title") or path.stem
            for ind in th.get("indicators", []):
                bump(ind["series"], 1.0, f"an indicator on your theme \"{title}\"")
                for t in th.get("tickers", []):
                    pairs.append((ind["series"], f"price:{t}", f"\"{ind['series']}\" is an indicator on your theme "
                                  f"\"{title}\", which lists {t}"))
            for t in th.get("tickers", []):
                bump(t, 0.85, f"{t} is in your theme \"{title}\"")
    except Exception:
        pass
    try:
        import supply_map
        m = supply_map.load(pod)
        for t in list(m.get("nodes", {})):
            for ln in supply_map.links(m, t):
                a, b = sorted((t, ln.other))
                pairs.append((f"price:{a}", f"price:{b}", f"{t} and {ln.other} are linked on your supply-chain map "
                              f"({ln.relation})"))
                bump(ln.other, 0.6, f"{ln.other} is on your supply-chain map")
    except Exception:
        pass
    seen, uniq = set(), []
    for a, b, why in pairs:
        if (a, b) not in seen and (b, a) not in seen and a != b:
            seen.add((a, b))
            uniq.append((a, b, why))
    return rel, uniq


def weight(name: str, s: dict, rel: dict) -> tuple[float, str]:
    best = rel.get(name, (0.3, "general data the pod collects"))
    for t in s.get("tickers", []):
        if rel.get(t, (0, ""))[0] > best[0]:
            best = rel[t]
    return best


# ---------- the six detectors ----------

def _z(x: float, hist: list[float]) -> float | None:
    if len(hist) < MIN_POINTS - 2:
        return None
    sd = st.pstdev(hist)
    return None if sd == 0 else (x - st.mean(hist)) / sd


def turn(vals: list[float]) -> dict | None:
    ch = changes(vals)
    if len(ch) < MIN_POINTS:
        return None
    last, before = ch[-1], ch[-6:-1]
    if not before or not (all(c > 0 for c in before) or all(c < 0 for c in before)) or (last > 0) == (before[0] > 0):
        return None
    z = _z(last, ch[:-1])
    if z is None or abs(z) < Z_BAR:
        return None
    way = "rising" if before[0] > 0 else "falling"
    return {"z": abs(z), "said": f"after {len(before)} months {way}, it moved {last:+.1f}{unit(vals)} the other way"}


def outlier(vals: list[float]) -> dict | None:
    ch = changes(vals)
    if len(ch) < MIN_POINTS:
        return None
    z = _z(ch[-1], ch[:-1])
    if z is None or abs(z) < Z_BAR:
        return None
    return {"z": abs(z), "said": f"its latest change ({ch[-1]:+.1f}{unit(vals)}) is {abs(z):.1f} standard deviations from usual"}


def _aligned(a: list[tuple[str, float]], b: list[tuple[str, float]]) -> tuple[list[str], list[float], list[float]]:
    db = dict(b)
    keys = [k for k, _ in a if k in db]
    da = dict(a)
    return keys, [da[k] for k in keys], [db[k] for k in keys]


def corr(x: list[float], y: list[float]) -> float | None:
    if len(x) < 4 or st.pstdev(x) == 0 or st.pstdev(y) == 0:
        return None
    mx, my = st.mean(x), st.mean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (len(x) * st.pstdev(x) * st.pstdev(y))


def t_of(r: float, n: int) -> float:
    return abs(r) * math.sqrt(max(n - 2, 1) / max(1 - r * r, 1e-9))


def split(a: list[tuple[str, float]], b: list[tuple[str, float]]) -> dict | None:
    keys, va, vb = _aligned(a, b)
    ca, cb = changes(va), changes(vb)
    if len(ca) < MIN_POINTS + 2:
        return None
    r = corr(ca[:-1], cb[:-1])
    if r is None or r < 0.5:
        return None
    za, zb = _z(ca[-1], ca[:-1]), _z(cb[-1], cb[:-1])
    if za is None or zb is None or (ca[-1] > 0) == (cb[-1] > 0) or abs(za - zb) < Z_BAR:
        return None
    return {"z": abs(za - zb), "r": r, "said": f"they usually move together (correlation {r:.2f}), but in {keys[-1]} "
            f"one moved {ca[-1]:+.1f} and the other {cb[-1]:+.1f}"}


def lead(a: list[tuple[str, float]], b: list[tuple[str, float]]) -> dict | None:
    """a's change one month before b's change, found on the older two-thirds, re-checked on the newest third."""
    keys, va, vb = _aligned(a, b)
    ca, cb = changes(va), changes(vb)
    x, y = ca[:-1], cb[1:]
    n = len(x)
    if n < 12:
        return None
    cut = (2 * n) // 3
    r_old, r_new = corr(x[:cut], y[:cut]), corr(x[cut:], y[cut:])
    if r_old is None or r_new is None:
        return None
    t = t_of(r_old, cut)
    if t < Z_BAR or (r_old > 0) != (r_new > 0) or abs(r_new) < 0.2:
        return None
    return {"z": t, "r": r_old, "r_new": r_new, "said": f"a change in the first has come a month before a change in "
            f"the second (correlation {r_old:.2f} in older data, {r_new:.2f} in the newest third); its latest change "
            f"was {ca[-1]:+.1f}"}


def stands_out(group: dict[str, list[float]]) -> list[tuple[str, dict]]:
    """Within a group of sibling series (same tracker family), the latest change far from the peers'."""
    last = {k: changes(v)[-1] for k, v in group.items() if len(v) >= 2}
    if len(last) < 5:
        return []
    out = []
    for k, x in last.items():
        peers = [v for kk, v in last.items() if kk != k]
        sd = st.pstdev(peers)
        if sd and abs(x - st.mean(peers)) / sd >= Z_BAR:
            z = abs(x - st.mean(peers)) / sd
            out.append((k, {"z": z, "said": f"its latest change ({x:+.1f}) is {z:.1f} standard deviations from "
                            f"{len(peers)} peers (their average {st.mean(peers):+.1f})"}))
    return out


def season(m: list[tuple[str, float]]) -> dict | None:
    if len(m) < 26:
        return None
    by = dict(m)
    last_key = m[-1][0]
    y, mo = int(last_key[:4]), int(last_key[5:7])
    prev = lambda yy: f"{yy - 1 if mo == 1 else yy}-{12 if mo == 1 else mo - 1:02d}"  # noqa: E731

    def ch(yy):
        k, p = f"{yy}-{mo:02d}", prev(yy)
        return (by[k] - by[p]) if k in by and p in by else None
    now, a, b = ch(y), ch(y - 1), ch(y - 2)
    if None in (now, a, b) or (a > 0) != (b > 0) or (now > 0) == (a > 0):
        return None
    hist = [abs(v2 - v1) for (_, v1), (_, v2) in zip(m, m[1:])][:-1]
    if not hist or abs(now) < st.median(hist):
        return None
    return {"z": Z_BAR, "said": f"this month usually {'rises' if a > 0 else 'falls'} (it did in {y - 2} and {y - 1}) "
            f"but {'fell' if now < 0 else 'rose'} this year"}


# ---------- the run ----------

def _family(name: str) -> str | None:
    return name.split(":", 1)[0] if ":" in name and not name.startswith(("price:", "metric:")) else None


def feedback_weights(pod: Path) -> dict[str, float]:
    p = pod / "data" / "overnight" / "feedback.csv"
    w = {k: 1.0 for k in KINDS}
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                k = r.get("kind", "")
                if k in w:
                    w[k] *= 1.1 if r.get("action") == "pin" else 0.93 if r.get("action") == "dismiss" else 1.0
    return {k: min(2.0, max(0.4, v)) for k, v in w.items()}


def find(pod: Path = POD, as_of: dt.date | None = None) -> dict:
    as_of = as_of or dt.date.today()
    data = load_series(pod, as_of)
    rel, pairs = relevance(pod)
    fw = feedback_weights(pod)
    mon = {k: monthly(s["pts"]) for k, s in data.items()}
    found, tests = [], 0

    def add(kind, names_, res, why_rel, w):
        sig = min(res["z"], 8) / 8
        found.append({"kind": kind, "series": names_, "said": res["said"], "z": round(res["z"], 2),
                      "score": round(sig * w * fw.get(kind, 1.0), 4), "relevance": why_rel,
                      "sources": [data[n]["source"] for n in names_ if n in data],
                      "labels": [data[n]["label"] for n in names_ if n in data],
                      "last": max((mon[n][-1][0] for n in names_ if mon.get(n)), default="")})
    for name, s in data.items():
        w, why = weight(name, s, rel)
        if w < 0.6:            # mechanism first: single series only when they touch your book, themes or map
            continue
        vals = [v for _, v in mon[name]]
        for kind, fn in (("turn", turn), ("outlier", outlier)):
            tests += 1
            r = fn(vals)
            if r:
                add(kind, [name], r, why, w)
                break
        tests += 1
        r = season(mon[name])
        if r:
            add("season", [name], r, why, w)
    for a, b, why in pairs:
        if a not in mon or b not in mon:
            continue
        w = max(weight(a, data[a], rel)[0], weight(b, data[b], rel)[0])
        for kind, fn in (("split", split), ("lead", lead)):
            tests += 1
            r = fn(mon[a], mon[b])
            if r:
                add(kind, [a, b], r, why, w)
    fams: dict[str, dict[str, list[float]]] = {}
    for name in data:
        f = _family(name)
        if f:
            fams.setdefault(f, {})[name] = [v for _, v in mon[name]]
    for f, group in fams.items():
        tests += 1
        for name, r in stands_out(group):
            w, why = weight(name, data[name], rel)
            add("stands out", [name], r, why if w >= 0.6 else f"one of {len(group)} {f} series", max(w, 0.5))
    found.sort(key=lambda x: (-x["score"], x["kind"], x["series"]))
    seen, uniq = set(), []
    for x in found:                    # one chart per series (or pair): the strongest pattern wins
        k = tuple(sorted(x["series"]))
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    found = uniq
    return {"as_of": as_of.isoformat(), "tests": tests, "series": len(data), "found": found}


def save(pod: Path, res: dict) -> Path:
    d = pod / "data" / "overnight"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"charts_{res['as_of']}.json"
    p.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return p


def latest(pod: Path) -> dict | None:
    ps = sorted((pod / "data" / "overnight").glob("charts_*.json")) if (pod / "data" / "overnight").exists() else []
    return json.loads(ps[-1].read_text(encoding="utf-8")) if ps else None


def record(pod: Path, kind: str, key: str, action: str) -> dict:
    """Zain pressed Pin or Dismiss on a chart card. Kept for the kind weights and so a dismissed chart stays gone."""
    if action not in ("pin", "dismiss") or kind not in KINDS:
        return {"ok": False, "error": "unknown action"}
    p = pod / "data" / "overnight" / "feedback.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["when", "kind", "key", "action"])
        w.writerow([dt.datetime.now().isoformat(timespec="seconds"), kind, key, action])
    return {"ok": True}


def acted(pod: Path) -> dict[str, str]:
    p = pod / "data" / "overnight" / "feedback.csv"
    out: dict[str, str] = {}
    if p.exists():
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r.get("key", "")] = r.get("action", "")
    return out


def key_of(x: dict) -> str:
    return f"{x['kind']}|{'+'.join(x['series'])}|{x['last']}"


# ---------- what you see ----------

TITLES = {"turn": "A turn", "outlier": "An outlier", "split": "Two lines parting", "lead": "One series leads another",
          "stands out": "One stands apart from its peers", "season": "A broken season"}
WEAK = {"turn": "one month can be noise or a revision; the next print shows whether the turn holds",
        "outlier": "a single odd point is often a data error or a one-off; check the source before reading into it",
        "split": "two series can part for a dull reason (timing, a one-off order) as easily as a real one",
        "lead": "a past lead can vanish once people notice it, and a link on the map is a belief until proven",
        "stands out": "one company's month can be lumpy (a big shipment, a calendar effect)",
        "season": "two years is a short history for a seasonal pattern"}


def mini_svg(pod: Path, names_: list[str], as_of: dt.date, w: int = 320, h: int = 110) -> str:
    data = load_series(pod, as_of)
    series = [monthly(data[n]["pts"])[-24:] for n in names_ if n in data]
    series = [s for s in series if len(s) >= 2]
    if not series:
        return ""
    months = sorted({k for s in series for k, _ in s})
    X = lambda i: 6 + i * (w - 12) / max(len(months) - 1, 1)  # noqa: E731
    lines = []
    for k, s in enumerate(series):
        d = dict(s)
        vals = [v for _, v in s]
        lo, hi = min(vals), max(vals)
        hi = hi if hi > lo else lo + 1
        pts = " ".join(f"{X(i):.1f},{h - 8 - (d[m] - lo) / (hi - lo) * (h - 20):.1f}" for i, m in enumerate(months) if m in d)
        dash = "" if k == 0 else " stroke-dasharray='4 3'"
        lines.append(f"<polyline fill='none' stroke='currentColor' stroke-width='1.6'{dash} points='{pts}'/>")
    return (f"<svg class='ovchart' viewBox='0 0 {w} {h}' role='img' aria-label='Chart of {e(', '.join(names_))}'>"
            f"{''.join(lines)}</svg>")


def card(pod: Path, x: dict, tests: int, as_of: dt.date) -> str:
    who = " and ".join(x["labels"] or x["series"])
    key = e(key_of(x))
    steps = [f"What the chart shows: {who}: {x['said']}.",
             f"Why it might matter to you: {x['relevance']}.",
             f"How unusual: {x['z']:.1f} on a bar of {Z_BAR:.0f} (standard deviations, or a t-statistic for a lead), "
             f"and it was 1 of {tests} tests run on this data.",
             f"Weakest link: {WEAK[x['kind']]}."]
    src = "; ".join(x["sources"][:2])
    keys = " + ".join(e(n) for n in x["series"])
    legend = (f"<div class='small muted'>solid: {e(x['labels'][0])} · dashed: {e(x['labels'][1])}, each on its own "
              "scale</div>") if len(x["labels"]) > 1 else ""
    return (f"<div class='ovcard' data-key='{key}'><div class='kick'>{e(TITLES[x['kind']])} · last data "
            f"{e(x['last'])}</div><p class='ovsaid'><b>{e(who)}</b>: {e(x['said'])}.</p>"
            f"{mini_svg(pod, x['series'], as_of)}{legend}"
            f"<details class='why'><summary class='small'>Why this chart?</summary><ol>"
            + "".join(f"<li>{e(s)}</li>" for s in steps) + "</ol></details>"
            f"<div class='small muted'>Pattern, not proof · series {keys} · source {e(src)}</div>"
            f"<div class='ovbtns'><button class='run ghost' onclick=\"chartAct(this,'{e(x['kind'])}','pin')\">Pin</button>"
            f"<button class='run ghost' onclick=\"chartAct(this,'{e(x['kind'])}','dismiss')\">Dismiss</button></div></div>")


def strip_html(pod: Path, as_of: dt.date | None = None) -> str:
    """The Overnight strip on Morning: the top charts not yet dismissed. Empty string when there is nothing."""
    res = latest(pod)
    if not res or not res.get("found"):
        return ""
    done = acted(pod)
    show = [x for x in res["found"] if done.get(key_of(x)) != "dismiss"][:TOP]
    pinned = [x for x in res["found"] if done.get(key_of(x)) == "pin"]
    if not show:
        return ""
    as_of = as_of or dt.date.fromisoformat(res["as_of"])
    more = f" · {len(pinned)} pinned" if pinned else ""
    return (f"<section class='overnight'><div class='kick'>Overnight · charts worth a look</div>"
            f"<p class='small muted'>The pod graphed {res['series']} series and ran {res['tests']} tests on "
            f"{e(res['as_of'])}; these cleared the bar and touch your book, themes or map{more}.</p>"
            f"<div class='ovgrid'>{''.join(card(pod, x, res['tests'], as_of) for x in show)}</div></section>")


CSS = (".overnight{margin:0 0 22px}.ovgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px;"
       "margin-top:10px}.ovcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}"
       ".ovcard .ovsaid{margin:6px 0 8px;font-size:14px;line-height:1.45}.ovchart{width:100%;height:110px;color:var(--accent);"
       "display:block;margin:4px 0}.ovbtns{display:flex;gap:8px;margin-top:10px}.ovcard.gone{opacity:.35}.ovcard.loud{border-color:var(--red,#b4423a)}.ovcard .why ol{margin:6px 0 0 18px;padding:0}")


def markdown(res: dict) -> str:
    lines = [f"# Overnight charts {res['as_of']}", "", f"{res['series']} series, {res['tests']} tests, "
             f"{len(res['found'])} cleared the bar. Patterns, not proof.", ""]
    for x in res["found"]:
        lines.append(f"- [{x['kind']}] {' + '.join(x['labels'] or x['series'])}: {x['said']} "
                     f"(score {x['score']}, {x['relevance']}) [src: {'; '.join(x['sources'])}]")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    as_of = None
    if "--as-of" in args:
        as_of = dt.date.fromisoformat(args[args.index("--as-of") + 1])
    if args and args[0] == "run":
        res = find(POD, as_of)
        p = save(POD, res)
        print(f"Chart finder: {res['series']} series, {res['tests']} tests, {len(res['found'])} cleared the bar -> {p}")
        return 0
    if args and args[0] == "show":
        res = latest(POD)
        print(markdown(res) if res else "No charts yet: run `python3 tools/chart_finder.py run`.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
