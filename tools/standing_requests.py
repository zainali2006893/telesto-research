"""Standing requests: research you want done by itself whenever something happens. No AI here, no trading.

    "As soon as any of my names reports, check guidance against consensus."
    "When a name in my book moves 5% or more in a day, find out why."
    "Every Monday, refresh the bear panel on my watch list."

Each request is one line in desk/standing_requests.json (yours; the app's form writes it, you can also edit it by hand):

    {"id": "o1", "when": "reports", "value": "", "names": "all", "do": "A4",
     "request": "Check the new guidance against consensus", "on": true}

when    reports     a new 10-Q, 10-K, 20-F, earnings release or call transcript arrives in a name's raw/
        new_file    any new file arrives in a name's raw/
        moves       a name's daily close moves by at least `value` percent (data/prices)
        weekly      once a week on the day in `value` (Mon ... Sun)
names   all | book (Long/Short status or held in Alpaca) | watch (Watch/Radar status) | "CBRS, NBIS"
do      a research helper (DO below) or "across" (ask `request` across the names, answered as one table)

These can only start research: the same helpers, gates, house-rules checks and Drafts tray as a run you start
yourself. Nothing here can place, time or size a trade. At most `per_day` jobs fire a day (default 4, set in the
file); the rest wait for tomorrow and say so. The first check only takes note of the files already there, so old
filings never fire anything.

    check(pod, today, enqueue)  ->  [fired, ...]   enqueue(job) puts a job in the app's queue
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

e = html.escape
WHEN = {"reports": "As soon as a name reports", "new_file": "When a new filing or file arrives",
        "moves": "When a name moves by at least", "weekly": "Every week on"}
DO = {"A4": "Check guidance and management's track record", "A9": "Find out why (links and read-throughs)",
      "A2": "Update the fact base", "A6": "Refresh the bear panel", "A15": "Write the starter pack",
      "A13": "Check the limits to growth", "across": "Ask one question across these names"}
NAMES_WORD = {"all": "any of my names", "book": "names in my book", "watch": "names on my watch list"}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PER_DAY = 4
REPORT_RE = re.compile(r"10-?Q|10-?K|20-?F|TRANSCRIPT|EARNINGS|EX-?99|PRESS[_ ]?RELEASE", re.I)
MAX_KEYS = 600


def path(pod: Path) -> Path:
    return pod / "desk" / "standing_requests.json"


def state_path(pod: Path) -> Path:
    return pod / "data" / "standing_requests" / "state.json"


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def load(pod: Path) -> dict:
    d = _read(path(pod), {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault("per_day", PER_DAY)
    d.setdefault("requests", [])
    return d


def describe(o: dict) -> str:
    """The request in one plain sentence."""
    who = NAMES_WORD.get(o.get("names", "all"), o.get("names", ""))
    w = o.get("when")
    if w == "reports":
        head = f"As soon as {who} reports"
    elif w == "new_file":
        head = f"When a new file arrives for {who}"
    elif w == "moves":
        head = f"When {who} moves {o.get('value') or 5}% or more in a day"
    else:
        head = f"Every {o.get('value') or 'Mon'} for {who}"
    do = DO.get(o.get("do", ""), o.get("do", ""))
    req = (o.get("request") or "").strip()
    return f"{head}: {do.lower()}" + (f" (\"{req}\")" if req else "")


def validate(o: dict) -> str:
    if o.get("when") not in WHEN:
        return "Pick when it should run."
    if o.get("do") not in DO:
        return "Pick what it should do."
    if o["when"] == "moves":
        try:
            v = float(o.get("value") or 0)
        except ValueError:
            return "The move needs a number, like 5."
        if not 1 <= v <= 50:
            return "Pick a move between 1% and 50%."
    if o["when"] == "weekly" and (o.get("value") or "") not in DAYS:
        return "Pick a day of the week."
    if o["do"] == "across" and not (o.get("request") or "").strip():
        return "Write the question to ask across your names."
    n = (o.get("names") or "all").strip()
    if n not in NAMES_WORD and not all(re.fullmatch(r"[A-Z0-9.\-]{1,12}", t.strip()) for t in n.upper().split(",") if t.strip()):
        return "Names: all, book, watch, or tickers separated by commas."
    if re.search(r"\b(buy|sell|order|short it|cover|position size|size the)\b", o.get("request") or "", re.I):
        return "Standing requests only start research, so leave trade words out of the request."
    return ""


def save_request(pod: Path, o: dict) -> dict:
    o = {"when": str(o.get("when", "")), "value": str(o.get("value", "")).strip(),
         "names": str(o.get("names", "all")).strip() or "all", "do": str(o.get("do", "")),
         "request": str(o.get("request", "")).strip()[:500], "on": bool(o.get("on", True)), "id": str(o.get("id", ""))}
    if o["names"] not in NAMES_WORD:
        o["names"] = ", ".join(t.strip().upper() for t in o["names"].split(",") if t.strip())
    why = validate(o)
    if why:
        return {"ok": False, "message": why}
    d = load(pod)
    ids = {x.get("id") for x in d["requests"]}
    if o["id"] and o["id"] in ids:
        d["requests"] = [dict(x, **o) if x.get("id") == o["id"] else x for x in d["requests"]]
    else:
        n = 1
        while f"o{n}" in ids:
            n += 1
        o["id"] = f"o{n}"
        o["created"] = dt.date.today().isoformat()
        d["requests"].append(o)
    _write(path(pod), d)
    return {"ok": True, "message": f"Saved: {describe(o)}.", "id": o["id"]}


def set_on(pod: Path, oid: str, on: bool) -> dict:
    d = load(pod)
    hit = False
    for x in d["requests"]:
        if x.get("id") == oid:
            x["on"], hit = bool(on), True
    if not hit:
        return {"ok": False, "message": "Unknown standing request."}
    _write(path(pod), d)
    return {"ok": True, "message": "Turned on." if on else "Paused. It won't fire until you turn it back on."}


def delete(pod: Path, oid: str) -> dict:
    d = load(pod)
    keep = [x for x in d["requests"] if x.get("id") != oid]
    if len(keep) == len(d["requests"]):
        return {"ok": False, "message": "Unknown standing request."}
    d["requests"] = keep
    _write(path(pod), d)
    return {"ok": True, "message": "Standing request deleted."}


# ---------- which names ----------

def _status(pod: Path, t: str) -> str:
    p = pod / "names" / t / "rules_sheet.md"
    try:
        m = re.search(r"(?im)^\|\s*Status\s*\|\s*([A-Za-z]+)", p.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return m.group(1).capitalize() if m else ""


def _held(pod: Path, today: dt.date) -> set[str]:
    best = None
    for p in (pod / "data" / "positions").glob("*.csv"):
        try:
            d = dt.date.fromisoformat(p.stem)
        except ValueError:
            continue
        if d <= today and (best is None or d > best[0]):
            best = (d, p)
    if not best:
        return set()
    with open(best[1], newline="") as f:
        return {r["ticker"].upper() for r in csv.DictReader(f) if r.get("ticker")}


def names_for(pod: Path, scope: str, today: dt.date) -> list[str]:
    base = pod / "names"
    allnames = sorted(d.name for d in base.iterdir() if d.is_dir() and not d.name.startswith(".")) if base.is_dir() else []
    scope = (scope or "all").strip()
    if scope == "all":
        return allnames
    if scope == "book":
        held = _held(pod, today)
        return [t for t in allnames if _status(pod, t) in ("Long", "Short") or t in held]
    if scope == "watch":
        return [t for t in allnames if _status(pod, t) in ("Watch", "Radar")]
    want = {t.strip().upper() for t in scope.split(",") if t.strip()}
    return [t for t in allnames if t in want]


# ---------- what happened ----------

def raw_files(pod: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    base = pod / "names"
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        raw = d / "raw"
        if raw.is_dir():
            out[d.name] = sorted(p.relative_to(raw).as_posix() for p in raw.rglob("*")
                                 if p.is_file() and not p.name.startswith(".") and p.name != "README.md")
    return out


def last_move(pod: Path, t: str) -> tuple[str, float] | None:
    p = pod / "data" / "prices" / f"{t}.csv"
    try:
        rows = [r for r in csv.DictReader(p.open(newline="")) if r.get("close")]
    except OSError:
        return None
    if len(rows) < 2:
        return None
    a, b = float(rows[-2]["close"]), float(rows[-1]["close"])
    return (rows[-1]["date"], (b / a - 1) * 100) if a else None


def check(pod: Path, today: dt.date, enqueue, dry_run: bool = False) -> list[dict]:
    """Fire every request whose event happened since the last check. enqueue(job) -> int (<0 = already queued).
    Returns what fired (and what waited over the daily cap). Writes data/standing_requests/state.json."""
    d = load(pod)
    st = _read(state_path(pod), {})
    files = raw_files(pod)
    known = {f"{t}/{f}" for t, fs in files.items() for f in fs}
    first = "known" not in st
    new = {} if first else {t: [f for f in fs if f"{t}/{f}" not in set(st.get("known", []))] for t, fs in files.items()}
    fired_today = st.get("fired_on", {}).get(today.isoformat(), 0)
    cap = int(d.get("per_day", PER_DAY) or 0)
    out: list[dict] = []
    for o in d["requests"]:
        if not o.get("on", True) or validate(o):
            continue
        keys = st.setdefault("fired", {}).setdefault(o["id"], [])
        events: list[tuple[str, str, str]] = []   # (key, ticker or '', why)
        names = names_for(pod, o.get("names", "all"), today)
        if o["when"] in ("reports", "new_file"):
            for t in names:
                for f in new.get(t, []):
                    if o["when"] == "new_file" or REPORT_RE.search(f):
                        events.append((f"{t}/{f}", t, f"new file {f.rsplit('/', 1)[-1]}"))
        elif o["when"] == "moves":
            lim = float(o.get("value") or 5)
            for t in names:
                mv = last_move(pod, t)
                if mv and abs(mv[1]) >= lim:
                    events.append((f"{t}/{mv[0]}", t, f"moved {mv[1]:+.1f}% on {mv[0]}"))
        elif o["when"] == "weekly" and DAYS[today.weekday()] == o.get("value"):
            wk = f"{today.isocalendar()[0]}-W{today.isocalendar()[1]}"
            events = [(f"{t}/{wk}", t, f"weekly ({o['value']})") for t in names]
            if o["do"] == "across":
                events = [(wk, "", f"weekly ({o['value']})")]
        if o["do"] == "across" and o["when"] != "weekly" and events:
            # one table per batch of events, not one per name
            events = [("|".join(k for k, _, _ in events), "", "; ".join(w for _, _, w in events)[:200])]
        for key, t, why in events:
            if key in keys:
                continue
            item = {"request_id": o["id"], "describe": describe(o), "ticker": t, "why": why, "do": o["do"]}
            if fired_today >= cap:
                item["status"] = "over the daily cap"
                out.append(item)
                continue        # not marked: it fires on a later day
            if not dry_run:
                job = {"kind": "across", "question": o["request"], "names": o.get("names", "all"),
                       "fired_by": describe(o)} if o["do"] == "across" else \
                      {"kind": "agent", "agent": o["do"], "ticker": t,
                       "request": (o.get("request") or "").strip() or f"Standing request: {why}.",
                       "fired_by": describe(o)}
                if enqueue(job) < 0:
                    item["status"] = "already queued"
                    out.append(item)
                    continue
            keys.append(key)
            fired_today += 1
            item["status"] = "fired"
            out.append(item)
        st["fired"][o["id"]] = keys[-MAX_KEYS:]
    st["known"] = sorted(known)
    st.setdefault("fired_on", {})[today.isoformat()] = fired_today
    st["fired_on"] = {k: v for k, v in st["fired_on"].items() if k >= (today - dt.timedelta(days=14)).isoformat()}
    st["last_check"] = dt.datetime.now().isoformat(timespec="seconds")
    if out:
        log = st.setdefault("log", [])
        log += [dict(x, when=st["last_check"]) for x in out]
        st["log"] = log[-100:]
    if not dry_run:
        _write(state_path(pod), st)
    return out


# ---------- the panel on the Tasks tab ----------

def panel_html(pod: Path) -> str:
    d = load(pod)
    st = _read(state_path(pod), {})
    rows = []
    for o in d["requests"]:
        n = sum(1 for x in st.get("log", []) if x.get("request_id") == o.get("id") and x.get("status") == "fired")
        oid = e(json.dumps(o.get("id", "")), quote=True)
        rows.append(f"<div class='so-row{'' if o.get('on', True) else ' off'}'><label class='so-tg'>"
                    f"<input type='checkbox' {'checked' if o.get('on', True) else ''} onchange='standOn({oid},this.checked)'>"
                    f"<span></span></label><div class='so-t'>{e(describe(o))}<div class='small muted'>"
                    f"{'Fired ' + str(n) + ' time' + ('s' if n != 1 else '') if n else 'Has not fired yet'}"
                    f"{' · paused' if not o.get('on', True) else ''}</div></div>"
                    f"<button class='run ghost tk-del' onclick='standDel({oid})'>Delete</button></div>")
    when_opts = "".join(f"<option value='{k}'>{e(v)}</option>" for k, v in WHEN.items())
    do_opts = "".join(f"<option value='{k}'>{e(v)}</option>" for k, v in DO.items())
    day_opts = "".join(f"<option>{x}</option>" for x in DAYS)
    last = st.get("last_check", "")
    return ("<div class='kick'>Runs by itself</div><h2 style='margin:4px 0 4px'>Standing requests</h2>"
            "<p class='small muted'>Research that starts on its own when something happens. Each run shows up in the "
            f"list above and lands as a draft, like any run you start. At most {int(d.get('per_day', PER_DAY))} a day; "
            "the rest wait for the next day. They only start research, never anything to do with trades."
            + (f" Last checked {e(last[:16].replace('T', ' '))}." if last else "") + "</p>"
            + ("".join(rows) or "<p class='small muted'>No standing requests yet.</p>")
            + "<div class='so-form'><select id='so-when' onchange='standForm()'>" + when_opts + "</select>"
            "<input id='so-pct' type='number' min='1' max='50' value='5' style='width:64px;display:none'> "
            f"<select id='so-day' style='display:none'>{day_opts}</select>"
            "<select id='so-names'><option value='all'>any of my names</option><option value='book'>names in my book</option>"
            "<option value='watch'>names on my watch list</option><option value='pick'>these tickers…</option></select>"
            "<input id='so-tickers' placeholder='CBRS, NBIS' style='display:none;width:120px'>"
            f"<select id='so-do' onchange='standForm()'>{do_opts}</select>"
            "<input id='so-req' placeholder='What to focus on (optional)' style='flex:1;min-width:220px'>"
            "<button class='run' onclick='standSave()'>Add</button></div>")


CSS = """
.so-row{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:8px 0}
.so-row.off .so-t{color:var(--muted)}.so-t{flex:1}
.so-tg{position:relative;width:34px;height:20px;flex:none}.so-tg input{opacity:0;width:0;height:0}
.so-tg span{position:absolute;inset:0;background:var(--line);border-radius:999px;cursor:pointer;transition:background .15s}
.so-tg span:before{content:'';position:absolute;left:3px;top:3px;width:14px;height:14px;border-radius:50%;background:#fff;transition:transform .15s}
.so-tg input:checked+span{background:var(--accent)}.so-tg input:checked+span:before{transform:translateX(14px)}
.so-form{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:12px}
"""

JS = r"""
/* ---------- Standing requests (tools/standing_requests.py) ---------- */
function standForm(){ var w=document.getElementById('so-when').value, d=document.getElementById('so-do').value;
  document.getElementById('so-pct').style.display=w==='moves'?'':'none';
  document.getElementById('so-day').style.display=w==='weekly'?'':'none';
  document.getElementById('so-req').placeholder=d==='across'?'The question to ask across them':'What to focus on (optional)'; }
document.addEventListener('change',function(ev){ if(ev.target&&ev.target.id==='so-names')
  document.getElementById('so-tickers').style.display=ev.target.value==='pick'?'':'none'; });
function standSave(){ var w=document.getElementById('so-when').value, n=document.getElementById('so-names').value;
  var o={when:w,value:w==='moves'?document.getElementById('so-pct').value:(w==='weekly'?document.getElementById('so-day').value:''),
    names:n==='pick'?document.getElementById('so-tickers').value:n,do:document.getElementById('so-do').value,
    request:document.getElementById('so-req').value,on:true};
  api('/api/standing/save',o).then(function(j){ toast(j.message); if(j.ok) refresh(true); }); }
function standOn(id,on){ api('/api/standing/on',{id:id,on:on}).then(function(j){ toast(j.message); refresh(true); }); }
function standDel(id){ api('/api/standing/delete',{id:id}).then(function(j){ toast(j.message); refresh(true); }); }
"""
