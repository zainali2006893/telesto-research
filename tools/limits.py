"""Limits to growth, shown as KPIs (an idea Alix Pasquet credits to Steve Mandel: track what will stop a company's
growth, and get out when it hits it).

No AI. The limits themselves come from the limits-to-growth analyst as a DRAFT (names/T/agents/limits.md); once Zain
approves it, it lives in names/T/report/limits.md and this tool reads it. Each limit is one block:

    ## Limit 1: Margins capped by chip yield
    - Metric: gross_margin_pct            (a metric name in names/T/metrics.csv, so the app can track it)
    - Now: 38 [src: ...]                  (the latest known value, tagged; metrics.csv wins when it has one)
    - Bites at: below 35                  (the level where the limit starts to hold growth back; "set by you" = blank)
    - Lifts at: above 45                  (optional: the level where the limit is loosening)
    - Applies to: this company            (or: whole sector)
    - Why it matters: ...
    - Watch for: ...; ...
    - Deadline: 2027-06-30                (optional)

Status per limit, from the latest number: HIT (past the bite level), NEAR (within 10% of it), LIFTING (past the lift
level), OK, or NO LEVEL / NO NUMBER. Information only: it never says what to do with a position.

    python3 tools/limits.py show names/CBRS        # the limits and their status
    python3 tools/limits.py check names/CBRS/agents/limits.md
"""
from __future__ import annotations

import argparse
import csv
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

NEAR = 0.10          # within 10% of the bite level counts as near
FIELDS = ["Metric", "Now", "Bites at", "Lifts at", "Applies to", "Why it matters", "Watch for", "Deadline"]
_CMP = re.compile(r"(?i)(below|under|less than|<=?|above|over|more than|>=?)\s*\$?\s*(-?\d[\d,]*\.?\d*)\s*(%|x|bn|m|k)?")
_NUM = re.compile(r"(?<![\w.])(-?\d[\d,]*\.?\d*)\s*(%|x|bn|m|k)?")
LOW = {"below", "under", "less than", "<", "<="}
STATUS_WORD = {"hit": "Hit", "near": "Near", "lifting": "Lifting", "ok": "OK",
               "nolevel": "No level set", "nonumber": "No number yet"}
STATUS_CLASS = {"hit": "crit", "near": "warn", "lifting": "good", "ok": "good", "nolevel": "muted", "nonumber": "muted"}
STATUS_HELP = {"hit": "past the level where it holds growth back",
               "near": "within 10% of the level where it bites",
               "lifting": "past the level where the limit is loosening",
               "ok": "clear of the level where it bites",
               "nolevel": "no bite level written yet: set one when you approve or edit",
               "nonumber": "no number for this metric yet: add it to metrics.csv or the Now line"}


def _field(block: str, name: str) -> str:
    m = re.search(rf"(?im)^\s*[-*]\s*\**{re.escape(name)}\**\s*:\s*(.*)$", block)
    return m.group(1).strip() if m else ""


def comparison(s: str) -> tuple[str, float] | None:
    """'below 35%' -> ('below', 35.0); 'set by you' -> None."""
    m = _CMP.search(s or "")
    if not m:
        return None
    return ("below" if m.group(1).lower() in LOW else "above"), float(m.group(2).replace(",", ""))


def number(s: str) -> float | None:
    s = re.sub(r"\[[^\]]*\]", " ", s or "")          # drop tags like [src: 10-Q p.4]
    m = _NUM.search(s)
    return float(m.group(1).replace(",", "")) if m else None


def parse(text: str) -> list[dict]:
    """Every '## Limit N: title' block -> a dict of its fields (missing ones are '')."""
    out = []
    parts = re.split(r"(?m)^##\s+", text or "")
    for part in parts[1:]:
        title, _, body = part.partition("\n")
        m = re.match(r"(?i)limit\s*\d*\s*[:.\-]?\s*(.*)", title.strip())
        if not m:
            continue
        d = {"title": m.group(1).strip() or title.strip(), "body": body}
        for f in FIELDS:
            d[f.lower().replace(" ", "_")] = _field(body, f)
        r = re.search(r"(?is)Reasoning:\s*(.*)", body)
        d["reasoning"] = r.group(1).strip() if r else ""
        out.append(d)
    return out


def latest_metric(name_dir: Path, metric: str) -> tuple[float, str] | None:
    """(value, 'date · source') from the newest metrics.csv row for this metric, or None."""
    p = name_dir / "metrics.csv"
    if not metric or not p.exists():
        return None
    best = None
    with p.open(newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            if (row.get("metric") or "").strip().lower() != metric.strip().lower():
                continue
            try:
                v = float(str(row.get("value", "")).replace(",", "").rstrip("%"))
            except ValueError:
                continue
            if best is None or (row.get("date") or "") >= best[2]:
                best = (v, f"{row.get('date', '')} · {row.get('source', 'metrics.csv')}", row.get("date") or "")
    return (best[0], best[1]) if best else None


def status(limit: dict, value: float | None) -> str:
    bite = comparison(limit.get("bites_at", ""))
    lift = comparison(limit.get("lifts_at", ""))
    if value is None:
        return "nonumber"
    if not bite:
        if lift and ((value > lift[1]) if lift[0] == "above" else (value < lift[1])):
            return "lifting"
        return "nolevel"
    side, lvl = bite
    if (value < lvl) if side == "below" else (value > lvl):
        return "hit"
    if lift and ((value > lift[1]) if lift[0] == "above" else (value < lift[1])):
        return "lifting"
    if abs(value - lvl) <= abs(lvl) * NEAR:
        return "near"
    return "ok"


def evaluate(limits: list[dict], name_dir: Path) -> list[dict]:
    """Adds 'value', 'value_from' and 'status' to each limit."""
    out = []
    for lim in limits:
        got = latest_metric(name_dir, lim.get("metric", ""))
        if got:
            value, src = got
            src = "metrics.csv " + src
        else:
            value, src = number(lim.get("now", "")), "the approved text"
        out.append({**lim, "value": value, "value_from": src, "status": status(lim, value)})
    return out


def approved_text(name_dir: Path) -> str:
    p = name_dir / "report" / "limits.md"
    if not p.exists():
        return ""
    raw = p.read_text(encoding="utf-8", errors="replace")
    return re.sub(r"^<!-- telesto-report .*? -->\n?", "", raw)


def for_name(name_dir: Path) -> list[dict]:
    return evaluate(parse(approved_text(name_dir)), name_dir)


def alerts(names: list[dict]) -> list[tuple[str, dict]]:
    """(ticker, limit) for every approved limit that is hit, near or lifting: Morning's to-do list."""
    out = []
    for n in names:
        for lim in for_name(n["dir"]):
            if lim["status"] in ("hit", "near", "lifting"):
                out.append((n["ticker"], lim))
    order = {"hit": 0, "near": 1, "lifting": 2}
    return sorted(out, key=lambda x: order[x[1]["status"]])


def check(text: str) -> list[str]:
    """Problems with a limits draft (check_agent_output A13 uses this)."""
    lims = parse(text)
    if not lims:
        return ["no '## Limit N: <name>' sections"]
    if len(lims) > 6:
        return [f"{len(lims)} limits: keep to the 6 that matter most"]
    out = []
    for lim in lims:
        who = f"Limit '{lim['title'][:40]}'"
        for f in ("metric", "applies_to", "why_it_matters"):
            if not lim[f]:
                out.append(f"{who}: missing '{f.replace('_', ' ').capitalize()}:'")
        b = lim["bites_at"]
        if not b:
            out.append(f"{who}: missing 'Bites at:' (a level, or 'set by you')")
        elif not comparison(b) and "set by you" not in b.lower():
            out.append(f"{who}: 'Bites at:' needs 'below N' or 'above N' (or 'set by you')")
        if lim["lifts_at"] and not comparison(lim["lifts_at"]) and "set by you" not in lim["lifts_at"].lower():
            out.append(f"{who}: 'Lifts at:' needs 'below N' or 'above N'")
        now = lim["now"]
        if now and number(now) is not None and not re.search(r"\[(src|calc|skip|tracker|macro|web|your view)", now, re.I):
            out.append(f"{who}: the 'Now:' number has no tag (cite or drop)")
        a = lim["applies_to"].lower()
        if a and not ("company" in a or "sector" in a):
            out.append(f"{who}: 'Applies to:' is 'this company' or 'whole sector'")
    return out


CSS = """
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;margin:8px 0}
.kpi{border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--card)}
.kpi .t{font-weight:700}.kpi .v{font-size:22px;font-weight:700;margin:4px 0}
.kpi .pill{float:right;font-size:12px;font-weight:700;padding:2px 8px;border-radius:99px;border:1px solid currentColor}
.kpi .s{font-size:12.5px;margin-top:4px}.kpi.sector{opacity:.85}
"""


def _fmt(v: float | None) -> str:
    if v is None:
        return "–"
    return f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"


def cards_html(limits: list[dict]) -> str:
    e = html.escape
    own = [x for x in limits if "sector" not in x.get("applies_to", "").lower()]
    shared = [x for x in limits if "sector" in x.get("applies_to", "").lower()]

    def card(x):
        st = x["status"]
        lift = f" · loosening {e(x['lifts_at'])}" if x.get("lifts_at") else ""
        watch = f"<div class='s'><b>Watch for:</b> {e(x['watch_for'])}</div>" if x.get("watch_for") else ""
        dl = f"<div class='s muted'>By {e(x['deadline'])}</div>" if x.get("deadline") else ""
        return (f"<div class='kpi{' sector' if x in shared else ''}'><span class='pill {STATUS_CLASS[st]}' "
                f"title='{e(STATUS_HELP[st])}'>{STATUS_WORD[st]}</span><div class='t'>{e(x['title'])}</div>"
                f"<div class='v'>{_fmt(x['value'])} <span class='small muted'>{e(x.get('metric', ''))}</span></div>"
                f"<div class='s'>Bites {e(x.get('bites_at') or 'no level yet')}{lift}</div>"
                f"<div class='s'><b>Why it matters:</b> {e(x.get('why_it_matters', ''))}</div>{watch}{dl}"
                f"<div class='s muted'>Number from {e(x['value_from'])}</div></div>")
    out = ""
    if own:
        out += "<div class='small muted'>Limits for this company</div><div class='kpis'>" + "".join(map(card, own)) + "</div>"
    if shared:
        out += ("<div class='small muted'>Limits the whole sector shares (they don't set this name apart)</div>"
                "<div class='kpis'>" + "".join(map(card, shared)) + "</div>")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show", "check"])
    ap.add_argument("path")
    a = ap.parse_args(argv)
    p = Path(a.path)
    if a.cmd == "check":
        probs = check(p.read_text(encoding="utf-8"))
        print("PASS" if not probs else "FAIL\n" + "\n".join(f"- {x}" for x in probs))
        return 0 if not probs else 1
    lims = for_name(p)
    if not lims:
        print(f"No approved limits in {p}/report/limits.md yet.")
        return 0
    for x in lims:
        print(f"[{STATUS_WORD[x['status']]:>13}] {x['title']}: {_fmt(x['value'])} {x['metric']} (bites {x['bites_at'] or '-'})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
