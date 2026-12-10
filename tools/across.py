"""One question across all your names, answered as one table. No AI here.

    "Which of my names changed guidance in the last month, and against what consensus?"
    "How did my book move this week?"   "Who has debt coming due?"   "When does each of my names report next?"

You pick the names (all, your book, your watch list, one theme or tickers) and type the question. Plain keyword
rules pick the tool that answers it, then that tool runs once per name and the answers come back as one table:
Company | Answer | Source. Every number comes from a file already in the pod (SEC filings in raw/, XBRL facts,
prices, the calendar, the evidence ledger), with its source as a link that opens the filing at the line.

When no tool fits, the table lists the checked facts in the evidence ledger that match your words for each name,
and you can hand the question to the sparring partner with those facts attached (that part uses Claude).

    ask(pod, question, names, today)  ->  saved answer {id, question, rows, columns, how, ...}
    data/across/<id>.json keeps every answer, so it shows in Tasks and in the chat.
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
import standing_requests  # noqa: E402  (shares the names-scope rules)

e = html.escape
STOP = set("a an and are as at be by did do does for from had has have how i in is it its last me my of on or "
           "our since that the their them these they this to vs was were what when where which who why will with "
           "week weeks month months quarter quarters year years names name companies company any all each".split())


def _window(q: str) -> int:
    ql = q.lower()
    m = re.search(r"(\d+)\s*(day|week|month)", ql)
    if m:
        return int(m.group(1)) * {"day": 1, "week": 7, "month": 31}[m.group(2)]
    if "today" in ql or "yesterday" in ql:
        return 2
    if "week" in ql:
        return 7
    if "month" in ql:
        return 31
    if "year" in ql:
        return 366
    return 92


def _src(name_dir: Path, rel: str) -> str:
    """A source tag the app turns into a link (rel is relative to the name folder)."""
    return f"[src: {rel.replace('raw/', '', 1)}]" if rel else ""


# ---------- the answerers: one function per kind of question ----------

def a_guidance(pod: Path, t: str, q: str, today: dt.date) -> dict:
    import guidance
    import models
    nd = pod / "names" / t
    found = guidance.find_guidance(nd)
    if not found:
        return {"answer": "No guidance found in its press releases in the pod.", "source": ""}
    days = _window(q)
    found.sort(key=lambda r: r["given_on"])
    recent = [r for r in found if r["given_on"] and (today - dt.date.fromisoformat(r["given_on"][:10])).days <= days]
    if not recent:
        last = found[-1]
        return {"answer": f"No new guidance in the last {days} days (last given {last['given_on']}).", "source": ""}
    r = recent[-1]
    before = [x for x in found if x["metric"] == r["metric"] and x["period"] == r["period"]
              and x["given_on"] < r["given_on"]]
    mid = (float(r["low"]) + float(r["high"])) / 2
    change = "first time given"
    if before:
        b = before[-1]
        bmid = (float(b["low"]) + float(b["high"])) / 2
        change = ("raised" if mid > bmid else "cut" if mid < bmid else "kept") + \
                 f" from {b['low']}-{b['high']} {b['unit']} ({b['given_on']})"
    cons = ""
    try:
        cmp_ = models.compare(nd, today)
        for row in cmp_["rows"]:
            if row["consensus"] is not None and r["metric"].lower()[:5] in (row["metric"] or "").lower() \
                    and (not r["period"] or r["period"].lower() in (row["period"] or "").lower()):
                cons = f"; consensus {row['consensus']:g} (licensed export, private)"
                break
    except Exception:
        pass
    text = (f"{r['metric']} {r['period']}: {r['low']}-{r['high']} {r['unit']}, {change}{cons}. "
            f"\"{r['quote'][:220]}\" {_src(nd, r['source'])}")
    return {"answer": text, "source": "", "changed": change.split(" ")[0] in ("raised", "cut")}


def _closes(pod: Path, t: str) -> list[tuple[dt.date, float]]:
    p = pod / "data" / "prices" / f"{t}.csv"
    try:
        rows = list(csv.DictReader(p.open(newline="")))
    except OSError:
        return []
    out = []
    for r in rows:
        try:
            out.append((dt.date.fromisoformat(r["date"][:10]), float(r["close"])))
        except (KeyError, ValueError, TypeError):
            continue
    return out


def a_move(pod: Path, t: str, q: str, today: dt.date) -> dict:
    px = [x for x in _closes(pod, t) if x[0] <= today]
    if len(px) < 2:
        return {"answer": "No prices in the pod yet.", "source": ""}
    days = _window(q) if re.search(r"week|month|year|\d+\s*day", q.lower()) else 7
    start = next((x for x in px if x[0] >= px[-1][0] - dt.timedelta(days=days)), px[0])
    ch = (px[-1][1] / start[1] - 1) * 100 if start[1] else 0
    return {"answer": f"{ch:+.1f}% from {start[0]} ({start[1]:.2f}) to {px[-1][0]} ({px[-1][1]:.2f})",
            "source": f"data/prices/{t}.csv", "sort": ch}


def a_next_event(pod: Path, t: str, q: str, today: dt.date) -> dict:
    p = pod / "desk" / "calendar.csv"
    rows = []
    try:
        rows = [r for r in csv.DictReader(p.open(newline="")) if (r.get("ticker") or "").upper() == t]
    except OSError:
        pass
    nxt = sorted((r for r in rows if (r.get("date") or "") >= today.isoformat()), key=lambda r: r["date"])
    if nxt:
        r = nxt[0]
        return {"answer": f"{r['date']}: {r.get('event', '')}", "source": "desk/calendar.csv", "sort": r["date"]}
    try:
        import idea_screens
        import xbrl
        m = idea_screens.fundamentals(xbrl.load(pod, t), None)
        if m.get("next_report"):
            return {"answer": f"About {m['next_report']} (estimated: last filing + 91 days; not on your calendar)",
                    "source": "", "sort": m["next_report"].isoformat()}
    except Exception:
        pass
    return {"answer": "Nothing on your calendar.", "source": "", "sort": "9999"}


def a_debt(pod: Path, t: str, q: str, today: dt.date) -> dict:
    import credit
    import xbrl
    facts = xbrl.load(pod, t)
    if not facts:
        return {"answer": "No SEC XBRL facts in the pod yet.", "source": ""}
    s = credit.stack(facts)
    if not s.get("debt"):
        return {"answer": "No debt reported in its XBRL facts.", "source": "SEC XBRL", "sort": 0}
    lev = f"{s['leverage']:.1f}x EBITDA" if s.get("leverage") is not None else "EBITDA not positive"
    due = f", ${s['due24']:,.0f}m due within 2 years" if s.get("due24") else ""
    return {"answer": f"Net debt ${s['net_debt']:,.0f}m ({lev}){due}, as of {s.get('as_of')}",
            "source": "SEC XBRL", "sort": -(s.get("due24") or 0)}


def a_growth(pod: Path, t: str, q: str, today: dt.date) -> dict:
    import idea_screens
    import xbrl
    m = idea_screens.fundamentals(xbrl.load(pod, t), None)
    if not m:
        return {"answer": "Not enough SEC quarters in the pod yet.", "source": ""}
    f = lambda v: "n/a" if v is None else f"{v:.1f}%"  # noqa: E731
    return {"answer": (f"Sales {m['rev_q'] / 1e6:,.0f}m in the quarter to {m['rev_end']}, {f(m['rev_yoy'])} on a year "
                       f"ago (quarter before: {f(m['rev_yoy_prev'])}); gross margin {f(m['gm'])} vs {f(m['gm_prev'])}, "
                       f"operating margin {f(m['om'])} vs {f(m['om_prev'])} a year ago"),
            "source": "SEC XBRL", "sort": m.get("rev_yoy") or 0}


def a_files(pod: Path, t: str, q: str, today: dt.date) -> dict:
    raw = pod / "names" / t / "raw"
    days = _window(q) if re.search(r"week|month|\d+\s*day|today", q.lower()) else 7
    new = []
    if raw.is_dir():
        for d in raw.iterdir():
            try:
                day = dt.date.fromisoformat(d.name)
            except ValueError:
                continue
            if d.is_dir() and 0 <= (today - day).days <= days:
                new += [f"{d.name}/{p.name}" for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
    if not new:
        return {"answer": f"Nothing new in the last {days} days.", "source": "", "sort": 0}
    import dashboard
    labels = [f"{dashboard._compact_src_label(x)} [src: {x}]" for x in sorted(new, reverse=True)[:4]]
    more = f" and {len(new) - 4} more" if len(new) > 4 else ""
    return {"answer": f"{len(new)} new: " + "; ".join(labels) + more, "source": "", "sort": len(new)}


def a_short(pod: Path, t: str, q: str, today: dt.date) -> dict:
    p = pod / "data" / "trackers" / "short.csv"
    try:
        rows = [r for r in csv.DictReader(p.open(newline="")) if t in (r.get("tickers") or "").upper().split()
                or (r.get("tickers") or "").upper() == t]
    except OSError:
        rows = []
    if not rows:
        return {"answer": "No short data in the pod yet.", "source": ""}
    latest: dict[str, dict] = {}
    for r in rows:
        if r["series"] not in latest or r["date"] > latest[r["series"]]["date"]:
            latest[r["series"]] = r
    bits = [f"{r['series'].split(':')[-1].replace('_', ' ')} {r['value']}{r.get('unit') or ''} ({r['date']})"
            for r in latest.values()][:4]
    return {"answer": "; ".join(bits), "source": "data/trackers/short.csv"}


def a_ledger(pod: Path, t: str, q: str, today: dt.date) -> dict:
    import ledger
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", q.lower()) if w not in STOP][:3]
    rows = []
    for w in words or [""]:
        rows += ledger.facts(pod, ticker=t, text=w, as_of=today, limit=5)
    seen, best = set(), []
    for r in rows:
        if r["id"] not in seen and r.get("status") == "checked":
            seen.add(r["id"])
            best.append(r)
    if not best:
        return {"answer": "No checked fact in the evidence ledger matches the question.", "source": ""}
    r = best[0]
    return {"answer": f"{r['claim']}: \"{(r.get('quote') or '')[:200]}\" [src: {r['source']}]"
            + (f" (+{len(best) - 1} more)" if len(best) > 1 else ""), "source": ""}


TOOLS = [  # (name, words that pick it, answerer, column header, how it works in one line)
    ("guidance", r"guid|outlook|forecast", a_guidance, "Guidance",
     "Guidance read word for word from each company's press releases in raw/ (the guidance ledger), newest first, "
     "compared with the guidance it gave before for the same measure and period; consensus from your Bloomberg or "
     "Capital IQ export when one is in raw/."),
    ("move", r"\bmove|moved|fell|rose|return|perform|price|up or down|drop|rall", a_move, "Move",
     "Price change from data/prices over the window in your question (a week if none)."),
    ("next", r"report next|next report|earnings date|when .*report|catalyst|next event|calendar|upcoming", a_next_event,
     "Next event", "Next row for each company on your calendar (desk/calendar.csv); otherwise an estimate from its "
     "last filing date."),
    ("debt", r"debt|leverage|credit|borrow(?!ing cost)|matur|refinanc", a_debt, "Debt",
     "Debt, cash and maturities from SEC XBRL facts (the same numbers as the Credit box)."),
    ("growth", r"growth|grow|revenue|sales|margin", a_growth, "Sales and margins",
     "Latest quarter from SEC XBRL facts against the same quarter a year earlier."),
    ("files", r"new file|filing|filed|8-k|10-q|10-k|what came in|new document", a_files, "New files",
     "Files that arrived in each company's raw/ folder in the window (a week if none)."),
    ("short", r"short interest|borrow cost|crowd|squeeze|fails to deliver|days to cover", a_short, "Short data",
     "Latest short interest, borrow and fails-to-deliver readings from data/trackers/short.csv."),
]


def pick(question: str) -> tuple:
    ql = question.lower()
    for tool in TOOLS:
        if re.search(tool[1], ql):
            return tool
    return ("ledger", "", a_ledger, "Checked facts",
            "No ready-made tool for this question, so each row is the checked fact in the evidence ledger that best "
            "matches your words. Hand it to the sparring partner for a written answer.")


# ---------- asking ----------

def across_dir(pod: Path) -> Path:
    return pod / "data" / "across"


def resolve_names(pod: Path, names: str, today: dt.date) -> list[str]:
    names = (names or "all").strip()
    if names.startswith("theme:"):
        try:
            import themes
            for path_, th in themes.load(pod):
                if names[6:] in (path_.stem, th.get("title")):
                    return [t for t in th.get("tickers", []) if (pod / "names" / t).is_dir()]
        except Exception:
            return []
        return []
    return standing_requests.names_for(pod, names, today)


def ask(pod: Path, question: str, names: str = "all", today: dt.date | None = None, fired_by: str = "") -> dict:
    today = today or dt.date.today()
    question = (question or "").strip()[:500]
    if not question:
        return {"ok": False, "message": "Type the question first."}
    tickers = resolve_names(pod, names, today)
    if not tickers:
        return {"ok": False, "message": "No companies match that choice."}
    key, _, fn, col, how = pick(question)
    now = dt.datetime.now()
    qid = now.strftime("%Y%m%d-%H%M%S") + f"-{key}"
    rec = {"id": qid, "question": question, "names": names, "tickers": tickers, "asked": now.isoformat(timespec="seconds"),
           "status": "running", "tool": key, "column": col, "how": how, "rows": [], "fired_by": fired_by}
    rows = []
    for t in tickers:
        try:
            r = fn(pod, t, question, today)
        except Exception as ex:   # one company's missing data must not sink the table
            r = {"answer": f"Couldn't answer for this company ({ex.__class__.__name__}).", "source": ""}
        rows.append({"ticker": t, "answer": r.get("answer", ""), "source": r.get("source", ""),
                     "sort": r.get("sort"), "changed": r.get("changed")})
    if key == "move":
        rows.sort(key=lambda r: -(r["sort"] or 0) if isinstance(r["sort"], (int, float)) else 0)
    elif key == "next":
        rows.sort(key=lambda r: str(r["sort"] or "9999"))
    elif key == "guidance":
        rows.sort(key=lambda r: (not r.get("changed"), r["answer"].startswith("No")))
    rec["rows"] = rows
    hits = sum(1 for r in rows if not re.match(r"(No |Nothing|Not enough|Couldn't)", r["answer"]))
    rec["summary"] = f"{hits} of {len(rows)} companies have an answer ({col.lower()})."
    rec["status"] = "done"
    rec["answered"] = dt.datetime.now().isoformat(timespec="seconds")
    d = across_dir(pod)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{qid}.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return {"ok": True, "message": rec["summary"], "answer": rec, "table_html": table_html(rec)}


def load(pod: Path, qid: str) -> dict | None:
    if not re.fullmatch(r"[\w\-]{5,80}", qid or ""):
        return None
    try:
        return json.loads((across_dir(pod) / f"{qid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list_questions(pod: Path, limit: int = 30) -> list[dict]:
    out = []
    for p in sorted(across_dir(pod).glob("*.json"), reverse=True)[:limit] if across_dir(pod).is_dir() else []:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def table_html(rec: dict) -> str:
    """The answer as one table card (sources become links in the app)."""
    rows = "".join(f"<tr><td><a href='#name-{e(r['ticker'])}'><b>{e(r['ticker'])}</b></a></td><td>{e(r['answer'])}</td>"
                   f"<td class='small muted'>{e(r['source'])}</td></tr>" for r in rec["rows"])
    names = rec.get("names") or "all"
    who = {"all": "all your names", "book": "your book", "watch": "your watch list"}.get(names, names)
    return (f"<div class='ac-card'><div class='kick'>Across {e(who)} · {len(rec['rows'])} companies</div>"
            f"<p class='ac-q'><b>{e(rec['question'])}</b></p>"
            f"<table class='ac-t'><thead><tr><th>Company</th><th>{e(rec['column'])}</th><th>From</th></tr></thead>"
            f"<tbody>{rows}</tbody></table><p class='small muted'>{e(rec['summary'])} How: {e(rec['how'])}</p>"
            + (f"<button class='run ghost' onclick='acrossToChat({e(json.dumps(rec['id']), quote=True)})'>"
               "Ask the sparring partner to write it up</button>" if rec.get("tool") == "ledger" else "")
            + "</div>")


def chat_message(pod: Path, qid: str) -> str:
    """The first message for a sparring-partner chat about a question the tools couldn't answer on their own:
    the question, the names, and the checked facts the table found (facts only; the partner writes the answer)."""
    rec = load(pod, qid)
    if not rec:
        return ""
    lines = [f"Question across my names ({', '.join(rec['tickers'])}): {rec['question']}", "",
             "Answer as one table: Company | Answer | Source, one row per company, then 3 numbered reasoning steps "
             "ending with the weakest link. Use only the checked facts below or your bundle; say 'not in the pod' "
             "where a company has nothing.", "", "Checked facts the pod found:"]
    lines += [f"- {r['ticker']}: {r['answer']}" for r in rec["rows"]]
    return "\n".join(lines)[:16000]


def api(pod: Path, action: str, args: dict) -> dict:
    if action == "ask":
        return ask(pod, str(args.get("question", "")), str(args.get("names", "all")))
    if action == "get":
        rec = load(pod, str(args.get("id", "")))
        return {"ok": True, "answer": rec, "table_html": table_html(rec)} if rec else {"ok": False, "message": "Not found."}
    if action == "list":
        return {"ok": True, "items": [{"id": r["id"], "question": r["question"], "asked": r["asked"],
                                       "summary": r.get("summary", ""), "table_html": table_html(r)}
                                      for r in list_questions(pod, 12)]}
    return {"ok": False, "message": "unknown action"}


CSS = """
.ac-card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:8px 0}
.ac-q{margin:4px 0 8px}.ac-t{width:100%;border-collapse:collapse;font-size:12.5px}
.ac-t th{text-align:left;font-weight:600;color:var(--muted);border-bottom:1px solid var(--line);padding:4px 6px}
.ac-t td{border-bottom:1px solid var(--line);padding:6px;vertical-align:top}
"""
