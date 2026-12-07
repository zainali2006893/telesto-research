"""The Documents tab: your desk documents as nicely set pages, each with a prompt bar. No AI in this file.

    Supply-chain map, Bottleneck map, Worldview   rendered, with who wrote them and when, and an Edit button
    Prompt bar                                     "Ask AI to add something": the document helper writes a DRAFT in
                                                   desk/doc_drafts/ (never in your document)
    Drafts under each document                    Use it (opens your editor with the draft pasted at the end, for you
                                                   to change and save yourself), Send feedback, Not useful
Your documents stay yours: only your own Save in the editor changes them.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402

e = html.escape
DOCS = [("supply_chain_map", "desk/supply_chain_map.md", "Supply-chain map",
         "Who supplies whom, layer by layer. Read-throughs follow the links you write here."),
        ("bottleneck_map", "desk/bottleneck_map.md", "Bottleneck map",
         "What constrains the build-out, who owns each constraint, who pays for it."),
        ("worldview", "desk/worldview.md", "Worldview", "Your beliefs about the world, in your words.")]
DOC_BY_PATH = {p: (k, title) for k, p, title, _ in DOCS}


def drafts_dir(pod: Path) -> Path:
    return pod / "desk" / "doc_drafts"


def _state(pod: Path) -> dict:
    p = drafts_dir(pod) / "state.json"
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return {}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def target_of(text: str) -> str:
    m = re.search(r"(?im)^For:\s*(\S+)", text)
    return m.group(1) if m else ""


def pending(pod: Path) -> list[dict]:
    st = _state(pod)
    out = []
    for p in sorted(drafts_dir(pod).glob("20*.md"), reverse=True) if drafts_dir(pod).exists() else []:
        text = p.read_text(encoding="utf-8", errors="replace")
        if st.get(p.name) == _sha(text):
            continue
        req = re.search(r"(?im)^Request:\s*(.+)$", text)
        out.append({"file": p.name, "target": target_of(text), "text": text, "request": req.group(1) if req else "",
                    "when": dt.datetime.fromtimestamp(p.stat().st_mtime)})
    return out


def set_aside(pod: Path, file: str) -> dict:
    p = drafts_dir(pod) / file
    if not re.match(r"^\d{4}-\d{2}-\d{2}\.md$", file or "") or not p.exists():
        return {"ok": False, "message": "That draft is gone."}
    st = _state(pod)
    st[file] = _sha(p.read_text(encoding="utf-8", errors="replace"))
    drafts_dir(pod).mkdir(parents=True, exist_ok=True)
    (drafts_dir(pod) / "state.json").write_text(json.dumps(st, indent=1))
    return {"ok": True, "message": "Set aside."}


def draft_body(pod: Path, file: str) -> str:
    """The part of a draft that goes into the editor when Zain clicks 'Use it': the Draft section only."""
    p = drafts_dir(pod) / file
    if not re.match(r"^\d{4}-\d{2}-\d{2}\.md$", file or "") or not p.exists():
        return ""
    text = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"(?ms)^## Draft\s*\n(.*?)(?=^## |\Z)", text)
    return (m.group(1) if m else text).strip()


def request_text(doc_path: str, ask: str) -> str:
    return f"For: {doc_path}. {ask.strip()}"


def render(pod: Path, have: bool, extra: list | None = None) -> str:
    """extra: [(key, title, html)] panes shown after your documents (unit economics, evidence, the capex ledger)."""
    waiting = pending(pod)
    nav = "".join(f"<button class='docbtn' data-doc='{k}' onclick=\"pickDoc('{k}')\">{e(t)}"
                  + (f" <span class='small'>· {n} draft{'s' if n > 1 else ''}</span>" if (n := sum(1 for w in waiting if w['target'] == p)) else "")
                  + "</button>" for k, p, t, _ in DOCS)
    panes = []
    for k, rel, title, why in DOCS:
        p = pod / rel
        text = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
        when = dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%-d %b") if p.exists() else ""
        body = (f"<div class='docbody'>{dashboard.md(text)}</div>" if text.strip() else
                f"<div class='empty'><span>Not written yet. {e(why)}</span><button class='run' onclick=\"editFile('{rel}')\">"
                "Start writing</button></div>")
        ds = []
        for d in (w for w in waiting if w["target"] == rel):
            ds.append(f"<div class='sec' style='border-style:dashed'><div class='top'><b>AI draft"
                      f"{': ' + e(d['request'][:120]) if d['request'] else ''}</b><span class='by'>You asked · "
                      f"{d['when']:%-d %b %H:%M}</span></div><details><summary>Read it</summary><div class='md'>"
                      f"{dashboard.md(d['text'])}</div></details><div class='small muted'>Nothing changes in your document "
                      "until you use it and save.</div><div>"
                      f"<button class='run' onclick=\"useDocDraft('{rel}','{e(d['file'])}')\">Use it (opens your editor)</button>"
                      f"<button class='run ghost' onclick=\"docFeedback('{rel}')\">Send feedback</button>"
                      f"<button class='run ghost' onclick=\"docAside('{e(d['file'])}')\">Not useful</button></div></div>")
        panes.append(f"<div class='docpane' data-doc='{k}'><div class='co-head'><div><div class='lbl'>Document</div>"
                     f"<h2 style='font-size:34px;margin:6px 0 0'>{e(title)}</h2></div><span class='by'>{'Written by Zain · last edit ' + when if when else 'Empty'} "
                     f"<button class='run ghost' onclick=\"editFile('{rel}')\">Edit</button></span></div>"
                     f"<div class='row askrow'><input class='txt' id='docask_{k}' aria-label='Ask about this document' "
                     f"placeholder='Ask AI to add something (it comes back as a draft), e.g. map the layers of the AI "
                     f"buildout first'><button class='run' onclick=\"docAsk('{rel}','{k}')\"{'' if have else ' disabled'}>"
                     f"Ask</button></div>{''.join(ds)}<div class='sec'>{body}</div>"
                     f"{link_table(pod, have) if k == 'supply_chain_map' else ''}</div>")
    for k, title, inner in extra or []:
        nav += f"<button class='docbtn' data-doc='{k}' onclick=\"pickDoc('{k}')\">{e(title)}</button>"
        panes.append(f"<div class='docpane' data-doc='{k}'><div class='co-head'><div><div class='lbl'>Desk tool</div>"
                     f"<h2 style='font-size:34px;margin:6px 0 0'>{e(title)}</h2></div></div>{inner}</div>")
    return (f"<div class='docs'><nav class='doclist'><div class='lbl'>Documents</div>{nav}</nav>"
            f"<div class='docmain'>{''.join(panes)}</div></div>")


FIRST_LINKS = ("Draft first links for the names in my pod ({names}): one ### TICKER block each with Suppliers, "
               "Customers, Peers and Shared bottlenecks in the map's format. Under each block add a 'Source:' line for "
               "every link (a filing, a call or a news report, with its date) and say how sure it is: confirmed in a "
               "filing, reported, or a guess. Leave out 'Why:' lines: the reasoning is mine to write.")


def link_table(pod: Path, have: bool) -> str:
    """The supply-chain map as a table (read from your file, never written), and a one-click first draft of links."""
    import supply_map
    m = supply_map.load(pod)
    nodes = m.get("nodes") or {}
    names = sorted(p.name for p in (pod / "names").glob("*") if p.is_dir()) if (pod / "names").exists() else []
    n_links = sum(len(getattr(x, k)) for x in nodes.values() for k in supply_map.LIST_FIELDS)
    ask = FIRST_LINKS.format(names=", ".join(names) or "none yet")
    btn = (f"<button class='run{' ghost' if n_links >= 5 else ''}' onclick=\"api('/api/doc/ask',{{doc:'desk/supply_chain_map.md',"
           f"text:{e(json.dumps(ask))}}}).then(after)\"{'' if have else ' disabled'}>Draft first links from my names</button>"
           " <span class='small muted'>Comes back as a draft with a source and a confidence for each link. You decide "
           "what goes in.</span>")
    if not nodes:
        return f"<div class='sec'><b>Links</b><p class='small muted'>No links written yet.</p>{btn}</div>"
    rows = "".join(f"<tr><td><b>{e(t)}</b><div class='small muted'>{e(n.layer)}</div></td><td>{e(', '.join(n.suppliers))}</td>"
                   f"<td>{e(', '.join(n.customers))}</td><td>{e(', '.join(n.peers))}</td><td>{e(', '.join(n.bottlenecks))}</td></tr>"
                   for t, n in sorted(nodes.items()))
    return (f"<div class='sec'><b>Links, as a table</b> <span class='small muted'>{len(nodes)} companies, {n_links} links. "
            "Read-throughs follow these.</span><div class='scroll'><table><tr><th>Company</th><th>Suppliers</th>"
            f"<th>Customers</th><th>Peers</th><th>Shared bottlenecks</th></tr>{rows}</table></div>{btn}</div>")


CSS = """
.docs{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start;margin-bottom:24px}
.doclist{flex:1 1 200px;display:flex;flex-direction:column;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px}
.doclist .lbl{font-size:11px;font-weight:600;letter-spacing:.01em;color:var(--muted)}
.docbtn{text-align:left;background:transparent;border:0;color:var(--ink2);font:500 14px Inter,sans-serif;padding:8px 10px;border-radius:8px;cursor:pointer}
.docbtn.on{background:var(--card2);color:var(--ink);box-shadow:inset 3px 0 0 var(--brand-red)}
.docmain{flex:999 1 560px;min-width:0}.docpane{display:none;flex-direction:column;gap:12px}.docpane.on{display:flex}
.askrow input{flex:1;min-width:240px}.docbody h1{font-size:22px}.docbody h2{font-size:18px}
"""

JS = r"""
function pickDoc(k){ try{localStorage.setItem('doc',k);}catch(x){} docShow(); }
function docShow(){ var k=null; try{k=localStorage.getItem('doc');}catch(x){}
  var panes=document.querySelectorAll('.docpane'); if(!panes.length) return;
  if(!k||!document.querySelector('.docpane[data-doc="'+k+'"]')) k=panes[0].dataset.doc;
  panes.forEach(function(p){p.classList.toggle('on',p.dataset.doc===k)});
  document.querySelectorAll('.docbtn').forEach(function(b){b.classList.toggle('on',b.dataset.doc===k)}); }
document.addEventListener('DOMContentLoaded',docShow);
function docAsk(rel,k){ var b=document.getElementById('docask_'+k); if(!b||!b.value.trim()){toast('Type what you want first.');return;}
  api('/api/doc/ask',{doc:rel,text:b.value}).then(function(j){ if(j.ok) b.value=''; after(j); }); }
function docAside(f){ api('/api/doc/draft',{action:'aside',file:f}).then(after); }
var DOCFB=null;
function docFeedback(rel){ DOCFB=rel; drawer("<div class='head'><h2>Send feedback</h2><button class='run' onclick='sendDocFeedback()'>Send</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>Say what to change. The helper writes a new draft.</div>"+
  "<textarea class='say' id='docfb'></textarea>"); }
function sendDocFeedback(){ var v=document.getElementById('docfb').value; if(!v.trim()){toast('Write your feedback first.');return;}
  api('/api/doc/ask',{doc:DOCFB,text:'Revise your last draft using my feedback: '+v}).then(function(j){ if(j.ok) document.getElementById('drawer').classList.remove('on'); after(j); }); }
function useDocDraft(rel,f){ api('/api/doc/draft',{action:'body',file:f}).then(function(j){ if(!j.ok){toast(j.message);return;}
  editFile(rel); var tries=0, iv=setInterval(function(){ var t=document.getElementById('edtext'); tries++;
    if(t&&t.value){ clearInterval(iv); t.value=t.value.replace(/\s*$/,'')+'\n\n'+j.text+'\n'; ED.dirty=true;
      toast('The draft is pasted at the end. Change what you like, then Save. Nothing is saved until you do.');
      api('/api/doc/draft',{action:'aside',file:f}); }
    if(tries>40) clearInterval(iv); },100); }); }
"""
