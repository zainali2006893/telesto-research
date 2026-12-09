"""Calls: your judgement calls about the market, in one table. Structure only: every word is yours. No AI.

Why (research doc idea 2, Zain approved 2026-12-08): a fund's research hangs off a few big views ("inference speed
gets priced as a premium", "HBM is less cyclical this time"). Each theme file can now carry one call:

    Call: one or two sentences, your view in your words
    Probability: 65%            how sure you are it comes true by the date
    By: 2027-06-30              when it should be settled
    Wrong if: dram:ddr5_16gb < 3.5 by 2027-03-31
                                house rule 5: metric, comparison, value, deadline. Written this way the pod checks it.
    Outcome: right | wrong      you fill this in once it is settled; the Calls page then scores it

The Calls tab lists every call with its date, days left, how its leading indicators read (from the theme's
## Indicators), whether the "wrong if" line has fired, which other themes and companies it links to, and a Brier
score (0 is perfect, 0.25 is what always saying 50% gets you) for the settled ones. Click a call to open its theme.

The pod never writes a call. "New call" only adds an empty theme file with the lines above for you to fill in.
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

FIELDS = {"call": "Call", "probability": "Probability", "by": "By", "wrong_if": "Wrong if", "outcome": "Outcome"}
WRONG = re.compile(r"^\s*(?P<series>[A-Za-z0-9_:.\-]+)\s*(?P<op><=|>=|<|>)\s*(?P<value>-?[\d.,]+)\s*%?\s*"
                   r"(?:by|before)\s+(?P<date>\d{4}-\d{2}-\d{2})\s*$", re.I)


def fields(text: str) -> dict:
    out = {}
    for k, label in FIELDS.items():
        m = re.search(rf"(?im)^{label}\s*:[ \t]*(.*)$", text)
        out[k] = m.group(1).strip() if m else ""
    return out


def _prob(s: str) -> float | None:
    try:
        v = float(s.strip().rstrip("%"))
    except ValueError:
        return None
    v = v / 100 if v > 1 else v
    return v if 0 <= v <= 1 else None


def _date(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s.strip()[:10])
    except ValueError:
        return None


def latest_value(pod: Path, series: str, as_of: dt.date) -> tuple[float, dt.date, str] | None:
    """Newest value of a series on or before as_of: price:TICKER, macro:SERIES or a tracker series."""
    s = series.strip()
    if s.lower().startswith("price:"):
        import ideas
        t = s.split(":", 1)[1].upper()
        for p in (pod / "data" / "prices" / f"{t}.csv", pod / "data" / "universe" / "prices" / f"{t}.csv"):
            if p.exists():
                px = ideas._prices(p, as_of)
                if px:
                    return px[-1][1], px[-1][0], f"data/prices/{t}.csv"
        return None
    try:
        import themes
        import trackers
        pts = (themes._macro(pod, s.split(":", 1)[1], as_of) if s.lower().startswith("macro:")
               else trackers.load_all(pod, as_of).get(s.lower(), []) or trackers.load_all(pod, as_of).get(s, []))
    except Exception:
        pts = []
    if not pts:
        return None
    last = pts[-1]
    return float(last[1]), last[0], f"tracker:{s}"


def wrong_if(pod: Path, rule: str, as_of: dt.date) -> dict:
    """{'state': fired|holding|lapsed|unclear|none, 'say': plain words}."""
    if not rule.strip():
        return {"state": "none", "say": "No 'Wrong if' line yet."}
    m = WRONG.match(rule)
    if not m:
        return {"state": "unclear", "say": "Write it as: series < value by YYYY-MM-DD, so the pod can check it."}
    v = float(m["value"].replace(",", ""))
    due = dt.date.fromisoformat(m["date"])
    got = latest_value(pod, m["series"], as_of)
    if got is None:
        return {"state": "unclear", "say": f"No data yet for {m['series']}."}
    now, day, src = got
    hit = {"<": now < v, "<=": now <= v, ">": now > v, ">=": now >= v}[m["op"]]
    if hit and day <= due:
        return {"state": "fired", "say": f"{m['series']} is {now:g} on {day:%-d %b %Y} [{src}], past your line of {v:g}."}
    if as_of > due:
        return {"state": "lapsed", "say": f"The line was not crossed by {due:%-d %b %Y}; {m['series']} last {now:g}."}
    return {"state": "holding", "say": f"{m['series']} is {now:g} on {day:%-d %b %Y} [{src}]; your line is {m['op']} {v:g} "
                                       f"by {due:%-d %b %Y}."}


STARTER_CALL = "your view in one or two sentences"


def is_starter(f: dict, th: dict) -> bool:
    """A New call file you haven't written yet: its placeholder must never show or score as a real 60% call."""
    import themes
    return (f.get("call") or "").strip().lower() == STARTER_CALL or themes.is_starter(th)


def starters(pod: Path = POD) -> list[str]:
    import themes
    out = []
    for p, th in themes.load(pod, starters=True):
        f = fields(p.read_text(encoding="utf-8", errors="replace"))
        if f["call"] and is_starter(f, th):
            out.append(p.name)
    return out


def calls(pod: Path = POD, as_of: dt.date | None = None) -> list[dict]:
    as_of = as_of or dt.date.today()
    import themes
    out = []
    for p, th in themes.load(pod):
        f = fields(p.read_text(encoding="utf-8", errors="replace"))
        if not f["call"] or is_starter(f, th):
            continue
        rs = []
        if th["indicators"]:
            try:
                import trackers
                series = trackers.load_all(pod, as_of)
            except Exception:
                series = {}
            for ind in th["indicators"]:
                s = ind["series"]
                pts = themes._macro(pod, s.split(":", 1)[1], as_of) if s.startswith("macro:") else series.get(s, [])
                rs.append(themes.reading(ind, pts, as_of))
        by = _date(f["by"])
        out.append({"stem": p.stem, "file": f"desk/themes/{p.name}", "title": th["title"] or p.stem, "call": f["call"],
                    "p": _prob(f["probability"]), "p_raw": f["probability"], "by": by,
                    "days": (by - as_of).days if by else None, "tickers": th["tickers"],
                    "way": sum(1 for r in rs if r["status"] == "your way"),
                    "against": sum(1 for r in rs if r["status"] == "against you"), "inds": len(rs),
                    "wrong": wrong_if(pod, f["wrong_if"], as_of), "wrong_raw": f["wrong_if"],
                    "outcome": f["outcome"].lower().split()[0] if f["outcome"] else ""})
    out.sort(key=lambda c: (c["outcome"] in ("right", "wrong"), c["wrong"]["state"] != "fired",
                            c["days"] if c["days"] is not None else 10 ** 6))
    return out


def brier(cs: list[dict]) -> tuple[float | None, int]:
    done = [c for c in cs if c["outcome"] in ("right", "wrong") and c["p"] is not None]
    if not done:
        return None, 0
    return sum((c["p"] - (1.0 if c["outcome"] == "right" else 0.0)) ** 2 for c in done) / len(done), len(done)


def _links(pod: Path, title: str) -> int:
    try:
        import connections
        res = connections.latest(pod)
        return len(connections.related(res, f"theme:{title}")) if res and "edges" in res else 0
    except Exception:
        return 0


STATE = {"fired": "<span class='pill crit'>Fired</span>", "holding": "<span class='pill good'>Holding</span>",
         "lapsed": "<span class='pill info'>Not crossed</span>", "unclear": "<span class='pill warn'>Can't check</span>",
         "none": "<span class='pill'>None yet</span>"}


def render(pod: Path = POD, as_of: dt.date | None = None) -> str:
    import theme
    as_of = as_of or dt.date.today()
    cs = calls(pod, as_of)
    head = theme.page_head("Your judgement", "Calls",
                           "Your big views about the market, each with how sure you are, when it settles and what would "
                           "prove it wrong. The research hangs off these. Every word here is yours.")
    btn = "<p><button class='run ghost' onclick=\"api('/api/calls/new',{}).then(after)\">New call</button> <button class='run ghost' onclick='openArticle()'>Drop an article</button></p>"
    st = starters(pod)
    if st:
        btn += (f"<p class='small muted'>Not written yet, so not shown or scored: {e(', '.join(st))}. Open it in "
                "Documents &gt; Themes and press Edit.</p>")
    if not cs:
        return (head + "<div class='empty'><span>No calls yet. A call lives in a theme file: add lines <code>Call:</code>, "
                "<code>Probability:</code>, <code>By:</code> and <code>Wrong if:</code> to a theme, or start a new one."
                "</span></div>" + btn)
    rows = []
    for c in cs:
        days = ("–" if c["days"] is None else f"{c['by']:%-d %b %Y}<div class='small muted'>"
                + (f"{c['days']} days left" if c["days"] >= 0 else f"{-c['days']} days past") + "</div>")
        ind = ("–" if not c["inds"] else f"{c['way']} of {c['inds']} your way"
               + (f"<div class='small crit'>{c['against']} against you</div>" if c["against"] else ""))
        out = ({"right": "<span class='pill good'>Right</span>", "wrong": "<span class='pill crit'>Wrong</span>"}
               .get(c["outcome"], "<span class='muted small'>Open</span>"))
        k = _links(pod, c["title"])
        rows.append(
            f"<tr class='callrow' onclick='goTheme({e(json.dumps(c['stem']), quote=True)})'>"
            f"<td><b>{e(c['title'])}</b><div class='callsay'>{e(c['call'])}</div>"
            + (f"<div class='small muted'>{e(', '.join(c['tickers'][:8]))}</div>" if c["tickers"] else "") + "</td>"
            f"<td class='num'>{e(c['p_raw'] or '–')}</td><td>{days}</td><td>{ind}</td>"
            f"<td>{STATE[c['wrong']['state']]}<div class='small muted'>{e(c['wrong']['say'])}</div></td>"
            f"<td class='num'>{k or '–'}</td><td>{out}</td></tr>")
    b, n = brier(cs)
    score = (f"<p class='small muted'>Settled calls: {n}. Brier score {b:.3f} (0 is perfect; always saying 50% scores "
             "0.25; lower is better).</p>" if n else
             "<p class='small muted'>When a call settles, add <code>Outcome: right</code> or <code>Outcome: wrong</code> "
             "to its theme file and it is scored here.</p>")
    return (head + "<div class='scroll'><table class='calls'><thead><tr><th>Call</th><th>Sure</th><th>Settles</th>"
            "<th>Leading indicators</th><th>Wrong if</th><th>Links</th><th>Outcome</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table></div>" + score + btn)


STARTER = """# A call (rename me)
Call: your view in one or two sentences
Probability: 60%
By: YYYY-MM-DD
Wrong if: series < value by YYYY-MM-DD
Question: what would have to be true?
Tickers:

## Indicators
- series | up | why this number would move first if you're right

## Notes
Your thinking, in your words. The pod never writes here.
"""


def new_call(pod: Path = POD) -> dict:
    import themes
    f = themes.folder(pod)
    f.mkdir(parents=True, exist_ok=True)
    n = 1
    while (f / f"call_{n}.md").exists():
        n += 1
    p = f / f"call_{n}.md"
    p.write_text(STARTER, encoding="utf-8")
    return {"ok": True, "message": f"Added desk/themes/{p.name}. Open it in Documents > Themes and press Edit to write "
                                   "your call.", "path": f"desk/themes/{p.name}"}


CSS = (".callrow{cursor:pointer}.callsay{margin:4px 0 2px;max-width:560px;line-height:1.45}"
       "table.calls td{vertical-align:top}")


def main(argv=None) -> int:
    for c in calls(POD):
        print(f"- {c['title']}: {c['call']} ({c['p_raw'] or '?'} by {c['by'] or '?'}) wrong-if {c['wrong']['state']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ---------- Morning: what moved your calls ----------

MOVED_DAYS = 3     # covers a weekend: Monday shows Friday onwards


def moved(pod: Path = POD, as_of: dt.date | None = None, days: int = MOVED_DAYS) -> list[dict]:
    """For each open call, what is new in the last few days: indicator prints (your way or against you), new filings
    and big moves on its companies, linked read-throughs, and whether its 'wrong if' line has fired. Calls with
    nothing new are left out."""
    as_of = as_of or dt.date.today()
    import evidence_log
    import themes
    by_stem = {p.stem: th for p, th in themes.load(pod)}
    out = []
    for c in calls(pod, as_of):
        if c["outcome"] in ("right", "wrong"):
            continue
        th = by_stem.get(c["stem"], {})
        try:
            items = evidence_log.stream(pod, c["tickers"], as_of, days=days, indicators=th.get("indicators", []))
        except Exception:
            items = []
        items = [x for x in items if x["date"] >= as_of - dt.timedelta(days=days)]
        if not items and c["wrong"]["state"] != "fired":
            continue
        way = sum(1 for x in items if x["tone"] == "your way")
        against = sum(1 for x in items if x["tone"] == "against you")
        out.append({"call": c, "items": items, "way": way, "against": against})
    out.sort(key=lambda m: (m["call"]["wrong"]["state"] != "fired", -m["against"], -len(m["items"])))
    return out


def moved_html(pod: Path = POD, as_of: dt.date | None = None, show: int = 4) -> str:
    """One quiet block on Morning: a line per call that had news, each item a click away. Empty when nothing moved."""
    ms = moved(pod, as_of)
    if not ms:
        return ""
    rows = []
    for m in ms[:show]:
        c = m["call"]
        tag = ("<span class='pill crit'>Wrong-if fired</span> " if c["wrong"]["state"] == "fired" else "")
        tone = (f"<span class='pill good'>{m['way']} your way</span> " if m["way"] else "") + (
            f"<span class='pill crit'>{m['against']} against you</span> " if m["against"] else "")
        bits = " · ".join(e(f"{x['kind']}: {x['text']}")[:140] for x in m["items"][:3])
        more = f" <span class='muted'>+{len(m['items']) - 3} more</span>" if len(m["items"]) > 3 else ""
        rows.append(f"<li><a class='mvcall' onclick='goTheme({e(json.dumps(c['stem']), quote=True)})'>{e(c['title'])}</a> "
                    f"{tag}{tone}<div class='small muted'>{bits}{more}</div></li>")
    extra = (f"<div class='small muted'>{len(ms) - show} more calls had news: see the Calls tab.</div>"
             if len(ms) > show else "")
    return (f"<section class='moved'><div class='kick'>What moved your calls · last {MOVED_DAYS} days</div>"
            f"<ul class='mvlist'>{''.join(rows)}</ul>{extra}</section>")


CSS += (".moved{margin:0 0 22px}.mvlist{list-style:none;padding:0;margin:8px 0 0}.mvlist li{padding:8px 0;"
        "border-bottom:1px solid var(--line)}.mvcall{font-weight:600;cursor:pointer;color:var(--ink)}"
        ".mvcall:hover{color:var(--accent)}")
