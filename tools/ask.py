"""One Ask box: a single door in for every question, with three modes. No AI here: it only decides which helper
takes the question.

Why (research doc "User flows", Zain approved 2026-12-08): there were seven doors in (the company prompt box,
Find out why, Debate my thesis, Talk it through, the sparring partner, the map coach and the worldview coach) and
it was never clear which to use. Now there is one Ask, opened from the sidebar or with the / key, and you pick
what kind of help you want:

    Answer   a researched, written answer with sources. It comes back as a draft to review (company), or as a
             conversation with the sparring partner when it is about your desk as a whole.
    Debate   argues against your view, one question at a time (the behavioural sparring partner on a company,
             the sparring partner on your desk).
    Coach    helps you think it through: asks questions and fetches facts, never writes your view (the thesis
             coach on a company, the map coach on your maps and themes).

What it is about is picked from the page you are on (a company page gives that company) and can be changed.
"""
from __future__ import annotations

MODES = ("answer", "debate", "coach")
MODE_HELP = {"answer": "A researched, written answer with sources. On a company it comes back as a draft to review.",
             "debate": "Argues against your view, one question at a time. You answer in your words.",
             "coach": "Helps you think it through: asks questions and finds facts, never writes your view."}


def route(mode: str, ticker: str = "") -> dict:
    """{kind: draft|chat, agent, chat_mode, label}: which helper takes the question."""
    mode = mode if mode in MODES else "answer"
    t = (ticker or "").strip().upper()
    if t:
        return {"answer": {"kind": "draft", "agent": "", "chat_mode": "", "label": f"Research answer on {t}"},
                "debate": {"kind": "chat", "agent": "A14", "chat_mode": "", "label": f"Debate {t}"},
                "coach": {"kind": "chat", "agent": "A0", "chat_mode": "", "label": f"Think {t} through"}}[mode]
    return {"answer": {"kind": "chat", "agent": "A0", "chat_mode": "", "label": "Ask about your desk"},
            "debate": {"kind": "chat", "agent": "A0", "chat_mode": "review", "label": "Debate your worldview"},
            "coach": {"kind": "chat", "agent": "A10", "chat_mode": "", "label": "Coach on your maps and themes"}}[mode]


def api_route(mode: str, ticker: str) -> dict:
    r = route(mode, ticker)
    return dict(r, ok=True, ticker=(ticker or "").strip().upper())


JS = r"""
/* ---------- One Ask box (tools/ask.py) ---------- */
var ASK_HELP=__ASK_HELP__, ASK={mode:'answer',t:''};
function askCtx(){ var h=location.hash||''; return h.indexOf('#name-')===0?h.slice(6):''; }
function openAsk(mode,t){ ASK.mode=mode||ASK.mode||'answer'; ASK.t=(t===undefined||t===null)?askCtx():t; askDraw(''); }
function askDraw(keep){ var cos=(loadCmdItems()||[]).filter(function(x){return x.hash&&x.hash.indexOf('#name-')===0;});
  var opts="<option value=''>Your desk, maps and themes</option>"+cos.map(function(x){ var t=x.hash.slice(6);
    return "<option value='"+esc(t)+"'"+(t===ASK.t?' selected':'')+">"+esc(x.title)+"</option>"; }).join('');
  var seg=['answer','debate','coach'].map(function(m){ return "<button class='askmode"+(m===ASK.mode?' on':'')+"' "+
    "onclick=\"ASK.mode='"+m+"';askDraw(document.getElementById('asktext').value)\">"+m.charAt(0).toUpperCase()+m.slice(1)+"</button>"; }).join('');
  drawer("<div class='head'><h2>Ask</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div>"+
    "<div class='askseg' role='tablist'>"+seg+"</div><div class='help'>"+esc(ASK_HELP[ASK.mode])+"</div>"+
    "<label class='small muted'>About</label> <select id='askabout' onchange='ASK.t=this.value'>"+opts+"</select>"+
    "<textarea class='say' id='asktext' style='margin-top:10px;min-height:110px' placeholder='"+
    (ASK.mode==='answer'?'e.g. why did it fall 8% this week, and does it touch my call?':
     ASK.mode==='debate'?'Optional: the point you want tested first':'Optional: what you are stuck on')+"'></textarea>"+
    "<div class='foot'><button class='run' onclick='askGo2()'>"+(ASK.mode==='answer'?'Ask':'Start')+"</button> "+
    "<span class='small muted'>Enter sends · Tab switches mode</span>"+
    " <button class='run ghost' style='margin-left:auto' onclick='openArticle()'>Drop an article</button></div>");
  var a=document.getElementById('asktext'); a.value=keep||''; a.focus();
  a.addEventListener('keydown',function(ev){ if(ev.key==='Enter'&&!ev.shiftKey){ ev.preventDefault(); askGo2(); }
    if(ev.key==='Tab'){ ev.preventDefault(); var ms=['answer','debate','coach']; ASK.mode=ms[(ms.indexOf(ASK.mode)+1)%3]; askDraw(a.value); } }); }
function askGo2(){ var text=(document.getElementById('asktext')||{}).value||''; var t=ASK.t||'';
  if(ASK.mode==='answer'&&t&&!text.trim()){ toast('Write your question first.'); return; }
  api('/api/ask/route',{mode:ASK.mode,ticker:t}).then(function(r){ if(!r.ok){toast(r.message);return;}
    if(r.kind==='draft'){ api('/api/ask',{ticker:t,text:text,agent:''}).then(function(j){
        if(j.guide){ drawer("<div class='head'><h2>Ask</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div><div class='md'>"+j.guide+"</div>"); return; }
        after(j);
        if(j.ok){ closeDrawerClean(); location.hash='#name-'+t; setTimeout(function(){ if(window.railTab) railTab(t,'drafts'); },300); } }); return; }
    api('/api/chat/start',{agent:r.agent,ticker:t,mode:r.chat_mode,first:text}).then(function(j){ if(!j.ok){toast(j.message);return;}
      showChat(j.chat); }); }); }
document.addEventListener('keydown',function(ev){ if(ev.key!=='/'||ev.metaKey||ev.ctrlKey||ev.altKey) return;
  if(typeof typing==='function'&&typing()) return; if(typeof drawerOpen==='function'&&drawerOpen()) return;
  ev.preventDefault(); openAsk('answer'); });
document.addEventListener('DOMContentLoaded',function(){ if(document.getElementById('ask-btn')) return;
  var b=document.createElement('button'); b.id='ask-btn'; b.title='Ask (/)'; b.onclick=function(){ openAsk('answer'); };
  b.innerHTML="<span class='lbl'>Ask</span><kbd>/</kbd>"; document.body.appendChild(b); });
"""

CSS = ("#ask-btn{position:fixed;left:12px;bottom:100px;width:calc(var(--side-w,216px) - 24px);z-index:8;border:0;border-radius:8px;"
       "background:var(--accent);color:#fff;font:600 13px/1 'Inter',system-ui,sans-serif;padding:10px 12px;text-align:left;cursor:pointer}"
       "#ask-btn kbd{float:right;opacity:.7;font:500 11px/1 ui-monospace,monospace}"
       "html[data-theme=dark] #ask-btn{color:#0E1320}"
       "@media(max-width:1500px){#ask-btn .lbl{display:none}#ask-btn kbd{float:none}}"
       ".askseg{display:inline-flex;border:1px solid var(--line);border-radius:9px;padding:3px;gap:3px;margin:10px 0 4px}"
       ".askmode{border:0;background:transparent;padding:6px 14px;border-radius:7px;font:500 13px 'Inter',system-ui,sans-serif;"
       "color:var(--ink2);cursor:pointer}.askmode.on{background:var(--accent);color:#fff}"
       "html[data-theme=dark] .askmode.on{color:#0E1320}")


def js() -> str:
    import json
    return JS.replace("__ASK_HELP__", json.dumps(MODE_HELP))
