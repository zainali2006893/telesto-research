"""The Companies tab: one research report per name, the fund's view. No AI, no trading.

Each page reads top to bottom like a report:
    Where we stand   status, label, position, profit or loss from entry, alert, one next step
    Report sections  Thesis, What the street thinks, Why we differ, Facts, Valuation, ... (drafts.SECTIONS)
                     each says who wrote it and when; an empty one says in plain words what fills it
    Side column      "Ask for something" (prompt box), the Drafts tray, add files
The A-codes of the agents never show: agents just fill sections, as drafts Zain approves.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import drafts  # noqa: E402
import limits  # noqa: E402

e = html.escape

CSS = """
.co-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:10px;margin-bottom:12px}
.co-head .lbl,.co .lbl{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.co-head h1{font-size:36px;margin:2px 0 0}
.stand{border:1px solid #B53544;border-radius:12px;background:var(--card);padding:14px 18px;margin-bottom:16px}
.stand .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin-top:8px}
.stand .k{font-size:12px;color:var(--muted)}.stand .v{font:600 20px/1.3 var(--serif)}
.co{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}
.co .main{flex:999 1 560px;min-width:0;display:flex;flex-direction:column;gap:12px}
.co .side{flex:1 1 330px;display:flex;flex-direction:column;gap:12px}
.sec .body h1,.sec .body h2,.sec .md h1,.sec .md h2{font-size:17px;margin:12px 0 4px}.sec .body h3,.sec .md h3{font-size:15px}
.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 18px}
.sec .top{display:flex;justify-content:space-between;gap:10px;align-items:baseline;flex-wrap:wrap}
.sec h3{font:500 20px/1.3 var(--serif);margin:0}.by{font-size:12px;color:var(--muted)}
.sec .body{margin-top:8px;max-height:520px;overflow:auto}.sec .body.open{max-height:none}
.empty{display:flex;flex-wrap:wrap;gap:10px;justify-content:space-between;align-items:center;border:1px dashed var(--line);
border-radius:10px;padding:10px 12px;margin-top:8px;color:var(--muted)}
.draft{border-top:1px solid var(--line);padding-top:10px;margin-top:10px}.draft:first-of-type{border-top:0;margin-top:0;padding-top:0}
.draft .snip{font-size:13px;color:var(--ink2);margin:4px 0}
.draft details{margin:4px 0}.draft details .md{max-height:420px;overflow:auto;background:var(--card2);border-radius:8px;padding:8px 10px}
.next{background:var(--card2);border-radius:10px;padding:8px 10px;margin-top:8px}
.askbox{display:flex;flex-direction:column;gap:6px}.askbox textarea{min-height:64px}
.labelpick select{padding:3px 6px}
"""

JS = r"""
function ask(t){ var b=document.getElementById('ask_'+t), w=document.getElementById('askwho_'+t);
  if(!b||!b.value.trim()){toast('Type what you want first.');return;}
  api('/api/ask',{ticker:t,text:b.value,agent:w?w.value:''}).then(function(j){ if(j.ok) b.value=''; after(j); }); }
function askAgent(t,a,req){ api('/api/ask',{ticker:t,text:req||'',agent:a}).then(after); }
function draftAct(t,f,act){ var s=document.getElementById('dsec_'+t+'_'+f.replace('.','_'));
  api('/api/draft',{action:act,ticker:t,file:f,section:s?s.value:''}).then(after); }
var DR=null;
function editDraft(t,f){ api('/api/draft',{action:'get',ticker:t,file:f}).then(function(j){ if(!j.ok){toast(j.message);return;}
  DR={t:t,f:f}; drawer("<div class='head'><h2>Edit draft: "+esc(j.title)+"</h2><button class='run' onclick='approveEdited()'>Approve my version</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>Change anything, then approve: your version goes into "+
  esc(j.section_title)+" exactly as you leave it. The agent's file is not touched.</div><textarea class='ed' id='drtext'>"+esc(j.text)+"</textarea>"); }); }
function approveEdited(){ if(!DR) return; var s=document.getElementById('dsec_'+DR.t+'_'+DR.f.replace('.','_'));
  api('/api/draft',{action:'approve',ticker:DR.t,file:DR.f,section:s?s.value:'',text:document.getElementById('drtext').value}).then(function(j){
  if(j.ok){DR=null; document.getElementById('drawer').classList.remove('on');} after(j); }); }
function feedbackDraft(t,f){ DR={t:t,f:f}; drawer("<div class='head'><h2>Send feedback</h2><button class='run' onclick='sendFeedback()'>Send</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>Say what to change. The agent revises its draft and it comes back here.</div>"+
  "<textarea class='say' id='fbtext' placeholder='e.g. the second fact has no page number; drop the guidance section'></textarea>"); }
function sendFeedback(){ if(!DR) return; var v=document.getElementById('fbtext').value; if(!v.trim()){toast('Write your feedback first.');return;}
  api('/api/draft',{action:'feedback',ticker:DR.t,file:DR.f,text:v}).then(function(j){ if(j.ok){DR=null; document.getElementById('drawer').classList.remove('on');} after(j); }); }
function setLabel(t,v){ api('/api/label',{ticker:t,label:v}).then(after); }
function talkIt(t){ openChat('A0',t); }
"""


def _when(s: str) -> str:
    try:
        d = dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return s or ""
    return d.strftime("%-d %b %H:%M") if d.date() == dt.date.today() else d.strftime("%-d %b")


def _mtime(p: Path) -> str:
    return dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%-d %b") if p.exists() else ""


def _snip(text: str, n: int = 260) -> str:
    lines = [ln.strip("#*- >").strip() for ln in text.splitlines()]
    flat = " ".join(ln for ln in lines if ln and not ln.startswith("<!--") and not ln.startswith("|"))
    return flat[:n] + ("…" if len(flat) > n else "")


def held_row(g: dict, t: str) -> dict | None:
    return next((r for r in (g.get("pos") or (None, None, []))[2] if r["ticker"].upper() == t), None)


def pl_from_entry(n: dict, row: dict | None) -> float | None:
    entry = (n.get("lines") or {}).get("Entry")
    last = n["prices"][-1][1] if n.get("prices") else (row or {}).get("current")
    if not entry and row:
        entry = row.get("avg_entry")
    if not entry or not last:
        return None
    short = n["status"] == "Short" or (row or {}).get("side") == "short"
    return ((entry - last) if short else (last - entry)) / entry * 100


def next_step(n: dict, name_dir: Path, waiting: list, busy: bool) -> tuple[str, str]:
    """(plain words, button html) for the one thing to do next on this name."""
    t = n["ticker"]
    if waiting:
        return (f"Read {len(waiting)} draft{'s' if len(waiting) > 1 else ''} in the tray and approve, edit or send "
                "feedback.", f"<a class='run' style='text-decoration:none;display:inline-block' href='#drafts-{e(t)}'>"
                "Go to drafts</a>")
    if busy:
        return "An agent is working on this name. Its result comes back here as a draft.", ""
    if n["alerts"]:
        a = n["alerts"][0]
        return f"{a.kind}: {a.message}", ""
    if not drafts.approved(name_dir, "facts") and not (name_dir / "agents" / "fact_base.md").exists():
        return ("Start with a fact base: every number from the filings, with its quote.",
                f"<button class='run' onclick=\"askAgent('{e(t)}','A2','')\">Ask for a starter fact base</button>")
    if not drafts.zain_filled(name_dir, "thesis.md"):
        return ("Write your thesis in a few lines.",
                f"<button class='run' onclick=\"editFile('names/{e(t)}/thesis.md')\">Write my thesis</button>")
    if not drafts.zain_filled(name_dir, "notes/why_we_differ.md"):
        return ("Write why your view differs from the street's.",
                f"<button class='run' onclick=\"editFile('names/{e(t)}/notes/why_we_differ.md')\">Write my view</button>")
    return "Nothing urgent. Ask for something below, or let the daily checks raise an alert.", ""


def stand_html(n: dict, g: dict, name_dir: Path, waiting: list, busy: bool) -> str:
    t = n["ticker"]
    row = held_row(g, t)
    pl = pl_from_entry(n, row)
    st = drafts.load_state(name_dir)
    opts = "".join(f"<option value='{x}'{' selected' if st.get('label') == x else ''} title='{e(drafts.LABEL_HELP[x])}'>"
                   f"{x}</option>" for x in drafts.LABELS)
    label = (f"<span class='labelpick'><select aria-label='Idea label' onchange=\"setLabel('{e(t)}',this.value)\">"
             f"<option value=''>Not labelled</option>{opts}</select></span>")
    size = f"{row['pct_of_book']:.1f}% of book" if row and row.get("pct_of_book") is not None else "Not held"
    plh = (f"<span class='{'good' if pl >= 0 else 'crit'}'>{pl:+.1f}%</span>" if pl is not None else
           "<span class='muted'>no entry yet</span>")
    alert = (e(dashboard.ALERT_MEANING.get(n["alerts"][0].kind, n["alerts"][0].message)) if n["alerts"]
             else "<span class='muted'>None today</span>")
    words, btn = next_step(n, name_dir, waiting, busy)
    return (f"<div class='stand'><div class='lbl'>Where we stand</div><div class='g'>"
            f"<div><div class='k'>Position</div><div class='v'>{e(size)}</div></div>"
            f"<div><div class='k'>Profit or loss from entry</div><div class='v'>{plh}</div></div>"
            f"<div><div class='k'>Alert</div><div class='small'>{alert}</div></div>"
            f"<div><div class='k'>Label (yours)</div><div>{label}</div></div>"
            f"<div style='grid-column:span 2'><div class='k'>One next step</div><div class='small'>{e(words)}</div>{btn}</div>"
            f"</div></div>")


def _zain_section(s: dict, t: str, name_dir: Path) -> str:
    rel = f"names/{t}/{s['file']}"
    p = name_dir / s["file"]
    edit = f"<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button>"
    if not drafts.zain_filled(name_dir, s["file"]):
        return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Only you write this</span></div>"
                f"<div class='empty'><span>{e(s['empty'])}</span><button class='run' onclick=\"editFile('{e(rel)}')\">"
                f"{e(s['btn'])}</button></div>")
    text = p.read_text(encoding="utf-8", errors="replace")
    return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Zain · {_mtime(p)} {edit}</span></div>"
            f"<div class='body'>{dashboard.md(text)}</div>")


def _ai_section(s: dict, t: str, name_dir: Path, waiting_in: set) -> str:
    a = drafts.approved(name_dir, s["key"])
    tray = (f"<div class='small warn' style='margin-top:6px'>A new draft for this section is waiting in the "
            f"<a href='#drafts-{e(t)}'>Drafts tray</a>.</div>") if s["key"] in waiting_in else ""
    if a:
        return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>{e(a['by'])} · {e(_when(a['when']))}</span></div>"
                f"{tray}<div class='body'>{dashboard.md(a['text'])}</div>")
    if tray:
        return f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Draft waiting</span></div>{tray}"
    btn = (f"<button class='run' onclick=\"askAgent('{e(t)}','{s['agent']}',{e(json.dumps(s.get('request', '')))})\">"
           f"{e(s['btn'])}</button>") if s.get("btn") else ""
    return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Empty</span></div>"
            f"<div class='empty'><span>{e(s['empty'])}</span>{btn}</div>")


def _sentiment(t: str, name_dir: Path, pod: Path) -> str:
    parts = []
    sp = name_dir / "packet" / "short_panel.md"
    if sp.exists():
        parts.append(f"<details><summary>Short interest, borrow cost, insider sales <span class='by'>· {_mtime(sp)}"
                     f"</span></summary>{dashboard.md(sp.read_text(encoding='utf-8', errors='replace'))}</details>")
    im = [r for r in dashboard.rows(pod / "data" / "options" / "implied_moves.csv") if r.get("ticker", "").upper() == t]
    if im:
        r = im[-1]
        parts.append(f"<p class='small'>Options: the market expects about <b>±{e(r.get('implied_move_pct', '?'))}%</b> "
                     f"on {e(r.get('event', 'the next print'))} ({e(r.get('event_date', r.get('date', '')))}).</p>")
    parts.append("<p class='small muted'>X chatter isn't tracked per name yet.</p>")
    body = "".join(parts)
    by = "Automatic" if len(parts) > 1 else "Empty"
    empty = "" if len(parts) > 1 else (f"<div class='empty'><span>{e(drafts.SECTION['sentiment']['empty'])}</span></div>")
    return (f"<div class='top'><h3>Sentiment and positioning</h3><span class='by'>{by}</span></div>{empty}"
            f"<div class='body'>{body if len(parts) > 1 else ''}</div>")


def _limits_section(inner: str, name_dir: Path) -> str:
    """Approved limits show as KPI cards (tools/limits.py) instead of plain text; the text stays one click away."""
    lims = limits.for_name(name_dir)
    if not lims:
        return inner
    top, _, rest = inner.partition("<div class='body'>")
    return (top + limits.cards_html(lims) + "<details><summary class='small muted'>The full text with the reasoning"
            "</summary><div class='body'>" + rest + "</details>")


def _signals_extra(name_dir: Path) -> str:
    rt = name_dir / "agents" / "read_throughs.md"
    if not rt.exists():
        return ""
    return (f"<details style='margin-top:8px'><summary>Read-throughs from linked companies (facts, automatic) "
            f"<span class='by'>· {_mtime(rt)}</span></summary>{dashboard.md(rt.read_text(encoding='utf-8', errors='replace'))}"
            "</details>")


def _log(name_dir: Path) -> str:
    rows = drafts.log_entries(name_dir, 12)
    raw = sorted((p.name for p in (name_dir / "raw").glob("20*") if p.is_dir()), reverse=True)[:3] \
        if (name_dir / "raw").exists() else []
    items = [f"<li>{e(_when(r['when']))} · {e(r['what'])}</li>" for r in rows]
    items += [f"<li>{e(d)} · Files added to raw/</li>" for d in raw]
    body = f"<ul class='small'>{''.join(items)}</ul>" if items else \
        f"<div class='empty'><span>{e(drafts.SECTION['log']['empty'])}</span></div>"
    return f"<div class='top'><h3>Log</h3><span class='by'>Automatic</span></div>{body}"


def sections_html(n: dict, name_dir: Path, pod: Path, waiting: list = ()) -> str:
    t = n["ticker"]
    waiting_in = {d["section"] for d in waiting}
    out = []
    for s in drafts.SECTIONS:
        if s["who"] == "zain":
            inner = _zain_section(s, t, name_dir)
            if s["key"] == "rules" and n.get("rules"):
                rows = "".join(f"<tr><td>{e(r['rule'].type)}</td><td>{e(r['rule'].text if hasattr(r['rule'], 'text') else str(r['rule']))}"
                               f"</td><td>{e(r['latest'])}</td><td>{'<b class=crit>hit</b>' if r['met'] else ''}</td></tr>"
                               for r in n["rules"])
                inner += (f"<details><summary>Each rule against the latest number</summary><table><tr><th>Type</th>"
                          f"<th>Rule</th><th>Latest</th><th></th></tr>{rows}</table></details>")
        elif s["key"] == "sentiment":
            inner = _sentiment(t, name_dir, pod)
        elif s["key"] == "log":
            inner = _log(name_dir)
        else:
            if s.get("hide_empty") and not drafts.approved(name_dir, s["key"]):
                continue
            inner = _ai_section(s, t, name_dir, waiting_in)
            if s["key"] == "signals":
                inner += _signals_extra(name_dir)
            if s["key"] == "limits":
                inner = _limits_section(inner, name_dir)
        out.append(f"<div class='sec' id='sec-{e(t)}-{s['key']}'>{inner}</div>")
    return "".join(out)


def next_html(t: str, agent: str) -> str:
    steps = drafts.NEXT.get(agent, [])
    if not steps and agent not in drafts.TALK_WORTHY:
        return ""
    btns = []
    for i, (label, a, req) in enumerate(steps):
        btns.append(f"<button class='run{'' if i == 0 else ' ghost'}' onclick=\"askAgent('{e(t)}','{a}',"
                    f"{e(json.dumps(req))})\">{'Logical next step: ' if i == 0 else ''}{e(label)}</button>")
    if agent == "A6":
        btns.insert(0, f"<button class='run ghost' onclick=\"openFile('names/{e(t)}/agents/bear_panel.md')\">"
                       "Write your rebuttals</button>")
    talk = ""
    if agent in drafts.TALK_WORTHY:
        talk = (f"<button class='run ghost' onclick=\"talkIt('{e(t)}')\">Talk it through</button>"
                "<div class='by'>“Talk it through” shows because this could change the thesis or how you see the position.</div>")
    return f"<div class='next'><div class='lbl'>Next step</div>{''.join(btns)}{talk}</div>"


def drafts_html(t: str, waiting: list) -> str:
    if not waiting:
        return ("<div class='muted small'>No drafts waiting. Ask for something above, or press a button in an empty "
                "section: the result comes back here for you to read before it goes into the report.</div>")
    out = []
    for d in waiting:
        sid = f"dsec_{t}_{d['file'].replace('.', '_')}"
        opts = "".join(f"<option value='{k}'{' selected' if k == d['section'] else ''}>{e(drafts.SECTION[k]['title'])}</option>"
                       for k in drafts.APPROVABLE)
        check = ""
        if d["check"] == "FAIL":
            check = (f"<div class='small warn'>The pod's check found {len(d['problems'])} problem(s): "
                     f"{e('; '.join(d['problems'][:3]))}</div>")
        asked = f"<div class='small'><b>You asked:</b> {e(d['request'][:300])}</div>" if d["request"] else ""
        out.append(
            f"<div class='draft'><b>{e(drafts.SECTION[d['section']]['title'])}{' (revised)' if d['revision'] else ''}</b>"
            f"<div class='by'>{e(d['who'])} · {d['when']:%-d %b %H:%M}</div>{asked}{check}"
            f"<div class='snip'>{e(_snip(d['text']))}</div>"
            f"<details><summary>Read it all</summary><div class='md'>{dashboard.md(d['text'])}</div></details>"
            f"<div class='small muted'>Goes into <select id='{e(sid)}' aria-label='Section'>{opts}</select></div>"
            f"<div><button class='run ghost' onclick=\"editDraft('{e(t)}','{e(d['file'])}')\">Edit</button>"
            f"<button class='run ghost' onclick=\"feedbackDraft('{e(t)}','{e(d['file'])}')\">Send feedback</button>"
            f"<button class='run' onclick=\"draftAct('{e(t)}','{e(d['file'])}','approve')\">Approve</button>"
            f"<button class='run ghost' onclick=\"draftAct('{e(t)}','{e(d['file'])}','dismiss')\">Not useful</button></div>"
            f"{next_html(t, d['agent'])}</div>")
    return "".join(out)


def ask_html(t: str, have: bool, busy: str) -> str:
    who = "".join(f"<option value='{a}'>{e(drafts.AGENT_NAME[a])}</option>" for a in drafts.ASKABLE)
    warn = ("" if have else "<div class='small warn'>Claude Code isn't installed or signed in, so requests can't run.</div>")
    status = f"<div class='small warn'>{e(busy)}</div>" if busy else ""
    return (f"<div class='sec askbox'><div class='lbl'>Ask for something</div>"
            f"<textarea class='txt' id='ask_{e(t)}' placeholder='e.g. check whether the street prices in platform revenue'>"
            f"</textarea><div class='row' style='align-items:center'><select id='askwho_{e(t)}' aria-label='Who does it'>"
            f"<option value=''>Pick for me</option>{who}</select>"
            f"<button class='run' onclick=\"ask('{e(t)}')\"{'' if have else ' disabled'}>Send</button></div>"
            f"<div class='by'>The result comes back as a draft below. Nothing goes into the report until you approve it.</div>"
            f"{status}{warn}"
            f"<div class='row' style='align-items:center;margin-top:10px;border-top:1px solid var(--line);padding-top:10px'>"
            f"<button class='run ghost' onclick=\"openChat('A14','{e(t)}')\"{'' if have else ' disabled'}>Debate my thesis</button>"
            f"<span class='small muted'>A conversation with an investor lens built on Alix Pasquet-style philosophy "
            f"(make money, not be right; how big is the mistake if wrong; limits to growth). One question at a time; "
            f"it argues, you decide, and it never writes your thesis.</span></div></div>")


def busy_line(t: str, cur: dict | None, pending: list) -> str:
    jobs = ([cur] if cur else []) + list(pending)
    mine = [j for j in jobs if j and j.get("ticker") == t]
    if not mine:
        return ""
    words = [f"{drafts.AGENT_NAME.get(j.get('agent', ''), 'An agent')} {'working now' if j is cur else 'waiting'}"
             for j in mine]
    return "In progress: " + ", ".join(words) + "."


def render(n: dict, g: dict, pod: Path, have: bool, cur=None, pending=(), extra_bottom: str = "",
           head_extra: str = "") -> str:
    t = n["ticker"]
    name_dir = n["dir"]
    waiting = drafts.pending(pod, name_dir)
    busy = busy_line(t, cur, list(pending))
    tags = "".join(f"<span class='pill'>{e(x)}</span> " for x in
                   ([n["status"]] + (["held"] if n.get("held") else []) + (["pre-system"] if n.get("legacy") else [])))
    price = ""
    if n.get("prices"):
        price = (f"<div class='sec'><details><summary><b>Price, with your entry and loss lines</b></summary>"
                 f"{dashboard.price_chart(n['prices'], n['lines'])}</details></div>")
    return (f"<div class='namecard' id='name-{e(t)}'>"
            f"<div class='co-head'><div><div class='lbl'>Company page · the fund's view</div><h1>{e(t)}</h1></div>"
            f"<div>{tags}</div></div>{head_extra}"
            + stand_html(n, g, name_dir, waiting, bool(busy))
            + "<div class='co'><div class='main'>" + sections_html(n, name_dir, pod, waiting) + price + extra_bottom + "</div>"
            + "<div class='side'>" + ask_html(t, have, busy)
            + f"<div class='sec' id='drafts-{e(t)}'><div class='lbl'>Drafts tray"
            f"{f' · {len(waiting)} waiting' if waiting else ''}</div>{drafts_html(t, waiting)}</div>"
            + "</div></div></div>")


CSS += limits.CSS
