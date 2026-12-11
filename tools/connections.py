"""Connections engine: links between your themes, the companies you follow and the ideas they depend on. No AI.

Why (Zain, 2026-12-08): SemiAnalysis and Citrini stay ahead by seeing links other people miss: one chain followed
end to end, and a theme followed out to its second-order losers. The pod already holds the raw material: your
supply-chain map, your theme files, your rules sheets and every company's filings and calls.

What it builds: a map of THINGS (companies, themes, concepts such as HBM, CoWoS or power) joined by LINKS. Each
link says where it came from:
    your belief   written by you: a line on your supply-chain map, a ticker or indicator in a theme file
    reported      found in a filing or call in names/<T>/raw/, with the exact sentence and its date
Nothing here is inferred by AI. The pod only joins links that already exist.

Five ways it finds something worth a look:
    1. hidden bridge      a theme links to a company or concept, which links to a company NOT in the theme
                          (Swanson's method: two literatures that never cite each other, joined by a middle term)
    2. shared weak point  two of your positions or themes depend on the same concept or bottleneck, so if one
                          is wrong the other may be too; flagged loudest when one is a long and the other a short
    3. spreading          a concept that 3 or more companies mention in their newest filings or calls but at most
                          one mentioned in the 100 days before: how a new theme shows up before it has a name
    4. who loses          peers on your map of a theme's companies that are not in the theme: candidates for
                          "who loses to the winners?" (house rule 11), to look at, never a call
    5. not moved yet      two companies linked on your map where one moved 8% or more over 5 trading days and the
                          other moved under 2%: a prompt to look, never a trade

Guardrails:
    - hubs count less: a company linked to more than 40% of the other companies (NVDA, TSMC; judged once 12+
      companies are on the map) or a word used by more than 75% of them ("AI") is left out
      of bridges, or every chain would run through it
    - mentions go stale: a "reported" link only counts from mentions in the last 365 days, and spreading only
      compares the last 100 days with the 100 before
    - point in time: only raw folders dated on or before as_of are read
    - your map stays yours: the engine never writes desk/supply_chain_map.md or your theme files; suggested links
      go to the map coach as questions

Usage:
    python3 tools/connections.py build [--as-of DATE]   # save data/connections/links_DATE.json
    python3 tools/connections.py show                   # print the latest findings
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape
HUB_SHARE = 0.4
HUB_MIN_GRAPH = 12      # companies: in a small map everyone looks linked to everyone, so judge company hubs at 12+
WORD_HUB_SHARE = 0.75   # a word nearly every company uses links nothing
HUB_MIN_COMPANIES = 5   # words: judge a word a hub once 5+ companies are on the map
STALE_DAYS = 365
SPREAD_WINDOW = 100
SPREAD_MIN = 3
MOVE_BIG, MOVE_SMALL, MOVE_DAYS = 8.0, 2.0, 5
TEXT_KINDS = ("TRANSCRIPT", "10Q", "10K", "8K", "EX99", "PR", "PRESS", "S1", "424B", "20F", "6K")


# ---------- the things and links ----------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def concepts(pod: Path) -> list[str]:
    """Words worth tracking: your map's bottlenecks, every sector pack's KPI terms, each name's kpi_terms.txt."""
    out: dict[str, str] = {}
    try:
        import supply_map
        for n in supply_map.load(pod)["nodes"].values():
            for b in n.bottlenecks:
                out.setdefault(_norm(b), b)
    except Exception:
        pass
    try:
        import sector_pack
        for name in sector_pack.available(pod):
            for k in sector_pack.load(name, pod).get("kpi_terms", []):
                out.setdefault(_norm(k), k)
    except Exception:
        pass
    for p in (pod / "names").glob("*/kpi_terms.txt") if (pod / "names").exists() else []:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and not line.startswith("#"):
                out.setdefault(_norm(line), line.strip())
    return [v for k, v in sorted(out.items()) if len(k) >= 2]


def _exact(term: str) -> bool:
    """Short capital-letter terms (HBM, CPO) match case-sensitively, so 'hbm' in a URL doesn't count."""
    return term.isupper() and len(term) <= 5


def _term_re(term: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", 0 if _exact(term) else re.I)


# A word used in its accounting sense says nothing about the business link it stands for elsewhere: ANT's "allocation"
# of purchase price or tax is not GOOG's allocation of compute. Sentences with these phrases don't count as a mention.
ACCOUNTING = re.compile(
    r"\b(?:income tax|tax(?:es|able)?\b|deferred|valuation allowance|purchase price|goodwill|intangible|fair value|"
    r"amorti[sz]|depreciat|stock-based|share-based|compensation expense|lease liabilit|right-of-use|"
    r"accounting (?:policy|policies|standard)|ASC \d|ASU \d|GAAP|forward-looking statements?|safe harbor|"
    r"in accordance with|carrying (?:amount|value)|impairment|allowance for|transaction price|"
    r"performance obligation)", re.I)
MAX_TRIES = 6   # matches looked at per file before giving up on a term


def business_sense(sentence: str) -> bool:
    return not ACCOUNTING.search(sentence)


def _sentence(text: str, start: int, end: int) -> str:
    a = max(0, text.rfind(". ", 0, start) + 2)
    b = text.find(". ", end)
    return text[a: (b + 1 if b > 0 else end + 160)][:300]


def _file_hits(f: Path, pats: list) -> list[list[str]]:
    """[[term, sentence]] for each term the file uses in its business sense (first such use only)."""
    import rawtext
    try:
        text = rawtext.normalise(rawtext.read_text(f))
    except Exception:
        return []
    low = text.lower()
    hits = []
    for term, pat, needle, exact in pats:
        # fast first pass: a plain substring check skips the regex for terms the file never mentions
        # (Zain's real filings are megabytes long; a case-blind regex per term per file hung the build)
        if needle not in (text if exact else low):
            continue
        for i, m in enumerate(pat.finditer(text)):
            if i >= MAX_TRIES:
                break
            sent = _sentence(text, m.start(), m.end())
            if business_sense(sent):
                hits.append([term, sent])
                break
    return hits


def mentions(pod: Path, terms: list[str], as_of: dt.date) -> dict[str, dict[str, list[tuple[dt.date, str, str]]]]:
    """ticker -> term -> [(date, file, sentence)] from text filings and calls in raw/, newest first."""
    import memo_cache
    pats = [(t, _term_re(t), t if _exact(t) else t.lower(), _exact(t)) for t in terms]
    out: dict[str, dict[str, list]] = {}
    for nd in sorted((pod / "names").glob("*")) if (pod / "names").exists() else []:
        raw = nd / "raw"
        if not raw.exists():
            continue
        for folder in sorted(raw.iterdir(), reverse=True):
            try:
                day = dt.date.fromisoformat(folder.name)
            except ValueError:
                continue
            if day > as_of or (as_of - day).days > STALE_DAYS:
                continue
            for f in sorted(folder.iterdir()):
                if not f.is_file() or not any(k in f.name.upper().replace("-", "") for k in TEXT_KINDS):
                    continue
                # raw files never change, so each file's hits are kept (runs/cache/) until the file or the list of
                # terms changes: the daily build re-read every filing (about 4 s on a real pod) to find the same hits
                hits = memo_cache.disk_cached(pod, ("mentions", str(f)), (memo_cache.signature([f]), tuple(terms)),
                                              lambda f=f: _file_hits(f, pats))
                for term, sent in hits:
                    out.setdefault(nd.name.upper(), {}).setdefault(term, []).append((day, f"{folder.name}/{f.name}", sent))
    return out


def _status(pod: Path, t: str) -> str:
    p = pod / "names" / t / "rules_sheet.md"
    if not p.exists():
        return ""
    m = re.search(r"(?im)^\|\s*Status\s*\|\s*([A-Za-z]+)", p.read_text(encoding="utf-8", errors="replace"))
    return m.group(1).capitalize() if m else ""


def graph(pod: Path, as_of: dt.date) -> dict:
    """{edges: [(a, b, kind, source, detail)], themes: {title: [tickers]}, mentions, status}."""
    edges: list[tuple[str, str, str, str, str]] = []
    th: dict[str, dict] = {}
    try:
        import themes
        for path, t in themes.load(pod):
            title = t.get("title") or path.stem
            th[title] = {"tickers": t.get("tickers", []), "indicators": [i["series"] for i in t.get("indicators", [])],
                         "file": f"desk/themes/{path.name}", "stem": path.stem}
            for tk in t.get("tickers", []):
                edges.append((f"theme:{title}", tk, "your belief", f"desk/themes/{path.name}", "in your theme"))
    except Exception:
        pass
    smap = {"nodes": {}}
    try:
        import supply_map
        smap = supply_map.load(pod)
        for t, n in smap["nodes"].items():
            for k in supply_map.LIST_FIELDS:
                for o in getattr(n, k):
                    edges.append((t, o, "your belief", supply_map.MAP, supply_map.WORD[k]))
            for b in n.bottlenecks:
                edges.append((t, f"concept:{b}", "your belief", supply_map.MAP, "shared bottleneck"))
    except Exception:
        pass
    terms = concepts(pod)
    ment = mentions(pod, terms, as_of)
    for t, by in ment.items():
        for term, hits in by.items():
            d, f, sent = hits[0]
            edges.append((t, f"concept:{term}", "reported", f"names/{t}/raw/{f}", sent))
    names = sorted(d.name.upper() for d in (pod / "names").glob("*") if d.is_dir()) if (pod / "names").exists() else []
    return {"edges": edges, "themes": th, "mentions": ment, "names": names, "map": smap,
            "status": {t: _status(pod, t) for t in names}, "history": {t: _history(pod, t) for t in names}}


def _history(pod: Path, t: str) -> dt.date | None:
    """The oldest dated text filing on file (by the filing's own date in its name, else the raw folder date)."""
    best = None
    for f in (pod / "names" / t / "raw").glob("*/*"):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", f.name) or re.match(r"(\d{4}-\d{2}-\d{2})$", f.parent.name)
        try:
            d = dt.date.fromisoformat(m.group(1)) if m else None
        except ValueError:
            d = None
        if d and (best is None or d < best):
            best = d
    return best


def _neighbours(edges) -> dict[str, set]:
    nb: dict[str, set] = {}
    for a, b, *_ in edges:
        nb.setdefault(a, set()).add(b)
        nb.setdefault(b, set()).add(a)
    return nb


def hubs(edges) -> set:
    """Things linked to so much that a path through them says little. Judged against things of the other kind:
    a word is a hub when more than WORD_HUB_SHARE of the companies use it ("AI"); a company is a hub when it is linked
    to more than HUB_SHARE of the other companies (NVDA, TSMC). Counting a company's words made 7 of 8 names
    hubs, because every long filing uses many tracked words."""
    nb = _neighbours(edges)
    comp = {k for k in nb if not k.startswith(("concept:", "theme:"))}
    out = set()
    if len(comp) >= HUB_MIN_COMPANIES:
        for k, v in nb.items():
            if k.startswith("concept:"):
                if len(v & comp) / len(comp) > WORD_HUB_SHARE and len(v & comp) >= 5:
                    out.add(k)
            elif k in comp and len(comp) >= HUB_MIN_GRAPH:
                if len(v & comp) / (len(comp) - 1) > HUB_SHARE and len(v & comp) >= 4:
                    out.add(k)
    return out


def _edge_detail(edges, a, b) -> tuple[str, str, str]:
    for x, y, kind, src, det in edges:
        if {x, y} == {a, b}:
            return kind, src, det
    return "", "", ""


# ---------- the five finders ----------

def bridges(g: dict) -> list[dict]:
    edges, hub = g["edges"], hubs(g["edges"])
    nb = _neighbours(edges)
    out = []
    for title, x in g["themes"].items():
        mine = set(x["tickers"])
        for mid in sorted(set().union(*[nb.get(t, set()) for t in mine]) if mine else set()):
            if mid in mine or mid in hub or mid.startswith("theme:"):
                continue
            for far in sorted(nb.get(mid, set())):
                if far in mine or far in hub or far.startswith(("theme:", "concept:")) or far == mid:
                    continue
                if not mid.startswith("concept:") and far not in g["names"]:
                    continue
                near = sorted(t for t in mine if mid in nb.get(t, set()))[0]
                k1, s1, d1 = _edge_detail(edges, near, mid)
                k2, s2, d2 = _edge_detail(edges, mid, far)
                out.append({"kind": "hidden bridge", "title": f"{far} may matter to your theme \"{title}\"",
                            "path": [f"theme:{title}", near, mid, far],
                            "steps": [f"Your theme \"{title}\" includes {near} ({x['file']}).",
                                      f"{near} links to {_name(mid)} ({k1}: {d1[:140]}) [{s1}].",
                                      f"{_name(mid)} links to {far} ({k2}: {d2[:140]}) [{s2}].",
                                      f"{far} is not in the theme. Weakest link: two links in a row can be a "
                                      "coincidence of words; read both sources before adding it."],
                            "sources": [s1, s2]})
    return _dedupe(out, key=lambda x: (x["path"][0], x["path"][-1]))


def _name(node: str) -> str:
    return node.split(":", 1)[1] if node.startswith(("concept:", "theme:")) else node


def shared_weak_points(g: dict) -> list[dict]:
    edges, hub = g["edges"], hubs(g["edges"])
    nb = _neighbours(edges)
    st = g["status"]
    active = [t for t in g["names"] if st.get(t) in ("Long", "Short", "Watch")]
    out = []
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            common = sorted(c for c in nb.get(a, set()) & nb.get(b, set()) if c.startswith("concept:") and c not in hub)
            if not common:
                continue
            opposite = {st.get(a), st.get(b)} == {"Long", "Short"}
            c = common[0]
            ka, sa, da = _edge_detail(edges, a, c)
            kb, sb, db = _edge_detail(edges, b, c)
            out.append({"kind": "shared weak point", "loud": opposite,
                        "title": (f"Your {st.get(a).lower()} {a} and {st.get(b).lower()} {b} both depend on "
                                  f"{_name(c)}"),
                        "path": [a, c, b],
                        "steps": [f"{a} links to {_name(c)} ({ka}: {da[:140]}) [{sa}].",
                                  f"{b} links to {_name(c)} ({kb}: {db[:140]}) [{sb}].",
                                  ("One is a long and the other a short, so a surprise in " + _name(c) + " could "
                                   "help one and hurt the other, or the two calls may quietly disagree."
                                   if opposite else "If your view of " + _name(c) + " is wrong, both may be wrong "
                                   "together."),
                                  "Weakest link: sharing a word is not the same as depending on it equally; the "
                                  "size of each company's exposure is not measured here."],
                        "sources": [sa, sb]})
    out.sort(key=lambda x: not x["loud"])
    return out


def spreading(g: dict, as_of: dt.date) -> list[dict]:
    out = []
    cut = as_of - dt.timedelta(days=SPREAD_WINDOW)
    old = cut - dt.timedelta(days=SPREAD_WINDOW)
    by_term: dict[str, dict[str, list]] = {}
    for t, terms in g["mentions"].items():
        for term, hits in terms.items():
            by_term.setdefault(term, {})[t] = hits
    hist = g.get("history", {})
    # "new" only means something for companies whose filings reach back before the window: a pod seeded last week
    # has no "before", so every word would look new
    with_past = {t for t, d in hist.items() if d and d <= old}
    for term, who in sorted(by_term.items()):
        now = {t for t, h in who.items() if t in with_past and any(d > cut for d, _, _ in h)}
        before = {t for t, h in who.items() if any(old < d <= cut for d, _, _ in h)}
        if len(now) >= SPREAD_MIN and len(before) <= 1:
            ex = [(t, [h for h in who[t] if h[0] > cut][0]) for t in sorted(now)][:3]
            out.append({"kind": "spreading", "title": f"\"{term}\" is new in {len(now)} companies' filings or calls",
                        "path": [f"concept:{term}"] + sorted(now),
                        "steps": [f"In the last {SPREAD_WINDOW} days {len(now)} companies mention \"{term}\": "
                                  f"{', '.join(sorted(now))}.",
                                  f"In the {SPREAD_WINDOW} days before, {len(before)} did.",
                                  "First mentions: " + " | ".join(f"{t}: \"{h[2][:120]}\" [{h[1]}]" for t, h in ex),
                                  "Weakest link: a word can spread because of boilerplate or one news event; read "
                                  "how each company uses it."],
                        "sources": [f"names/{t}/raw/{h[1]}" for t, h in ex]})
    return out


def who_loses(g: dict) -> list[dict]:
    m = g["map"].get("nodes", {})
    out = []
    for title, x in g["themes"].items():
        mine = set(x["tickers"])
        for t in sorted(mine):
            n = m.get(t)
            for p in sorted(getattr(n, "peers", []) if n else []):
                if p not in mine:
                    out.append({"kind": "who loses", "title": f"{p} competes with {t}, in your theme \"{title}\"",
                                "path": [f"theme:{title}", t, p],
                                "steps": [f"Your theme \"{title}\" includes {t}.",
                                          f"Your supply-chain map lists {p} as a peer or competitor of {t}.",
                                          f"If {t} wins share, {p} may be the one losing it (house rule 11: shorts "
                                          "are first-class). This is a name to look at, never a call.",
                                          "Weakest link: competitors can both win in a growing market."],
                                "sources": ["desk/supply_chain_map.md", x["file"]]})
    return _dedupe(out, key=lambda x: x["path"][-1])


def _ret(pod: Path, t: str, as_of: dt.date, days: int) -> float | None:
    p = pod / "data" / "prices" / f"{t}.csv"
    if not p.exists():
        return None
    px = []
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                d, c = dt.date.fromisoformat(r["date"][:10]), float(r["close"])
            except (KeyError, ValueError, TypeError):
                continue
            if d <= as_of:
                px.append((d, c))
    px.sort()
    if len(px) <= days or not px[-days - 1][1]:
        return None
    return (px[-1][1] / px[-days - 1][1] - 1) * 100


def not_moved(pod: Path, g: dict, as_of: dt.date) -> list[dict]:
    out, seen = [], set()
    for a, b, kind, src, det in g["edges"]:
        if a.startswith(("theme:", "concept:")) or b.startswith(("theme:", "concept:")) or kind != "your belief":
            continue
        ra, rb = _ret(pod, a, as_of, MOVE_DAYS), _ret(pod, b, as_of, MOVE_DAYS)
        if ra is None or rb is None:
            continue
        for x, rx, y, ry in ((a, ra, b, rb), (b, rb, a, ra)):
            if abs(rx) >= MOVE_BIG and abs(ry) < MOVE_SMALL and (x, y) not in seen:
                seen.add((x, y))
                out.append({"kind": "not moved yet", "title": f"{x} moved {rx:+.1f}% in {MOVE_DAYS} days; {y} "
                            f"({det} on your map) moved {ry:+.1f}%", "path": [x, y],
                            "steps": [f"{x} moved {rx:+.1f}% over the last {MOVE_DAYS} trading days [src: data/prices/{x}.csv].",
                                      f"{y}, linked as {det} on your supply-chain map, moved {ry:+.1f}% [src: data/prices/{y}.csv].",
                                      "Research on linked companies (Ali and Hirshleifer, NBER) found linked stocks' "
                                      "moves often follow each other with a lag. This is a prompt to look at why.",
                                      f"Weakest link: {x} may have moved for a reason that has nothing to do with {y}."],
                            "sources": [f"data/prices/{x}.csv", f"data/prices/{y}.csv"]})
    return out


def _dedupe(items: list[dict], key) -> list[dict]:
    seen, out = set(), []
    for x in items:
        k = key(x)
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def theme_links(g: dict) -> list[tuple]:
    """Theme to theme: two of your themes are linked when they share a company, an indicator, or a bottleneck/idea
    that a company in each depends on. Each link says which."""
    nb = _neighbours(g["edges"])
    hub = hubs(g["edges"])
    out = []
    items = sorted(g["themes"].items())
    for i, (ta, xa) in enumerate(items):
        for tb, xb in items[i + 1:]:
            why = []
            both = sorted(set(xa["tickers"]) & set(xb["tickers"]))
            if both:
                why.append("both include " + ", ".join(both))
            inds = sorted(set(xa["indicators"]) & set(xb["indicators"]))
            if inds:
                why.append("both watch " + ", ".join(inds))
            ca = {c for t in xa["tickers"] for c in nb.get(t, set()) if c.startswith("concept:") and c not in hub}
            cb = {c for t in xb["tickers"] for c in nb.get(t, set()) if c.startswith("concept:") and c not in hub}
            shared = sorted(_name(c) for c in ca & cb)
            if shared:
                why.append("companies in each depend on " + ", ".join(shared[:4]))
            if why:
                out.append((f"theme:{ta}", f"theme:{tb}", "linked themes", f"{xa['file']} + {xb['file']}",
                            "; ".join(why)))
    return out


ORDER = {"shared weak point": 0, "hidden bridge": 1, "spreading": 2, "not moved yet": 3, "who loses": 4}


def build(pod: Path = POD, as_of: dt.date | None = None) -> dict:
    as_of = as_of or dt.date.today()
    g = graph(pod, as_of)
    found = (shared_weak_points(g) + bridges(g) + spreading(g, as_of) + not_moved(pod, g, as_of) + who_loses(g))
    found.sort(key=lambda x: (not x.get("loud"), ORDER.get(x["kind"], 9)))
    edges = g["edges"] + theme_links(g)
    res = {"as_of": as_of.isoformat(), "links": len(edges), "found": found,
           "hubs": sorted(hubs(g["edges"])), "edges": [[a, b, k, src, det[:240]] for a, b, k, src, det in edges],
           "themes": {t: x["stem"] for t, x in g["themes"].items()}, "names": g["names"]}
    d = pod / "data" / "connections"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"links_{as_of.isoformat()}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def latest(pod: Path) -> dict | None:
    d = pod / "data" / "connections"
    ps = sorted(d.glob("links_*.json")) if d.exists() else []
    return json.loads(ps[-1].read_text(encoding="utf-8")) if ps else None


def markdown(res: dict, limit: int = 40) -> str:
    lines = [f"# Connections {res['as_of']}", "",
             f"{res['links']} links on the map (your beliefs plus mentions found in filings and calls). Prompts to "
             "look, never calls. Hubs left out of bridges: " + (", ".join(res["hubs"]) or "none") + ".", ""]
    for x in res["found"][:limit]:
        lines += [f"## {x['kind'].capitalize()}: {x['title']}", "", "Reasoning:"]
        lines += [f"{i}. {s}" for i, s in enumerate(x["steps"], 1)] + [""]
    return "\n".join(lines) + "\n"


def passes(x: dict) -> bool:
    """Good enough for Morning (the rest stay in the links drawer and the helpers' bundles):
    a long and a short sharing a weak point, both found in filings; a word spreading against a real history;
    a linked company that hasn't moved yet; a bridge with at least one link that is your own belief."""
    k = x.get("kind")
    if k == "shared weak point":
        return bool(x.get("loud")) and all("/raw/" in s for s in x.get("sources", []))
    if k == "hidden bridge":
        return any("supply_chain_map" in s or "desk/themes" in s for s in x.get("sources", []))
    return k in ("spreading", "not moved yet")


def cards_html(pod: Path, limit: int = 2) -> str:
    """Up to `limit` link cards for Morning's Overnight strip: only findings that pass, shared weak points first."""
    res = latest(pod)
    if not res or not res.get("found"):
        return ""
    out = []
    for x in [f for f in res["found"] if passes(f)][:limit]:
        steps = "".join(f"<li>{e(s)}</li>" for s in x["steps"])
        out.append(f"<div class='ovcard link{' loud' if x.get('loud') else ''}'><div class='kick'>New link · "
                   f"{e(x['kind'])}</div><p class='ovsaid'><b>{e(x['title'])}</b></p>"
                   f"<div class='small muted'>{e(' → '.join(_name(p) for p in x['path']))}</div>"
                   f"<details class='why'><summary class='small'>Why this link?</summary><ol>{steps}</ol></details>"
                   "<div class='small muted'>A prompt to look, never a call</div></div>")
    return "".join(out)


# ---------- linked-to lines and the link drawer (click through, no new panels) ----------

def node_of(kind: str, key: str) -> str:
    return f"{kind}:{key}" if kind in ("theme", "concept") else key.upper()


def related(res: dict, node: str) -> list[dict]:
    """Everything one step from a node: [{node, label, kind, source, detail}], your beliefs first."""
    out, seen = [], set()
    for a, b, kind, src, det in res.get("edges", []):
        if node not in (a, b):
            continue
        other = b if a == node else a
        if other in seen:
            continue
        seen.add(other)
        out.append({"node": other, "label": _name(other), "kind": kind, "source": src, "detail": det})
    order = {"linked themes": 0, "your belief": 1, "reported": 2}
    out.sort(key=lambda x: (order.get(x["kind"], 3), not x["node"].startswith("theme:"), x["label"].lower()))
    return out


def _js(s: str) -> str:
    return e(json.dumps(s), quote=True)


def chip(res: dict, x: dict) -> str:
    n = x["node"]
    tip = e(f"{x['kind']}: {x['detail'][:200]} [{x['source']}]", quote=True)
    if n.startswith("theme:"):
        stem = res.get("themes", {}).get(_name(n), "")
        return f"<a class='lchip th' title='{tip}' onclick='goTheme({_js(stem)})'>{e(_name(n))}</a>"
    if n.startswith("concept:"):
        return f"<a class='lchip co' title='{tip}' onclick='openLinks({_js(n)})'>{e(_name(n))}</a>"
    if n in res.get("names", []):
        return f"<a class='lchip' title='{tip}' href='#name-{e(n)}'>{e(n)}</a>"
    return f"<a class='lchip out' title='{tip}' onclick='openLinks({_js(n)})'>{e(n)}</a>"


def linked_line(pod: Path, node: str, show: int = 8) -> str:
    """One quiet line under a page's head: what this links to, each a click-through. Plus one line for any finding
    worth a look that runs through it."""
    res = latest(pod)
    if not res or "edges" not in res:
        return ""
    rel = [x for x in related(res, node) if not (node.startswith("theme:") and x["kind"] == "your belief"
                                                  and not x["node"].startswith("theme:"))]
    finds = [f for f in res.get("found", []) if node in f["path"]]
    if not rel and not finds:
        return ""
    chips = " ".join(chip(res, x) for x in rel[:show])
    more = (f" <a class='lchip more' onclick='openLinks({_js(node)})'>all {len(rel)}</a>" if len(rel) > show else
            (f" <a class='lchip more' onclick='openLinks({_js(node)})'>why linked</a>" if rel else ""))
    line = f"<div class='linked small'><b>Linked to</b> {chips}{more}</div>" if rel else ""
    if finds:
        f = finds[0]
        line += (f"<div class='linked small'><b>Worth a look</b> <a class='lfind{' loud' if f.get('loud') else ''}' "
                 f"onclick='openLinks({_js(node)})'>{e(f['title'])}</a>"
                 + (f" <span class='muted'>+{len(finds) - 1} more</span>" if len(finds) > 1 else "") + "</div>")
    return line


def _detail_src(x: dict) -> str:
    """The sentence, with its source as a link on the sentence itself when it comes from a raw file."""
    det, src = e(x["detail"][:240]), x.get("source") or ""
    if "/raw/" in src:
        return f"<span class='small'>&quot;{det}&quot; [src: {e(src)}]</span>"
    return f"<span class='small'>{det}</span> <span class='small muted'>({e(src.rsplit('/', 1)[-1] or 'your files')})</span>"


def links_html(pod: Path, node: str) -> str:
    """The drawer behind every chip: each link with its sentence and source, then the findings through it."""
    res = latest(pod)
    if not res:
        return "<p class='small muted'>No links yet: they build in the daily run.</p>"
    rel = related(res, node)
    finds = [f for f in res.get("found", []) if node in f["path"]]
    kinds = {"linked themes": "Your themes that connect", "your belief": "From your map and themes",
             "reported": "Said in filings and calls"}
    out = [f"<p class='small muted'>Every link from {e(_name(node))}, with where it comes from. "
           "Prompts to look, never calls.</p>"]
    for k, title in kinds.items():
        rows = [x for x in rel if x["kind"] == k]
        if rows:
            out.append(f"<div class='kick' style='margin:14px 0 6px'>{e(title)}</div><ul class='llist'>"
                       + "".join(f"<li>{chip(res, x)} {_detail_src(x)}</li>" for x in rows) + "</ul>")
    for f in finds[:6]:
        out.append(f"<div class='kick' style='margin:14px 0 6px'>Worth a look · {e(f['kind'])}</div>"
                   f"<p><b>{e(f['title'])}</b></p><ol class='small'>"
                   + "".join(f"<li>{e(x)}</li>" for x in f["steps"]) + "</ol>")
    if len(out) == 1:
        out.append("<p class='small muted'>Nothing links here yet.</p>")
    return "".join(out)


def api_links(pod: Path, node: str) -> dict:
    node = (node or "").strip()
    if not node or len(node) > 200:
        return {"ok": False, "message": "Nothing to show."}
    return {"ok": True, "title": _name(node), "html": links_html(pod, node)}


JS = r"""
/* ---------- links between themes, companies and ideas (tools/connections.py) ---------- */
function openLinks(n){ api('/api/links',{node:n}).then(function(j){ if(!j.ok){toast(j.message);return;}
  drawer("<div class='head'><h2>Linked: "+esc(j.title)+"</h2><button class='run ghost' onclick='closeDrawer()' "+
  "aria-label='Close'>&#x2715; Close</button></div>"+j.html); }); }
function goTheme(stem){ if(drawerOpen()) closeDrawerClean(); location.hash='#docs';
  setTimeout(function(){ if(window.pickDoc) pickDoc('themes');
    setTimeout(function(){ var el=document.getElementById('theme-'+stem); if(el){ el.scrollIntoView({behavior:'smooth',block:'start'});
      el.classList.add('flash'); setTimeout(function(){el.classList.remove('flash');},1200);} },120); },60); }
"""

CSS = (".linked{margin:8px 0 0;line-height:2}.lchip{display:inline-block;padding:1px 9px;margin:0 4px 0 0;border:1px solid "
       "var(--line);border-radius:999px;cursor:pointer;text-decoration:none;color:inherit;font-size:12px}"
       ".lchip:hover{border-color:var(--accent)}.lchip.th{background:rgba(0,0,0,.03)}.lchip.co{font-style:italic}"
       ".lchip.out{border-style:dashed}.lchip.more{border:none;color:var(--accent)}.lfind{cursor:pointer;color:var(--accent)}"
       ".lfind.loud{color:var(--red,#b4423a)}.llist{list-style:none;padding:0;margin:0}.llist li{margin:0 0 8px}"
       ".sec.flash{outline:2px solid var(--accent);outline-offset:4px;transition:outline-color .6s}")


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    as_of = dt.date.fromisoformat(args[args.index("--as-of") + 1]) if "--as-of" in args else None
    if args and args[0] == "build":
        res = build(POD, as_of)
        print(f"Connections: {res['links']} links, {len(res['found'])} worth a look "
              f"(data/connections/links_{res['as_of']}.json)")
        return 0
    if args and args[0] == "show":
        res = latest(POD)
        print(markdown(res) if res else "Nothing yet: run `python3 tools/connections.py build`.")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
