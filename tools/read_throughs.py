"""Read-throughs: when a company on your supply-chain map files, reports or prints Taiwan monthly revenue,
log the FACTS for every name you linked to it. No AI, no judgement, same answer every time.

House rules it keeps:
  - Facts only (rule 1 allows mechanical parsers before your first read). It never says what a fact means
    for the next quarter: that is an opinion, so it waits for your first read (A9 link hunter judges it).
  - Cite or drop (rule 2): every number carries its tag. Filing facts come from the source company's own
    metrics.csv rows and its A2 fact base (already quoted and checked), tagged [src: SOURCE:date/file], which
    the Checker can verify against that company's raw/ files. Taiwan monthly revenue is tagged
    [tracker: twrev:<code> DATE]. A number whose source isn't a raw/ file says so: "(not a raw/ file: check it)".
  - Never your words (rule 4): it reads desk/supply_chain_map.md and writes only
        names/<TICKER>/agents/read_throughs.md          per name (agents/ is where generated files go)
        data/read_throughs/index.csv                    every entry, for the Today feed and the name banner
        data/read_throughs/digest.md                    the last 60 days, for A0, A1 and the map coach
        data/read_throughs/map_gaps.md                  tools/supply_map.py's gap list, for the map coach
  - Point in time (rule 7): each entry is dated the day its data arrived (the raw/ folder date, or the day the
    Taiwan print was public); --as-of DATE leaves out anything later.

What counts as an event:
  filing   a dated raw/ folder of a company that has a names/ folder holding results or news (a 10-Q, 10-K,
           8-K or 6-K, a press release, a transcript; a folder of insider forms alone doesn't count): the file
           types, the metrics.csv rows dated that day (with the previous value of the same metric) and the fact
           base rows sourced from that day's files. Bloomberg and Capital IQ files are named, never their numbers.
  twrev    a Taiwan monthly revenue print (tools/trackers.py tw_revenue): revenue, year-on-year, month-on-month
           and year-to-date change, for every name linked to TW:<code> on your map (or listed with that code in
           the sector pack's tw_revenue "tickers").

Files are only rewritten when their content changes, so the app doesn't refresh for nothing.

Usage:
    python3 tools/read_throughs.py build [--as-of DATE] [--days 120]
    python3 tools/read_throughs.py show NBIS
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_agent_output as cao  # noqa: E402
import rules_sheet as rs  # noqa: E402
import sector_pack  # noqa: E402
import supply_map  # noqa: E402

POD = Path(__file__).resolve().parent.parent
OUT_NAME = "read_throughs.md"
INDEX_FIELDS = ["date", "source", "target", "relation", "kind", "headline", "id"]
LICENSED = re.compile(r"(?i)(^|_)(BBG|CIQ|BLOOMBERG|CAPIQ)(_|$)")
SKIP_RAW = {"README.md", "raw_manifest.json"}
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Files that carry results or company news: a folder holding only insider forms (Form 4, 144) is left out.
RESULTS = re.compile(r"(?i)SEC_(10Q|10K|8K|20F|6K|40F|EX99|S1|F1|424B)|TRANSCRIPT|CALL|RELEASE|PRESENTATION")
MAX_FACTS = 12
DIGEST_DAYS = 60


@dataclass
class Event:
    date: dt.date
    source: str              # ticker or TW:code
    kind: str                # filing | twrev
    headline: str
    facts: list[str] = field(default_factory=list)
    detail: list[str] = field(default_factory=list)   # file names, source lines

    @property
    def id(self) -> str:
        return "rt-" + hashlib.sha256(f"{self.date}|{self.source}|{self.kind}|{self.headline}".encode()).hexdigest()[:10]


# ---------------------------------------------------------------- events

def file_kind(name: str, ticker: str) -> str:
    """'NVDA_SEC_10Q_2026Q3.txt' -> 'SEC 10Q'; 'NVDA_TRANSCRIPT_2026Q3.txt' -> 'TRANSCRIPT'."""
    stem = Path(name).stem
    parts = [p for p in re.split(r"_+", stem) if p]
    if parts and parts[0].upper() == ticker.upper():
        parts = parts[1:]
    if not parts:
        return "file"
    if parts[0].upper() == "SEC" and len(parts) > 1:
        return f"SEC {parts[1].upper()}"
    return parts[0].upper()


def _metrics(name_dir: Path) -> list[dict]:
    p = name_dir / "metrics.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f)]


def _src_tag(ticker: str, source: str, name_dir: Path) -> str:
    """A metrics.csv source -> '[src: T:date/file]' when it names a raw/ file, else a plain warning."""
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2}/[^\s(]+)", source or "")
    if m and (name_dir / "raw" / m.group(1)).is_file():
        return f"[src: {ticker}:{m.group(1)}]"
    return f"(source: {(source or 'not given').strip()[:160]}; not a raw/ file: check it before you cite it)"


def _fact_rows(name_dir: Path, day: str) -> list[str]:
    """A2 fact base rows of the source company whose source is one of that day's raw files."""
    p = name_dir / "agents" / "fact_base.md"
    if not p.exists():
        return []
    head, body = cao.table_rows(cao.strip_comments(p.read_text(encoding="utf-8")))
    need = ["claim", "value", "period", "exact quote", "source"]
    if any(c not in head for c in need):
        return []
    ix = {c: head.index(c) for c in need + (["unit"] if "unit" in head else [])}
    t = name_dir.name
    out = []
    for row in body:
        if len(row) < len(head) or not row[ix["source"]].strip().startswith(day + "/"):
            continue
        if LICENSED.search(row[ix["source"]]):
            continue
        quote = re.sub(r"\[src:\s*(\d{4}-\d{2}-\d{2}/)", lambda m_: f"[src: {t}:{m_.group(1)}", row[ix["exact quote"]])
        value = re.sub(r"\s*\[[a-z]+:?[^\]]*\]", "", row[ix["value"]]).strip()
        unit = row[ix["unit"]].strip() if "unit" in ix else ""
        blank = ("", "n/a", "none", "-")
        if value.lower() in blank:
            value = ""
        elif unit.lower() not in blank and not (unit.startswith("%") and value.endswith("%")):
            value = f"{value} {unit}"
        what = ", ".join(x for x in (value, row[ix["period"]].strip()) if x.lower() not in blank)
        out.append(f"{row[ix['claim']].strip()}" + (f" ({what})" if what else "") + f": {quote.strip()}")
    return out


def filing_events(pod: Path, sources: set[str], start: dt.date, as_of: dt.date) -> list[Event]:
    out = []
    for t in sorted(sources):
        d = pod / "names" / t
        raw = d / "raw"
        if not raw.is_dir():
            continue
        metrics = _metrics(d)
        for folder in sorted(raw.iterdir()):
            if not folder.is_dir() or not DATE_DIR.match(folder.name):
                continue
            day = dt.date.fromisoformat(folder.name)
            if day < start or day > as_of:
                continue
            files = sorted(p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")
                           and p.name not in SKIP_RAW)
            if not any(RESULTS.search(f) for f in files):   # insider forms alone are not a read-through
                continue
            kinds: dict[str, int] = {}
            for f in files:
                k = file_kind(f, t)
                kinds[k] = kinds.get(k, 0) + 1
            ev = Event(day, t, "filing", "new files: " + ", ".join(f"{n}x {k}" for k, n in sorted(kinds.items())))
            ev.detail = [f"Files: " + ", ".join(f"{t}:{folder.name}/{f}" for f in files[:12])
                         + (f" (+{len(files) - 12} more)" if len(files) > 12 else "")]
            for r in metrics:
                if (r.get("date") or "")[:10] != folder.name or LICENSED.search(r.get("source", "")):
                    continue
                metric, value = (r.get("metric") or "").strip(), (r.get("value") or "").strip()
                prev = [x for x in metrics if (x.get("metric") or "").strip() == metric and (x.get("date") or "")[:10] < folder.name]
                prev_txt = ""
                if prev:
                    p0 = sorted(prev, key=lambda x: x["date"])[-1]
                    prev_txt = (f" (previous: {p0['value'].strip()} on {p0['date'][:10]} "
                                f"{_src_tag(t, p0.get('source', ''), d)})")
                ev.facts.append(f"{metric}: {value} {_src_tag(t, r.get('source', ''), d)}{prev_txt}")
            ev.facts += [f"From {t}'s fact base: {x}" for x in _fact_rows(d, folder.name)]
            if not ev.facts:
                ev.facts.append(f"No numbers pulled yet. {t}'s metrics.csv has no rows dated {folder.name}, and its "
                                f"fact base (A2, facts only) has none from these files.")
            ev.facts = ev.facts[:MAX_FACTS]
            out.append(ev)
    return out


TW_PARTS = (("", "revenue", "thousand NTD"), (":yoy_pct", "year on year", "%"), (":mom_pct", "month on month", "%"),
            (":ytd_yoy_pct", "year to date vs last year", "%"))


def twrev_events(pod: Path, codes: set[str], start: dt.date, as_of: dt.date) -> list[Event]:
    p = pod / "data" / "trackers" / "tw_revenue.csv"
    if not p.exists() or not codes:
        return []
    rows: dict[tuple[str, str], dict[str, dict]] = {}
    with open(p, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            m = re.match(r"twrev:(\d{4,6})(:[a-z_]+)?$", (r.get("series") or "").strip().lower())
            if not m or m.group(1) not in codes:
                continue
            try:
                day = dt.date.fromisoformat(r["date"][:10])
            except (KeyError, ValueError):
                continue
            if start <= day <= as_of:
                rows.setdefault((m.group(1), r["date"][:10]), {})[m.group(2) or ""] = r
    out = []
    for (code, day), parts in sorted(rows.items()):
        base = parts.get("") or next(iter(parts.values()))
        month = re.search(r"(\d{4}-\d{2})\s*$", base.get("source", ""))
        name = re.search(r"\),\s*\d+\s+(.+?),\s*\d{4}-\d{2}\s*$", base.get("source", ""))
        label = name.group(1) if name else f"TW:{code}"
        ev = Event(dt.date.fromisoformat(day), f"TW:{code}", "twrev",
                   f"{label}: Taiwan monthly revenue" + (f" for {month.group(1)}" if month else ""))
        for suffix, what, unit in TW_PARTS:
            r = parts.get(suffix)
            if r:
                ev.facts.append(f"{what}: {r['value']} {unit} [tracker: twrev:{code}{suffix} {day}]")
        ev.detail = [f"Source: {base.get('source', '')}"]
        out.append(ev)
    return out


# ---------------------------------------------------------------- who hears about it

def pack_links(pod: Path) -> dict[str, list[str]]:
    """TW code -> tickers listed with it in a sector pack's tw_revenue list (or trackers.json)."""
    out: dict[str, list[str]] = {}
    try:
        entries = sector_pack.tw_revenue_companies(pod)
    except Exception:
        entries = []
    for e in entries:
        ts = e.get("tickers") or []
        ts = ts if isinstance(ts, list) else re.split(r"[,; ]+", str(ts))
        out[str(e.get("code", "")).strip()] = [str(x).strip().upper() for x in ts if str(x).strip()]
    return out


FLIP = {"supplier": "customer", "customer": "supplier", "peer": "peer"}


def targets(m: dict, source: str, pod: Path, packs: dict[str, list[str]]) -> list[tuple[str, str]]:
    """(name with a names/ folder, how it's linked) for one source."""
    out, seen = [], set()
    for ln in supply_map.links(m, source):
        if (pod / "names" / ln.other).is_dir() and ln.other not in seen:
            seen.add(ln.other)
            # ln.relation is what OTHER is to SOURCE; say it from the other side: what SOURCE is to this name
            if ln.relation.startswith("shares"):
                rel = f"{source} and {ln.other} share a bottleneck you wrote down: {ln.relation.split(': ', 1)[1]}"
            else:
                rel = f"{source} is a {FLIP[ln.relation]} of {ln.other}"
            out.append((ln.other, rel))
    if source.startswith("TW:"):
        for t in packs.get(source[3:], []):
            if (pod / "names" / t).is_dir() and t not in seen:
                seen.add(t)
                out.append((t, f"{source} is listed with {t} in the sector pack's Taiwan revenue list"))
    return out


def meaning(relation: str, kind: str = "") -> tuple[str, str]:
    """(what this kind of link can tell you, how much weight it deserves), in plain words. Same answer every time."""
    r = relation.lower()
    if kind == "capex" or "capex" in kind:
        what = ("A customer's capital spending is, in part, its suppliers' future revenue: rising capex usually means "
                "more orders over the next one to three quarters.")
    elif "is a supplier of" in r or kind == "twrev":
        what = ("A supplier's sales tend to lead its customers' shipments by a month to a quarter: strong supplier "
                "sales suggest customers are building more.")
    elif "is a customer of" in r:
        what = "A customer's sales and spending are this company's demand: if the customer grows, orders usually follow."
    elif "peer" in r:
        what = ("A peer's numbers show demand and pricing for the same product. Strength can mean a strong market or "
                "share taken from this company; it cuts both ways.")
    elif "bottleneck" in r:
        what = "Both depend on the same scarce input, so news about it (supply, price) touches both."
    else:
        what = "A company you linked on your map reported something."
    strength = ("How strong: a hint, not proof. One company's numbers include business unrelated to this link, and "
                "timing between them varies.")
    return what, strength


# ---------------------------------------------------------------- writing

def _write_if_changed(p: Path, text: str) -> bool:
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return True


def entry_md(ev: Event, relation: str) -> list[str]:
    return ([f"## {ev.date.isoformat()} · {ev.source} · {ev.headline}", "", f"Id: {ev.id}",
             f"Link: {relation} (your supply-chain map)"] + ev.detail + [""] + [f"- {x}" for x in ev.facts] + [""])


def name_md(ticker: str, entries: list[tuple[Event, str]], m: dict, as_of: dt.date) -> str:
    lines = [f"# Read-throughs for {ticker} (facts only)", "",
             "<!-- Built by tools/read_throughs.py (no AI). Do not edit: it is rebuilt from your supply-chain map and",
             "     the data on file. Each entry is what a company linked to this name filed or printed, with its source.",
             "     What it means for the next 1 to 3 months is a judgement: yours, and A9's after your first read. -->", "",
             f"Point in time: {as_of.isoformat()} · map dated {m.get('date') or 'not dated'} · {len(entries)} entr"
             f"{'y' if len(entries) == 1 else 'ies'}, newest first", ""]
    for ev, rel in entries:
        lines += entry_md(ev, rel)
    if not entries:
        lines.append("Nothing yet: no company linked to this name on your map has filed or printed in the window.")
    return "\n".join(lines).rstrip() + "\n"


def build(pod: Path = POD, as_of: dt.date | None = None, days: int = 120) -> dict:
    """Rebuild every name's read_throughs.md, the index, the digest and the gaps file. Returns a summary."""
    as_of = as_of or dt.date.today()
    start = as_of - dt.timedelta(days=days)
    m = supply_map.load(pod)
    packs = pack_links(pod)
    names = sorted(d.name for d in (pod / "names").glob("*") if d.is_dir()) if (pod / "names").exists() else []
    nodes = set(m["nodes"]) | {o for n in m["nodes"].values() for k in supply_map.LIST_FIELDS for o in getattr(n, k)}
    sources = {t for t in nodes if not t.startswith("TW:") and t in names}
    codes = {t[3:] for t in nodes if t.startswith("TW:")} | {c for c, ts in packs.items() if ts}
    events = filing_events(pod, sources, start, as_of) + twrev_events(pod, codes, start, as_of)
    try:   # big buyers' capex, from SEC XBRL, for companies on your map (the capex ledger saves their facts)
        import capex_ledger
        for d_, t_, head, facts in capex_ledger.capex_events(pod, {t for t in nodes if not t.startswith("TW:")}, start, as_of):
            events.append(Event(d_, t_, "capex", head, facts))
    except Exception:
        pass
    per: dict[str, list[tuple[Event, str]]] = {t: [] for t in names}
    index = []
    for ev in events:
        for t, rel in targets(m, ev.source, pod, packs):
            per.setdefault(t, []).append((ev, rel))
            index.append({"date": ev.date.isoformat(), "source": ev.source, "target": t, "relation": rel,
                          "kind": ev.kind, "headline": ev.headline, "id": ev.id})
    changed = 0
    for t, entries in per.items():
        entries.sort(key=lambda x: (x[0].date, x[0].source), reverse=True)
        out = pod / "names" / t / "agents" / OUT_NAME
        if not entries and not out.exists():
            continue
        changed += _write_if_changed(out, name_md(t, entries, m, as_of))
    index.sort(key=lambda r: (r["date"], r["source"], r["target"]), reverse=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=INDEX_FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(index)
    d = pod / "data" / "read_throughs"
    _write_if_changed(d / "index.csv", buf.getvalue())
    _write_if_changed(d / "digest.md", digest_md(events, per, as_of, m))
    _write_if_changed(d / "map_gaps.md", supply_map.gaps_md(m, pod) + "\n")
    return {"events": len(events), "entries": len(index), "names": sum(1 for v in per.values() if v),
            "files_changed": changed, "map": m.get("exists", False)}


def digest_md(events: list[Event], per: dict[str, list], as_of: dt.date, m: dict) -> str:
    cut = as_of - dt.timedelta(days=DIGEST_DAYS)
    recent = sorted((e for e in events if e.date >= cut), key=lambda e: (e.date, e.source), reverse=True)
    reach: dict[str, list[str]] = {}
    for t, entries in per.items():
        for ev, _ in entries:
            reach.setdefault(ev.id, []).append(t)
    lines = [f"# Read-through digest, last {DIGEST_DAYS} days to {as_of.isoformat()} (facts only, tools/read_throughs.py)", "",
             f"Map dated {m.get('date') or 'not dated'}. Each event, which of your names it reaches, and its numbers.", ""]
    for ev in recent:
        lines += [f"## {ev.date.isoformat()} · {ev.source} · {ev.headline}",
                  f"Reaches: {', '.join(sorted(reach.get(ev.id, []))) or 'none of your names'}"] + [f"- {x}" for x in ev.facts] + [""]
    if not recent:
        lines.append("No events in the window.")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- reading (app)

def load_index(pod: Path = POD) -> list[dict]:
    p = pod / "data" / "read_throughs" / "index.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def latest(pod: Path, targets_: set[str] | None = None, n: int = 5) -> list[dict]:
    """The n newest entries reaching any of targets_ (all names if None), one line per source event and name."""
    rows = [r for r in load_index(pod) if targets_ is None or r["target"] in targets_]
    return rows[:n]


def for_name(pod: Path, ticker: str, since: dt.date | None = None) -> list[dict]:
    return [r for r in load_index(pod) if r["target"] == ticker and (since is None or r["date"] >= since.isoformat())]


def active_names(pod: Path) -> set[str]:
    """Names you hold or follow: every name whose rules sheet isn't Closed or Avoid."""
    out = set()
    for d in (pod / "names").glob("*") if (pod / "names").exists() else []:
        if not d.is_dir():
            continue
        st = ""
        if (d / "rules_sheet.md").exists():
            try:
                st = (rs.parse(d / "rules_sheet.md").get("status") or "").lower()
            except Exception:
                st = ""
        if st not in ("closed", "avoid"):
            out.add(d.name)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "show"])
    ap.add_argument("ticker", nargs="?")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    ap.add_argument("--days", type=int, default=120)
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else None
    if a.cmd == "build":
        s = build(pod, as_of, a.days)
        if not s["map"]:
            print("No desk/supply_chain_map.md yet, so nothing is linked (Taiwan prints still reach names listed in the "
                  "sector pack). Write the map from the Desk tab.")
        print(f"Read-throughs: {s['events']} event(s), {s['entries']} entr(ies) across {s['names']} name(s); "
              f"{s['files_changed']} file(s) updated.")
        return 0
    if not a.ticker:
        ap.error("give a ticker")
    p = pod / "names" / a.ticker.upper() / "agents" / OUT_NAME
    print(p.read_text(encoding="utf-8") if p.exists() else f"No read-throughs for {a.ticker.upper()} yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
