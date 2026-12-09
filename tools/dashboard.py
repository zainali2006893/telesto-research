"""Dashboard: one read-only web page that shows the whole pod at a glance. No AI, no trading.

It reads the pod's files and writes ONE self-contained HTML file you open in your browser
(double-click it, or `open dashboard/index.html` on a Mac). Nothing is sent anywhere, and the
page has no buttons, forms or order controls of any kind: it only shows what the files say.
Re-run it whenever you want a fresh view (daily.sh does it for you at the end).

Screens (tabs at the top of the page, like the mockup):
    Idea board     every name by status (Radar, Watch, Long, Short, Avoid, Closed), your one-line call,
                   confidence from the call log, and how many Monitor alerts it has today
    Name pages     one per name: status, price chart with entry / review / exit / target lines,
                   rules with the latest value next to each, Gatekeeper steps, earnings cards,
                   your thesis, agent outputs
    Bear panels    each persona's argument and probability, and whether you have rebutted it yet
    Monitor        today's alerts, data gaps, and past alert files
    Calls          Brier score, calibration chart, open and closed calls
    Portfolio      account value, return vs SPY/QQQ, positions with P/L and loser lines, book shape (tools/portfolio.py)
    Desk           upcoming catalysts, latest A1 radar, A0 sparring log, tracker digest
    Skill evals    the latest skill eval run (tools/skill_eval.py), if any

Usage:
    python3 tools/dashboard.py                    # writes dashboard/index.html, as of today
    python3 tools/dashboard.py --as-of 2027-01-15 # what it would have shown on that date
    python3 tools/dashboard.py --demo             # FAKE sample data only -> dashboard/demo.html
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gatekeeper  # noqa: E402
import monitor  # noqa: E402
import positions as pos  # noqa: E402
import rules_sheet as rs  # noqa: E402
import score_calls  # noqa: E402
import base_rates  # noqa: E402
import collector  # noqa: E402
import earnings  # noqa: E402
import portfolio  # noqa: E402
import review  # noqa: E402
import xlog  # noqa: E402
import variant_table  # noqa: E402

POD = Path(__file__).resolve().parent.parent
STATUSES = ["Radar", "Watch", "Long", "Short", "Avoid", "Closed"]
STATUS_COLOR = {"Radar": "#8A8499", "Watch": "#6B4FA8", "Long": "#2F7D57", "Short": "#A86A12",
                "Avoid": "#8A8499", "Closed": "#8A8499"}
ALERT_TONE = {"EXIT LINE": "crit", "KILL": "crit", "NO RULES SHEET": "warn", "OVER SIZE": "warn",
              "AVERAGED DOWN": "crit", "REVIEW": "warn", "STATUS CHECK": "warn", "ENTRY CHECK": "info",
              "TRADE SPENT": "warn", "SIGNPOST MISSED": "warn", "WATCH EXPIRED": "warn",
              "INVESTMENT CHECK": "good", "UPGRADE": "good", "TARGET": "good", "DEADLINE SOON": "info",
              "SIGNPOST HIT": "good", "RULE EXPIRED": "info", "SHEET PROBLEM": "info"}
e = html.escape
STALE_METRIC_DAYS = 120   # a reported number older than this is shown faded (it predates the last quarter)
STALE_PRICE_DAYS = 7      # a last price older than this is flagged


def mark_svg(size: int = 30) -> str:
    """The Telesto mark: white concentric rings (drawn, so the page needs no image files)."""
    rings = "".join(f'<circle cx="50" cy="50" r="{r}" fill="none" stroke="#F4F1EA" stroke-width="3.2"/>'
                    for r in range(46, 5, -6))
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 100 100" aria-hidden="true">{rings}'
            '<circle cx="50" cy="50" r="2.6" fill="#F4F1EA"/></svg>')


MARK_SVG = mark_svg()
FAVICON = "data:image/svg+xml," + __import__("urllib.parse").parse.quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="18" fill="#1E1438"/>'
    + mark_svg(100).split(">", 1)[1].replace("</svg>", "") + "</svg>")


# ---------- small readers ----------

def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def rows(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def dated_files(folder: Path, as_of: dt.date, pattern: str = "*.md") -> list[tuple[dt.date, Path]]:
    """Files whose name holds a date on or before as_of, newest first."""
    out = []
    for p in folder.glob(pattern):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
        if m:
            try:
                d = dt.date.fromisoformat(m.group(1))
            except ValueError:
                continue
            if d <= as_of:
                out.append((d, p))
    return sorted(out, reverse=True)


def one_liner(thesis_text: str) -> str:
    """The first line of your own words under 'The call in one sentence' (shown as you wrote it).
    Empty while that section is still blank: never a heading, a bare list number or a template line."""
    text = re.sub(r"(?s)<!--.*?-->", "", thesis_text)

    def words(lines) -> str:
        for line in lines:
            s = line.strip()
            if s.startswith("#"):
                return ""
            if s and not re.fullmatch(r"(\d+[.)]|[-*])\s*", s) and not re.match(r"(?i)date\s*:", s):
                return re.sub(r"^(\d+[.)]|[-*])\s+", "", s)
        return ""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"(?i)^#+\s*the call in one sentence\s*$", line.strip()):
            return words(lines[i + 1:])
    return words(l for l in lines if not l.strip().startswith("#"))


# ---------- tiny markdown to HTML (headings, tables, lists, blockquotes, hr, links, bold/italic, code) ----------

def _compact_src_label(ref: str) -> str:
    """Shorten a verbose raw path like '2026-12-05/ANT_SEC_8K_2026-11-19__...htm' -> '8-K 2026-11-19'."""
    parts = [p.strip() for p in (ref or "").split(";") if p.strip()]
    labels = []
    for p in parts[:2]:
        prefix = ""
        if ":" in p and not p.startswith("http"):
            who, _, rest = p.partition(":")
            if who.isupper() and len(who) <= 12:
                prefix = f"{who} "
                p = rest
        name = p.rsplit("/", 1)[-1]
        base = name.split("__", 1)[0]
        m_sec = re.search(r"_(?:SEC_)?(10-?[KQ]|8-?K|20-?F|6-?K|424B\d*|S-?1(?:/A)?|S-?8|FORM\s?4|FORM\s?144|DEF\s?14A)_(\d{4}-\d{2}-\d{2}|20\d{2}Q[1-4])", base, re.I)
        if m_sec:
            form = m_sec.group(1).upper().replace("10K", "10-K").replace("10Q", "10-Q").replace("8K", "8-K").replace("20F", "20-F").replace("6K", "6-K")
            labels.append(f"{prefix}{form} {m_sec.group(2)}")
            continue
        m_tr = re.search(r"(?:transcript|call).*?(\d{4}[-Q]\d{1,2}(?:-\d{2})?)", base, re.I)
        if m_tr:
            labels.append(f"{prefix}Call {m_tr.group(1)}")
            continue
        short = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", base)
        labels.append(prefix + (short[:26] + "…" if len(short) > 26 else short))
    if len(parts) > 2:
        labels.append(f"+{len(parts) - 2}")
    return "; ".join(labels) or ref


def _tag_html(m: re.Match, compact_tags: bool) -> str:
    kind = m.group(1)
    detail = m.group(2) or ""
    full = f"[{kind}{detail}]"
    if not compact_tags:
        return f'<span class="tag">{full}</span>'
    k = kind.lower()
    if k == "src":
        raw_ref = detail.lstrip(":").strip()
        label = _compact_src_label(html.unescape(raw_ref))
        return (f'<span class="tag tag-src srclink" role="button" tabindex="0" data-ref="{e(raw_ref)}" '
                f'title="{full}">[{e(label)}]</span>')
    if k in ("macro", "tracker", "mark"):
        raw_ref = detail.lstrip(":").strip()
        short = raw_ref[:28] + ("…" if len(raw_ref) > 28 else "")
        return f'<span class="tag tag-{k}" title="{full}">[{k}: {short}]</span>'
    return f'<span class="tag tag-{k}" title="{full}">{full}</span>'


NUM_BEFORE_SRC = re.compile(r'(?<![\w.])([-+]?\$?\d[\d,]*(?:\.\d+)?%?(?:\s?(?:bn|m|k|x|pp|bps|billion|million|trillion|thousand))?)(\s*)'
                            r'<span class="tag tag-src srclink"(?= role="button" tabindex="0" data-ref="([^"]*)")')
SRC_TAG_RE = re.compile(r"\s*\[(src|mine|calc|skip|macro|tracker|mark)(:[^\]]*)?\]", re.I)


def src_cell(ref: str) -> str:
    """A short source label for a table cell (full path on hover): '10-Q 2026Q3' instead of the raw file name."""
    ref = ref or ""
    note = ""
    m = re.match(r"(.*?)\s*(\([^)]*\))\s*$", ref)
    if m and "/" in m.group(1):
        ref, note = m.group(1), " " + m.group(2)
    if "/" not in ref and "__" not in ref and not re.search(r"\.(txt|htm|html|xml|pdf|csv|xlsx)$", ref, re.I):
        return e(ref + note)
    return (f"<span class='srclink' role='button' tabindex='0' data-ref='{e(ref)}' title='{e(ref)}'>"
            f"{e(_compact_src_label(ref) + note)}</span>")


def export_name(name: str) -> str:
    """'Bloomberg export' / 'Capital IQ export' / the file name, for a consensus or data file."""
    up = (name or "").upper()
    return "Bloomberg export" if "BBG" in up else "Capital IQ export" if "CIQ" in up else name


def strip_tags(s: str) -> str:
    """Plain text for short UI lines (calendar, cards, titles): source tags dropped, spacing tidied."""
    s = SRC_TAG_RE.sub("", s or "")
    return re.sub(r"\s+([;,.:])", r"\1", re.sub(r"[ \t]{2,}", " ", s)).strip()


def tags_only(s: str) -> str:
    """Bold and compact source chips on text that is ALREADY escaped (the draft review uses it)."""
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return re.sub(r"\[(src|mine|calc|skip|macro|tracker|mark)(:[^\]]*)?\]", lambda m: _tag_html(m, True), s, flags=re.I)


def inline(s: str, compact_tags: bool = False) -> str:
    s = e(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"\[(src|mine|calc|skip|macro|tracker|mark)(:[^\]]*)?\]",
               lambda m: _tag_html(m, compact_tags), s, flags=re.I)
    if compact_tags:   # the number in front of a source chip opens the source too
        s = NUM_BEFORE_SRC.sub(lambda m: f'<span class="srcnum srclink" data-ref="{m.group(3)}">{m.group(1)}</span>'
                               f'{m.group(2)}<span class="tag tag-src srclink"', s)
    return s


def md(text: str, compact_tags: bool = False) -> str:
    text = re.sub(r"(?s)<!--.*?-->", "", text)
    if "| source" in text.lower():   # fact tables cite their source once (Source column): link the quotes too
        import fact_table
        text = fact_table.expand(text)
    out, para, table, lst, quote = [], [], [], [], []

    def flush():
        nonlocal para, table, lst, quote
        if para:
            out.append("<p>" + " ".join(inline(x, compact_tags) for x in para) + "</p>")
        if quote:
            out.append("<blockquote>" + "<br>".join(inline(x, compact_tags) for x in quote) + "</blockquote>")
        if table:
            body = [r for r in table if not re.fullmatch(r"\|?[\s:|-]+\|?", r)]
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in body]
            if cells:
                h = "".join(f"<th>{inline(c, compact_tags)}</th>" for c in cells[0])
                b = "".join("<tr>" + "".join(f"<td>{inline(c, compact_tags)}</td>" for c in r) + "</tr>" for r in cells[1:])
                out.append(f'<div class="scroll"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')
        if lst:
            out.append("<ul>" + "".join(f"<li>{inline(x, compact_tags)}</li>" for x in lst) + "</ul>")
        para, table, lst, quote = [], [], [], []

    for line in text.splitlines():
        s = line.strip()
        if not s:
            flush()
        elif re.fullmatch(r"[-*_]{3,}", s):
            flush()
            out.append("<hr>")
        elif s.startswith(">"):
            if para or table or lst:
                flush()
            quote.append(s.lstrip(">").strip())
        elif s.startswith("|"):
            if para or lst or quote:
                flush()
            table.append(s)
        elif re.match(r"^#{1,6}\s", s):
            flush()
            level = min(len(s) - len(s.lstrip("#")) + 1, 5)
            out.append(f"<h{level}>{inline(s.lstrip('#').strip(), compact_tags)}</h{level}>")
        elif re.match(r"^([-*+]|\d+[.)])\s+", s):
            if para or table or quote:
                flush()
            lst.append(re.sub(r"^([-*+]|\d+[.)])\s+", "", s))
        else:
            if table or lst or quote:
                flush()
            para.append(s)
    flush()
    return "\n".join(out)


# ---------- charts (inline SVG, single series, reference lines labelled directly) ----------

def price_chart(prices, lines: dict[str, float], w: int = 640, h: int = 220, markers=None) -> str:
    """Price line with entry/review/exit/target lines. markers: [(date, label)] drawn as dashed upright lines
    with a number (events ahead stretch the time axis so a coming lock-up or catalyst shows), listed under it."""
    if len(prices) < 2:
        return '<p class="muted">Not enough prices yet for a chart (data/prices/TICKER.csv).</p>'
    markers = sorted(m for m in (markers or []) if m[0] >= prices[0][0])
    pad_l, pad_r, pad_t, pad_b = 48, 120, 12 + (14 if markers else 0), 26
    vals = [c for _, c in prices] + [v for v in lines.values() if v]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi += 1
    lo, hi = lo - (hi - lo) * 0.06, hi + (hi - lo) * 0.06
    d0, d1 = prices[0][0], max([prices[-1][0]] + [m[0] for m in markers])
    span = max((d1 - d0).days, 1)
    x = lambda d: pad_l + (d - d0).days / span * (w - pad_l - pad_r)  # noqa: E731
    y = lambda v: pad_t + (hi - v) / (hi - lo) * (h - pad_t - pad_b)  # noqa: E731
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Price since {d0.isoformat()} with entry, review, exit and target lines" class="chart">']
    for frac in (0, 0.5, 1):  # recessive grid
        v = lo + (hi - lo) * frac
        parts.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                     f'<text x="{pad_l - 6}" y="{y(v) + 4:.1f}" class="axis" text-anchor="end">{v:,.2f}</text>')
    styles = {"Entry": "ref-entry", "Review": "ref-warn", "Exit": "ref-crit", "Target": "ref-good"}
    placed = []
    for name, v in lines.items():
        if not v:
            continue
        yy = y(v)
        ly = yy + 4
        while any(abs(ly - p) < 13 for p in placed):  # keep direct labels from colliding
            ly += 13
        placed.append(ly)
        parts.append(f'<line x1="{pad_l}" x2="{w - pad_r}" y1="{yy:.1f}" y2="{yy:.1f}" class="{styles.get(name, "ref-entry")}"/>'
                     f'<text x="{w - pad_r + 6}" y="{ly:.1f}" class="label">{e(name)} {v:,.2f}</text>')
    pts = " ".join(f"{x(d):.1f},{y(c):.1f}" for d, c in prices)
    parts.append(f'<polyline points="{pts}" class="series"/>')
    for d, c in prices:  # hover targets bigger than the mark
        parts.append(f'<circle cx="{x(d):.1f}" cy="{y(c):.1f}" r="7" class="hit"><title>{d.isoformat()}: {c:,.2f}</title></circle>')
    dl, cl = prices[-1]
    parts.append(f'<circle cx="{x(dl):.1f}" cy="{y(cl):.1f}" r="4" class="last"/>')
    for i, (md, lab) in enumerate(markers, 1):
        mx = x(md)
        ahead = md > dl
        parts.append(f'<g class="mark{" ahead" if ahead else ""}"><line x1="{mx:.1f}" x2="{mx:.1f}" y1="{pad_t - 2}" '
                     f'y2="{h - pad_b}" /><circle cx="{mx:.1f}" cy="{pad_t - 8}" r="7"/><text x="{mx:.1f}" '
                     f'y="{pad_t - 5}" text-anchor="middle">{i}</text><title>{md.isoformat()}: {e(lab)}</title></g>')
    parts.append(f'<text x="{pad_l}" y="{h - 6}" class="axis">{d0.isoformat()}</text>'
                 f'<text x="{w - pad_r}" y="{h - 6}" class="axis" text-anchor="end">{d1.isoformat()}</text></svg>')
    if markers:
        parts.append("<ol class='marklist'>" + "".join(
            f"<li><b>{md.day} {md:%b %Y}</b> {e(lab)}{' <span class=muted>(ahead)</span>' if md > dl else ''}</li>"
            for md, lab in markers) + "</ol>")
    return "".join(parts)


def calibration_chart(buckets: list[dict], w: int = 360, h: int = 300) -> str:
    if not buckets:
        return '<p class="muted">No closed calls yet, so no calibration chart.</p>'
    pad = 40
    x = lambda v: pad + v / 100 * (w - 2 * pad)  # noqa: E731
    y = lambda v: h - pad - v / 100 * (h - 2 * pad)  # noqa: E731
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Calibration: stated confidence against hit rate" class="chart small">']
    for v in (0, 50, 100):
        parts.append(f'<line x1="{x(0)}" x2="{x(100)}" y1="{y(v)}" y2="{y(v)}" class="grid"/>'
                     f'<text x="{x(0) - 6}" y="{y(v) + 4}" class="axis" text-anchor="end">{v}%</text>'
                     f'<text x="{x(v)}" y="{h - pad + 16}" class="axis" text-anchor="middle">{v}%</text>')
    parts.append(f'<line x1="{x(0)}" y1="{y(0)}" x2="{x(100)}" y2="{y(100)}" class="ref-entry"/>'
                 f'<text x="{x(100) - 4}" y="{y(100) + 30}" class="label" text-anchor="end">well calibrated</text>')
    for b in buckets:
        r = 5 + min(b["n"], 10)
        parts.append(f'<circle cx="{x(b["avg_conf"]):.1f}" cy="{y(b["hit_rate"]):.1f}" r="{r}" class="dot">'
                     f'<title>{b["range"]}: said {b["avg_conf"]:.0f}%, right {b["hit_rate"]:.0f}% of {b["n"]} call(s)</title></circle>')
    parts.append(f'<text x="{w / 2}" y="{h - 4}" class="axis" text-anchor="middle">How sure you said you were</text>'
                 f'<text x="12" y="{h / 2}" class="axis" transform="rotate(-90 12 {h / 2})" text-anchor="middle">How often you were right</text></svg>')
    return "".join(parts)


# ---------- gather ----------

def bear_points(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"(?ms)^##\s+(.+?)\n(.*?)(?=^##\s|\Z)", re.sub(r"(?s)<!--.*?-->", "", text)):
        body = m.group(2)
        field = lambda n: (re.search(rf"(?im)^\**{n}\**\s*:[ \t]*(.*)$", body) or [None, ""])[1].strip()  # noqa: E731
        reb = field("Rebuttal")
        steps = []
        rm = re.search(r"(?ims)^\**reasoning\**\s*:\s*\n(.*?)(?=^\s*\**[A-Z][A-Za-z ]+\**\s*:|\Z)", body)
        if rm:
            steps = [re.sub(r"^\s*\d{1,2}[.)]\s+", "", x).strip() for x in re.split(r"(?m)^(?=\s*\d{1,2}[.)]\s)", rm.group(1))
                     if x.strip()]
        out.append({"persona": m.group(1).strip(), "argument": field("Argument"), "probability": field("Probability"),
                    "reasoning": [" ".join(x.split()) for x in steps],
                    "test": field("Falsification test"), "rebuttal": reb,
                    "rebutted": len(re.sub(r"\(you write this\)", "", reb, flags=re.I).split()) >= 5})
    return out


def gather(pod: Path, as_of: dt.date) -> dict:
    calls_path = pod / "calls" / "call_log.csv"
    call_rows = rows(calls_path)
    scored = score_calls.score(call_rows, as_of) if call_rows else None
    calls_by_id = {r.get("call_id", ""): r for r in call_rows}
    alerts, gaps, checked = monitor.run(pod, as_of)
    pos_day, pos_findings, pos_table = pos.check(pod, as_of)
    if collector.load_config(pod).get("held_exception", True):
        pos_findings = [f for f in pos_findings if f[1] != "NO RULES SHEET"]
    names = []
    legacy_set = pos.legacy(pod)
    for d in sorted(p for p in (pod / "names").glob("*") if p.is_dir()):
        sheet_path = d / "rules_sheet.md"
        sheet = rs.parse(sheet_path) if sheet_path.exists() else None
        t = (sheet.ticker if sheet else d.name).upper()
        status = (sheet.get("status").title() if sheet else "") or "Radar"
        prices = monitor.load_prices(pod / "data" / "prices" / f"{t}.csv", as_of)
        metrics = monitor.load_metrics(d / "metrics.csv", as_of)
        call = calls_by_id.get(sheet.get("linked call_id")) if sheet else None
        if not call:
            call = next((r for r in reversed(call_rows) if r.get("ticker", "").upper() == t), None)
        lines, entry_note = {}, ""
        held_row = next((r for r in pos_table if r["ticker"].upper() == t), None)
        if sheet:
            entry = sheet.number("entry price")
            if not entry and held_row and held_row.get("avg_entry"):
                entry, entry_note = held_row["avg_entry"], "Alpaca average cost"
            short = sheet.get("direction").lower() == "short" or status == "Short"
            if entry:
                lv = pos.lines_for(sheet, entry, short)
                lines = {"Entry": entry, "Review": lv["review_price"], "Exit": lv["exit_price"]}
            if sheet.number("target price"):
                lines["Target"] = sheet.number("target price")
        rules = []
        if sheet:
            live = prices
            if held_row and held_row.get("current") and pos_day and (not prices or prices[-1][0] < pos_day):
                live = prices + [(pos_day, held_row["current"])]   # Alpaca's latest price, as the Monitor uses
            values = {**monitor.trackers.latest_values(pod, as_of), **metrics,
                      **monitor.derived(sheet, live, as_of, entry if entry_note else None)}
            for r in sheet.rules:
                v = rs.lookup(values, r.metric)
                rules.append({"rule": r, "latest": f"{v[1]:g} ({v[0].isoformat()})" if v else "no data",
                              "met": bool(v) and rs.compare(v[1], r.comparison, r.value),
                              "stale": bool(v) and (as_of - v[0]).days > STALE_METRIC_DAYS})
        try:
            gate = gatekeeper.evaluate(d)
        except Exception as ex:  # a half-written folder must not break the page
            gate = {"error": (False, f"Gatekeeper could not read this folder: {ex}")}
        names.append({
            "ticker": t, "dir": d, "sheet": sheet, "status": status if status in STATUSES else "Radar",
            "thesis": one_liner(read(d / "thesis.md")), "thesis_md": read(d / "thesis.md"),
            "call": call, "prices": prices, "lines": lines, "rules": rules, "gate": gate,
            "alerts": [a for a in alerts if a.ticker.upper() == t],
            "bear": bear_points(read(d / "agents" / "bear_panel.md")),
            "agents": sorted(p.name for p in (d / "agents").glob("*.md") if p.name != "README.md") if (d / "agents").exists() else [],
            "cards": sorted((d / "earnings_cards").glob("*.md")) if (d / "earnings_cards").exists() else [],
            "check_reports": dated_files(d / "check_reports", as_of),
            "metrics": metrics, "entry_note": entry_note, "held": held_row is not None,
            "legacy": t in legacy_set,
        })
    upcoming = []
    for r in rows(pod / "desk" / "calendar.csv"):
        try:
            day = dt.date.fromisoformat((r.get("date") or "")[:10])
        except ValueError:
            continue
        if as_of <= day <= as_of + dt.timedelta(days=60):
            upcoming.append((day, r.get("ticker", ""), r.get("event", ""), r.get("what_it_tests", "")))
    for n in names:
        if n["sheet"] and n["sheet"].date("main catalyst date") and n["status"] in ("Watch", "Long", "Short"):
            day = n["sheet"].date("main catalyst date")
            if day >= as_of:
                upcoming.append((day, n["ticker"], "Main catalyst (rules sheet)", ""))
    upcoming.sort()
    radar = dated_files(pod / "desk" / "radar", as_of)
    spar = [x for x in dated_files(pod / "desk" / "sparring", as_of) if "review" not in x[1].name]
    digest = dated_files(pod / "data" / "trackers", as_of, "digest_*.md")
    past_alerts = dated_files(pod / "alerts", as_of)
    evals = dated_files(pod / "evals" / "results", as_of)
    weekly = dated_files(pod / "desk" / "weekly", as_of)
    return {"pod": pod, "as_of": as_of, "names": names, "alerts": alerts, "gaps": gaps, "checked": checked,
            "scored": scored, "call_rows": call_rows, "pos": (pos_day, pos_findings, pos_table),
            "upcoming": upcoming, "radar": radar[:1], "spar": spar[:1], "digest": digest[:1],
            "past_alerts": past_alerts[:14], "evals": evals[:1], "weekly": weekly[:1]}


# ---------- render ----------

CSS = """
:root{--bg:#F7F5F9;--card:#FFFFFF;--card2:#F3F0F6;--line:#E6E2EC;--ink:#1A1626;--ink2:#514B66;--muted:#8A8499;
--accent:#2A1F45;--link:#4B3A8C;--good:#2F7D57;--warn:#A86A12;--crit:#B83A48;--info:#55607A;--brand-red:#C84B57;--navy:#1C1530;
--serif:"Iowan Old Style","Source Serif Pro","Source Serif 4",Charter,"Palatino Linotype",Georgia,serif;
--grad:linear-gradient(100deg,#201833 0%,#2E2140 55%,#5A2A3B 100%);color-scheme:light}
*{box-sizing:border-box}a{color:var(--link)}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 Inter,system-ui,-apple-system,"Helvetica Neue",sans-serif;-webkit-font-smoothing:antialiased}
header.top{position:sticky;top:0;z-index:3;background:var(--navy);color:#F4F1EA;padding:0 28px;min-height:64px;display:flex;flex-wrap:wrap;gap:8px 28px;align-items:center}

.brand{display:flex;gap:12px;align-items:center;text-decoration:none;color:#F4F1EA}.brand svg{flex:none}
.brand .wm{font:400 22px/1.1 var(--serif);letter-spacing:.005em}header.top .sub{color:#A9A2BD;font-size:11.5px}
nav.tabs{display:flex;flex-wrap:wrap;gap:2px;align-self:stretch;margin:0 auto}nav.tabs a{display:flex;align-items:center;padding:0 16px;min-height:64px;color:#B9B3CC;text-decoration:none;font-weight:500;border-bottom:2px solid transparent}
nav.tabs a:hover{color:#FFFFFF}nav.tabs a.on{color:#FFFFFF;border-bottom-color:var(--brand-red)}
main{padding:40px 48px 32px;max-width:1520px;margin:0 auto}section.page{display:none}section.page.on{display:block}
h1{font:400 40px/1.15 var(--serif);margin:0 0 12px;letter-spacing:-.012em}h2{font:400 24px/1.3 var(--serif);margin:32px 0 10px}h3{font-size:15px;margin:14px 0 6px}h4,h5{font-size:14px;margin:10px 0 4px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:16px}
.tile,.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px}
.tile .k{font-size:11px;letter-spacing:.01em;font-weight:600;color:var(--muted)}.tile .v{font:400 26px/1.3 var(--serif);margin-top:4px}
.board{display:grid;grid-template-columns:repeat(6,minmax(170px,1fr));gap:12px;min-width:1060px}
.col h3{font-size:13px;letter-spacing:.03em;margin:0 0 8px}.col .card{margin-bottom:10px;display:block;color:var(--ink);text-decoration:none}
.col a.card:hover{border-color:var(--ink2)}.row{display:flex;justify-content:space-between;gap:8px}
.muted{color:var(--muted)}.small{font-size:12px}.mono{font-family:'JetBrains Mono',ui-monospace,monospace}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--card);margin:6px 0;border-radius:10px}
th,td{border-bottom:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:top}th{font-size:11px;letter-spacing:.01em;color:var(--muted);font-weight:600}
.pill{display:inline-block;font-size:12px;font-weight:600;letter-spacing:.01em;padding:3px 8px;border-radius:5px;border:0;background:var(--card2);color:var(--ink2);white-space:nowrap}.pill.crit{background:#F8E6E8}.pill.warn{background:#F8EEDC}.pill.good{background:#E3F1E9}.pill.info{background:#E9ECF3}
.crit{color:var(--crit)}.warn{color:var(--warn)}.good{color:var(--good)}.info{color:var(--info)}
.tag{color:var(--muted);font-size:11px}code{font-family:'JetBrains Mono',ui-monospace,monospace;font-size:12px}
.tag-src,.tag-calc,.tag-mine,.tag-macro,.tag-tracker,.tag-mark,.tag-skip{display:inline-block;padding:0 6px;border-radius:4px;font:500 10.5px/1.7 Inter,system-ui,sans-serif;letter-spacing:.02em;border:1px solid var(--line);background:var(--card2);color:var(--ink2);vertical-align:1px;cursor:help}
.tag-src{color:#3F4A6B;border-color:#D9DEEA;background:#F2F4F9}.tag-mine{color:var(--good);border:1px dashed #9CC7B0;background:#F1F8F4}.tag-calc{color:var(--info)}.tag-tracker,.tag-macro{color:var(--warn);border-color:#EAD9B8;background:#FBF6EC}
blockquote{margin:10px 0;padding:10px 16px;border-left:3px solid var(--brand-red);background:var(--card2);border-radius:0 8px 8px 0;color:var(--ink2)}
hr{border:0;border-top:1px solid var(--line);margin:14px 0}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:16px}
.chart{width:100%;max-width:760px;height:auto}.chart.wide{max-width:1100px}.chart .grid{stroke:var(--line);stroke-width:1}
.chart .axis{fill:var(--muted);font-size:11px}.chart .label{fill:var(--ink2);font-size:11px}
.chart .series{fill:none;stroke:var(--accent);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.chart .series.bench1{stroke:var(--muted);stroke-width:1.5;stroke-dasharray:5 3}.chart .series.bench2{stroke:var(--info);stroke-width:1.5;stroke-dasharray:2 3}.chart .series.bench3{stroke:var(--warn);stroke-width:1.5;stroke-dasharray:8 3 2 3}
.xaccts{display:flex;flex-wrap:wrap;gap:6px 14px;font-weight:600}
.chart .label.strong{font-weight:700;fill:var(--ink)}
.riskbar{display:grid;grid-template-columns:minmax(0,1.4fr) 1fr 44px;gap:8px;align-items:center;margin:6px 0;font-size:13px}
.riskbar .lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.riskbar .num{text-align:right}
.riskbar .bar{height:8px;border-radius:6px;background:var(--card2);overflow:hidden}
.riskbar .bar i{display:block;height:100%;background:var(--accent)}.riskbar.hot .bar i{background:var(--warn)}
.chart .hit{fill:transparent}.chart .hit:hover{fill:var(--accent);fill-opacity:.25}
.chart .last{fill:var(--accent);stroke:var(--card);stroke-width:2}
.chart .ref-entry{stroke:var(--muted);stroke-width:1;stroke-dasharray:4 3}.chart .ref-warn{stroke:var(--warn);stroke-width:1.5;stroke-dasharray:6 3}
.chart .ref-crit{stroke:var(--crit);stroke-width:1.5}.chart .ref-good{stroke:var(--good);stroke-width:1.5;stroke-dasharray:2 3}
.chart .mark line{stroke:#B83A48;stroke-dasharray:3 3;stroke-width:1}.chart .mark circle{fill:#B83A48}
.chart .mark text{fill:#fff;font:600 9px Inter,system-ui,sans-serif}.chart .mark.ahead line{stroke:#7A6F94}.chart .mark.ahead circle{fill:#7A6F94}
.marklist{columns:2;column-gap:24px;font-size:12px;color:var(--ink2);margin:6px 0 0;padding-left:20px}.marklist li{break-inside:avoid;margin:2px 0}
.chart .dot{fill:var(--accent);fill-opacity:.8;stroke:var(--card);stroke-width:2}
.banner{background:#FBF3E4;color:#7A4E0E;border:1px solid #EFDDBA;border-radius:10px;padding:10px 14px;font-weight:500;margin-bottom:12px}
.chart.small{max-width:420px}.namecard{scroll-margin-top:90px;margin-bottom:28px;padding-bottom:12px;border-bottom:2px solid var(--line)}
.stale{opacity:.5}.namecard{display:none}.namecard.on{display:block}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}.chips a{padding:6px 11px;border:1px solid var(--line);border-radius:7px;text-decoration:none;font:600 12px/1.2 Inter,system-ui,sans-serif;letter-spacing:.03em;background:var(--card);color:var(--ink)}
.chips a.on{background:var(--accent);color:#FFFFFF !important;border-color:var(--accent)}
footer{color:var(--muted);font-size:12px;padding:16px 24px;text-align:center}
"""

JS = """
function show(keep){var first=document.querySelector('nav.tabs a');var def=first?first.getAttribute('href').slice(1):'board';
var id=(location.hash||'#'+def).slice(1);var el=id?document.getElementById(id):null;var isName=id.indexOf('name-')===0;
var target=null;
if(!el&&id.indexOf('sec-')===0){ /* a section that isn't on the page (e.g. empty and hidden): open its company */
  document.querySelectorAll('.namecard').forEach(function(c){ if(id.indexOf('sec-'+c.id.slice(5)+'-')===0){ id=c.id; isName=true; el=c; } }); }
if(id==='names'){ /* the Companies tab remembers the company you had open */
  var last=null; try{last=localStorage.getItem('lastco');}catch(x){}
  if(last&&document.getElementById(last)){ id=last; isName=true; el=document.getElementById(last); } }
if(el&&!isName&&!(el.tagName==='SECTION'&&el.classList.contains('page'))){
  /* an anchor inside a page (e.g. #sec-AXTI-differ): open its page and company, then scroll to it */
  var sp=el.closest('section.page');var nc=el.closest('.namecard');
  if(sp){target=el;if(nc){id=nc.id;isName=true;}else{id=sp.id;}}}
var pg=(document.getElementById(id)||isName)?id:def;
if(isName&&!document.getElementById(id))pg='names';
document.querySelectorAll('section.page').forEach(function(s){s.classList.toggle('on',s.id===pg||(isName&&s.id==='names'))});
document.querySelectorAll('nav.tabs a').forEach(function(a){a.classList.toggle('on',a.getAttribute('href')==='#'+pg||(isName&&a.getAttribute('href')==='#names'))});
var cards=document.querySelectorAll('.namecard');var want=isName?id:(cards[0]?cards[0].id:'');
cards.forEach(function(c){c.classList.toggle('on',c.id===want)});
if(isName&&want){ try{localStorage.setItem('lastco',want);}catch(x){} }
/* a soft fade when the page or company changes (not on live refresh, which keeps the same page) */
var key=pg+'|'+want; if(window.__shown&&window.__shown!==key&&keep!==true){
  var sec=document.getElementById(isName?'names':pg), card=isName?document.getElementById(want):null;
  [sec,card].forEach(function(n){ if(!n) return; n.classList.remove('enter'); void n.offsetWidth; n.classList.add('enter');
    setTimeout(function(){n.classList.remove('enter')},400); }); }
window.__shown=key;
document.querySelectorAll('.chips a').forEach(function(a){a.classList.toggle('on',a.getAttribute('href')==='#'+want)});
if(target&&keep!==true){setTimeout(function(){target.scrollIntoView({block:'start'});},0);}
else if(keep!==true)setTimeout(function(){window.scrollTo(0,0)},0);}
if('scrollRestoration' in history)history.scrollRestoration='manual';
window.addEventListener('hashchange',show);document.addEventListener('DOMContentLoaded',show);
"""


# What each alert means, in plain words (hover text on the label).
ALERT_MEANING = {
    "EXIT LINE": "Down 20% from your entry: the hard exit line in your loss rule.",
    "KILL": "One of your kill rules fired: the thesis broke on a test you set yourself.",
    "NO RULES SHEET": "You hold this name but its rules sheet isn't filled in, so nothing can be checked.",
    "OVER SIZE": "The position is above the 10% of the book limit.",
    "AVERAGED DOWN": "You added at a lower price without a written re-underwrite dated before the add.",
    "REVIEW": "Down 10% from your entry: re-read the memo and write a re-underwrite, or close it.",
    "STATUS CHECK": "The status in your rules sheet doesn't match what you hold in Alpaca.",
    "ENTRY CHECK": "Your Alpaca average cost is more than 2% away from the entry in your rules sheet.",
    "TRADE SPENT": "The main catalyst has passed: decide whether it ends or becomes a 12-month investment.",
    "SIGNPOST MISSED": "A signpost you expected by a date didn't happen.",
    "WATCH EXPIRED": "This has sat on Watch past its date without a decision.",
    "INVESTMENT CHECK": "The catalyst passed and it's working: rewrite the thesis for 12 months.",
    "UPGRADE": "An upgrade trigger you set has been met.",
    "TARGET": "The price reached your target.",
    "DEADLINE SOON": "A rule's deadline is coming up soon.",
    "SIGNPOST HIT": "A signpost you were watching for happened.",
    "RULE EXPIRED": "A rule's deadline passed without it firing; update or remove it.",
    "SHEET PROBLEM": "A rule in the sheet is too vague to check (it needs metric, comparison, value, deadline).",
}


# What each alert kind is called on screen: plain words, sentence case (the kinds stay as they are in the logs).
ALERT_LABEL = {"SHEET PROBLEM": "Rule needs fixing", "RULE EXPIRED": "Rule expired", "DEADLINE SOON": "Deadline soon",
               "SIGNPOST HIT": "Signpost hit", "NO RULES SHEET": "No rules yet", "OVER SIZE": "Over 10% of the book"}


def alert_label(kind: str) -> str:
    return ALERT_LABEL.get(kind, kind.capitalize() if kind.isupper() else kind)


def pill(kind: str) -> str:
    return (f'<span class="pill {ALERT_TONE.get(kind, "info")}" title="{e(ALERT_MEANING.get(kind, ""))}">'
            f'{e(alert_label(kind))}</span>')


def tile(k: str, v: str, tone: str = "") -> str:
    return f'<div class="tile"><div class="k">{e(k)}</div><div class="v {tone}">{v}</div></div>'


def render_board(g: dict) -> str:
    names, s = g["names"], g["scored"]
    open_calls = len(s["open"]) if s else 0
    brier = f'{s["overall"]["brier"]:.2f}' if s and s["overall"] else "-"
    failing = sum(1 for n in names if n["gate"].get("log_call") and not n["gate"]["log_call"][0]
                  and "Checker" in n["gate"]["log_call"][1])
    nxt = g["upcoming"][0] if g["upcoming"] else None
    nxt_txt = f'<span style="font:600 14px/1.4 Inter,system-ui,sans-serif">{e(nxt[1])} {e(nxt[2])}<br>{nxt[0].strftime("%d %b")}</span>' if nxt else "-"
    serious = sum(1 for a in g["alerts"] if ALERT_TONE.get(a.kind) in ("crit", "warn"))
    out = ['<div class="tiles">', tile("Open calls", str(open_calls)),
           tile("Monitor alerts today", str(len(g["alerts"])), "warn" if serious else ""),
           tile("Memos failing the Checker", str(failing), "warn" if failing else ""),
           tile("Brier score (closed calls)", brier), tile("Next catalyst", nxt_txt), "</div>"]
    out.append('<div class="scroll"><div class="board">')
    for st in STATUSES:
        group = [n for n in names if n["status"] == st]
        closed_calls = []
        if st == "Closed" and s:
            closed_calls = s["closed"][-5:]
        count = len(group) + (len(closed_calls) if st == "Closed" else 0)
        out.append(f'<div class="col"><h3 style="color:{STATUS_COLOR[st]}">{st.upper()} <span class="muted">· {count}</span></h3>')
        for n in group:
            conf = n["call"].get("confidence_pct", "") if n["call"] else ""
            conf = f'<span class="mono small">{e(conf)}%</span>' if conf else ""
            started = bool(n["sheet"]) and n["sheet"].started
            direction = n["sheet"].get("direction") if started else ""
            worst = sorted(n["alerts"], key=lambda a: monitor.ORDER.index(a.kind))
            quiet = "All rules quiet" if started else "Not started"
            note = (f'<div class="small {ALERT_TONE.get(worst[0].kind, "info")}" style="font-weight:600;margin-top:6px">'
                    f'{len(worst)} alert(s): {e(worst[0].kind)}</div>') if worst else f'<div class="small muted" style="margin-top:6px">{quiet}</div>'
            out.append(f'<a class="card" href="#name-{e(n["ticker"])}"><div class="row"><b>{e(n["ticker"])}</b>{conf}</div>'
                       f'<div class="small muted">{e(direction)}</div>'
                       f'<div class="small" style="margin-top:4px">{e(n["thesis"][:160])}</div>{note}</a>')
        for c in closed_calls:
            out.append(f'<div class="card"><div class="row"><b>{e(c.get("ticker", ""))} {e(c.get("direction", ""))}</b>'
                       f'<span class="mono small">{c["_conf"]:.0f}%</span></div><div class="small muted">'
                       f'{"Right" if c["_out"] else "Wrong"} · Brier {c["_brier"]:.2f}</div></div>')
        if not group and not closed_calls:
            out.append('<div class="card small muted" style="border-style:dashed">None.</div>')
        out.append("</div>")
    out.append("</div></div>")
    return "".join(out)


def render_name(n: dict, as_of: dt.date, extra: str = "", app_parts: dict | None = None) -> str:
    """app_parts (the app only): {"top", "work", "bottom"} HTML placed in workflow order, with a plain line
    under each heading. The static dashboard passes none and looks as before."""
    ap = app_parts or {}
    why = (lambda txt: f"<p class='purpose'>{txt}</p>") if app_parts else (lambda txt: "")
    t, sheet = n["ticker"], n["sheet"]
    tags = ('<span class="pill">held</span> ' if n.get("held") else "") + \
        ('<span class="pill warn">pre-system</span>' if n.get("legacy") else "")
    out = [f'<div class="namecard" id="name-{e(t)}"><h1>{e(t)} <span class="pill" style="color:{STATUS_COLOR[n["status"]]}">{e(n["status"])}</span> {tags}</h1>']
    if n["thesis"]:
        out.append(f'<p><b>Your call:</b> {e(n["thesis"])}</p>')
    dr = review.drift(n["dir"], as_of)
    if dr:
        out.append(f"<p class='warn small'><b>Thesis drift.</b> {e(dr)}</p>")
    if extra:
        out.append(extra)
    out.append(ap.get("top", ""))
    if app_parts:
        out.append("<h2>How it's doing</h2>" + why("The price against your entry and loss lines, and each of your rules "
                                                   "with the latest number. Checked every day."))
    if n["alerts"]:
        out.append("<h3>Alerts today</h3><ul>" + "".join(f"<li>{pill(a.kind)} {e(a.message)}</li>" for a in n["alerts"]) + "</ul>")
    out.append('<div class="grid2"><div>')
    out.append("<h3>Price, with your lines</h3>" + price_chart(n["prices"], n["lines"]))
    if n["prices"] and n["lines"].get("Entry"):
        last = n["prices"][-1][1]
        entry = n["lines"]["Entry"]
        short = sheet and (sheet.get("direction").lower() == "short" or n["status"] == "Short")
        move = (entry - last) / entry * 100 if short else (last - entry) / entry * 100
        age = (as_of - n["prices"][-1][0]).days
        out.append(f'<p class="small">Last {last:,.2f} on {n["prices"][-1][0].isoformat()}'
                   + (f' <span class="warn">({age} days old: run the collector)</span>' if age > STALE_PRICE_DAYS else '')
                   + f': <b>{move:+.1f}%</b> from entry. '
                   f'Drawdown is measured from entry, never from the high.</p>')
    out.append("</div><div>")
    if sheet and not sheet.started:
        out.append(f"<h3>Rules sheet</h3><p class='muted'>Not started. When you're ready, fill in names/{e(t)}/rules_sheet.md: "
                   "status, direction, entry and your rules. Until then nothing here raises alerts.</p>")
    elif sheet:
        keep = ["direction", "style", "pair other leg", "entry date", "entry price", "position size (% of book)",
                "target price", "horizon", "main catalyst date", "linked call_id"]
        trs = "".join(f"<tr><td>{e(k.capitalize())}</td><td>{e(sheet.get(k))}</td></tr>" for k in keep if sheet.get(k))
        if n.get("entry_note") and n["lines"].get("Entry"):
            trs += f"<tr><td>Entry ({e(n['entry_note'])})</td><td>{n['lines']['Entry']:,.2f}</td></tr>"
        out.append(f"<h3>Rules sheet: status</h3><table><tbody>{trs}</tbody></table>")
    out.append("</div></div>")
    if n["rules"] and sheet and sheet.started:
        out.append("<h3>Rules, with the latest value</h3><div class='scroll'><table><thead><tr><th>Type</th><th>Rule</th>"
                   "<th>Deadline</th><th>Latest</th><th>Fired?</th></tr></thead><tbody>")
        for r in n["rules"]:
            rule = r["rule"]
            out.append(f"<tr><td>{e(rule.type)}</td><td>{e(rule.metric_text)} {e(rule.comparison)} {e(rule.value_text)}</td>"
                       f"<td>{e(rule.deadline.isoformat() if rule.deadline else 'any time')}</td><td class='mono small{' stale' if r.get('stale') else ''}'>{e(r['latest'])}{' · old' if r.get('stale') else ''}</td>"
                       f"<td>{'<b>yes</b>' if r['met'] else 'no'}</td></tr>")
        out.append("</tbody></table></div>")
    if sheet and sheet.problems:
        out.append("<p class='warn small'>Rules too vague to check: " + e("; ".join(sheet.problems)) + "</p>")
    if app_parts:   # the app shows the same thing as "The 12 steps", in plainer words
        out.append(ap.get("work", ""))
    else:
        out.append(f"<details id='gk-{e(t)}'><summary><b>Gatekeeper: which steps may start</b></summary><table><thead><tr><th>Step</th><th>Allowed</th><th>Why</th></tr></thead><tbody>")
        for step in gatekeeper.STEPS:
            if step in n["gate"]:
                ok, reason = n["gate"][step]
                out.append(f"<tr><td>{e(step)}</td><td class='{'good' if ok else 'warn'}'>{'yes' if ok else 'BLOCKED'}</td><td>{e(reason)}</td></tr>")
        out.append("</tbody></table></details>")
    if app_parts and (n["metrics"] or n["cards"]):
        out.append("<h2>The numbers</h2>" + why("What the company has reported, how your estimates compare with the "
                                                "Street's, and the earnings card for the next print."))
    if n["metrics"]:
        out.append("<h3>Latest reported numbers</h3><table><thead><tr><th>Metric</th><th>Value</th><th>Public on</th><th>Source</th></tr></thead><tbody>")
        for k, (d, v, src) in sorted(n["metrics"].items()):
            old = (as_of - d).days > STALE_METRIC_DAYS
            out.append(f"<tr{' class=stale' if old else ''}><td>{e(k)}</td><td class='mono'>{v:g}</td><td>{d.isoformat()}"
                       f"{' · ' + str((as_of - d).days) + ' days old' if old else ''}</td><td class='small'>{src_cell(src)}</td></tr>")
        out.append("</tbody></table>")
    out.append(render_numbers(n, as_of))
    for card in n["cards"]:
        if card.stem.endswith("_score"):
            continue
        out.append(f"<h3>Earnings card: {e(card.stem)}</h3>" + md(read(card)))
        try:
            pb = earnings.playbook(card, as_of=as_of)
            if pb["print_date"] and pb["print_date"] <= as_of.isoformat():
                out.append("<div class='card'>" + md(earnings.score_card(card, as_of=as_of)) + "</div>")
            if pb["move"] is not None or pb["trigger_fired"] is not None or pb["problems"] or pb["implied"] is not None:
                out.append("<div class='card'>" + md(earnings.render_playbook(pb)) + "</div>")
        except Exception as ex:  # a half-filled card must not break the page
            out.append(f"<p class='warn small'>Couldn't score this card: {e(str(ex))}</p>")
    if n["check_reports"]:
        d, p = n["check_reports"][0]
        verdict = "PASS" if "PASS" in read(p)[:400] else "see report"
        out.append(f"<p class='small'>Latest Checker report: {e(p.name)} ({verdict})</p>")
    out.append(ap.get("bottom", ""))
    if n["agents"]:
        out.append("<p class='small'>Agent outputs: " + ", ".join(f"<code>{e(a)}</code>" for a in n["agents"]) + "</p>")
    if n["thesis_md"]:
        out.append(f"<details><summary>Your thesis (thesis.md)</summary>{md(n['thesis_md'])}</details>")
    out.append("</div>")
    return "".join(out)


def render_numbers(n: dict, as_of: dt.date) -> str:
    """Your numbers vs the Street (scored after the print) and the base rate for your growth."""
    try:
        vt = variant_table.table(n["dir"], as_of)
        br = base_rates.check(n["dir"], n["dir"].parent.parent)
    except Exception as ex:  # a half-filled estimates file must not break the page
        return f"<p class='warn small'>Couldn't compare your numbers: {e(str(ex))}</p>"
    if not vt["rows"]:
        return ""
    out = ["<h3>Your numbers vs the Street</h3><div class='scroll'><table><thead><tr><th>Metric</th><th>Period</th>"
           "<th>Yours</th><th>Street</th><th>Gap</th><th>Actual</th><th>Closer</th></tr></thead><tbody>"]
    for r in vt["rows"]:
        gap = f"{r['gap_pct']:+.1f}%" if r["gap_pct"] is not None else ""
        wide = " <span class='pill warn'>widest gap</span>" if r["widest"] else ""
        out.append(f"<tr><td>{e(r['metric'])}{wide}</td>"
                   f"<td>{e(r['period'])}</td><td class='mono'>{r['yours']:g}</td>"
                   f"<td class='mono'>{'' if r['street'] is None else format(r['street'], 'g')}</td><td class='mono'>{gap}</td>"
                   f"<td class='mono'>{'' if r['actual'] is None else format(r['actual'], 'g')}</td>"
                   f"<td class='{'good' if r['closer'] == 'you' else 'warn' if r['closer'] == 'Street' else ''}'>{e(r['closer'])}</td></tr>")
    out.append("</tbody></table></div>")
    src = vt["source"] or "no consensus file yet (consensus.csv, or a BBG EE export in raw/)"
    score = f" So far you were closer {vt['you_closer']} of {vt['scored']} time(s)." if vt["scored"] else ""
    src_txt = (f"<span title='{e(src)}'>{e(export_name(Path(src).name))}</span>" if vt["source"] else e(src))
    out.append(f"<p class='small muted'>Street numbers: {src_txt}. Private licensed data: never publish.{score}</p>")
    for r in br["rows"]:
        tone = {"common": "good", "unusual": "warn", "rare": "crit"}[r["verdict"]]
        out.append(f"<p class='small'><b>Base rate:</b> your revenue path ({r['from']} to {r['to']}) is "
                   f"<b>{r['growth_pct']:.0f}% a year</b>. Of {e(r['table'])}, <b class='{tone}'>{r['share_pct']:g}%</b> grew "
                   f"sales at least about that fast over 3 years ({r['verdict']}). "
                   f"<span class='muted'>{e(br['source'])}</span></p>")
    if not br["rows"] and br["problems"]:
        out.append(f"<p class='small muted'>Base rate: {e(br['problems'][0])}.</p>")
    return "".join(out)


def render_bear_one(n: dict, heading: bool = True) -> str:
    """One name's bear panel: each persona's point and whether you've rebutted it."""
    if not n["bear"]:
        return ""
    done = sum(b["rebutted"] for b in n["bear"])
    out = [f'<h2><a href="#name-{e(n["ticker"])}">{e(n["ticker"])}</a> <span class="muted small">{done} of {len(n["bear"])} rebutted</span></h2>'
           if heading else f'<h3>Bear panel <span class="muted small">{done} of {len(n["bear"])} rebutted</span></h3>',
           '<div class="grid2">']
    for b in n["bear"]:
        state = '<span class="pill good">rebutted</span>' if b["rebutted"] else '<span class="pill warn">needs your rebuttal</span>'
        out.append(f'<div class="card"><div class="row"><b>{e(b["persona"])}</b><span class="mono">{e(b["probability"])}</span></div>'
                   f'<p>{inline(b["argument"])}</p>'
                   + (f'<details><summary class="small">How the bear gets there ({len(b["reasoning"])} steps)</summary><ol class="small">'
                      + "".join(f"<li>{inline(x)}</li>" for x in b["reasoning"]) + "</ol></details>" if b.get("reasoning") else "")
                   + f'<p class="small"><b>Falsification test:</b> {inline(b["test"])}</p>'
                   f'<p class="small">{state} {inline(b["rebuttal"]) if b["rebutted"] else ""}</p></div>')
    out.append("</div>")
    return "".join(out)


def render_bears(g: dict) -> str:
    return "".join(render_bear_one(n) for n in g["names"]) or '<p class="muted">No bear panels yet (names/TICKER/agents/bear_panel.md).</p>'


def render_monitor(g: dict) -> str:
    out = [f'<p>Checked {g["checked"]} open idea(s) (Watch, Long, Short) as of {g["as_of"].isoformat()}. '
           'Alerts are information only. Every decision is yours.</p>']
    if g["alerts"]:
        out.append("<table><thead><tr><th>Alert</th><th>Ticker</th><th>What fired</th></tr></thead><tbody>")
        out += [f"<tr><td>{pill(a.kind)}</td><td><a href='#name-{e(a.ticker)}'>{e(a.ticker)}</a></td><td>{e(a.message)}</td></tr>" for a in g["alerts"]]
        out.append("</tbody></table>")
    else:
        out.append("<p class='good'>No alerts. Nothing fired.</p>")
    if g["gaps"]:
        out.append("<h3>Data gaps (rules that couldn't be checked)</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in g["gaps"]) + "</ul>")
    if g["past_alerts"]:
        out.append("<h3>Past alert files</h3><ul>" + "".join(f"<li><code>alerts/{e(p.name)}</code></li>" for _, p in g["past_alerts"]) + "</ul>")
    return "".join(out)


def render_calls(g: dict) -> str:
    s = g["scored"]
    if not s:
        return '<p class="muted">No calls logged yet (calls/call_log.csv).</p>'
    o = s["overall"]
    out = ['<div class="tiles">', tile("Closed calls", str(o["n"]) if o else "0"),
           tile("Accuracy score (Brier)", f'{o["brier"]:.3f}' if o else "-"),
           tile("Hit rate", f'{o["hit_rate"]:.0f}%' if o else "-"),
           tile("Calibration", f'<span style="font:600 15px/1.4 Inter,system-ui,sans-serif">{e(score_calls.verdict(o))}</span>' if o else "-"),
           tile("Open calls", str(len(s["open"]))), "</div>",
           '<p class="small muted">Accuracy score (Brier score): it punishes being confidently wrong. 0 is perfect; 0.25 is what '
           'you would get by always saying 50%; lower is better. The chart puts how sure you said you were (across) against how '
           'often you were right (up). On the dashed line means your % can be trusted; below it means you were overconfident.</p>',
           '<div class="grid2"><div>', calibration_chart(s["buckets"]), "</div><div>"]
    if s["buckets"]:
        out.append("<table><thead><tr><th>Confidence</th><th>Calls</th><th>Said</th><th>Right</th><th>Accuracy score</th></tr></thead><tbody>")
        out += [f"<tr><td>{b['range']}</td><td>{b['n']}</td><td>{b['avg_conf']:.0f}%</td><td>{b['hit_rate']:.0f}%</td><td>{b['brier']:.3f}</td></tr>" for b in s["buckets"]]
        out.append("</tbody></table>")
    for key in ("direction", "style"):
        groups = {k: v for k, v in s["by"].get(key, {}).items() if v}
        if groups:
            out.append(f"<h4>By {key}</h4><table><tbody>" + "".join(
                f"<tr><td>{e(k)}</td><td>{v['n']} call(s)</td><td>Brier {v['brier']:.3f}</td><td>{e(score_calls.verdict(v))}</td></tr>" for k, v in groups.items()) + "</tbody></table>")
    out.append("</div></div>")
    if s["overdue"]:
        out.append("<h3 class='warn'>Past their horizon with no outcome</h3><ul>" + "".join(f"<li>{e(x)}</li>" for x in s["overdue"]) + "</ul>")
    cols = ["call_id", "ticker", "status", "direction", "style", "open_date", "confidence_pct", "horizon_months", "catalyst_date", "close_date", "outcome", "thesis"]
    out.append("<h3>Every call</h3><div class='scroll'><table><thead><tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr></thead><tbody>")
    for r in g["call_rows"]:
        out.append("<tr>" + "".join(f"<td>{e(r.get(c) or '')}</td>" for c in cols) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def render_x(pod: Path, links: bool = False) -> str:
    """links=False on the static page (it never carries outside links); the local app shows them as links."""
    accts = xlog.accounts(pod)
    if not accts:
        return ""
    c = xlog.counts(pod)
    items = []
    for a in sorted(accts, key=lambda r: (-c.get(r["handle"].lower(), (0, ""))[0], r["handle"].lower())):
        n, last = c.get(a["handle"].lower(), (0, ""))
        url = a.get("url") or f"https://x.com/{a['handle']}"
        safe = url if re.match(r"^https://(x|twitter)\.com/[A-Za-z0-9_]{1,15}$", url) else "#"
        tag = (f"<a href='{e(safe)}' target='_blank' rel='noopener noreferrer'>@{e(a['handle'])}</a>" if links
               else f"<span>@{e(a['handle'])}</span>")
        items.append(tag
                     + (f" <span class='muted small'>{n}</span>" if n else ""))
    recent = sorted(xlog.log(pod), key=lambda r: r.get("date", ""), reverse=True)[:5]
    out = [f"<h2>X accounts you follow ({len(accts)})</h2><div class='card'><div class='xaccts'>{' '.join(items)}</div>"]
    if recent:
        out.append("<h3>Latest logged posts</h3><ul class='small'>" + "".join(
            f"<li>{e(r.get('date', ''))} <b>@{e(r.get('account', ''))}</b> {e(r.get('summary', ''))}"
            f"{' · ' + e(r['tickers']) if r.get('tickers') else ''}</li>" for r in recent) + "</ul>")
    out.append("<p class='small muted'>List: desk/x_accounts.csv. Log a post: <code>python3 tools/xlog.py add URL "
               "\"summary\" TICKERS</code>. Numbers are posts logged per account.</p></div>")
    return "".join(out)


def render_desk(g: dict, app: bool = False) -> str:
    """app=True: the weekly review is left out (it's on Today) and each part gets a plain line on what it's for."""
    why = (lambda t: f"<p class='purpose'>{t}</p>") if app else (lambda t: "")
    out = ["<h2>Coming up (next 60 days)</h2>" + why("Dated events across the book and what each one tests.")]
    if g["upcoming"]:
        out.append("<table><thead><tr><th>Date</th><th>Ticker</th><th>Event</th><th>What it tests</th></tr></thead><tbody>")
        out += [f"<tr><td style='white-space:nowrap'>{d.isoformat()}</td><td>{e(t)}</td><td>{e(strip_tags(ev))}</td>"
                f"<td>{e(strip_tags(w))}</td></tr>" for d, t, ev, w in g["upcoming"]]
        out.append("</tbody></table>")
    else:
        out.append("<p class='muted'>Nothing dated in the next 60 days (add events to desk/calendar.csv, or a main catalyst "
                   "date to a rules sheet).</p>")
    parts = [("Latest weekly review", g.get("weekly", []), "No weekly review yet (built on Sundays by daily.sh, "
              "or: python3 tools/review.py weekly).", "")] if not app else []
    parts += [("This week's radar" + ("" if app else " (A1)"), g["radar"], "No radar yet. Run it with the button above.",
               "New ideas, short candidates and hedges from the weekly radar. You decide which become names."),
              ("Last sparring session" + ("" if app else " (A0)"), g["spar"], "No sparring session yet.",
               "The log of your last argument with the sparring partner: what you said, what it pushed back on."),
              ("Alternative data this week", g["digest"], "No alternative data digest yet (it is built by daily.sh).",
               "Free outside data (web traffic, hiring, prediction markets, GPU rental prices, Taiwan monthly sales): "
               "the biggest moves this week.")]
    for title, items, empty, purpose in parts:
        out.append(f"<h2>{title}</h2>" + why(purpose))
        if items:
            d, p = items[0]
            out.append(f"<p class='small muted'>{e(p.name)}</p><div class='card'>{md(read(p))}</div>")
        else:
            out.append(f"<p class='muted'>{empty}</p>")
    out.append(render_x(g["pod"], links=g.get("x_links", False)))
    return "".join(out)


def render_evals(g: dict) -> str:
    if not g["evals"]:
        return ('<p class="muted">No skill eval run yet. In Terminal: <code>python3 tools/skill_eval.py grade-all --save</code></p>')
    d, p = g["evals"][0]
    return f"<p class='small muted'>{e(p.name)}</p><div class='card'>{md(read(p))}</div>"


def render(g: dict, demo: bool = False, extra_pages=None, name_extra=None, extra_head: str = "",
           footer: str = "", order=None, only=None) -> str:
    """extra_pages / name_extra / extra_head / only are used only by the local app (tools/pod_app.py).
    The static page this tool writes never has them: it stays read-only, with no buttons or forms.
    only: list of (key, label) tabs to show, in order; pages it leaves out are not rendered."""
    as_of = g["as_of"]
    tabs = [("board", "Idea board"), ("names", "Names"), ("bears", "Bear panels"), ("monitor", "Monitor"),
            ("calls", "Calls"), ("positions", "Portfolio"), ("desk", "Desk"), ("evals", "Skill evals")]
    tabs += [(k, label) for k, label, _ in (extra_pages or [])]
    if only:
        tabs = list(only)
    if order:
        rank = {k: i for i, k in enumerate(order)}
        tabs.sort(key=lambda kv: rank.get(kv[0], len(rank)))
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in tabs)
    banner = '<div class="banner">Demo: FAKE sample data only (made-up companies)</div>' if demo else ""
    chips = "".join(f'<a href="#name-{e(n["ticker"])}" style="color:{STATUS_COLOR[n["status"]]}">{e(n["ticker"])}</a>' for n in g["names"])

    def names_html():
        return ((f'<h1>Names</h1><nav class="chips" aria-label="Pick a name">{chips}</nav>' if g["names"] else "") +
                "".join(render_name(n, as_of, name_extra(n) if name_extra else "") for n in g["names"])
                or '<p class="muted">No names yet. Start one with tools/new_name.py TICKER.</p>')
    pages = {   # built only for the tabs shown
        "board": lambda: "<h1>Idea board</h1>" + render_board(g),
        "names": names_html,
        "bears": lambda: "<h1>Bear panels</h1>" + render_bears(g),
        "monitor": lambda: "<h1>Monitor alerts</h1>" + render_monitor(g),
        "calls": lambda: "<h1>Call log and calibration</h1>" + render_calls(g),
        "positions": lambda: "<h1>Portfolio</h1>" + portfolio.render(g["pod"], as_of, g["pos"][1], g["pos"][2]),
        "desk": lambda: "<h1>Desk</h1>" + render_desk(g),
        "evals": lambda: "<h1>Skill evals</h1>" + render_evals(g),
    }
    for k, _, html_ in extra_pages or []:
        pages[k] = (lambda h=html_: h)
    body = "".join(f'<section class="page" id="{k}">{pages[k]()}</section>' for k, _ in tabs)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Telesto Research · {as_of.isoformat()}</title><link rel="icon" href="{FAVICON}"><style>{CSS}</style><script>{JS}</script>{extra_head}</head><body>'
            f'<header class="top"><a class="brand" href="#{tabs[0][0]}">{MARK_SVG}<div><div class="wm">Telesto Research</div><div class="sub">As of {as_of.strftime("%A %d %B %Y")} · research only, no trading</div></div></a>'
            f'<nav class="tabs" aria-label="Pod screens">{nav}</nav></header><main>{banner}{body}</main>'
            + (f'<footer>{footer}</footer>' if footer else
               '<footer>Built by tools/dashboard.py from the pod\'s files. Read-only: trades happen in Alpaca, by you.</footer>')
            + '</body></html>\n')


def demo_pod(tmp: Path) -> Path:
    """A throwaway pod made only of the FAKE examples, so you can see every screen filled in."""
    pod = tmp / "pod"
    for name in ("FAKECO", "FAKEMART"):
        shutil.copytree(POD / "examples" / name, pod / "names" / name)
    (pod / "data" / "prices").mkdir(parents=True)
    shutil.copy(POD / "examples" / "prices" / "FAKECO.csv", pod / "data" / "prices" / "FAKECO.csv")
    (pod / "calls").mkdir()
    shutil.copy(POD / "examples" / "FAKECO" / "call_log_FAKE.csv", pod / "calls" / "call_log.csv")
    for sub in ("sectors", "templates"):
        shutil.copytree(POD / sub, pod / sub)
    return pod


def build(pod: Path, as_of: dt.date, out: Path, demo: bool = False) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(gather(pod, as_of), demo=demo), encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of", help="YYYY-MM-DD (default today)")
    ap.add_argument("--out", help="output file (default dashboard/index.html, or dashboard/demo.html with --demo)")
    ap.add_argument("--demo", action="store_true", help="build from the FAKE examples only")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.demo:
        as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date(2026, 12, 4)
        with tempfile.TemporaryDirectory() as tmp:
            out = build(demo_pod(Path(tmp)), as_of, Path(a.out) if a.out else pod / "dashboard" / "demo.html", demo=True)
    else:
        as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
        out = build(pod, as_of, Path(a.out) if a.out else pod / "dashboard" / "index.html")
    print(f"Dashboard written: {out}\nOpen it in your browser (on a Mac: open {out}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
