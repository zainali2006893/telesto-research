"""Theme pieces: the theme writer's research notes and their charts, on the Ideas tab. Plain Python, no AI.

The theme writer (A17) answers a question about a theme, a bottleneck or a macro shift, the way the house
playbook says good research works: the mechanism first, the map, who wins and who loses, what the prices
already assume, the evidence against and what would change the view. It may also ask for up to four charts,
one line each, built only from series the pod already has:

    Chart: TSMC monthly sales vs NVIDIA | tracker:twrev:2330:yoy_pct | price:NVDA | Why: TSMC books the chips first

This file draws those charts (evidence.load_series + evidence.chart_svg, so nothing on a chart is made up by
the AI), lists the series the writer may use (in its bundle), checks a piece's shape, names saved pieces,
and keeps Zain's Look closer / Pass / Later choice in data/ideas/theme_state.json.

    python tools/theme_pieces.py series        # what the writer may chart
    python tools/theme_pieces.py list          # pieces and their status
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import evidence  # noqa: E402

POD = Path(__file__).resolve().parent.parent
e = html.escape

SECTIONS = ("The shift", "Consensus view", "The map", "Order of effects", "Who wins and who loses", "Basket",
            "What's priced", "Catalysts", "Evidence against", "What would change it", "Data to pull next", "Charts")
REASONED = ("The shift", "The map", "Who wins and who loses", "Basket", "What's priced")
BASKET_MIN, BASKET_MAX = 4, 12
TAG = re.compile(r"\s*\[[a-z]+:[^\]]*\]")   # source tags, left out of the one-line preview
SCENARIOS = ("Fast", "Slow", "Fails")
SHORT_ROLES = ("loser", "short")
MAX_CHARTS = 4
MAX_SERIES_PER_CHART = 3
CHART_MONTHS = 36           # the last three years: enough for a cycle, short enough to read
STATUSES = {"new": "New", "look": "Looking closer", "pass": "Passed", "later": "Later"}
REF = re.compile(r"^(?:price:[A-Za-z0-9.\-]+|tracker:\S+|macro:[A-Za-z0-9_]+|metric:[A-Za-z0-9.\-]+:.+|"
                 r"ledger:(?:capex_yoy|revenue_yoy))$")


def folder(pod: Path) -> Path:
    return pod / "desk" / "ideas" / "themes"


def state_path(pod: Path) -> Path:
    return pod / "data" / "ideas" / "theme_state.json"   # outside desk/ideas: the writer can't touch your choices


# ---------- what the writer may chart ----------

def available(pod: Path, as_of: dt.date | None = None) -> dict[str, str]:
    """ref -> short label, for every series that has at least two months of data on file."""
    as_of = as_of or dt.date.today()
    out: dict[str, str] = {}
    for d in (pod / "data" / "prices", pod / "data" / "universe" / "prices"):
        for p in sorted(d.glob("*.csv")) if d.exists() else []:
            t = p.stem.upper()
            if evidence.LICENSED.search(t) or f"price:{t}" in out:
                continue
            if len(evidence.monthly(evidence.load_series(pod, f"price:{t}", as_of))) >= 2:
                out[f"price:{t}"] = f"{t} share price"
    try:
        import trackers
        for s, pts in sorted(trackers.load_all(pod, as_of).items()):
            if len(evidence.monthly([(x[0], x[1]) for x in pts])) >= 2 and not evidence.LICENSED.search(s):
                unit = pts[-1][2] if pts and len(pts[-1]) > 2 else ""
                out[f"tracker:{s}"] = f"tracker {s}" + (f" ({unit})" if unit else "")
    except Exception:
        pass
    mdir = pod / "data" / "macro"
    for p in sorted(mdir.glob("*.csv")) if mdir.exists() else []:
        if len(evidence.monthly(evidence.load_series(pod, f"macro:{p.stem}", as_of))) >= 2:
            out[f"macro:{p.stem.upper()}"] = f"FRED {p.stem.upper()}"
    for p in sorted((pod / "names").glob("*/metrics.csv")) if (pod / "names").exists() else []:
        t = p.parent.name.upper()
        try:
            import baskets
            hist = baskets._history(pod, t, as_of)
        except Exception:
            hist = {}
        for name, pts in sorted(hist.items()):
            if len(evidence.monthly(pts)) >= 2 and not evidence.LICENSED.search(name):
                out[f"metric:{t}:{name}"] = f"{t} {name} (from its filings)"
    for key in ("capex_yoy", "revenue_yoy"):
        try:
            if len(evidence.monthly(evidence.load_series(pod, f"ledger:{key}", as_of))) >= 2:
                out[f"ledger:{key}"] = {"capex_yoy": "big buyers' capex, % vs a year ago",
                                        "revenue_yoy": "suppliers' revenue, % vs a year ago"}[key]
        except Exception:
            pass
    return out


def series_markdown(pod: Path, as_of: dt.date | None = None) -> str:
    """The list that goes in the writer's bundle. Prices go on one line each group, to stay short."""
    av = available(pod, as_of)
    prices = sorted(r[6:] for r in av if r.startswith("price:"))
    lines = ["# Series you may chart", "",
             "Use these refs exactly in `Chart:` lines. Anything not listed has no data on file and the check will",
             "refuse it. Prices are daily closes; everything is reduced to one value per month.", ""]
    if prices:
        lines += ["## Share prices (price:TICKER)", "", ", ".join(prices), ""]
    for head, pre in (("Trackers (free alternative data)", "tracker:"), ("Macro (FRED)", "macro:"),
                      ("Company numbers from filings", "metric:"), ("Capex ledger", "ledger:")):
        refs = [(r, lab) for r, lab in av.items() if r.startswith(pre)]
        if refs:
            lines += [f"## {head}", ""] + [f"- {r} | {lab}" for r, lab in refs[:150]] + [""]
    if len(lines) <= 5:
        lines += ["Nothing on file yet: write `Chart: none` under ## Charts and say which data would help."]
    return "\n".join(lines)


# ---------- reading a piece ----------

def sections(text: str) -> dict[str, str]:
    parts = re.split(r"(?m)^##\s+(.+?)\s*$", text)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def title(text: str) -> str:
    m = re.search(r"(?m)^#\s+(.+)$", text)
    return m.group(1).strip() if m else ""


def charts(text: str) -> list[dict]:
    """Every 'Chart: title | ref | ref | Why: ...' line under ## Charts."""
    body = sections(text).get("Charts", "")
    out = []
    for line in body.splitlines():
        m = re.match(r"^\s*(?:[-*]\s*)?Chart\s*:\s*(.+)$", line, re.I)
        if not m or m.group(1).strip().lower().startswith("none"):
            continue
        parts = [x.strip() for x in m.group(1).split("|")]
        why = next((x.split(":", 1)[1].strip() for x in parts[1:] if x.lower().startswith("why:")), "")
        refs = [x.strip("` ") for x in parts[1:] if not x.lower().startswith("why:")]
        out.append({"title": parts[0], "refs": [r for r in refs if r], "why": why})
    return out


def field(text: str, name: str) -> str:
    m = re.search(rf"(?im)^\s*(?:[-*]\s*)?\**{re.escape(name)}\**\s*:[ \t]*(.*)$", text)
    return m.group(1).strip() if m else ""


def tickers_in(line: str) -> list[str]:
    return re.findall(r"\b[A-Z][A-Z0-9.]{0,6}\b", line or "")


def check(text: str, pod: Path | None = None) -> list[str]:
    """A17's shape: a title, every section, a Losers line, and charts that only use series on file."""
    out = []
    if not title(text):
        out.append("first line must be '# <title of the piece>'")
    secs = sections(text)
    for s in SECTIONS:
        if s not in secs:
            out.append(f"missing '## {s}'")
    who = secs.get("Who wins and who loses", "")
    if who and not field(who, "Winners"):
        out.append("'## Who wins and who loses' needs a 'Winners:' line (tickers, or 'none listed' and why)")
    if who and not field(who, "Losers"):
        out.append("'## Who wins and who loses' needs a 'Losers:' line: who loses to the winners (short candidates "
                   "to research)")
    bsec = secs.get("Basket", "")
    if bsec:
        rows = basket(text)
        if not BASKET_MIN <= len(rows) <= BASKET_MAX:
            out.append(f"'## Basket' has {len(rows)} names in its table; use {BASKET_MIN} to {BASKET_MAX} "
                       "(| Ticker | Role | Theme share | Why |)")
        for r in rows:
            if not r["role"] or not r["why"]:
                out.append(f"basket row {r['ticker']}: needs a Role and a Why")
        for sc in SCENARIOS:
            if not field(bsec, sc):
                out.append(f"'## Basket' needs a '{sc}:' line (how the basket does if the theme comes {sc.lower()})"
                           if sc != "Fails" else "'## Basket' needs a 'Fails:' line (how the basket does if the "
                           "theme doesn't happen)")
    cs = charts(text)
    if "Charts" in secs and not cs and not re.search(r"(?im)^\s*(?:[-*]\s*)?Chart\s*:\s*none", secs["Charts"]):
        out.append("'## Charts' has no 'Chart: title | ref | ref | Why: ...' line (or 'Chart: none' and why)")
    if len(cs) > MAX_CHARTS:
        out.append(f"{len(cs)} charts; the limit is {MAX_CHARTS} (pick the ones that show the mechanism)")
    av = available(pod) if pod is not None and cs else {}
    for c in cs:
        if not c["refs"]:
            out.append(f"chart '{c['title']}': no series")
        if len(c["refs"]) > MAX_SERIES_PER_CHART:
            out.append(f"chart '{c['title']}': {len(c['refs'])} series; at most {MAX_SERIES_PER_CHART}")
        if not c["why"]:
            out.append(f"chart '{c['title']}': add '| Why: ...' (what the reader should see, and why the series "
                       "are linked)")
        for r in c["refs"]:
            if not REF.match(r):
                out.append(f"chart '{c['title']}': '{r}' is not a series ref (price:T, tracker:..., macro:..., "
                           "metric:T:name, ledger:capex_yoy)")
            elif evidence.LICENSED.search(r):
                out.append(f"chart '{c['title']}': '{r}' is licensed data; charts use free data only")
            elif pod is not None and r not in av and r.lower() not in {k.lower() for k in av}:
                out.append(f"chart '{c['title']}': no data on file for '{r}' (use a ref from 'Series you may chart')")
    return out


# ---------- files and Zain's choices ----------

def basket(text: str) -> list[dict]:
    """Rows of the Basket table: | Ticker | Role | Theme share | Why |. Role 'loser' or 'short' = a short leg."""
    out = []
    for line in sections(text).get("Basket", "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if len(cells) < 2 or set(cells[0]) <= set("-: ") or cells[0].lower() == "ticker":
            continue
        t = re.sub(r"[^A-Za-z0-9.\-]", "", cells[0]).upper()
        if not t:
            continue
        role = cells[1] if len(cells) > 1 else ""
        out.append({"ticker": t, "role": role, "share": cells[2] if len(cells) > 2 else "",
                    "why": cells[3] if len(cells) > 3 else "",
                    "side": "short" if any(w in role.lower() for w in SHORT_ROLES) else "long"})
    return out


def basket_tickers(pod: Path) -> list[str]:
    """Every ticker in a theme piece's basket that you didn't pass on: the idea finder fetches their prices daily."""
    st = load_state(pod)
    out: list[str] = []
    for p in pieces(pod):
        if st.get(p.name, {}).get("status") == "pass":
            continue
        for r in basket(p.read_text(encoding="utf-8", errors="replace")):
            if r["ticker"] not in out:
                out.append(r["ticker"])
    return out


def _close(pod: Path, t: str, on_or_after: dt.date, as_of: dt.date) -> tuple[dt.date, float] | None:
    pts = [x for x in evidence.load_series(pod, f"price:{t}", as_of) if x[0] >= on_or_after]
    return min(pts) if pts else None


def tracking(pod: Path, p: Path, as_of: dt.date) -> dict:
    """How the basket has done since the piece came out, in each name's direction (a short that fell counts as a
    gain), equal weight, against SPY and SMH. Plain arithmetic on the price files; no AI."""
    try:
        start = dt.date.fromisoformat(p.stem[:10])
    except ValueError:
        return {"rows": [], "basket": None, "bench": {}, "start": None}
    rows = []
    for r in basket(p.read_text(encoding="utf-8", errors="replace")):
        a, b = _close(pod, r["ticker"], start, as_of), _close(pod, r["ticker"], as_of, as_of) or None
        last = sorted(evidence.load_series(pod, f"price:{r['ticker']}", as_of))[-1:] or [None]
        last = last[0]
        ret = None
        if a and last and last[0] > a[0] and a[1]:
            ret = (last[1] / a[1] - 1) * 100
        rows.append({**r, "ret": ret, "dir_ret": None if ret is None else (ret if r["side"] == "long" else -ret)})
    got = [x["dir_ret"] for x in rows if x["dir_ret"] is not None]
    bench = {}
    for t in ("SPY", "SMH"):
        a = _close(pod, t, start, as_of)
        last = sorted(evidence.load_series(pod, f"price:{t}", as_of))[-1:]
        if a and last and last[0][0] > a[0] and a[1]:
            bench[t] = (last[0][1] / a[1] - 1) * 100
    return {"rows": rows, "basket": sum(got) / len(got) if got else None, "priced": len(got), "bench": bench,
            "start": start}


def tracking_html(pod: Path, p: Path, as_of: dt.date) -> str:
    tr = tracking(pod, p, as_of)
    if not tr["rows"]:
        return ""
    cls = lambda v: "" if v is None else "good" if v >= 0 else "crit"  # noqa: E731
    fmt = lambda v: "-" if v is None else f"{v:+.1f}%"  # noqa: E731
    trs = "".join(f"<tr><td><b>{e(r['ticker'])}</b></td><td>{e(r['role'])}</td><td>{e(r['side'].title())}</td>"
                  f"<td class='n {cls(r['dir_ret'])}'>{fmt(r['dir_ret'])}</td></tr>" for r in tr["rows"])
    head = ""
    if tr["basket"] is not None:
        vs = " · ".join(f"{t} {fmt(v)}" for t, v in tr["bench"].items())
        head = (f"<p class='small'>Basket since {e(str(tr['start']))}: <b class='{cls(tr['basket'])}'>"
                f"{fmt(tr['basket'])}</b> (equal weight, shorts counted as gains when they fall, "
                f"{tr['priced']} of {len(tr['rows'])} names priced){' · ' + e(vs) if vs else ''}</p>")
    else:
        head = ("<p class='small muted'>No returns yet: prices for these names arrive with the next daily data run "
                "(the idea finder fetches them).</p>")
    return (f"<details class='small'><summary>Basket tracker</summary>{head}<table><thead><tr><th>Name</th><th>Role"
            f"</th><th>Side</th><th class='n'>Since</th></tr></thead><tbody>{trs}</tbody></table></details>")


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:48].rstrip("-") or "theme"


def finish(path: Path) -> Path:
    """After a passing run: today's file gets a name from its title, so several pieces a day can sit side by side."""
    text = path.read_text(encoding="utf-8", errors="replace")
    day = path.stem[:10]
    base = f"{day}_{slug(title(text))}"
    target, n = path.with_name(base + ".md"), 2
    while target.exists() and target != path:
        target, n = path.with_name(f"{base}-{n}.md"), n + 1
    if target != path:
        path.rename(target)
    return target


def pieces(pod: Path) -> list[Path]:
    d = folder(pod)
    return sorted((p for p in d.glob("20*.md")), key=lambda p: (p.stem[:10], p.stat().st_mtime),
                  reverse=True) if d.exists() else []


def load_state(pod: Path) -> dict:
    p = state_path(pod)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def resolve(pod: Path, name: str) -> Path | None:
    name = Path(name or "").name
    p = folder(pod) / name
    return p if name.endswith(".md") and p.exists() and p.parent == folder(pod) else None


def decide(pod: Path, name: str, status: str) -> dict:
    """Look closer adds an EMPTY theme starter whose only filled line is Source: the piece. The rest is Zain's."""
    p = resolve(pod, name)
    if p is None:
        return {"ok": False, "message": "That theme piece isn't on file."}
    if status not in STATUSES:
        return {"ok": False, "message": "Unknown choice."}
    st = load_state(pod)
    rec = st.get(p.name, {})
    msg = {"pass": "Passed. It stays in the list below.", "later": "Kept for later.", "new": "Back to new."}.get(status, "")
    if status == "look" and not rec.get("theme_file"):
        import themes
        r = themes.add_starter(pod)
        target = pod / r["path"]
        text = target.read_text(encoding="utf-8")
        src = f"Source: desk/ideas/themes/{p.name} ({title(p.read_text(encoding='utf-8', errors='replace'))})"
        text = text.replace("Links:\n", f"Links:\n{src}\n", 1)
        target.write_text(text, encoding="utf-8")
        rec["theme_file"] = r["path"]
        msg = (f"Added {r['path']} with this piece as its source. Write the theme in your words: Documents > Themes, "
               "then Edit.")
    elif status == "look":
        msg = f"Already in your themes: {rec['theme_file']}."
    rec.update(status=status, when=dt.date.today().isoformat())
    st[p.name] = rec
    state_path(pod).parent.mkdir(parents=True, exist_ok=True)
    state_path(pod).write_text(json.dumps(st, indent=1, sort_keys=True), encoding="utf-8")
    return {"ok": True, "message": msg}


# ---------- drawing ----------

def _labels(pod: Path, refs: list[str]) -> dict[str, str]:
    """Plain names for the chart key: a share price reads 'FAKECO share price', a tracker its own name."""
    out = {}
    for r in refs:
        if r.startswith("price:"):
            out[r] = f"{r[6:].upper()} share price"
        elif r.startswith("tracker:"):
            try:
                import themes
                out[r] = themes.label(r[8:])
            except Exception:
                out[r] = r[8:]
        elif r.startswith("macro:"):
            out[r] = f"FRED {r[6:].upper()}"
        elif r.startswith("metric:"):
            _, t, name = r.split(":", 2)
            out[r] = f"{t.upper()} {name}"
    return out


def chart_html(pod: Path, c: dict, as_of: dt.date) -> str:
    start = f"{as_of.year - CHART_MONTHS // 12}-{as_of.month:02d}"
    series, missing = [], []
    labels = {k: v for k, v in _labels(pod, c["refs"]).items()}
    for r in c["refs"][:MAX_SERIES_PER_CHART]:
        if evidence.LICENSED.search(r):
            missing.append(r)
            continue
        try:
            m = {k: v for k, v in evidence.monthly(evidence.load_series(pod, r, as_of)).items() if k >= start}
        except Exception:
            m = {}
        if len(m) >= 2:
            series.append((labels.get(r, r), m))
        else:
            missing.append(r)
    head = f"<h4>{e(c['title'])}</h4>" + (f"<p class='small'>{e(c['why'])}</p>" if c["why"] else "")
    if not series:
        return f"<div class='card tchart'>{head}<p class='small muted'>No data on file for {e(', '.join(missing))}.</p></div>"
    svg = evidence.chart_svg(series)
    words = []
    if len(series) >= 2:
        try:
            words = evidence.strength_words(evidence.stats(series[0][1], series[1][1]))
        except Exception:
            words = []
    note = (f"<p class='small muted'>{e(' '.join(words))}</p>" if words else "") + \
           (f"<p class='small muted'>No data on file for {e(', '.join(missing))}.</p>" if missing else "")
    return f"<div class='card tchart'>{head}{svg}{note}</div>"


def piece_html(pod: Path, p: Path, as_of: dt.date) -> str:
    text = p.read_text(encoding="utf-8", errors="replace")
    body = re.sub(r"(?ms)^##\s+Charts\s*\n.*?(?=^##\s|\Z)", "", text.split("\n", 1)[-1])
    body = re.sub(r"(?m)^(\s*(?:Topic|Winners|Losers|Reasoning|Wrong if|Flips if)\s*:)", r"\n\1", body)   # own lines
    cs = charts(text)
    return (dashboard.md(body, compact_tags=True)
            + ("<h3>Charts</h3>" + "".join(chart_html(pod, c, as_of) for c in cs) if cs else ""))


def render(pod: Path, as_of: dt.date, have: bool) -> str:
    """The Theme pieces card on the Ideas tab: ask box, the writer's state, then each piece."""
    st = load_state(pod)
    out = ["<h2>Theme pieces</h2><div class='card'><label for='theme_topic'><b>What should the theme writer look "
           "into?</b> <span class='muted small'>A theme, a bottleneck or a macro shift. Leave it empty and it picks "
           "one from your themes, maps and radar.</span></label>"
           "<textarea id='theme_topic' rows='2' maxlength='600' placeholder='For example: who loses if HBM supply "
           "catches up in 2027, or what happens to neoclouds when GPU rental prices fall'></textarea>"
           f"<button class='run' onclick='writeTheme()'{'' if have else ' disabled'}>Write a theme piece</button> "
           f"<button class='run ghost' onclick='writeTheme(1)'{'' if have else ' disabled'}>Thought experiment</button>"
           "<details class='small muted' style='margin-top:8px'><summary>How it works</summary>One run on your Claude "
           "plan. It reads your themes, maps, radar and the free data on file, may search the web, and writes the "
           "mechanism, the consensus, the order of effects, a basket of 4 to 12 names that should hold up whether "
           "the theme comes fast, slow or not at all, what's priced, catalysts, the evidence against and up to four "
           "charts. Thought experiment writes it as a scenario from the future (what broke, in what order). The "
           "basket tracker shows how the names have done since, against SPY and SMH. Update this theme re-runs "
           "it with what changed and says whether the theme is early, crowded or late. The charts are "
           "drawn by the app from data on file, so the lines are real numbers. Look closer starts an empty theme "
           "file for you to write in.</details></div>", run_state(pod)]
    ps = pieces(pod)
    if not ps:
        out.append("<p class='muted'>No theme pieces yet.</p>")
    order = {"new": 0, "later": 1, "look": 2, "pass": 3}
    for p in sorted(ps, key=lambda x: order.get(st.get(x.name, {}).get("status", "new"), 0)):
        rec = st.get(p.name, {})
        s = rec.get("status", "new")
        text = p.read_text(encoding="utf-8", errors="replace")
        who = sections(text).get("Who wins and who loses", "")
        shift = sections(text).get("The shift", "").strip().split("Reasoning:")[0].strip()
        n = e(p.name)
        btns = ("" if s == "look" else
                f"<button class='run' onclick=\"themeAct('{n}','look')\">Look closer</button>") + \
               ("" if s == "pass" else f"<button class='run ghost' onclick=\"themeAct('{n}','pass')\">Pass</button>") + \
               ("" if s in ("later", "look") else
                f"<button class='run ghost' onclick=\"themeAct('{n}','later')\">Later</button>")
        names = " ".join(f"<span class='pill'>{e(x)}</span>" for x in (field(who, "Winners") and
                                                                      ["Winners: " + field(who, "Winners")] or []) +
                         (field(who, "Losers") and ["Losers: " + field(who, "Losers")] or []))
        out.append(f"<div class='idea tpiece'><div class='top'><div><b>{e(title(text) or p.stem)}</b> "
                   f"<span class='small muted'>{e(p.stem[:10])}</span></div><span class='pill'>{STATUSES.get(s, s)}"
                   f"</span></div><p>{e(TAG.sub('', shift)[:400])}</p><div class='small'>{names}</div>"
                   + (f"<p class='small muted'>Theme file: {e(rec['theme_file'])}</p>" if rec.get("theme_file") else "")
                   + (f"<details{' open' if s == 'new' and p == ps[0] else ''}><summary>Read the piece</summary>"
                      f"<div class='md'>{piece_html(pod, p, as_of)}</div></details>")
                   + tracking_html(pod, p, as_of)
                   + f"<div>{btns}<button class='run ghost' onclick=\"updateTheme('{n}')\">Update this theme</button>"
                   "</div></div>")
    return "".join(out)


def run_state(pod: Path) -> str:
    try:
        import agent_runner
        runs = [r for r in agent_runner.list_runs(pod, 60) if r.get("agent") == "A17"]
    except Exception:
        runs = []
    if not runs:
        return ""
    r = runs[0]
    if r.get("status") == "running":
        return ("<div class='card'><b>The theme writer is working</b> <span class='small muted'>(started "
                f"{e((r.get('started') or '')[11:16])}). The piece appears here when it is done.</span></div>")
    if r.get("status") not in ("finished", "skipped") or r.get("check") not in ("PASS", ""):
        why = r.get("message") or "; ".join(r.get("problems") or [])[:300] or "no reason recorded"
        return ("<div class='card'><b class='crit'>The last theme piece did not finish</b>"
                f"<p class='small'>{e(why)}</p><p class='small muted'>Press Write a theme piece to try again. The "
                "details are in Workshop, under runs.</p></div>")
    return ""


JS = r"""
function writeTheme(x){ var b=document.getElementById('theme_topic'); api('/api/ideas/theme',{topic:b?b.value:'',mode:x?'thought':''}).then(function(j){ after(j); if(j.ok&&b) b.value=''; }); }
function updateTheme(f){ api('/api/ideas/theme',{update:f}).then(after); }
function themeAct(f,s){ api('/api/ideas/theme-act',{file:f,status:s}).then(after); }
"""


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["series"]:
        print(series_markdown(POD))
        return 0
    st = load_state(POD)
    for p in pieces(POD):
        print(f"{p.name}: {title(p.read_text(encoding='utf-8', errors='replace'))} "
              f"[{st.get(p.name, {}).get('status', 'new')}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
