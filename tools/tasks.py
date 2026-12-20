"""Tasks: one inbox for every job the pod does for you. No AI, no trading.

Every agent run (runs/<id>/run.json), every conversation (runs/chats/<id>.json), every question asked across all
your names (data/across/<id>.json), every job still waiting in the app's queue, and every standing request that
fired shows up here as one row. Each row has a status:

    working    running now
    needs_you  a draft to review, or a conversation where it is your turn to reply
    error      it failed, was blocked, or its output failed the house-rules check
    partial    partly done: a run that stopped part way (e.g. the usage limit ran out) with useful parts saved;
               "Finish this run" does only what is missing
    queued     waiting for the job in front of it
    done       finished, nothing waiting on you (or you marked it done)

You can mark any task done (it moves to Done) or delete it (it leaves the list). Neither touches the files the
job made: the run record stays in runs/ for the audit trail and any draft stays in the company's Drafts tray.
Your choices live in data/tasks/state.json.

    items(pod, current, pending)  ->  [task, ...] newest first, deleted ones left out
    counts(tasks)                 ->  {"all": n, "working": n, ...}
    act(pod, task_id, action)     ->  done | undo | delete
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

e = html.escape
STATUSES = ("working", "needs_you", "partial", "error", "queued", "done")
STATUS_WORD = {"working": "Working", "needs_you": "Needs you", "partial": "Partly done", "error": "Error",
               "queued": "Queued", "done": "Done"}
FILTERS = (("all", "All"),) + tuple((k, STATUS_WORD[k]) for k in STATUSES)
MAX_RUNS = 200
MAX_CHATS = 60
ID_RE = re.compile(r"^(run|chat|across|queue):[\w.\-]{1,120}$")


# ---------- your choices: done / deleted ----------

def state_path(pod: Path) -> Path:
    return pod / "data" / "tasks" / "state.json"


def load_state(pod: Path) -> dict:
    try:
        return json.loads(state_path(pod).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(pod: Path, st: dict) -> None:
    p = state_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


def act(pod: Path, task_id: str, action: str) -> dict:
    """Mark a task done, undo that, or delete it from the list. The job's own files are never touched."""
    if not ID_RE.match(task_id or ""):
        return {"ok": False, "message": "Unknown task."}
    st = load_state(pod)
    if action == "done":
        st[task_id] = "done"
        msg = "Marked done."
    elif action == "delete":
        st[task_id] = "deleted"
        msg = "Removed from your tasks. Its record stays in runs/ and any draft stays in the Drafts tray."
    elif action == "undo":
        st.pop(task_id, None)
        msg = "Back as it was."
    else:
        return {"ok": False, "message": "Unknown action."}
    _save_state(pod, st)
    return {"ok": True, "message": msg}


# ---------- gathering the jobs ----------

def _when(s: str) -> dt.datetime:
    try:
        w = dt.datetime.fromisoformat((s or "")[:19])
        return w
    except ValueError:
        return dt.datetime(1970, 1, 1)


def _agent_name(code: str) -> str:
    try:
        import agent_inputs
        return agent_inputs.SPECS[code].name if code in agent_inputs.SPECS else code
    except Exception:
        return code


def _pending_files(pod: Path) -> dict[str, set]:
    """{TICKER: {file names waiting in the Drafts tray}}."""
    out: dict[str, set] = {}
    try:
        import drafts
    except Exception:
        return out
    names = pod / "names"
    if not names.is_dir():
        return out
    for d in sorted(names.iterdir()):
        if d.is_dir() and (d / "agents").is_dir():
            try:
                out[d.name] = {x["file"] for x in drafts.pending(pod, d)}
            except Exception:
                continue
    return out


def _log_tail(run_dir: Path, n: int = 12) -> list[str]:
    p = run_dir / "log.txt"
    try:
        lines = [ln.strip() for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return []
    return lines[-n:]


def _run_task(pod: Path, r: dict, pending: dict[str, set]) -> dict:
    who = r.get("agent_name") or _agent_name(r.get("agent", ""))
    t = r.get("ticker") or ""
    status_raw, check = r.get("status", ""), r.get("check", "")
    out = r.get("output") or ""
    result = None
    if status_raw == "running":
        status = "working"
    elif status_raw in ("failed", "blocked", "error") or check == "FAIL":
        status = "error"
    elif status_raw == "finished" and out and t and Path(out).name in pending.get(t, set()):
        status = "needs_you"
        result = {"label": "Draft ready to review", "file": Path(out).name, "ticker": t}
    else:
        status = "done"
        if out and t:
            result = {"label": "Result", "file": Path(out).name, "ticker": t}
    if r.get("offense") and t:   # a whole-team run: its report opens in the viewer
        result = {"label": "Open the report", "offense": r["offense"], "ticker": t, "file": "report.md"}
        try:
            import offense
            rd = offense.run_dir_of(pod, t, r["offense"])
            pr = offense.progress(rd) if rd else None
        except Exception:   # a half-written run folder must not break the inbox
            pr = None
        if pr and pr["word"] == "working":
            status = "working"
        elif pr and pr["word"] in ("paused", "partly done") and r.get("status") != "running":
            status = "partial"
            check = ""
            line = ("Paused when the Claude usage limit ran out." if pr["word"] == "paused" else
                    "Stopped part way. What was written is saved and can be opened.")
            r = {**r, "message": line + " Finish this run does only the missing parts.",
                 "problems": [f"Still to do: {', '.join(pr['missing'])}"]}
            result["label"] = "Open what is done so far"
        elif pr and not pr["missing"]:
            status = "done"
        elif status == "needs_you":
            status = "done"
    if r.get("fired_by"):
        kind = "Standing request"
    elif r.get("request"):
        kind = "You asked"
    else:
        kind = "Research run"
    title = (r.get("request") or "").strip() or f"{who}" + (f" on {t}" if t else " (desk)")
    msg = r.get("message") or ""
    if status_raw == "skipped":
        msg = msg or "Nothing new since the last run, so it was skipped."
    return {"id": f"run:{r['id']}", "source": "run", "kind": kind, "title": title[:160], "who": who, "ticker": t,
            "when": r.get("started", ""), "ended": r.get("ended", ""), "status": status, "line": msg[:240],
            "agent": r.get("agent", ""), "result": result, "request": r.get("request", ""),
            "problems": (r.get("problems") or [])[:6], "check": check, "fired_by": r.get("fired_by", ""),
            "log": _log_tail(pod / "runs" / r["id"]) if status in ("error", "working") else []}


def _chat_task(c: dict) -> dict:
    try:
        import agent_chat
        label = agent_chat.label(c)
    except Exception:
        label = c.get("agent", "Conversation")
    label = re.sub(r"^A\d+\s+", "", label)
    if c.get("ticker"):
        label = label.replace(f" · {c['ticker']}", "")
    msgs = c.get("messages") or []
    last = msgs[-1] if msgs else {}
    if c.get("status") == "thinking":
        status, line = "working", "Thinking about its reply."
    elif last.get("error"):
        status, line = "error", (last.get("text") or "The last reply failed.")[:200]
    elif last.get("who") == "agent":
        status, line = "needs_you", "Your turn to reply."
    else:
        status, line = "done", f"{len(msgs)} message{'' if len(msgs) == 1 else 's'}"
    first_you = next((m.get("text", "") for m in msgs if m.get("who") == "you"), "")
    return {"id": f"chat:{c['id']}", "source": "chat", "kind": "Conversation", "title": (c.get("title") or "").strip() or label,
            "who": label, "ticker": c.get("ticker", ""), "when": c.get("started", ""), "ended": "",
            "status": status, "line": line, "chat": c["id"], "request": first_you[:300], "result": None,
            "problems": [], "check": "", "log": []}


def _across_tasks(pod: Path) -> list[dict]:
    try:
        import across
    except Exception:
        return []
    out = []
    for q in across.list_questions(pod, limit=40):
        st = {"running": "working", "failed": "error"}.get(q.get("status"), "done")
        out.append({"id": f"across:{q['id']}", "source": "across", "kind": "Across your names",
                    "title": q.get("question", "")[:160], "who": "Across your names", "ticker": "",
                    "when": q.get("asked", ""), "ended": q.get("answered", ""), "status": st,
                    "line": q.get("summary", ""), "across": q["id"], "request": q.get("question", ""),
                    "result": {"label": "Answer table", "across": q["id"]}, "problems": [], "check": "", "log": []})
    return out


def items(pod: Path, current: dict | None = None, pending_jobs: list[dict] | None = None) -> list[dict]:
    """Every task, newest first, without the ones you deleted. `current`/`pending_jobs` come from the app's queue."""
    st = load_state(pod)
    pend = _pending_files(pod)
    out: list[dict] = []
    for i, j in enumerate(pending_jobs or []):
        who = (_agent_name(j.get("agent", "")) if j.get("kind") == "agent" else
               "Offensive research team" if j.get("kind") in ("offense", "offense_finish") else "Run all ready")
        t = j.get("ticker", "")
        out.append({"id": f"queue:{i}-{j.get('agent', 'auto')}-{t or 'desk'}", "source": "queue",
                    "kind": "Standing request" if j.get("fired_by") else ("You asked" if j.get("request") else "Research run"),
                    "title": (j.get("request") or f"{who}" + (f" on {t}" if t else "")).strip()[:160], "who": who,
                    "ticker": t, "when": dt.datetime.now().isoformat(timespec="seconds"), "ended": "",
                    "status": "queued", "line": f"{i + 1} job(s) ahead of it" if i else "Next in line",
                    "request": j.get("request", ""), "result": None, "problems": [], "check": "", "log": []})
    runs_dir = pod / "runs"
    if runs_dir.is_dir():
        for p in sorted(runs_dir.glob("*/run.json"), reverse=True)[:MAX_RUNS]:
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if r.get("id"):
                out.append(_run_task(pod, r, pend))
    chats = runs_dir / "chats"
    if chats.is_dir():
        for p in sorted(chats.glob("*.json"), reverse=True)[:MAX_CHATS]:
            try:
                c = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if c.get("id") and (any(m.get("who") == "you" for m in c.get("messages") or [])
                                or c.get("status") == "thinking"):   # an opener nobody answered is not a task
                out.append(_chat_task(c))
    out += _across_tasks(pod)
    kept = []
    for x in out:
        mark = st.get(x["id"])
        if mark == "deleted":
            continue
        if mark == "done" and x["status"] != "working":
            x["status"], x["marked"] = "done", True
        kept.append(x)
    kept.sort(key=lambda x: (x["status"] != "queued", _when(x["when"])), reverse=False)
    queued = [x for x in kept if x["status"] == "queued"]
    rest = sorted((x for x in kept if x["status"] != "queued"), key=lambda x: _when(x["when"]), reverse=True)
    return queued + rest


def counts(ts: list[dict]) -> dict:
    c = {"all": len(ts)}
    for s in STATUSES:
        c[s] = sum(1 for x in ts if x["status"] == s)
    return c


# ---------- what the page shows ----------

def _day(s: str, today: dt.date) -> str:
    d = _when(s).date()
    if d == today:
        return "Today"
    if d == today - dt.timedelta(days=1):
        return "Yesterday"
    return d.strftime("%a %d %b") if d.year > 1970 else "Earlier"


def detail_html(x: dict) -> str:
    """The middle pane for one task: what you asked, who did it, what came back, and what you can do."""
    when = _when(x["when"])
    parts = [f"<div class='kick'>{e(x['kind'])}{' · ' + e(x['ticker']) if x['ticker'] else ''}</div>",
             f"<h2 class='tk-h'>{e(x['title'])}</h2>",
             f"<div class='small muted'>{e(x['who'])} · {e(when.strftime('%a %d %b %H:%M') if when.year > 1970 else '')}"
             f"{' · finished ' + e(x['ended'][11:16]) if x.get('ended') else ''} · "
             f"<span class='tk-st {x['status']}'>{STATUS_WORD[x['status']]}</span>"
             f"{' (you marked it)' if x.get('marked') else ''}</div>"]
    if x.get("fired_by"):
        parts.append(f"<p class='small'>Started by your standing request: <b>{e(x['fired_by'])}</b></p>")
    if x.get("request") and x["request"].strip() != x["title"].strip():
        parts.append(f"<div class='tk-you'><div class='kick'>You asked</div><p>{e(x['request'])}</p></div>")
    if x.get("line"):
        parts.append(f"<p>{e(x['line'])}</p>")
    if x.get("problems"):
        parts.append("<div class='kick'>What the check found</div><ul class='small'>"
                     + "".join(f"<li>{e(str(p))}</li>" for p in x["problems"]) + "</ul>")
    if x.get("log"):
        parts.append("<details class='tk-log'><summary class='small'>Its last steps</summary><ol class='small'>"
                     + "".join(f"<li>{e(ln[:220])}</li>" for ln in x["log"]) + "</ol></details>")
    res = x.get("result")
    if res:
        if res.get("across"):
            open_js = f"openAcross({json.dumps(res['across'])})"
            name = "Answer table"
        elif res.get("offense"):
            open_js = f"offView({json.dumps(res['ticker'])},{json.dumps(res['offense'])},'')"
            name = "Offensive research"
        else:
            open_js = f"openDraftFile({json.dumps(res['ticker'])},{json.dumps(res['file'])})"
            name = res["file"]
        parts.append(f"<div class='tk-file' onclick='{e(open_js, quote=True)}' role='button' tabindex='0'>"
                     f"<span class='tk-fi'>▤</span><div><b>{e(res['label'])}</b><div class='small muted'>{e(name)}</div></div>"
                     "<span class='tk-open'>Open</span></div>")
    if x.get("chat"):
        parts.append(f"<button class='run' onclick='resumeChat({e(json.dumps(x['chat']), quote=True)})'>Open the conversation</button> ")
    btns = []
    tid = e(json.dumps(x["id"]), quote=True)
    if x["status"] == "partial" and (x.get("result") or {}).get("offense"):
        res_ = x["result"]
        btns.append(f"<button class='run' onclick='offFinish({e(json.dumps(res_['ticker']), quote=True)},"
                    f"{e(json.dumps(res_['offense']), quote=True)})'>Finish this run</button>")
    if x["status"] == "error" and x.get("agent") and x["agent"] != "OFFENSE" and x["source"] == "run":
        btns.append(f"<button class='run' onclick='taskRetry({e(json.dumps(x['agent']), quote=True)},"
                    f"{e(json.dumps(x['ticker']), quote=True)})'>Try again</button>")
    if x["source"] != "queue":
        if x.get("marked"):
            btns.append(f"<button class='run ghost' onclick='taskAct({tid},\"undo\")'>Undo mark done</button>")
        elif x["status"] != "done":
            btns.append(f"<button class='run ghost' onclick='taskAct({tid},\"done\")'>Mark done</button>")
        btns.append(f"<button class='run ghost tk-del' onclick='taskAct({tid},\"delete\")'>Delete</button>")
    if btns:
        parts.append("<div class='tk-btns'>" + " ".join(btns) + "</div>")
    return "".join(parts)


def api_list(pod: Path, current: dict | None, pending_jobs: list[dict], today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    ts = items(pod, current, pending_jobs)
    rows = [{"id": x["id"], "title": x["title"], "status": x["status"], "kind": x["kind"], "ticker": x["ticker"],
             "day": "Waiting" if x["status"] == "queued" else _day(x["when"], today),
             "time": _when(x["when"]).strftime("%H:%M") if _when(x["when"]).year > 1970 else "",
             "detail_html": detail_html(x)} for x in ts]
    return {"ok": True, "items": rows, "counts": counts(ts)}


def render(pod: Path) -> str:
    """The Tasks tab: filters, the list on the left, the chosen task in the middle, standing requests below.
    The list is filled by JS from /api/tasks/list so it stays live without reloading the page."""
    chips = "".join(f"<button class='tk-chip{' on' if k == 'all' else ''}' data-f='{k}' onclick=\"taskFilter('{k}')\">"
                    f"{e(w)} <span class='n' id='tkn-{k}'></span></button>" for k, w in FILTERS)
    try:
        import standing_requests
        orders = standing_requests.panel_html(pod)
    except Exception as ex:   # never take the tab down
        orders = f"<p class='small muted'>Standing requests couldn't load: {e(str(ex))}</p>"
    return ("<div class='page-head'><div class='kick'>Everything the pod is doing for you</div><h1>Tasks</h1>"
            "<p class='small muted'>Every job in one list: research runs, conversations, standing requests and questions "
            "across your names. Mark one done or delete it once it has served its purpose.</p></div>"
            f"<div class='tk-chips' role='tablist'>{chips}</div>"
            "<div class='tk-wrap'><div class='tk-list' id='tk-list'><p class='small muted'>Loading…</p></div>"
            "<div class='tk-detail' id='tk-detail'><p class='small muted'>Pick a task on the left.</p></div></div>"
            f"<section class='tk-orders' id='standing-requests'>{orders}</section>")


CSS = """
.tk-chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 14px}
.tk-chip{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:5px 12px;font:500 12.5px Inter,system-ui,sans-serif;color:var(--ink2);cursor:pointer}
.tk-chip .n{color:var(--muted);margin-left:2px}.tk-chip.on{background:var(--ink);color:var(--card);border-color:var(--ink)}.tk-chip.on .n{color:inherit;opacity:.7}
.tk-wrap{display:grid;grid-template-columns:minmax(260px,360px) 1fr;gap:16px;align-items:start}
.tk-list{background:var(--card);border:1px solid var(--line);border-radius:12px;max-height:68vh;overflow:auto;padding:6px 0}
.tk-day{font:600 10.5px/1 Inter,system-ui,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);padding:12px 14px 6px}
.tk-row{display:flex;gap:9px;align-items:center;padding:7px 14px;cursor:pointer;font-size:13px}
.tk-row:hover{background:var(--card2)}.tk-row.on{background:color-mix(in srgb,var(--accent) 10%,transparent)}
.tk-row .t{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.tk-row .tm{color:var(--muted);font-size:11.5px;font-variant-numeric:tabular-nums}
.tk-row.st-done .t{color:var(--muted);text-decoration:line-through;text-decoration-color:color-mix(in srgb,var(--muted) 50%,transparent)}
.tk-dot{width:8px;height:8px;border-radius:50%;flex:none;background:var(--muted)}
.tk-dot.working{background:var(--accent);animation:tkpulse 1.2s ease-in-out infinite}.tk-dot.needs_you{background:var(--warn)}
.tk-dot.error{background:var(--crit)}.tk-dot.partial{background:var(--warn)}.tk-dot.queued{background:transparent;border:1.5px solid var(--muted)}.tk-dot.done{background:var(--good)}
@keyframes tkpulse{50%{opacity:.35}}@media (prefers-reduced-motion:reduce){.tk-dot.working{animation:none}}
.tk-detail{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;min-height:240px}
.tk-h{font:500 21px/1.3 var(--serif);margin:4px 0 6px}
.tk-st{font-weight:600}.tk-st.working{color:var(--accent)}.tk-st.needs_you{color:var(--warn)}.tk-st.error{color:var(--crit)}.tk-st.partial{color:var(--warn)}.tk-st.done{color:var(--good)}
.tk-you{background:var(--card2);border-radius:10px;padding:10px 14px;margin:14px 0}.tk-you p{margin:4px 0 0}
.tk-file{display:flex;gap:12px;align-items:center;border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:14px 0;cursor:pointer;max-width:520px}
.tk-file:hover{border-color:var(--accent)}.tk-fi{font-size:18px;color:var(--accent)}.tk-file div{flex:1}.tk-open{color:var(--accent);font-weight:600;font-size:12.5px}
.tk-btns{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}.tk-del{color:var(--crit)}
.tk-orders{margin-top:28px}
@media(max-width:1100px){.tk-wrap{grid-template-columns:1fr}}
"""

JS = r"""
/* ---------- Tasks inbox (tools/tasks.py) ---------- */
var TK={f:'all',sel:'',items:[]};
function taskFilter(f){ TK.f=f; [].forEach.call(document.querySelectorAll('.tk-chip'),function(b){ b.classList.toggle('on',b.getAttribute('data-f')===f); }); taskDraw(); }
function taskLoad(){ if(!document.getElementById('tk-list')) return;
  api('/api/tasks/list',{}).then(function(j){ if(!j.ok) return; TK.items=j.items;
    Object.keys(j.counts).forEach(function(k){ var n=document.getElementById('tkn-'+k); if(n) n.textContent=j.counts[k]||''; });
    var b=document.getElementById('tasks-badge'); if(b) b.textContent=(j.counts.needs_you+(j.counts.partial||0)+j.counts.error)||'';
    taskDraw(); }); }
function taskDraw(){ var l=document.getElementById('tk-list'); if(!l) return;
  var xs=TK.items.filter(function(x){ return TK.f==='all'||x.status===TK.f; });
  if(!xs.length){ l.innerHTML="<p class='small muted' style='padding:10px 14px'>Nothing here.</p>"; }
  else { var day='', h='';
    xs.forEach(function(x){ if(x.day!==day){ day=x.day; h+="<div class='tk-day'>"+esc(day)+"</div>"; }
      h+="<div class='tk-row st-"+x.status+(x.id===TK.sel?' on':'')+"' onclick=\"taskPick('"+x.id.replace(/'/g,'')+"')\">"+
        "<span class='tk-dot "+x.status+"'></span><span class='t'>"+(x.ticker?'<b>'+esc(x.ticker)+'</b> ':'')+esc(x.title)+"</span>"+
        "<span class='tm'>"+esc(x.time)+"</span></div>"; });
    l.innerHTML=h; }
  var cur=TK.items.filter(function(x){return x.id===TK.sel;})[0]||xs[0];
  var d=document.getElementById('tk-detail'); if(d&&cur){ TK.sel=cur.id; d.innerHTML=cur.detail_html;
    [].forEach.call(l.querySelectorAll('.tk-row'),function(r){ r.classList.toggle('on',r.getAttribute('onclick').indexOf("'"+cur.id+"'")>0); }); } }
function taskPick(id){ TK.sel=id; taskDraw(); }
function taskAct(id,action){ api('/api/tasks/act',{id:id,action:action}).then(function(j){ toast(j.message); taskLoad(); }); }
function taskRetry(agent,t){ api('/api/run',{agent:agent,ticker:t,force:true}).then(function(j){ after(j); taskLoad(); }); }
function openDraftFile(t,f){ location.hash='#name-'+t; setTimeout(function(){ if(window.railTab) railTab(t,'drafts'); },300); }
setInterval(function(){ if((location.hash||'')==='#tasks'&&!document.hidden) taskLoad(); },5000);
window.addEventListener('hashchange',function(){ if(location.hash==='#tasks') taskLoad(); });
document.addEventListener('DOMContentLoaded',function(){ taskLoad(); });
"""
