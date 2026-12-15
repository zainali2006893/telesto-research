"""The chat dock: one chat panel docked on the right of every tab, beside the work. No AI in this file.

It replaces the Ask pop-up. Along the top you pick the kind of help (Answer, Debate, Coach, All names) and what
it is about (your desk, a company, or for All names: all, book, watch list or a theme). Both are one click, and
the "about" follows the company page you are on. A second menu switches between your recent conversations for that
choice, or starts a new one.

What comes back sits inside the chat:
  - Answer on a company: your question, then a card that says Queued / Working / Draft ready (Open the draft) /
    Failed (Try again). The answer itself is a draft in the company's Drafts tray, as before.
  - Debate and Coach: the conversation itself (the same helpers as before: behavioural sparring partner, sparring
    partner, map coach).
  - All names: one table per question (tools/across.py).

Fold the dock away with the arrow at its top right (or press \\ ); "/" opens it and puts the cursor in the box.

    feed_html(pod, ticker, current, pending)  ->  the "Answer on a company" thread as HTML
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tasks  # noqa: E402

e = html.escape
FEED_MAX = 12


def feed_html(pod: Path, ticker: str, current: dict | None, pending: list[dict]) -> tuple[str, bool]:
    """(html, busy): your research questions on one company with their result cards, oldest first."""
    t = (ticker or "").upper()
    xs = [x for x in tasks.items(pod, current, pending) if x["ticker"] == t and x["source"] in ("run", "queue")
          and (x.get("request") or "").strip()][:FEED_MAX]
    if not xs:
        return ("<div class='dk-empty'>Ask anything about " + e(t) + ". The answer comes back here as a card and as "
                "a draft in its Drafts tray.</div>", False)
    out = []
    for x in reversed(xs):
        out.append(f"<div class='msg you'>{e(x['request'])}</div>")
        st = x["status"]
        if st == "needs_you" and x.get("result"):
            card = (f"<b>Draft ready</b><div class='small muted'>{e(x['who'])} · {e(x['result']['file'])}</div>"
                    f"<div class='dk-btns'><button class='run' onclick='openDraftFile({e(json.dumps(t), quote=True)},"
                    f"{e(json.dumps(x['result']['file']), quote=True)})'>Open the draft</button>"
                    "<button class='run ghost' onclick='openReview()'>Review all drafts</button></div>")
        elif st == "done":
            card = (f"<b>Done</b><div class='small muted'>{e(x['who'])}: {e(x['line'] or 'finished')}</div>"
                    + (f"<div class='dk-btns'><button class='run ghost' onclick='offView({e(json.dumps(t), quote=True)},"
                       f"{e(json.dumps(x['result']['offense']), quote=True)},\"\")'>Open</button></div>"
                       if x.get("result") and x["result"].get("offense") else
                       f"<div class='dk-btns'><button class='run ghost' onclick='openDraftFile({e(json.dumps(t), quote=True)},"
                       f"{e(json.dumps(x['result']['file']), quote=True)})'>Open</button></div>" if x.get("result") else ""))
        elif st == "error" and x.get("agent") == "OFFENSE":
            card = f"<b>It didn't finish</b><div class='small'>{e(x['line'] or 'The run failed.')}</div>"
        elif st == "error":
            card = (f"<b>It didn't finish</b><div class='small'>{e(x['line'] or 'The run failed.')}</div>"
                    f"<div class='dk-btns'><button class='run' onclick='taskRetry({e(json.dumps(x['agent']), quote=True)},"
                    f"{e(json.dumps(t), quote=True)});setTimeout(dockLoad,800)'>Try again</button></div>")
        else:
            card = (f"<b>{'Working on it' if st == 'working' else 'Queued'}</b><div class='small muted'>{e(x['who'])}"
                    f"{': ' + e(x['line']) if x.get('line') else ''}</div>")
        out.append(f"<div class='msg agent dk-card st-{st}'><span class='tk-dot {st}'></span><div>{card}</div></div>")
    busy = any(x["status"] in ("working", "queued") for x in xs)
    return "".join(out), busy


CSS = """
#dock{position:fixed;top:0;right:0;bottom:0;width:var(--dock-w,380px);z-index:30;background:var(--card);border-left:1px solid var(--line);display:none;flex-direction:column}
body.dock-on #dock{display:flex}body.dock-on main,body.dock-on footer{margin-right:var(--dock-w,380px)}
#dock-tab{position:fixed;right:0;top:42%;z-index:29;writing-mode:vertical-rl;border:1px solid var(--line);border-right:0;border-radius:8px 0 0 8px;background:var(--card);color:var(--ink2);font:600 12px Inter,system-ui,sans-serif;padding:12px 6px;cursor:pointer}
body.dock-on #dock-tab{display:none}
.dk-hd{display:flex;align-items:center;gap:6px;padding:12px 12px 6px}
.dk-modes{display:flex;gap:2px;border:1px solid var(--line);border-radius:9px;padding:2px;flex:1}
.dk-mode{flex:1;border:0;background:transparent;border-radius:7px;padding:6px 4px;font:500 12px Inter,system-ui,sans-serif;color:var(--ink2);cursor:pointer;white-space:nowrap}
.dk-mode.on{background:var(--accent);color:#fff}html[data-theme=dark] .dk-mode.on{color:#0E1320}
.dk-x{border:0;background:transparent;color:var(--muted);font-size:16px;cursor:pointer;padding:4px 6px}
.dk-ctx{display:flex;gap:6px;padding:4px 12px 8px;border-bottom:1px solid var(--line)}
.dk-ctx select{flex:1;min-width:0;font-size:12.5px}
.dk-title{padding:6px 12px;border-bottom:1px solid var(--line)}
.dk-title input{width:100%;border:1px solid transparent;background:transparent;font-weight:600;font-size:13.5px;padding:3px 6px;border-radius:6px;color:inherit}
.dk-title input:hover{border-color:var(--line)}.dk-title input:focus{border-color:var(--accent,#2F55B5);outline:none;background:var(--card,#fff)}
.dk-help{font-size:11.5px;color:var(--muted);padding:6px 14px 0}
.dk-msgs{flex:1;overflow:auto;padding:10px 12px;display:flex;flex-direction:column;gap:8px}
#dock .msg{max-width:94%;padding:8px 11px;border-radius:12px;font-size:13px;line-height:1.5}
#dock .msg.you{align-self:flex-end;background:var(--accent);color:#fff;border-bottom-right-radius:4px;white-space:pre-wrap}
html[data-theme=dark] #dock .msg.you{color:#0E1320}
#dock .msg.agent{align-self:flex-start;background:var(--card2);border-bottom-left-radius:4px}
#dock .msg.err{background:color-mix(in srgb,var(--crit) 12%,transparent)}
#dock .msg.thinking:after{content:'…';animation:tkpulse 1.2s infinite}
#dock .msg .note{font-size:11.5px;color:var(--warn);margin-top:4px}
.dk-card{display:flex;gap:9px;align-items:flex-start;border:1px solid var(--line);background:var(--card)!important}.dk-card .tk-dot{margin-top:5px}
.dk-btns{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}.dk-btns .run{padding:5px 10px;font-size:12px}
#dock .ac-card{margin:0;max-width:100%;align-self:stretch;font-size:12px}
.dk-empty{color:var(--muted);font-size:12.5px;padding:18px 6px;text-align:center}
.dk-foot{border-top:1px solid var(--line);padding:10px 12px;display:flex;gap:8px;align-items:flex-end}
.dk-foot textarea{flex:1;min-height:44px;max-height:180px;resize:vertical;font:13px/1.45 Inter,system-ui,sans-serif;border:1px solid var(--line);border-radius:10px;padding:8px 10px;background:var(--bg);color:var(--ink)}
.dk-foot .small{font-size:11px}
#ask-btn{display:none}
body.dock-on .askwrap{display:none}
body.dock-on #toast{right:calc(var(--dock-w,380px) + 16px)}
@media(max-width:1600px){:root{--dock-w:340px}}
/* Drawers never slide under the chat (2026-12-11). A drawer opens to the left of the open chat and is sized to the room
   left over. A wide review (side-by-side draft, review queue, coverage grid) folds the chat away while it is open, so the
   draft gets the whole width; the Chat tab on the right edge brings it back, and closing the review restores it. */
#drawer .head{flex-wrap:wrap;row-gap:8px}
body.dock-on #drawer{right:var(--dock-w,380px);width:min(680px,calc(96vw - var(--dock-w,380px)))}
body.dock-on.drawer-wide #drawer{width:min(1180px,calc(100vw - var(--dock-w,380px) - 24px))}
body.drawer-open:not(.dock-on) #drawer{padding-right:46px}
body.drawer-open:not(.dock-on) #dock-tab{z-index:31;box-shadow:-4px 0 14px rgba(28,21,48,.12)}
@media(min-width:1880px){body.dock-on.drawer-open:not(.drawer-wide) main,body.dock-on.drawer-open:not(.drawer-wide) footer{margin-right:var(--dock-w,380px)}
body.dock-on.drawer-open:not(.drawer-wide) #drawer{box-shadow:-12px 0 40px rgba(28,21,48,.14)}}
"""

JS = r"""
/* ---------- The chat dock (tools/dock.py) ---------- */
var DK={mode:localStorage.getItem('dk-mode')||'answer', about:'', chat:null, pinned:false, t:null};
var DK_HELP={answer:'A researched answer with sources. On a company it comes back as a draft card here and in its Drafts tray.',
  debate:'Argues against your view, one question at a time. Answer in your words.',
  coach:'Helps you think it through: asks questions and finds facts, never writes your view.',
  across:'One question across many companies, answered as one table. Numbers come from files in the pod, each with its source.'};
function dockOpen(on){ if(typeof DK_WAS!=='undefined'&&DK_WAS!==null) DK_WAS='you'; document.body.classList.toggle('dock-on',on); localStorage.setItem('dk-open',on?'1':'0'); }
function dockCtxFromPage(){ var h=location.hash||''; return h.indexOf('#name-')===0?h.slice(6):''; }
function dockCompanies(){ return (loadCmdItems()||[]).filter(function(x){return x.hash&&x.hash.indexOf('#name-')===0;})
  .map(function(x){ return {t:x.hash.slice(6),title:x.title}; }); }
function dockBuild(){ if(document.getElementById('dock')) return;
  var d=document.createElement('aside'); d.id='dock'; d.setAttribute('aria-label','Chat');
  d.innerHTML="<div class='dk-hd'><div class='dk-modes' role='tablist'>"+
    [['answer','Answer'],['debate','Debate'],['coach','Coach'],['across','All names']].map(function(m){
      return "<button class='dk-mode' data-m='"+m[0]+"' onclick=\"dockMode('"+m[0]+"')\">"+m[1]+"</button>"; }).join('')+
    "</div><button class='dk-x' title='Fold away (\\)' onclick='dockOpen(false)' aria-label='Fold the chat away'>&#x2192;</button></div>"+
    "<div class='dk-ctx'><select id='dk-about' onchange='dockAbout(this.value,true)' aria-label='About'></select>"+
    "<select id='dk-conv' onchange='dockConv(this.value)' aria-label='Conversation'></select></div>"+
    "<div class='dk-title' id='dk-title' style='display:none'><input id='dk-tname' maxlength='80' aria-label='Conversation name' "+
    "title='Rename: type a name and press Enter. Your name is never changed by the app.' "+
    "onkeydown=\"if(event.key==='Enter'){event.preventDefault();this.blur();}\" onchange='dockRename(this.value)'></div>"+
    "<div class='dk-help' id='dk-help'></div><div class='dk-msgs' id='dk-msgs'></div>"+
    "<div class='dk-foot'><textarea id='dk-say' placeholder='Ask…'></textarea><button class='run' onclick='dockSend()'>Send</button></div>";
  document.body.appendChild(d);
  var tab=document.createElement('button'); tab.id='dock-tab'; tab.textContent='Chat'; tab.onclick=function(){ dockOpen(true); dockFocus(); };
  document.body.appendChild(tab);
  document.getElementById('dk-say').addEventListener('keydown',function(ev){ if(ev.key==='Enter'&&!ev.shiftKey){ ev.preventDefault(); dockSend(); } });
  var saved=localStorage.getItem('dk-open'); dockOpen(saved===null?window.innerWidth>=1280:saved==='1');
  DK.about=dockCtxFromPage(); dockDraw(); dockWatchWide(); }
/* A wide review folds the chat away for as long as it is open, then puts it back as it was. Only the page's look
   changes: the saved open/closed choice is left alone. If you open or fold the chat yourself during the review,
   your choice stands when it closes. */
var DK_WAS=null;
function dockWatchWide(){ var b=document.body.classList;
  new MutationObserver(function(){ var wide=b.contains('drawer-open')&&b.contains('drawer-wide');
    if(wide&&DK_WAS===null){ DK_WAS=b.contains('dock-on'); if(DK_WAS) b.remove('dock-on'); }
    else if(!wide&&DK_WAS!==null){ var w=DK_WAS; DK_WAS=null; if(w===true) b.add('dock-on'); } })
  .observe(document.body,{attributes:true,attributeFilter:['class']}); }
function dockMode(m){ DK.mode=m; localStorage.setItem('dk-mode',m); DK.chat=null;
  if(m==='across'&&(!DK.about||DK.about.indexOf(':')<0&&['all','book','watch'].indexOf(DK.about)<0)) DK.about='all';
  if(m!=='across'&&['all','book','watch'].indexOf(DK.about)>=0||m!=='across'&&DK.about.indexOf('theme:')===0) DK.about=dockCtxFromPage();
  dockDraw(); dockFocus(); }
function dockAbout(v,byHand){ DK.about=v; DK.pinned=!!byHand; DK.chat=null; dockDraw(); }
function dockRoute(){ var t=DK.mode==='across'?'':DK.about; return {mode:DK.mode,t:t}; }
function dockDraw(){ if(!document.getElementById('dock')) return;
  [].forEach.call(document.querySelectorAll('.dk-mode'),function(b){ b.classList.toggle('on',b.getAttribute('data-m')===DK.mode); });
  var a=document.getElementById('dk-about'), opts='';
  if(DK.mode==='across'){ opts=[['all','All my companies'],['book','My book'],['watch','My watch list']].map(function(x){
      return "<option value='"+x[0]+"'"+(DK.about===x[0]?' selected':'')+">"+x[1]+"</option>"; }).join('')+
    (window.DK_THEMES||[]).map(function(x){ return "<option value='theme:"+esc(x[0])+"'"+(DK.about==='theme:'+x[0]?' selected':'')+">Theme: "+esc(x[1])+"</option>"; }).join(''); }
  else { opts="<option value=''>Your desk, maps and themes</option>"+dockCompanies().map(function(x){
      return "<option value='"+esc(x.t)+"'"+(x.t===DK.about?' selected':'')+">"+esc(x.title)+"</option>"; }).join(''); }
  a.innerHTML=opts;
  document.getElementById('dk-help').textContent=DK_HELP[DK.mode];
  var s=document.getElementById('dk-say'); s.placeholder=DK.mode==='answer'?(DK.about?'Ask about '+DK.about+'…':'Ask about your desk…'):
    DK.mode==='debate'?'The point you want tested (optional)':DK.mode==='coach'?'What you are stuck on (optional)':'e.g. who changed guidance this month?';
  dockLoad(); }
function dockConvOptions(list,label){ var c=document.getElementById('dk-conv');
  c.style.display=list===null?'none':''; if(list===null) return;
  c.innerHTML="<option value=''>New "+esc(label)+"</option>"+list.map(function(x){ return "<option value='"+esc(x.id)+"'"+
    (DK.chat&&DK.chat.id===x.id?' selected':'')+">"+esc(x.label)+"</option>"; }).join(''); }
function dockConv(id){ if(!id){ DK.chat=null; dockTitle(null); dockLoad(); return; }
  api('/api/chat/get',{id:id}).then(function(j){ if(j.ok){ DK.chat=j.chat; dockShowChat(j.chat); } }); }
function dockLoad(){ var r=dockRoute(); clearTimeout(DK.t); if(!DK.chat) dockTitle(null);
  api('/api/dock/feed',{mode:r.mode,ticker:r.t,names:DK.about}).then(function(j){ if(!j.ok){ toast(j.message); return; }
    if(j.kind==='chat'){ dockConvOptions(j.chats,'conversation'); if(DK.chat){ dockShowChat(DK.chat); }
      else document.getElementById('dk-msgs').innerHTML="<div class='dk-empty'>"+esc(j.label)+". Send a message to start, or pick an earlier conversation above.</div>"; }
    else { dockConvOptions(null); var m=document.getElementById('dk-msgs'); m.innerHTML=j.html; m.scrollTop=m.scrollHeight;
      if(j.busy) DK.t=setTimeout(dockLoad,4000); } }); }
function dockTitle(c){ var w=document.getElementById('dk-title'), i=document.getElementById('dk-tname'); if(!w) return;
  w.style.display=c?'':'none'; if(c&&document.activeElement!==i){ i.value=c.title||''; i.placeholder=c.label||'Untitled'; } }
function dockRename(v){ if(!DK.chat) return; v=(v||'').trim(); if(!v) return;
  api('/api/chat/rename',{id:DK.chat.id,title:v}).then(function(j){ if(!j.ok){ toast(j.message); return; } DK.chat=j.chat; toast('Renamed.'); dockLoad(); }); }
function dockShowChat(c){ DK.chat=c; dockTitle(c); var m=c.messages.map(function(x){ return "<div class='msg "+x.who+(x.error?' err':'')+(x.html?' md':'')+"'>"+(x.html||esc(x.text))+
    (x.notes||[]).map(function(n){return "<div class='note'>"+esc(n)+"</div>"}).join('')+"</div>"; }).join('');
  if(c.status==='thinking') m+="<div class='msg agent muted thinking'>thinking</div>";
  var b=document.getElementById('dk-msgs'); b.innerHTML=m||"<div class='dk-empty'>"+esc(c.help||'')+"</div>"; b.scrollTop=b.scrollHeight;
  clearTimeout(DK.t); if(c.status==='thinking') DK.t=setTimeout(function(){ if(DK.chat&&DK.chat.id===c.id) dockConv(c.id); },2000); }
function dockSend(){ var s=document.getElementById('dk-say'), text=s.value; var r=dockRoute();
  if(r.mode==='across'){ if(!text.trim()){ toast('Type the question first.'); return; }
    var box=document.getElementById('dk-msgs'); box.innerHTML+="<div class='msg you'>"+esc(text)+"</div><div class='msg agent thinking'>working it out</div>"; box.scrollTop=box.scrollHeight;
    api('/api/across',{action:'ask',question:text,names:DK.about||'all'}).then(function(j){ if(!j.ok){ toast(j.message); dockLoad(); return; } s.value=''; dockLoad(); }); return; }
  api('/api/ask/route',{mode:r.mode,ticker:r.t}).then(function(rt){ if(!rt.ok){ toast(rt.message); return; }
    if(rt.kind==='draft'){ if(!text.trim()){ toast('Type your question first.'); return; }
      api('/api/ask',{ticker:r.t,text:text,agent:''}).then(function(j){
        if(j.guide){ var b=document.getElementById('dk-msgs'); var em=b.querySelector('.dk-empty'); if(em) em.remove();
          b.innerHTML+="<div class='msg you'>"+esc(text)+"</div><div class='msg agent md'>"+j.guide+"</div>"; b.scrollTop=b.scrollHeight; s.value=''; return; }
        toast(j.message); if(j.ok){ s.value=''; dockLoad(); } }); return; }
    if(DK.chat&&DK.chat.status!=='thinking'){ if(!text.trim()) return;
      api('/api/chat/send',{id:DK.chat.id,text:text}).then(function(k){ if(!k.ok){ toast(k.message); return; } s.value=''; dockShowChat(k.chat); }); return; }
    api('/api/chat/start',{agent:rt.agent,ticker:r.t,mode:rt.chat_mode,first:text}).then(function(j){ if(!j.ok){ toast(j.message); return; }
      s.value=''; dockShowChat(j.chat); dockLoad(); }); }); }
function dockFocus(){ var s=document.getElementById('dk-say'); if(s) s.focus(); }
/* every old door into a chat now opens the dock */
function openAsk(mode,t){ dockBuild(); dockOpen(true); DK.mode=mode||DK.mode; DK.about=(t===undefined||t===null)?dockCtxFromPage():t; DK.chat=null; dockDraw(); dockFocus(); }
function showChat(c){ dockBuild(); dockOpen(true); DK.mode=(c.agent==='A14'?'debate':c.agent==='A10'||(c.agent==='A0'&&c.ticker)?'coach':DK.mode==='across'?'answer':DK.mode);
  DK.about=c.ticker||''; dockDraw(); DK.chat=c; dockShowChat(c); if(typeof closeDrawerClean==='function'&&drawerOpen()&&document.querySelector('#drawer .msgs')) closeDrawerClean(); }
function openAcross(id){ dockBuild(); dockOpen(true); DK.mode='across'; DK.about='all'; DK.chat=null; dockDraw(); }
function acrossToChat(id){ api('/api/across',{action:'chatmsg',id:id}).then(function(j){ if(!j.ok){ toast(j.message); return; }
  api('/api/chat/start',{agent:'A0',ticker:'',mode:'',first:j.text}).then(function(c){ if(!c.ok){ toast(c.message); return; }
    DK.mode='answer'; DK.about=''; dockDraw(); dockShowChat(c.chat); }); }); }
window.addEventListener('hashchange',function(){ if(!document.getElementById('dock')||DK.pinned||DK.mode==='across') return;
  var t=dockCtxFromPage(); if(t!==DK.about&&(t||DK.about)){ DK.about=t; DK.chat=null; dockDraw(); } });
document.addEventListener('keydown',function(ev){ if(ev.metaKey||ev.ctrlKey||ev.altKey) return;
  if(ev.key==='\\'&&!(typeof typing==='function'&&typing())){ ev.preventDefault(); dockOpen(!document.body.classList.contains('dock-on')); } },true);
document.addEventListener('DOMContentLoaded',dockBuild);
"""
