"""Telesto Research: the pod's local app. One live page for the whole pod. Research only, no trading.

Start it with   ./pod   (or ./pod app, or double-click "Pod.command" in Finder). It opens
http://127.0.0.1:8765 in your browser. It runs only on your Mac: it listens on 127.0.0.1 (this computer),
nothing is sent anywhere, and it stops when you close the Terminal window (or press Ctrl+C).

Screens (it reuses tools/dashboard.py for the read-only ones):
  Today      what needs you now: alerts, steps waiting on you (with buttons that open the right file in your
             editor), agents that can run, the next two weeks of catalysts, files stuck in inbox/, recent runs,
             and a box to start a new name
  Ideas      the idea board            Names    one name at a time, with the 12 steps and its files
  Agents     run agents; queue; live log; output check results
  Add data   drag files in: inbox/ -> Filer -> names/TICKER/raw/<today>/ -> locked by raw_guard
  Monitor, Bear panels, Calls, Positions, Desk, Skill evals   as in the dashboard
Live refresh: when any pod file changes, the page updates by itself within a few seconds.

Agent runs (tools/agent_runner.py) use Claude Code with your Pro login, one at a time through a queue.
The Gatekeeper is asked first, your own files are guarded and put back if touched, and every output is
checked with check_agent_output.py. "Run all ready" walks the 12 steps like `./pod run TICKER --yes`,
stopping at the first step that is yours. A0 and A7 are conversations: you talk to them in a side panel
(tools/agent_chat.py), with the same guards on every turn.

Your own files (first read, thesis, memo, rules sheet, estimates, notes, worldview, bottleneck map) open in
the side panel too (tools/editor.py). The app saves exactly what you typed there, nothing else: the date
fills itself in on a first read, the old version is backed up, and agents still can never write these files.

Supply chain: Today shows the newest read-throughs (facts from companies you linked on your supply-chain map),
each name page shows a banner when a linked company filed or printed since you last looked, and Desk has your
map (you write it), its gap list and the A10 map coach (a conversation that asks; it never writes your map).

What it never has: any trade, order or position-sizing control.

Usage:
    python3 tools/pod_app.py [--port 8765] [--no-open]
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_chat  # noqa: E402
import alert_acks  # noqa: E402
import app_board  # noqa: E402
import agent_inputs  # noqa: E402
import collector  # noqa: E402
import source_view  # noqa: E402
import source_links  # noqa: E402
import tasks  # noqa: E402
import standing_requests  # noqa: E402
import across  # noqa: E402
import dock  # noqa: E402
import alpaca_keys  # noqa: E402
import agent_runner  # noqa: E402
import dashboard  # noqa: E402
import drills  # noqa: E402
import editor  # noqa: E402
import filer  # noqa: E402
import journal  # noqa: E402
import market  # noqa: E402
import new_name  # noqa: E402
import pod_cli  # noqa: E402
import pod_steps  # noqa: E402
import portfolio  # noqa: E402
import positions as pos  # noqa: E402
import raw_guard  # noqa: E402
import review  # noqa: E402
import scorecard  # noqa: E402
import xthread  # noqa: E402
import read_throughs  # noqa: E402
import supply_map  # noqa: E402
import primer  # noqa: E402
import usage  # noqa: E402
import themes  # noqa: E402
import first_run  # noqa: E402
import chart_finder  # noqa: E402
import review_queue  # noqa: E402
import connections  # noqa: E402
import look  # noqa: E402
import calls_page  # noqa: E402
import ask as ask_box  # noqa: E402
import articles  # noqa: E402
import coverage  # noqa: E402
import overnight  # noqa: E402
import offense  # noqa: E402
import daily_run  # noqa: E402
import sector_pack  # noqa: E402
import company_page  # noqa: E402
import morning  # noqa: E402
import calendar_page  # noqa: E402
import idea_screens  # noqa: E402
import ideas  # noqa: E402
import documents  # noqa: E402
import drafts  # noqa: E402
import gatekeeper  # noqa: E402
import structured_forms  # noqa: E402
import theme  # noqa: E402
import theme_pieces  # noqa: E402
import baskets  # noqa: E402
import pairs  # noqa: E402
import risk_flags  # noqa: E402
import unit_econ  # noqa: E402
import valuation_proposals  # noqa: E402
import evidence  # noqa: E402
import capex_ledger  # noqa: E402

POD = Path(__file__).resolve().parent.parent
e = html.escape
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
MAX_UPLOAD = 200 * 1024 * 1024
SKIP_DIRS = {".git", "__pycache__", "dashboard", ".claude", "evals/runs", "node_modules", "assets",
             "runs/cache"}   # runs/cache: the app's own speed caches (writing them is not a change to your pod)
STATE_TONE = {"done": "good", "ready": "info", "you": "warn", "blocked": "muted", "later": "muted", "optional": "muted"}
STATE_WORD = {"done": "done", "ready": "can run now", "you": "waiting on you", "blocked": "not yet",
              "later": "later", "optional": "any time"}
HEADLESS = [a for a in agent_runner.SKILLS if a not in agent_runner.INTERACTIVE]
TABS = [("today", "Morning"), ("tasks", "Tasks"), ("views", "Calls"), ("names", "Companies"), ("book", "Book"), ("calendar", "Calendar"), ("ideas", "Ideas"),
        ("desk", "Documents"), ("workshop", "Workshop")]
# Old links (#positions, #monitor, #agents ...) land on the tab that holds that page now.
OLD_TABS = {"board": "names", "bears": "names", "agents": "names", "positions": "book", "monitor": "book",
            "calls": "book", "intake": "workshop", "evals": "workshop"}
OPENABLE_ROOTS = ("names/", "desk/", "calls/", "alerts/", "runs/", "inbox/", "data/", "watchlist.csv", "trackers.json")
OPENABLE_SUFFIX = {".md", ".csv", ".txt", ".json", ".log"}
ASSETS = {"banner.jpg": "image/jpeg", "mark.png": "image/png", "wordmark.png": "image/png"}
AUTO_MAX_AGENTS = 6

APP_CSS = """
.hero{position:relative;border-radius:16px;overflow:hidden;padding:28px 28px 24px;margin:0 0 18px;
background:linear-gradient(90deg,rgba(15,25,35,.95) 0%,rgba(30,20,56,.85) 50%,rgba(104,46,71,.75) 100%),var(--grad)}
.hero:after{content:'';position:absolute;inset:0;pointer-events:none;opacity:.6;
background:url('/assets/brand/banner.jpg') right center/auto 160% no-repeat;
-webkit-mask-image:linear-gradient(90deg,transparent 45%,#000 80%);mask-image:linear-gradient(90deg,transparent 45%,#000 80%)}
.hero>*{position:relative;z-index:1}
@media (max-width:1300px){.hero:after{background-size:auto 120%}}@media (max-width:1000px){.hero:after{display:none}}
.hero h1{font-size:34px;margin:0 0 6px}.hero .sub{color:var(--ink2)}
.hero .stats{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}
.hero .stat{position:relative;background:rgba(18,13,34,.82);border:1px solid rgba(244,241,234,.18);border-radius:12px;padding:8px 14px;min-width:120px}
.hero .stat b{display:block;font:500 24px/1.2 var(--serif)}.hero .stat span{font-size:12px;color:var(--ink2)}
.today{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:18px}
@media (max-width:1000px){.today{grid-template-columns:1fr}}
.item{display:flex;gap:10px;align-items:flex-start;padding:10px 0;border-bottom:1px solid var(--line)}.item:last-child{border-bottom:0}
.item .t{font:600 13px/1.4 'JetBrains Mono',ui-monospace,monospace;min-width:72px}.item .t a{text-decoration:none}
.steps{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin:10px 0 16px}
.step{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
.step .n{font:600 12px/1.2 'JetBrains Mono',ui-monospace,monospace;color:var(--muted)}
.step.you{border-color:var(--warn)}.step.ready{border-color:var(--accent)}.step.done{opacity:.8}
button.run,a.run,label.run{font:500 13px/1 Inter,system-ui,sans-serif;padding:9px 14px;border-radius:7px;border:1px solid var(--accent);
background:var(--accent);color:#fff;cursor:pointer;margin:4px 6px 0 0;text-decoration:none;display:inline-block}
button.run:hover,a.run:hover{filter:brightness(1.25)}
button.run[disabled]{background:transparent;color:var(--muted);border-color:var(--line);cursor:not-allowed;filter:none}
button.ghost,a.run.ghost,label.run.ghost{background:var(--card);color:var(--ink);border-color:#D8D3E0}button.ghost:hover,a.run.ghost:hover{filter:none;border-color:var(--ink2)}button.file{background:var(--card);color:var(--ink2);border-color:var(--line)}
button.file:before{content:"\\2197  "}button.file.edit:before{content:"\\270E  "}
.quick{display:flex;flex-wrap:wrap;gap:4px;margin:0 0 6px}
#drop{border:2px dashed var(--line);border-radius:14px;padding:40px;text-align:center;background:var(--card);margin:10px 0;transition:.15s}
#drop.over,.drop.over{border-color:var(--accent);background:var(--card2)}
.drop{border:1px dashed var(--line);border-radius:12px;padding:12px 14px;margin:12px 0;background:var(--card)}
.item.quiet{opacity:.7}
pre.log{background:#F3F0F6;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:420px;overflow:auto;
font-size:12px;white-space:pre-wrap}pre.log:empty{display:none}
.live{position:fixed;left:14px;bottom:10px;font-size:11px;color:var(--muted)}
.live:before{content:"";display:inline-block;width:7px;height:7px;border-radius:9px;background:var(--good);margin-right:6px}
.live.off:before{background:var(--crit)}
select,input.txt{font:inherit;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
#toast{position:fixed;right:16px;bottom:16px;max-width:520px;background:var(--navy);color:#F4F1EA;border:0;
border-radius:10px;padding:12px 16px;box-shadow:0 10px 30px rgba(28,21,48,.25);display:none;z-index:9}
.qlist{margin:6px 0 0;padding-left:18px}
textarea.txt{font:inherit;width:100%;min-height:54px;padding:8px 10px;border-radius:8px;border:1px solid var(--line);
background:var(--card);color:var(--ink)}input.txt.w{width:100%}
.form p{margin:6px 0}.form label{display:block;font-size:12px;color:var(--muted);margin-top:6px}
.drill .q{font:500 18px/1.4 var(--serif);margin:6px 0}.drill input.txt{width:80px}
.purpose{color:var(--muted);margin:-2px 0 12px;max-width:860px}h3+.purpose,h2+.purpose{margin-top:-6px}
.nextstep{border:1px solid var(--line);border-left:4px solid var(--brand-red);border-radius:10px;padding:10px 14px;margin:10px 0 14px;background:var(--card2)}
.nextstep .lbl{font-size:12px;color:var(--muted);letter-spacing:.01em;}
.roles{columns:2;column-gap:28px}.roles div{break-inside:avoid;margin:0 0 6px}@media(max-width:800px){.roles{columns:1}}
.hero a.stat{text-decoration:none;color:inherit}
.dataline{margin-top:14px;color:var(--ink2)}.dataline .run{margin-left:8px;padding:3px 10px;font-size:12px}
.tickers{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 0}.tickers a{padding:4px 11px;border:1px solid var(--line);border-radius:99px;text-decoration:none;font-weight:600;background:var(--card)}
.new{border-left:3px solid var(--accent);padding-left:10px}
#drawer{position:fixed;top:0;right:0;bottom:0;width:min(680px,96vw);background:var(--card);border-left:1px solid var(--line);
box-shadow:-12px 0 40px rgba(28,21,48,.14);z-index:8;display:none;flex-direction:column;padding:16px 18px;
overflow-y:auto;overscroll-behavior:contain}
#drawer.on{display:flex}#drawer .head{display:flex;align-items:center;gap:8px}#drawer .head h2{margin:0;flex:1;font-size:20px}
/* The drawer sits beside the page only when the screen is wide enough for the three-column company page to stay
   whole (about 1280px left over); otherwise it floats over the page and nothing gets squashed. */
@media(min-width:1880px){body.drawer-open:not(.drawer-wide) #drawer{width:600px;box-shadow:none}
body.drawer-open:not(.drawer-wide) main,body.drawer-open:not(.drawer-wide) footer{margin-right:600px}}
#drawer .help{font-size:12px;color:var(--ink2);margin:6px 0}
#drawer textarea.ed{flex:1;width:100%;font:13px/1.55 'JetBrains Mono',ui-monospace,monospace;padding:10px;border-radius:10px;
border:1px solid var(--line);background:var(--card2);color:var(--ink);resize:none}
#drawer .msgs{flex:1;overflow:auto;padding:4px 2px}
#drawer .msg{border-radius:12px;padding:9px 12px;margin:8px 0;white-space:pre-wrap;line-height:1.5}
#drawer .msg.you{background:var(--card2);margin-left:60px;border:1px solid var(--line)}
#drawer .msg.agent{background:var(--card);border:1px solid var(--line);margin-right:30px}
#drawer .msg.md{white-space:normal}#drawer .msg.md p{margin:0 0 10px}#drawer .msg.md p:last-child{margin-bottom:0}
#drawer .msg.md ol,#drawer .msg.md ul{margin:4px 0 10px;padding-left:20px}#drawer .msg.md h2,#drawer .msg.md h3{font-size:15px;margin:6px 0}
#drawer .msg.err{border-color:var(--crit)}#drawer .msg .note{font-size:12px;color:var(--warn);margin-top:6px}
#drawer textarea.say{width:100%;min-height:70px;font:inherit;padding:8px;border-radius:10px;border:1px solid var(--line);
background:var(--card2);color:var(--ink)}
#drawer .foot{margin-top:8px}#drawer .warns{font-size:12px;color:var(--warn)}#drawer .warns div{margin:2px 0}
.thinking:after{content:'…';animation:blink 1.2s infinite}@keyframes blink{50%{opacity:.2}}
/* motion: short and quiet, and off for people who ask their Mac for less motion */
@keyframes fadeup{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes slidein{from{transform:translateX(24px);opacity:.4}to{transform:none;opacity:1}}
.enter{animation:fadeup .28s ease-out}
#drawer.on{animation:slidein .22s ease-out}
.rpane.on{animation:fadeup .2s ease-out}
details[open]>*:not(summary){animation:fadeup .18s ease-out}
.run,.chips a,nav.tabs a,.outline a{transition:background-color .15s,color .15s,border-color .15s,box-shadow .15s}
.run:hover{box-shadow:0 2px 8px rgba(28,21,48,.12)}
#toast{transition:opacity .2s}
@media (prefers-reduced-motion: reduce){*{animation:none !important;transition:none !important}}
.run.working{position:relative;color:transparent !important;pointer-events:none}
.run.working:after{content:"";position:absolute;left:50%;top:50%;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;
border:2px solid currentColor;border-color:var(--muted) transparent var(--muted) transparent;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.run.queued{background:var(--card2) !important;color:var(--ink2) !important;border:1px dashed var(--line) !important;cursor:default}
.run.queued:before{content:"";display:inline-block;width:7px;height:7px;border-radius:9px;background:var(--good,#2f7d4f);margin-right:7px;animation:blink 1.2s infinite}
#cmdk-btn{position:fixed;right:24px;top:14px;z-index:5;font:400 13px/1 Inter,system-ui,sans-serif;padding:10px 14px;min-width:200px;text-align:left;
border-radius:8px;border:1px solid #3A3150;background:#251D3B;color:#A9A2BD;cursor:pointer}
#cmdk-btn:hover{border-color:#5A4F75;color:#fff}
#cmdk{position:fixed;inset:0;background:rgba(28,21,48,.35);backdrop-filter:blur(4px);z-index:20;display:none;
align-items:flex-start;justify-content:center;padding-top:12vh}
#cmdk.on{display:flex}
.cmdbox{width:min(560px,92vw);background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;
box-shadow:0 20px 60px rgba(28,21,48,.25)}
.cmdbox input{width:100%;padding:14px 16px;font:15px Inter,system-ui,sans-serif;background:var(--card);color:var(--ink);
border:0;border-bottom:1px solid var(--line);outline:none}
.cmdlist{max-height:340px;overflow:auto;padding:6px}
.cmditem{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;border-radius:8px;cursor:pointer;font-size:13px}
.cmditem:hover,.cmditem.sel{background:var(--card2);color:var(--ink)}
.cmditem .kind{font-size:11px;color:var(--muted)}
#syncnote{margin-left:8px;color:var(--warn);cursor:pointer;display:none}
"""

APP_JS = r"""
var POD_STAMP=null, POD_BUSY=false, POD_PENDING_SYNC=false;
/* Running state: the button you pressed shows it is working until the app answers, and a button that starts
   an agent keeps saying so (and where the answer will land) until the page refreshes with the result. */
var LAST_BTN=null, LAST_AT=0;
document.addEventListener('click',function(ev){ var b=ev.target.closest&&ev.target.closest('button,a.run');
  if(b){ LAST_BTN=b; LAST_AT=Date.now(); } },true);
var RUN_PATHS={'/api/ask':1,'/api/run':1,'/api/run-all':1,'/api/ideas':1,'/api/draft':1};
function api(path, body){
  var b=(LAST_BTN&&Date.now()-LAST_AT<800)?LAST_BTN:null, label=b?b.innerHTML:'';
  if(b){ b.classList.add('working'); b.setAttribute('aria-busy','true'); if(b.tagName==='BUTTON') b.disabled=true; }
  return fetch(path,{method:'POST',headers:{'X-Pod':'1','Content-Type':'application/json'},
  body:JSON.stringify(body||{})}).then(function(r){return r.json()}).then(function(j){
    if(b){ b.classList.remove('working'); b.removeAttribute('aria-busy');
      if(RUN_PATHS[path]&&j&&j.ok&&!j.skipped&&(path!=='/api/draft'||(body&&body.action==='feedback'))){
        b.classList.add('queued'); b.innerHTML='Started · '+(j.lands||'the answer lands in Drafts'); }
      else { if(b.tagName==='BUTTON') b.disabled=false; } }
    return j; }).catch(function(err){ if(b){ b.classList.remove('working'); b.innerHTML=label; if(b.tagName==='BUTTON') b.disabled=false; }
    toast('The app did not answer. Is ./pod still running?'); throw err; }); }
function chartAct(b,kind,action){ var c=b.closest('.ovcard'); api('/api/chart',{kind:kind,key:c.getAttribute('data-key'),action:action})
  .then(function(j){ if(j&&j.ok){ if(action==='dismiss'){ c.classList.add('gone'); } else { b.textContent='Pinned'; b.disabled=true; } } }); }
function toast(m){var b=document.getElementById('toast'); if(!b||!m) return; b.textContent=m; b.style.display='block';
  clearTimeout(window._tt); window._tt=setTimeout(function(){b.style.display='none'},9000);}
function typing(){var a=document.activeElement; return a&&(a.tagName==='INPUT'||a.tagName==='SELECT'||a.tagName==='TEXTAREA');}
function drawerOpen(){ var d=document.getElementById('drawer'); return d&&d.classList.contains('on'); }
function setSyncNote(on){ POD_PENDING_SYNC=!!on; var n=document.getElementById('syncnote'); if(n) n.style.display=on?'inline':'none'; }
/* Live refresh without the flicker: only the parts of the page whose HTML changed are swapped,
   scroll stays put and open sections stay open. The first load (or a change in page shape) swaps everything. */
var POD_PREV=null;
function _key(el,i){ return el.id||(el.tagName+':'+i); }
function _shell(n){ var c=n.cloneNode(true); c.querySelectorAll('.namecard[id]').forEach(function(x){ x.replaceWith(document.createComment(x.id)); }); return c.outerHTML; }
function _snap(tpl){ var m={}; [].forEach.call(tpl.children,function(n,i){ var k=_key(n,i);
  if(n.querySelector('.namecard[id]')){ m['shell:'+k]=_shell(n); n.querySelectorAll('.namecard[id]').forEach(function(c){ m['card:'+c.id]=c.outerHTML; }); }
  else m[k]=n.outerHTML; }); return m; }
function _swap(o,n){ var ids=[], idx=[]; o.querySelectorAll('details').forEach(function(d,i){ if(d.open){ if(d.id) ids.push(d.id); else idx.push(i);} });
  o.replaceWith(n); var all=n.querySelectorAll('details');
  ids.forEach(function(id){ var d=document.getElementById(id); if(d) d.open=true; });
  idx.forEach(function(i){ if(all[i]&&!all[i].id) all[i].open=true; }); }
function patchMain(h){
  var main=document.querySelector('main'), tpl=document.createElement('div'); tpl.innerHTML=h;
  var snap=_snap(tpl), nk=[].slice.call(tpl.children), ok=[].slice.call(main.children);
  var same=POD_PREV&&nk.length===ok.length&&nk.every(function(n,i){ return _key(n,i)===_key(ok[i],i); });
  if(!same){ var open=[]; main.querySelectorAll('details[open][id]').forEach(function(d){open.push(d.id)});
    main.innerHTML=h; open.forEach(function(id){var d=document.getElementById(id); if(d) d.open=true}); POD_PREV=snap; return; }
  nk.forEach(function(n,i){ var k=_key(n,i), o=ok[i];
    if(('shell:'+k) in snap){
      if(snap['shell:'+k]!==POD_PREV['shell:'+k]){ _swap(o,n); return; }
      n.querySelectorAll('.namecard[id]').forEach(function(c){ if(snap['card:'+c.id]!==POD_PREV['card:'+c.id]){
        var oc=document.getElementById(c.id); if(oc) _swap(oc,c.cloneNode(true)); } });
    } else if(snap[k]!==POD_PREV[k]) _swap(o,n);
  });
  POD_PREV=snap; }
function refresh(force){ if(POD_BUSY||(!force&&(typing()||drawerOpen()))){ if(!force&&POD_STAMP!==null) setSyncNote(true); return; }
  setSyncNote(false);
  fetch('/api/main').then(function(r){return r.text()}).then(function(h){
    var y=window.scrollY; patchMain(h); show(true); if(window.vsInit) vsInit(); if(window.docShow) docShow();
    if(window.railInit) railInit(); if(window.outlineSpy) outlineSpy();
    window.scrollTo(0,y);
    var lv=document.getElementById('livelog'); if(lv) lv.scrollTop=lv.scrollHeight; });}
function poll(){fetch('/api/stamp').then(function(r){return r.json()}).then(function(j){
  if(POD_STAMP!==null && j.stamp!==POD_STAMP) refresh(false); POD_STAMP=j.stamp;
  var b=document.getElementById('livebadge'); b.className='live'; b.textContent='live · '+new Date().toLocaleTimeString();
}).catch(function(){var b=document.getElementById('livebadge'); b.className='live off'; b.textContent='app stopped: run ./pod again';});}
setInterval(poll, 2500); document.addEventListener('DOMContentLoaded', function(){ poll(); fetch('/api/main').then(function(r){return r.text()}).then(function(h){ var t=document.createElement('div'); t.innerHTML=h; POD_PREV=_snap(t); }); });
function after(j){ toast(j.message); refresh(true); }
function runAgent(a,t,force){ api('/api/run',{agent:a,ticker:t,force:!!force}).then(function(j){
  if(j.skipped){ if(confirm(j.message+'\n\nRun it anyway? It uses your Pro plan.')) runAgent(a,t,true); return; } after(j); }); }
function runAll(t){ var what=t?('every agent that can run on '+t):'every agent that can run, on every name';
  if(!confirm('Queue '+what+'? Each run uses your Claude Pro plan. It stops at the first step that is yours.')) return;
  api('/api/run-all',{ticker:t}).then(after); }
function clearQueue(){ api('/api/queue/clear',{}).then(after); }
function openFile(p){ api('/api/open',{path:p}).then(function(j){toast(j.message)}); }
function newName(){ var t=document.getElementById('nn_t').value, s=document.getElementById('nn_s').value, c=document.getElementById('nn_c').value;
  api('/api/new-name',{ticker:t,sector:s,company:c}).then(function(j){ toast(j.message); if(j.ok){document.activeElement.blur();
  refresh(true); setTimeout(function(){location.hash='#name-'+j.ticker;},600);} }); }
function saveJournal(t){ var f=function(id){var el=document.getElementById(id+'_'+t); return el?el.value:'';};
  api('/api/journal',{ticker:t,decision:f('jd'),confidence:f('jc'),why:f('jw'),mood:f('jm'),call_id:f('ji'),
    premortem:[f('jp1'),f('jp2'),f('jp3')]}).then(function(j){ toast(j.message); if(j.ok){document.activeElement.blur(); refresh(true);} }); }
function answerDrill(id){ var v=document.getElementById('drill_pct').value;
  api('/api/drill',{id:id,pct:v}).then(function(j){ var b=document.getElementById('drillres');
    if(b){b.textContent=j.message;} if(j.ok){ document.activeElement.blur(); setTimeout(function(){refresh(true)},2500);} }); }
var ED=null, CHAT=null, CHAT_T=null;
function esc(x){var d=document.createElement('div'); d.textContent=x==null?'':String(x); return d.innerHTML;}
function drawer(h){var d=document.getElementById('drawer'); d.innerHTML=h; d.classList.add('on'); document.body.classList.remove('drawer-wide'); document.body.classList.add('drawer-open');}
function closeDrawerClean(){ document.getElementById('drawer').classList.remove('on'); document.body.classList.remove('drawer-open','drawer-wide');
  ED=null; CHAT=null; clearTimeout(CHAT_T); }
function closeDrawer(){ if(ED&&ED.dirty&&!confirm('Close without saving?')) return;
  closeDrawerClean(); refresh(true); }
function editFile(p){ api('/api/file',{path:p}).then(function(j){ if(!j.ok){toast(j.message);return;}
  ED={path:p,version:j.version,dirty:false};
  drawer("<div class='head'><h2>"+esc(j.label)+"</h2><button class='run file' onclick=\"openFile('"+esc(p)+"')\">Open in my editor</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>"+esc(j.help)+
    (j.exists?"":" <b>Not written yet: this is the template.</b>")+"</div>"+
    "<textarea class='ed' id='edtext' spellcheck='true' oninput='ED.dirty=true'></textarea>"+
    "<div class='foot'><button class='run' onclick='saveFile()'>Save</button> <span class='small muted'>Cmd+S saves</span>"+
    " <span id='edmsg' class='small'></span><div class='warns' id='edwarn'></div></div>");
  var t=document.getElementById('edtext'); t.value=j.text; t.focus();
  t.addEventListener('keydown',function(ev){ if((ev.metaKey||ev.ctrlKey)&&ev.key==='s'){ev.preventDefault(); saveFile();} }); }); }
function saveFile(){ if(!ED) return; var t=document.getElementById('edtext');
  api('/api/save',{path:ED.path,text:t.value,version:ED.version}).then(function(j){
    document.getElementById('edmsg').textContent=j.message+(j.gate?' '+j.gate:'');
    document.getElementById('edwarn').innerHTML=(j.warnings||[]).map(function(w){return '<div>⚠ '+esc(w)+'</div>'}).join('');
    if(j.ok){ ED.version=j.version; ED.dirty=false; if(j.text!==t.value){var c=t.selectionStart; t.value=j.text; t.selectionStart=t.selectionEnd=c;} }
    else if(j.conflict){ document.getElementById('edmsg').innerHTML=esc(j.message)+" <button class='run ghost' onclick=\"ED.dirty=false;editFile('"+esc(ED.path)+"')\">Reload</button>"; } }); }
function openChat(a,t,mode){ api('/api/chat/start',{agent:a,ticker:t||'',mode:mode||''}).then(function(j){
  if(!j.ok){toast(j.message);return;} showChat(j.chat); }); }
function resumeChat(id){ api('/api/chat/get',{id:id}).then(function(j){ if(j.ok) showChat(j.chat); else toast(j.message); }); }
function showChat(c){ var keep=document.getElementById('say'), draft=keep?keep.value:'';
  CHAT=c; var m=c.messages.map(function(x){ return "<div class='msg "+x.who+(x.error?' err':'')+(x.html?' md':'')+"'>"+(x.html||esc(x.text))+
    (x.notes||[]).map(function(n){return "<div class='note'>⚠ "+esc(n)+"</div>"}).join('')+"</div>"; }).join('');
  if(c.status==='thinking') m+="<div class='msg agent muted thinking'>thinking</div>";
  drawer("<div class='head'><h2>"+esc(c.label)+"</h2><button class='run ghost' onclick=\"openChat('"+c.agent+"','"+esc(c.ticker||'')+"','"+esc(c.mode||'')+"')\">New conversation</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>"+esc(c.help)+"</div>"+
    "<div class='msgs' id='msgs'>"+m+"</div><div class='foot'><textarea class='say' id='say' placeholder='Your answer, in your words. Enter sends, Shift+Enter for a new line.'></textarea>"+
    "<button class='run' onclick='sendChat()'"+(c.status==='thinking'?' disabled':'')+">Send</button></div>");
  var s=document.getElementById('say'); s.value=draft; s.focus();
  s.addEventListener('keydown',function(ev){ if(ev.key==='Enter'&&!ev.shiftKey){ev.preventDefault(); sendChat();} });
  var b=document.getElementById('msgs'); b.scrollTop=b.scrollHeight;
  clearTimeout(CHAT_T); if(c.status==='thinking') CHAT_T=setTimeout(function(){ if(CHAT&&CHAT.id===c.id) resumeChat(c.id); },2000); }
function sendChat(){ if(!CHAT) return; var s=document.getElementById('say'); var v=s.value; if(!v.trim()) return;
  api('/api/chat/send',{id:CHAT.id,text:v}).then(function(j){ if(!j.ok){toast(j.message);return;} s.value=''; showChat(j.chat); }); }
function refreshMarket(){ api('/api/refresh',{}).then(after); }
function buildWeekly(){ api('/api/weekly',{}).then(after); }
function markSeen(){ var c=document.querySelector('.namecard.on'); if(c&&location.hash.indexOf('#name-')===0)
  setTimeout(function(){ api('/api/seen',{ticker:c.id.slice(5)}); },1500); }
window.addEventListener('hashchange',markSeen); document.addEventListener('DOMContentLoaded',markSeen);
function upload(files,t,out){ out=out||document.getElementById('uplog');
  POD_BUSY=true; var left=files.length, lines=[], id=out?out.id:'';
  [].forEach.call(files,function(f){
    fetch('/api/upload?filename='+encodeURIComponent(f.name)+'&ticker='+encodeURIComponent(t||''),
      {method:'POST',headers:{'X-Pod':'1'},body:f}).then(function(r){return r.json()}).then(function(j){
        lines.push((j.ok?'✓ ':'✗ ')+j.message); if(out) out.textContent=lines.join('\n');
        if(--left===0){ POD_BUSY=false; refresh(true); setTimeout(function(){var o=id&&document.getElementById(id); if(o) o.textContent=lines.join('\n');},400); }
      });});}
function dropZone(ev){ return ev.target.closest && (ev.target.closest('#drop')||ev.target.closest('.drop')); }
document.addEventListener('dragover',function(ev){ var z=dropZone(ev); if(z){ev.preventDefault(); z.classList.add('over');}});
document.addEventListener('dragleave',function(ev){ var z=dropZone(ev); if(z) z.classList.remove('over');});
document.addEventListener('drop',function(ev){ var z=dropZone(ev); if(!z) return; ev.preventDefault(); z.classList.remove('over');
  if(z.id==='drop'){ upload(ev.dataTransfer.files, document.getElementById('hint').value, document.getElementById('uplog')); }
  else { var t=z.getAttribute('data-ticker'); upload(ev.dataTransfer.files, t, document.getElementById('uplog-'+t)); } });
function setLegacy(t,on){ api('/api/legacy',{ticker:t,on:on}).then(after); }
function buildPrimer(){ var l=document.getElementById('primer_layer'); api('/api/primer',{layer:l?l.value:''}).then(function(j){ toast(j.message); }); }
function xThread(t){ api('/api/xthread',{ticker:t}).then(function(j){ toast(j.message); }); }
function exportScorecard(){ api('/api/scorecard',{}).then(function(j){ toast(j.message); }); }
function alertAct(act,t,k){ api('/api/alert',{action:act,ticker:t,kind:k}).then(after); }
var OLD_TABS=__OLD_TABS__;
function oldTab(){ var h=(location.hash||'').slice(1); if(OLD_TABS[h]) history.replaceState(null,'','#'+OLD_TABS[h]); }
oldTab(); window.addEventListener('hashchange',oldTab,true);

/* ---------- Command Palette (Cmd+K) & Keyboard Navigation ---------- */
var CMD_ITEMS=[], CMD_SEL=0;
var CMD_FN={refresh:function(){refreshMarket();}, ideas:function(){findIdeas();}, scorecard:function(){exportScorecard();},
  edit:function(p){editFile(p);}, call:function(){openCallModal('');}};
function loadCmdItems(){
  var el=document.getElementById('pod-cmd-data');
  try{ return el?JSON.parse(el.textContent):[]; }catch(e){ return []; }
}
function openCmdk(){
  var ov=document.getElementById('cmdk'), inp=document.getElementById('cmdkinp');
  if(!ov||!inp) return;
  CMD_ITEMS=loadCmdItems(); CMD_SEL=0; ov.classList.add('on'); inp.value=''; renderCmdk(''); inp.focus();
}
function closeCmdk(){ var ov=document.getElementById('cmdk'); if(ov) ov.classList.remove('on'); }
function renderCmdk(q){
  var box=document.getElementById('cmdklist'); if(!box) return;
  q=(q||'').toLowerCase().trim();
  var hits=CMD_ITEMS.filter(function(x){ return !q || (x.title+' '+x.kind).toLowerCase().indexOf(q)>=0; }).slice(0,18);
  CMD_SEL=Math.min(CMD_SEL, Math.max(0, hits.length-1));
  box.innerHTML=hits.map(function(x,i){
    return "<div class='cmditem"+(i===CMD_SEL?' sel':'')+"' data-idx='"+i+"' onclick='execCmdk("+i+")'><span>"+esc(x.title)+"</span><span class='kind'>"+esc(x.kind)+"</span></div>";
  }).join('')||"<div class='small muted' style='padding:10px'>No matches.</div>";
  box._hits=hits;
}
function execCmdk(i){
  var box=document.getElementById('cmdklist'), hits=(box&&box._hits)||[];
  var item=hits[i]; if(!item) return; closeCmdk();
  if(item.hash) location.hash=item.hash;
  else if(item.fn&&CMD_FN[item.fn]) CMD_FN[item.fn](item.arg);
}
document.addEventListener('keydown',function(ev){
  if((ev.metaKey||ev.ctrlKey)&&ev.key.toLowerCase()==='k'){ ev.preventDefault(); openCmdk(); return; }
  var ov=document.getElementById('cmdk');
  if(ov&&ov.classList.contains('on')){
    var box=document.getElementById('cmdklist'), n=(box&&box._hits?box._hits.length:0);
    if(ev.key==='Escape'){ ev.preventDefault(); closeCmdk(); return; }
    if(ev.key==='ArrowDown'){ ev.preventDefault(); CMD_SEL=Math.min(n-1,CMD_SEL+1); renderCmdk(document.getElementById('cmdkinp').value); return; }
    if(ev.key==='ArrowUp'){ ev.preventDefault(); CMD_SEL=Math.max(0,CMD_SEL-1); renderCmdk(document.getElementById('cmdkinp').value); return; }
    if(ev.key==='Enter'){ ev.preventDefault(); execCmdk(CMD_SEL); return; }
    return;
  }
  if(ev.key==='Escape'&&drawerOpen()){ closeDrawer(); return; }
  if(!typing()&&!ev.metaKey&&!ev.ctrlKey&&!ev.altKey&&ev.key>='1'&&ev.key<='9'){
    var tabs=document.querySelectorAll('nav.tabs a'); var t=tabs[Number(ev.key)-1]; if(t) location.hash=t.getAttribute('href');
  }
});
"""


# ---------- live stamp ----------

def stamp(pod: Path) -> str:
    """Changes whenever any pod file changes: newest modification time plus the file count."""
    newest, count = 0, 0
    for root, dirs, files in os.walk(pod):
        rel = Path(root).relative_to(pod).as_posix()
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and (f"{rel}/{d}" if rel != "." else d) not in SKIP_DIRS]
        for f in files:
            if f.endswith((".pyc", ".tmp")) or f == "app_state.json":
                continue
            try:
                m = os.stat(os.path.join(root, f)).st_mtime_ns
            except OSError:
                continue
            count += 1
            newest = max(newest, m)
    return f"{newest}-{count}"


# ---------- Alpaca refresh: on open, then every 15 minutes ----------

class Refresher:
    """Pulls prices, positions and implied moves from Alpaca (read-only) in the background, one refresh at a time."""

    def __init__(self, pod: Path):
        self.pod = pod
        self.lock = threading.Lock()
        self.busy = False

    def run_now(self) -> bool:
        if not self.lock.acquire(blocking=False):
            return False
        self.busy = True

        def work():
            try:
                if any(d for _, d in filer.inbox_files(self.pod)):   # Bloomberg / Capital IQ drop folders
                    filer.file_inbox(self.pod)
                maybe_starters(self.pod)
                market.refresh(self.pod)
                check_standing(self.pod)
                try:
                    ideas.refresh_universe(self.pod)   # once a day: the stocks the idea finder screens
                    idea_screens.fetch(self.pod)       # their SEC numbers, each refreshed once a week
                except (Exception, SystemExit):        # no SEC contact set up yet, or a network hiccup
                    pass
            except Exception as ex:  # never let a network hiccup take the app down
                market._save_status(self.pod, {"when": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                                               "linked": True, "steps": [], "problems": [f"refresh failed: {ex}"]})
            finally:
                self.busy = False
                self.lock.release()
        threading.Thread(target=work, daemon=True).start()
        return True

    def loop(self, minutes: int = market.REFRESH_MINUTES) -> None:
        def tick():
            while True:
                if alpaca_keys.have(alpaca_keys.load(self.pod)):
                    self.run_now()
                time.sleep(minutes * 60)
        threading.Thread(target=tick, daemon=True).start()


_REFRESHERS: dict[str, Refresher] = {}


def refresher_for(pod: Path) -> Refresher:
    key = str(pod)
    if key not in _REFRESHERS:
        _REFRESHERS[key] = Refresher(pod)
    return _REFRESHERS[key]


def data_line(pod: Path) -> str:
    """One line on Today: is Alpaca linked, when were prices last pulled, anything that went wrong."""
    if not alpaca_keys.have(alpaca_keys.load(pod)):
        return ("<div class='small dataline'>Prices: Alpaca isn't linked yet. Run <code>./pod setup alpaca</code> once "
                "in Terminal, then reopen the app.</div>")
    st = market.last_refresh(pod)
    busy = refresher_for(pod).busy
    when = ""
    if st.get("when"):
        try:
            when = dt.datetime.fromisoformat(st["when"]).strftime("%H:%M")
        except ValueError:
            when = st["when"]
    msg = (f"Prices from Alpaca (IEX feed), updated {e(when)}" if when else "Prices from Alpaca: first refresh pending")
    if busy:
        msg += " · refreshing…"
    probs = st.get("problems") or []
    warn = f" <span class='warn'>· {e(probs[0])}</span>" if probs else ""
    return (f"<div class='small dataline'>{msg}{warn} <button class='run ghost' onclick='refreshMarket()'>Refresh now</button>"
            "</div>")


# ---------- the queue: one agent at a time ----------

class Queue:
    """Jobs run one after another in a background thread. A job is one agent, or "auto" (walk the 12 steps
    for a name and run whatever may run, like `./pod run TICKER --yes`). Every job asks the Gatekeeper again
    when its turn comes, so nothing runs on a step that closed in the meantime."""

    def __init__(self, pod: Path):
        self.pod = pod
        self.jobs: collections.deque = collections.deque()
        self.current: dict | None = None
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.history: list[str] = []

    def add(self, job: dict) -> int:
        with self.lock:
            if any(j == job for j in self.jobs) or self.current == job:
                return -1
            self.jobs.append(job)
            ahead = len(self.jobs) - 1 + (1 if self.current else 0)
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, daemon=True)
                self.thread.start()
            return ahead

    def clear(self) -> int:
        with self.lock:
            n = len(self.jobs)
            self.jobs.clear()
            return n

    def snapshot(self) -> tuple[dict | None, list[dict]]:
        with self.lock:
            return self.current, list(self.jobs)

    def _work(self) -> None:
        while True:
            with self.lock:
                if not self.jobs:
                    self.current = None
                    return
                self.current = self.jobs.popleft()
            job = self.current
            try:
                if job["kind"] == "agent":
                    rec = agent_runner.start(job["agent"], job.get("ticker") or None, self.pod,
                                             force=bool(job.get("force")), request=job.get("request", ""),
                                             fired_by=job.get("fired_by", ""))
                    self.history.append(f"{job['agent']} {job.get('ticker', '')}: {rec['status']} {rec.get('check', '')}")
                elif job["kind"] == "offense":   # a whole research team on one thesis (tools/offense.py)
                    r = offense.start(self.pod, job["ticker"], job.get("thesis", ""), job.get("stance", "thesis"),
                                      job.get("specialists", offense.DEFAULT_SPECIALISTS))
                    self.history.append(f"Offensive research on {job['ticker']}: {r.get('message', '')}")
                elif job["kind"] == "offense_finish":   # only the parts a cut-off run is missing
                    r = offense.finish(self.pod, job["ticker"], job["id"])
                    self.history.append(f"Offensive research on {job['ticker']}: {r.get('message', '')}")
                elif job["kind"] == "across":   # a standing request that asks one question across your names
                    r = across.ask(self.pod, job["question"], job.get("names", "all"), fired_by=job.get("fired_by", ""))
                    self.history.append(f"Across your names: {r.get('message', '')}")
                else:
                    lines: list[str] = []
                    pod_cli.run_name(job["ticker"], self.pod, yes=True, out=lines.append, max_agents=AUTO_MAX_AGENTS)
                    stop = next((ln for ln in reversed(lines) if ln.startswith("STOP")), "steps 1 to 8 done")
                    self.history.append(f"{job['ticker']}: {stop}")
            except Exception as ex:  # one bad job must not stop the queue
                self.history.append(f"{job}: {ex.__class__.__name__}: {ex}")
            self.history = self.history[-20:]
            notify("Telesto Research", self.history[-1] if self.history else "agent run finished")


QUEUES: dict[str, Queue] = {}


def notify(title: str, text: str) -> None:
    """A Mac notification when a queued job finishes, so you can work elsewhere while agents run."""
    if sys.platform != "darwin":
        return
    script = f"display notification {json.dumps(text[:200])} with title {json.dumps(title)}"
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def queue_for(pod: Path) -> Queue:
    key = str(pod.resolve())
    if key not in QUEUES:
        QUEUES[key] = Queue(pod)
    return QUEUES[key]


def job_label(j: dict) -> str:
    if j["kind"] == "offense":
        return f"Offensive research team on {j.get('ticker', '')}"
    if j["kind"] == "offense_finish":
        return f"Finishing the offensive research run on {j.get('ticker', '')}"
    if j["kind"] == "across":
        return f"Across your names: {j.get('question', '')[:60]}"
    if j["kind"] == "agent":
        return f"{j['agent']} {agent_inputs.SPECS[j['agent']].name}" + (f" on {j['ticker']}" if j.get("ticker") else " (desk)")
    return f"Run all ready on {j['ticker']}"


# ---------- pieces ----------

def walks(g: dict, pod: Path) -> dict[str, list]:
    out = {}
    for n in g["names"]:
        try:
            out[n["ticker"]] = pod_steps.walk(n["dir"], pod, g["as_of"], alerts=g["alerts"])
        except Exception as ex:  # a half-written folder must not break the page
            out[n["ticker"]] = ex
    return out


def file_buttons(paths: list[str]) -> str:
    out = []
    for p in paths:
        label = Path(p.rstrip("/")).name + ("/" if p.endswith("/") else "")
        if editor.editable(p):
            out.append(f"<button class='run file edit' onclick=\"editFile('{e(p)}')\" title='Write it here'>{e(label)}</button>")
        else:
            out.append(f"<button class='run file' onclick=\"openFile('{e(p)}')\" title='Open in your editor'>{e(label)}</button>")
    return "".join(out)


def steps_html(t: str, steps, have: bool) -> str:
    if isinstance(steps, Exception):
        return f"<p class='warn small'>Couldn't work out the 12 steps: {e(str(steps))}</p>"
    out = ["<div class='steps'>"]
    for s in steps:
        btns = "".join(f"<button class='run' onclick=\"runAgent('{a}','{e(t)}')\"{'' if have else ' disabled'}>Run {a}</button>"
                       for a in s.agents)
        if s.num == 6 and s.state in ("you", "done"):
            btns += f"<button class='run ghost' onclick=\"openChat('A7','{e(t)}')\">Talk to the A7 coach</button>"
        if s.num == 12:
            btns += "<button class='run ghost' onclick=\"openAsk('debate','')\">Talk to A0</button>"
        todo = f"<div class='small warn' style='margin-top:4px'><b>You:</b> {e(s.todo)}</div>" if s.todo else ""
        out.append(f"<div class='step {s.state}'><div class='n'>{s.num:02d} · {e(s.who)}</div><b>{e(s.title)}</b> "
                   f"<span class='small {STATE_TONE[s.state]}'>{STATE_WORD[s.state]}</span>"
                   f"<div class='small'>{e(s.why)}</div><div class='small muted'>Now: {e(s.detail)}</div>"
                   f"{todo}{file_buttons(s.files)}{btns}</div>")
    out.append("</div>")
    return "".join(out)


def next_step_html(t: str, steps, have: bool, ready: int) -> str:
    """The first thing to do on this name, in one box at the top of its page."""
    if isinstance(steps, Exception) or not steps:
        return ""
    cur = next((s for s in steps if s.num <= 8 and s.state != "done"), None)
    if cur is None:
        alert = next((s for s in steps if s.num == 10 and s.state == "you"), None)
        if alert is None:
            return ("<div class='nextstep'><div class='lbl'>Next step</div><b>Nothing to do today.</b> Steps 1 to 8 are "
                    "done; the pod checks your rules every day and will raise an alert when one is hit.</div>")
        cur = alert
    if cur.state == "you":
        what = f"<b>Your turn:</b> {e(cur.todo or cur.detail)}"
    elif cur.state == "ready":
        btns = "".join(f"<button class='run' onclick=\"runAgent('{a}','{e(t)}')\"{'' if have else ' disabled'}>"
                       f"Run {a}</button>" for a in cur.agents)
        what = f"<b>Agents can run now</b> ({e(', '.join(cur.agents))}). {btns}"
    else:
        what = f"<b>Waiting:</b> {e(cur.detail)}"
    return (f"<div class='nextstep'><div class='lbl'>Next step · step {cur.num} of 12: {e(cur.title)}</div>"
            f"<div class='small muted'>{e(cur.why)}</div><div style='margin-top:6px'>{what}</div>"
            f"<div>{file_buttons(cur.files)}</div></div>")


def roles_html() -> str:
    rows = "".join(f"<div><b>{a}</b> {e(r)}</div>" for a, r in app_board.ROLES.items())
    return ("<details class='card' id='roles'><summary><b>What each agent does</b> <span class='small muted'>(A0 to A9, "
            "one line each)</span></summary><p class='small muted'>Agents research, check and argue. They never write "
            "your notes, thesis, memo or rules. They may recommend a trade; you decide and place it. Every agent shows "
            f"its reasoning step by step.</p><div class='roles small'>{rows}</div></details>")


def name_extra(n: dict, steps, have: bool, pod: Path | None = None, cur=None, pending=()) -> dict:
    """The app's parts of a name page, in workflow order. top: next step, your files, what's new.
    work: agents, the 12 steps, the bear panel. bottom: drop zone and decision journal."""
    t = n["ticker"]
    pod = pod or n["dir"].parent.parent
    quick = file_buttons([f"names/{t}/notes/first_read.md", f"names/{t}/thesis.md", f"names/{t}/estimates.csv",
                          f"names/{t}/memo.md", f"names/{t}/rules_sheet.md", f"names/{t}/agents/", f"names/{t}/raw/"])
    run, wait = app_board.queued_pairs(cur, list(pending))
    row, ready = app_board.badges(n, pod, run, wait, have)
    run_all = (f"<button class='run' onclick=\"runAll('{e(t)}')\"{'' if have and ready else ' disabled'}>"
               f"Run all ready for {e(t)}{f' ({ready})' if ready else ''}</button>")
    step8 = next((s for s in steps if s.num == 8), None) if not isinstance(steps, Exception) else None
    drop = ("<h2>Add files</h2>" + purpose("Filings, transcripts, Bloomberg or Capital IQ exports for this name. Each is "
                                           "dated, labelled and locked so it can never be edited.")
            + f"<div class='drop' data-ticker='{e(t)}'><b>Drop {e(t)} files here</b>"
            f"<pre class='log' id='uplog-{e(t)}'></pre></div>")
    xok, xwhy = xthread.ready(n["dir"])
    xbtn = (f"<button class='run ghost' onclick=\"xThread('{e(t)}')\"{'' if xok else ' disabled'} title='{e(xwhy)}'>"
            "X thread + chart</button>")
    top = (rt_banner(n, pod, xbtn) + next_step_html(t, steps, have, ready)
           + f"<div class='quick'><span class='small muted'>Your files:</span> {quick} {xbtn}</div>" + since_html(n))
    work = ("<h2>Research</h2>" + purpose("The agents' work on this name and where it stands. Hover a badge to see what "
                                          "the agent does and why it is locked or ready; click a Ready one to run it.")
            + f"<h3>Agents {run_all}</h3>{row}"
            + f"<details id='steps-{e(t)}'><summary><b>All 12 steps</b> <span class='small muted'>"
            f"{e(app_board.progress(steps)[1])}</span></summary>" + steps_html(t, steps, have) + "</details>"
            + (purpose("Five outside critics attack your thesis. Write a rebuttal of 5+ words under each point in "
                       "bear_panel.md; a point you can't answer becomes a kill rule or ends the idea.")
               if n.get("bear") else "")
            + dashboard.render_bear_one(n, heading=False))
    bottom = (drop + "<h2>Decision journal</h2>" + purpose("Before you trade: what you decided, how sure you are, your "
                                                           "mood, and a pre-mortem (imagine it lost 20%: why?). Saved word "
                                                           "for word; the post-mortem reads it later.")
              + journal_html(n, open_=bool(step8 and step8.state == "you" and "journal" in (step8.todo + step8.detail))))
    return {"top": top, "work": work, "bottom": bottom}


def rt_line(r: dict, show_target: bool = False) -> str:
    who = (f"{e(r['source'])} &rarr; <a href='#name-{e(r['target'])}'>{e(r['target'])}</a>" if show_target
           else e(r["source"]))
    return (f"<div class='item'><div class='t'>{e(dt.date.fromisoformat(r['date']).strftime('%d %b'))}</div><div>"
            f"<b>{who}</b> {e(r['headline'])}<div class='small muted'>{e(r['relation'])}</div></div></div>")


def rt_banner(n: dict, pod: Path, xbtn: str = "") -> str:
    """A banner at the top of a name page when a company linked to it on your map filed or printed since you last
    looked (or in the last 14 days if you haven't looked yet). Facts only; the judging is A9's, after your first read."""
    t = n["ticker"]
    seen = review.last_seen(pod, t)
    since = seen.date() if seen else dt.date.today() - dt.timedelta(days=14)
    rows = read_throughs.for_name(pod, t, since)
    if not rows:
        return ""
    rel = f"names/{t}/agents/read_throughs.md"
    more = f" (+{len(rows) - 3} more)" if len(rows) > 3 else ""
    return (f"<details class='card new' id='rt-{e(t)}' open><summary><b>Supply chain: {len(rows)} new read-through"
            f"{'' if len(rows) == 1 else 's'}</b> <span class='small muted'>from companies you linked to {e(t)} on your "
            f"map, since {since.strftime('%d %b')}{more}. Facts only.</span></summary>"
            + "".join(rt_line(r) for r in rows[:3])
            + f"<div>{file_buttons([rel])}{xbtn} <span class='small muted'>What it means for the next 1 to 3 months: "
            "A9 judges it after your first read; the call is yours.</span></div></details>")


def rt_card(pod: Path, exempt_note: bool = True) -> str:
    """Today: the 5 newest read-throughs reaching names you hold or follow."""
    m = supply_map.load(pod)
    rows = read_throughs.latest(pod, read_throughs.active_names(pod), 5)
    head = "<h2>Supply-chain signals</h2><div class='card'>"
    if not m.get("exists"):
        return (head + "<p class='muted'>Write your supply-chain map to turn these on: when a company you link to one "
                "of your names files or prints Taiwan monthly revenue, the facts show up here.</p>"
                + file_buttons(["desk/supply_chain_map.md"]) + "</div>")
    body = "".join(rt_line(r, True) for r in rows) or "<p class='muted'>Nothing yet from the companies on your map.</p>"
    return head + body + ("<p class='small muted'>Facts only, from your map's links. "
                          "<a href='#desk'>Map and gaps on Desk</a>.</p></div>")


def since_html(n: dict) -> str:
    pod = n["dir"].parent.parent
    when = review.last_seen(pod, n["ticker"])
    if not when:
        return ""
    items = review.changes_since(n["dir"], pod, when)
    if not items:
        return f"<p class='small muted'>Nothing new since you last looked ({when:%d %b %H:%M}).</p>"
    files = review.new_raw_files(n["dir"], when)
    more = (f"<details id='newraw-{e(n['ticker'])}'><summary class='small'>Show the {len(files)} file name(s)</summary>"
            "<ul class='small muted'>" + "".join(f"<li><code>{e(f)}</code></li>" for f in files[:60]) + "</ul></details>") if files else ""
    return (f"<div class='new small'><b>New since you last looked</b> ({when:%d %b %H:%M}): "
            + "; ".join(e(x) for x in items) + more + "</div>")


def journal_html(n: dict, open_: bool = False) -> str:
    t = e(n["ticker"])
    past = journal.entries(n["dir"])
    moods = "".join(f"<option>{m}</option>" for m in journal.MOODS)
    rows = "".join(f"<li>{e(x['date'])} · {e(str(x['confidence'] if x['confidence'] is not None else ''))}% · {e(x['mood'])}: "
                   f"{e(x['decision'][:120])}<div class='muted'>Pre-mortem: {e('; '.join(x['premortem']))}</div></li>"
                   for x in past[-5:][::-1])
    call = (n.get("call") or {}).get("call_id", "") if n.get("call") else ""
    return (f"<details class='card' id='journal-{t}'{' open' if open_ else ''}><summary><b>Write an entry</b> "
            f"<span class='small muted'>({len(past)} so far; saved word for word in "
            f"notes/journal.md, never edited)</span></summary><div class='form'>"
            f"<label>Your decision, in your words</label><input class='txt w' id='jd_{t}'>"
            f"<p><label>Confidence %</label><input class='txt' id='jc_{t}' size='5' placeholder='65'> "
            f"<label>Mood right now</label><select id='jm_{t}'>{moods}</select> "
            f"<label>Call id (from the call log)</label><input class='txt' id='ji_{t}' size='8' value='{e(call)}'></p>"
            f"<label>Why</label><textarea class='txt' id='jw_{t}'></textarea>"
            f"<label><b>Pre-mortem.</b> {e(journal.PREMORTEM_Q)} Three reasons.</label>"
            f"<input class='txt w' id='jp1_{t}' placeholder='1'><input class='txt w' id='jp2_{t}' placeholder='2' style='margin-top:4px'>"
            f"<input class='txt w' id='jp3_{t}' placeholder='3' style='margin-top:4px'>"
            f"<p><button class='run' onclick=\"saveJournal('{t}')\">Save entry</button> "
            f"<span class='small muted'>A reason you can measure belongs in the rules sheet as a kill rule.</span></p></div>"
            + (f"<ul class='small'>{rows}</ul>" if rows else "") + "</details>")


def run_card(r: dict, pod: Path, live: bool = False) -> str:
    tone = {"finished": "good" if r.get("check") == "PASS" else "warn", "running": "info", "blocked": "warn",
            "failed": "crit", "busy": "warn"}.get(r.get("status"), "info")
    probs = "".join(f"<li>{e(p)}</li>" for p in (r.get("problems") or [])[:30])
    yours = "".join(f"<li class='crit'>{e(p)}</li>" for p in r.get("your_files_changed") or [])
    log = ""
    lp = pod / "runs" / r["id"] / "log.txt"
    if lp.exists():
        text = lp.read_text(encoding="utf-8", errors="replace")
        log = f"<pre class='log'{' id=livelog' if live else ''}>{e(text[-20000:])}</pre>"
    out_file = ""
    if r.get("output"):
        out_file = f" · {file_buttons([r['output']])}" if (pod / r["output"]).exists() else f" · <code>{e(r['output'])}</code>"
    body = (f"<div class='small'>Allowed to start: {e(r.get('gatekeeper', ''))}</div>"
            f"<div class='small'>Output check (sources, structure, reasoning, no trade talk): <b>{e(r.get('check') or '-')}</b>{out_file}</div>"
            + (f"<div class='small'>Problems the check found:</div><ul class='small'>{probs}</ul>" if probs else "")
            + (f"<div class='small crit'><b>The agent touched your files. They were put back</b> (its version is in "
               f"runs/{e(r['id'])}/quarantine/):</div><ul class='small'>{yours}</ul>" if yours else "")
            + log)
    head = (f"<b>{e(r['agent'])} {e(r.get('agent_name', ''))}</b> {e(r.get('ticker', ''))} "
            f"<span class='pill {tone}'>{e(r.get('status', ''))}{' · ' + e(r['check']) if r.get('check') else ''}</span> "
            f"<span class='small muted'>{e(r.get('started', '').replace('T', ' '))}{usage_note(r)}</span>"
            f"<div class='small'>{e(r.get('message', ''))}</div>")
    if live:
        return f"<div class='card'>{head}{body}</div>"
    return f"<details class='card' id='run-{e(r['id'])}' style='margin-bottom:8px'><summary>{head}</summary>{body}</details>"


def usage_note(r: dict) -> str:
    u = r.get("usage") or {}
    if not u:
        return ""
    fresh = int(u.get("input", 0)) + int(u.get("cache_write", 0))
    return (f" · {usage._k(fresh)} new tokens in, {usage._k(int(u.get('cache_read', 0)))} cache reads, "
            f"{usage._k(int(u.get('output', 0)))} out, {u.get('turns', 0)} turns, API-price ${float(u.get('cost_usd', 0)):.2f}")


def queue_html(pod: Path) -> str:
    cur, pending = queue_for(pod).snapshot()
    if not cur and not pending:
        return ""
    items = (f"<li><b>now:</b> {e(job_label(cur))}</li>" if cur else "") + "".join(f"<li>{e(job_label(j))}</li>" for j in pending)
    btn = "<button class='run ghost' onclick='clearQueue()'>Clear the queue</button>" if pending else ""
    return f"<div class='card'><b>Queue</b> <span class='small muted'>(one at a time)</span><ul class='qlist small'>{items}</ul>{btn}</div>"


# ---------- screens ----------

def group_steps(yours: list) -> list[list]:
    """Names stuck on the same step with the same to-do become one row, in first-seen order."""
    groups: dict[tuple, list] = {}
    for t, s in yours:
        key = (s.num, s.title, (s.todo or s.detail).replace(f"names/{t}/", "names/TICKER/").replace(t, "TICKER"))
        groups.setdefault(key, []).append((t, s))
    return list(groups.values())


def held_exempt(pod: Path, as_of: dt.date) -> set[str]:
    """Tickers held in Alpaca that skip the step reminders (pod_config.json "held_exception", on by default)."""
    if not collector.load_config(pod).get("held_exception", True):
        return set()
    return set(pos.load_latest(pod, as_of)[1])


def purpose(text: str, tag: str = "p") -> str:
    """One plain line under a heading: what this part is for and what to do with it."""
    return f"<{tag} class='purpose'>{text}</{tag}>"


def thesis_rel(n: dict) -> str:
    return f"names/{n['ticker']}/thesis.md"


def drill_card(pod: Path, as_of: dt.date) -> str:
    """Two-minute calibration box: a past event with a known answer, you give a probability, it scores you."""
    s = drills.score(pod)
    run = (f"Your last {s['last']} answers score {s['brier']:.3f} (accuracy score: 0 is perfect, 0.25 is what "
            "always saying 50% gets you; lower is better)."
           if s["brier"] is not None else "No answers yet.")
    q = drills.next_question(pod, dt.date.today())
    out = ["<details class='card drill' id='drill'><summary><b>Optional practice: calibration drill</b> "
           "<span class='small muted'>(2 minutes, skip it if it isn't useful)</span></summary>",
           purpose("What it's for: training your % guesses to be honest. You see a past market question with a known "
                   "answer (for example \"did this stock rise 10% in the next month?\"), type how likely you think it was, "
                   "and it scores you. If you often say 80% and are right only 60% of the time, you're overconfident, and "
                   "your real calls will be too. Your track record above does the same with your real calls, but slowly; "
                   "this is quick practice.")]
    if q is None:
        if s.get("today", 0) >= drills.PER_DAY:
            out.append(f"<p class='muted'>Done for today ({drills.PER_DAY} answered). Back tomorrow.</p>")
        else:
            out.append("<p class='muted'>No questions yet. They are made from price history at least 60 days old, which "
                       "arrives once Alpaca is linked.</p>")
    else:
        out.append(f"<p><b>{e(q['question'])}</b></p><p class='small muted'>{e(q.get('context', ''))}</p>"
                   "<p>Chance it happened: <input class='txt' id='drill_pct' size='4' inputmode='numeric' placeholder='%'> % "
                   f"<button class='run' onclick=\"answerDrill('{e(q['id'])}')\">Answer</button></p>"
                   "<p class='small' id='drillres'></p>")
    out.append(f"<p class='small muted'>{e(run)}</p></details>")
    return "".join(out)


def weekly_card(g: dict) -> str:
    items = g.get("weekly") or []
    btn = "<button class='run ghost' onclick='buildWeekly()'>Build this week's review now</button>"
    if not items:
        return ("<h2>Weekly review</h2>" + purpose("One page on the week: what moved, what fired, what's waiting on you. "
                                                  "Built every Sunday; read it before Monday.") + f"<div class='card'>{btn}</div>")
    d, p = items[0]
    return (f"<h2>Weekly review</h2>" + purpose("One page on the week: what moved, what fired, what's waiting on you. "
                                                "Built every Sunday; read it before Monday.")
            + f"<div class='card'><details><summary>Week to {d.strftime('%d %b')}</summary>"
            f"{dashboard.md(dashboard.read(p))}</details><p>{btn}</p></div>")


def alert_row(a, pod: Path, quiet: bool = False) -> str:
    """One alert line with Acknowledge / Snooze 7d (or Undo when it is already quiet)."""
    t, k = e(a.ticker), e(a.kind)
    if quiet:
        entry = alert_acks.load(pod).get(alert_acks.key(a.ticker, a.kind), {})
        btns = (f"<span class='small muted'>{e(alert_acks.describe(entry))}</span> "
                f"<button class='run ghost' onclick=\"alertAct('undo','{t}','{k}')\">Undo</button>")
    else:
        btns = (f"<button class='run ghost' onclick=\"alertAct('ack','{t}','{k}')\" title='Hide while it keeps firing; "
                f"it comes back if it stops and fires again'>Acknowledge</button>"
                f"<button class='run ghost' onclick=\"alertAct('snooze','{t}','{k}')\" title='Hide for 7 days'>Snooze 7d</button>")
    sheet = file_buttons([f"names/{a.ticker}/rules_sheet.md"] if (pod / "names" / a.ticker).exists() else [])
    return (f"<div class='item{' quiet' if quiet else ''}'><div class='t'><a href='#name-{t}'>{t}</a></div><div>"
            f"{dashboard.pill(a.kind)} {e(a.message)}<div>{sheet}{btns}</div></div></div>")


def first_name(pod: Path) -> str:
    """Your first name for the greeting: pod_config "your_name", else the first word of your SEC contact
    (name then email), else nothing. Never a name baked into the code."""
    cfg = collector.load_config(pod)
    name = (cfg.get("your_name") or "").strip()
    if not name:
        ua = (cfg.get("sec_user_agent") or "").strip()
        name = ua.split()[0] if ua and "@" not in ua.split()[0] else ""
    return name.split()[0][:30] if name else ""


def today_page(g: dict, pod: Path, w: dict, have: bool) -> str:
    """The Morning tab (tools/morning.py): your desk on the left, markets and Asia on the right. No clutter."""
    as_of = g["as_of"]
    exempt = held_exempt(pod, as_of)
    serious_all = [a for a in g["alerts"] if dashboard.ALERT_TONE.get(a.kind) in ("crit", "warn")]
    shown, quiet = alert_acks.split(pod, serious_all, as_of)
    serious = sorted((a for a in shown if a.ticker not in exempt), key=lambda x: dashboard.monitor.ORDER.index(x.kind))
    now = dt.datetime.now()
    hello = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"
    moves = morning.day_moves(pod)
    held = [r["ticker"].upper() for r in g["pos"][2]]
    ps = portfolio.summary(pod, as_of)
    items = morning.desk_items(pod, g, held, moves, as_of, serious)
    who = first_name(pod)
    out = [theme.page_head(as_of.strftime("%A · %-d %B"), f"{hello}, {who}." if who else f"{hello}.", e(morning.headline_count(len(items), dt.datetime.now().astimezone())),
                           right=data_line(pod) + daily_run.freshness_html(pod))]
    try:
        out.append(first_run.card_html(pod))
    except Exception:   # the setup card must never take Morning down
        pass
    q = queue_html(pod)
    if q:
        out.append(q)
    try:
        out.append(calls_page.moved_html(pod))   # what moved your calls: the news that touches each of your views
    except Exception:
        pass
    try:
        out.append(overnight.morning_html(pod))   # overnight charts and drafts: patterns worth a look, never proof
    except Exception:
        pass
    note = ""
    if exempt or quiet:
        held_alerts = [a for a in shown if a.ticker in exempt]
        note = ("<p class='small muted' style='margin-top:14px'>" + (f"Alerts on names you already hold ({e(', '.join(sorted(exempt)))}) are on "
                f"<a href='#book'>Book</a>{f' ({len(held_alerts)})' if held_alerts else ''}. " if exempt else "")
                + (f"{len(quiet)} alert(s) you've acknowledged or snoozed are hidden." if quiet else "") + "</p>")
    out.append("<div class='mgrid'><div>" + morning.todo_html(pod, g, held, moves, as_of, alerts=serious) + note
               + "</div><div><div class='colhead'><h2>Markets</h2></div>" + morning.markets_html(moves, ps["day_pct"])
               + morning.asia_html(pod, as_of) + morning.catalysts_week_html(pod, g, as_of)
               + "<p class='small muted'>Agent runs and data are on <a href='#workshop'>Workshop</a>.</p></div></div>")
    return "".join(out)


def company_bottom(n: dict) -> str:
    """Add files and the decision journal, folded at the foot of a company page."""
    t = n["ticker"]
    return (f"<div class='sec'><details><summary><b>Add files</b> <span class='small muted'>filings, transcripts, "
            f"Bloomberg or Capital IQ exports</span></summary>"
            + purpose("Each file is dated, labelled and locked so it can never be edited.")
            + f"<div class='drop' data-ticker='{e(t)}'><b>Drop {e(t)} files here</b><pre class='log' id='uplog-{e(t)}'></pre>"
            f"</div></details></div><div class='sec'><details><summary><b>Decision journal</b> <span class='small muted'>"
            "before you trade: what you decided, how sure you are, a pre-mortem</span></summary>"
            + journal_html(n, open_=True) + "</details></div>")


def company_files(n: dict) -> str:
    """One quiet row of the company's other files under its name: your notes, the agents' raw output, raw/."""
    t = n["ticker"]
    xok, xwhy = xthread.ready(n["dir"])
    xbtn = (f"<button class='run ghost' onclick=\"xThread('{e(t)}')\"{'' if xok else ' disabled'} title='{e(xwhy)}'>"
            "X thread + chart</button>")
    return (f"<div class='quick'><span class='small muted'>Other files:</span> "
            + file_buttons([f"names/{t}/notes/first_read.md", f"names/{t}/estimates.csv", f"names/{t}/memo.md",
                            f"names/{t}/agents/", f"names/{t}/raw/"]) + f" {xbtn}</div>")


def split_book(g: dict) -> tuple[list, list]:
    """Companies tab groups: names held in Alpaca or marked Long/Short on their rules sheet ("In the book"),
    then everything still being worked on (watch, radar, ideas)."""
    book, working = [], []
    for n in g["names"]:
        held = company_page.held_row(g, n["ticker"].upper()) or n["status"] in ("Long", "Short")
        (book if held else working).append(n)
    return book, working


def names_page(g: dict, pod: Path, w: dict, have: bool) -> str:
    """The Companies tab: one research report per name (tools/company_page.py), in three columns."""
    cur, pending = queue_for(pod).snapshot()
    out = []
    if not have:
        out.append("<p class='warn'>Claude Code isn't installed or isn't on PATH, so requests can't run. Install it, run "
                   "<code>claude</code> once in Terminal to sign in with your Pro plan, then restart the app.</p>")
    book, working = split_book(g)
    left = ""
    if g["names"]:
        def chip(n):
            k = len(drafts.pending(pod, n["dir"]))
            return (f"<a href='#name-{e(n['ticker'])}' title='{e(n['status'])}'>{e(n['ticker'])}"
                    + (f"<small>{k}</small>" if k else "") + "</a>")
        for label, group in (("In the book", book), ("Working on", working)):
            if group:
                left += (f"<div class='kick'>{label}</div>"
                         f"<nav class='chips' aria-label='{label}'>{''.join(chip(n) for n in group)}</nav>")
        left += ("<p style='margin-top:10px'><button class='run ghost' onclick='openCoverage()' title='Every company against "
                 "the same questions (G)'>Coverage grid</button></p>")
        in_book = {n["ticker"] for n in book}
        out += [company_page.render(n, g, pod, have, cur, pending, extra_bottom=company_bottom(n),
                                    head_extra=company_files(n), left=left, in_book=n["ticker"] in in_book)
                for n in book + working]
    else:
        out.append(theme.page_head("Telesto research", "Companies", "No companies yet. Add one below: it gets its "
                                   "own report page, and agents can start with a fact base."))
    packs = sector_pack.available(pod) if (pod / "sectors").exists() else []
    opts = "".join(f"<option value='{e(p)}'>{e(p)}</option>" for p in packs if not p.startswith("_"))
    if g["names"]:
        out.append(coverage.block(pod, g))
    out.append("<details class='card' id='newname' style='margin-top:18px'><summary><b>Add a company</b></summary>"
               "<p class='small muted'>Sets up its page and adds it to your watchlist. The sector choice gives the "
               "agents a short briefing on that industry. Then drop in filings, or ask for a starter fact base.</p>"
               "<p><input class='txt' id='nn_t' placeholder='Ticker' size='8'> "
               f"<select id='nn_s'><option value=''>core pack only</option>{opts}</select> "
               "<input class='txt' id='nn_c' placeholder='Company name (helps the Filer)' size='28'> "
               "<button class='run' onclick='newName()'>Create</button></p></details>")
    return "".join(out)


def _safe(fn) -> str:
    """A desk add-on must never break the page it sits on."""
    try:
        return fn() or ""
    except Exception as ex:   # pragma: no cover - shown, not hidden
        return f"<p class='small muted'>(This part couldn't be drawn: {e(ex.__class__.__name__)})</p>"


def book_page(g: dict, pod: Path) -> str:
    as_of = g["as_of"]
    shown, quiet = alert_acks.split(pod, g["alerts"], as_of, prune=False)
    out = [theme.page_head("Telesto research", "Book", "Your real money: are you beating the market, which loss lines "
                           "or rules have fired, and how good your past calls were. Information only."),
           "<p><button class='run ghost' onclick='exportScorecard()' title='Percentages only: no dollar "
           "amounts, quantities or costs'>Export public scorecard</button> <span class='small muted'>A page you can post: your "
           "return against SPY, QQQ and SMH, positions as % of the book, and your calls. No dollar amounts. Read it "
           "before you post it.</span></p>",
           portfolio.render(pod, as_of, g["pos"][1], g["pos"][2], app=True),
           _safe(lambda: pairs.render(pod, as_of)),
           _safe(lambda: risk_flags.flags_html(risk_flags.all_flags(pod, as_of))),
           _safe(lambda: risk_flags.options_gap_html(risk_flags.options_gap(pod, as_of))),
           _safe(lambda: baskets.render(pod, as_of)),
           "<h2>Alerts</h2>" + purpose(f"An alert fires when a price line or one of your rules is hit (checked "
                                       f"{g['checked']} open idea(s) on {as_of.isoformat()}). Information only: every decision "
                                       "is yours. Acknowledge hides one you've dealt with until it stops and fires again; "
                                       "Snooze hides it for a week. Hover a label to see what it means."),
           "<div class='card'>"]
    out.append("".join(alert_row(a, pod) for a in sorted(shown, key=lambda x: dashboard.monitor.ORDER.index(x.kind)))
               or "<p class='good'>No alerts. Nothing fired.</p>")
    if quiet:
        out.append(f"<details id='bookquiet'><summary class='small muted'>{len(quiet)} acknowledged or snoozed</summary>"
                   + "".join(alert_row(a, pod, quiet=True) for a in quiet) + "</details>")
    out.append("</div>")
    if g["gaps"]:
        out.append(f"<details class='card' id='gaps'><summary><b>Rules the pod couldn't check</b> <span class='small muted'>"
                   f"({len(g['gaps'])}: a number they need is missing)</span></summary><ul class='small'>" + "".join(f"<li>{e(x)}</li>" for x in g["gaps"])
                   + "</ul></details>")
    open_calls = [r for r in (g.get("call_rows") or []) if not (r.get("outcome") or "").strip() and r.get("call_id")]
    open_btns = "".join(
        f"<button class='run ghost' onclick=\"closeCallModal('{e(r['call_id'])}','{e(r.get('ticker', ''))}')\">"
        f"Close {e(r['call_id'])}</button>" for r in open_calls[:8]
    )
    out.append("<h2>Your track record</h2>" + purpose("How often your calls were right, and whether your confidence "
                                                     "matches reality: if you say 70%, you should be right about 7 times "
                                                     "in 10.")
               + f"<p><button class='run' onclick=\"openCallModal('')\">Log new call</button> {open_btns}</p>"
               + dashboard.render_calls(g))
    out.append(drill_card(pod, as_of))
    out.append(weekly_card(g))
    return "".join(out)


def map_section(pod: Path, have: bool) -> str:
    """Desk: your supply-chain map (you write it), the map coach (it asks), the gap list and primer packets (mechanical)."""
    dis = "" if have else " disabled"
    m = supply_map.load(pod)
    gp = pod / "data" / "read_throughs" / "map_gaps.md"
    gaps = dashboard.md(dashboard.read(gp)) if gp.exists() else e(supply_map.gaps_md(m, pod))
    n_links = sum(len(getattr(x, k)) for x in m["nodes"].values() for k in supply_map.LIST_FIELDS)
    state = (f"{len(m['nodes'])} companies, {n_links} links, dated {m['date'] or 'not yet'}" if m.get("exists")
             else "not written yet")
    layers = "".join(f"<option value='{i}'>{e(x)}</option>" for i, x in enumerate(m["layers"], 1))
    prim = (f"<p class='small'>State of the stack packet: <select id='primer_layer'>{layers}</select> "
            "<button class='run ghost' onclick='buildPrimer()'>Build packet</button> <span class='muted'>Numbers, links "
            "and read-throughs for one layer, gathered for your own write-up. No sentences written for you.</span></p>"
            if layers and m["nodes"] else "")
    return ("<h2>Supply-chain map</h2><div class='card'><p>" + file_buttons(["desk/supply_chain_map.md"])
            + f" <span class='small muted'>Yours: {e(state)}. Read-throughs follow the links you write.</span></p><p>"
            f"<button class='run ghost' onclick=\"openChat('A10','')\"{dis}>Talk to the map coach</button>"
            f"<button class='run ghost' onclick=\"openChat('A10','','worldview')\"{dis}>Coach my worldview</button>"
            f"<button class='run ghost' onclick=\"openChat('A10','','news')\"{dis}>Walk the newest read-throughs</button>"
            "</p><p class='small muted'>The coach asks one question at a time (gaps, links you haven't made, who loses, "
            "what would change your mind) and looks up a fact when you say 'fact: ...'. It never writes your map.</p>"
            f"{prim}<details id='mapgaps'><summary class='small'><b>Gaps in the map</b> (mechanical)</summary>{gaps}</details>"
            "</div>")


def desk_page(g: dict, pod: Path, have: bool) -> str:
    dis = "" if have else " disabled"
    return (theme.page_head("Telesto research", "Living documents", "Your maps and worldview, in your words. The AI adds "
                            "to them only when you ask, as a draft you choose to use.") + documents.render(pod, have, [
                ("themes", "Themes", _safe(lambda: themes.render(pod))),
                ("unit_econ", "Unit economics", _safe(lambda: unit_econ.render(pod))),
                ("evidence", "Evidence charts", _safe(lambda: evidence.render(pod))),
                ("capex_ledger", "Capex vs supplier revenue", _safe(lambda: capex_ledger.render(pod)))])
            + "<details class='card' id='desktools' style='margin-top:10px'><summary><b>Desk tools</b> <span class='small muted'>"
              "weekly radar, sparring partner, map coach, supply-chain signals</span></summary>"
            + purpose("The whole market rather than one name: the weekly radar of new ideas and shorts, and a sparring "
                      "partner to test your views.")
            + "<div class='card'><p>"
            f"<button class='run' onclick=\"runAgent('A1','')\"{dis}>Run the weekly radar</button> "
            "<span class='small muted'>Up to 5 new ideas, who loses to the winners (short candidates), and hedges for "
            "risks your ideas share. Once a week is enough.</span></p><p>"
            f"<button class='run ghost' onclick=\"openChat('A0','')\"{dis}>Talk to the sparring partner</button>"
            f"<button class='run ghost' onclick=\"openChat('A0','','review')\"{dis}>Monthly worldview review</button> "
            "<span class='small muted'>Bring a view or a headline; it argues the other side as hard as it can.</span></p>"
            "<p class='small muted'>Your desk files: " + file_buttons(["desk/worldview.md", "desk/bottleneck_map.md",
                                                                       "desk/calendar.csv"]) + "</p></div>"
            + rt_card(pod) + map_section(pod, have) + chats_html(pod) + dashboard.render_desk(g, app=True) + "</details>")


def workshop_page(g: dict, pod: Path, have: bool) -> str:
    runs = agent_runner.list_runs(pod)
    current = next((r for r in runs if r.get("status") == "running"), None)
    out = [theme.page_head("Telesto research", "Workshop", "") + purpose("Behind the scenes: add files by hand, see what each agent run did and how "
                                        "many tokens it used. Each run first checks it is allowed to start, reads only the "
                                        "files it is allowed to see, and has its output checked afterwards. You rarely "
                                        "need this tab.")]
    q = queue_html(pod)
    if q:
        out.append(q)
    if current:
        out.append("<h2>Running now</h2>" + run_card(current, pod, live=True))
    out.append(intake_page(g, pod).replace("<h1>Add data</h1>", "<h2>Add data</h2>", 1))
    out.append("<h2>Tokens</h2>" + purpose("How much of your Claude plan each agent used this week. Runs whose files "
                                           "hadn't changed were skipped to save tokens.") + usage.html_table(pod))
    out.append("<h2>Past agent runs</h2>" + purpose("Click a run to see its log, its output file and whether it passed "
                                                    "its check."))
    out += [run_card(r, pod) for r in runs if r is not current] or ["<p class='muted'>No runs yet.</p>"]
    out.append("<details class='card' id='evals'><summary><b>Agent tests</b> <span class='small muted'>(only needed after an "
               "agent's instructions change)</span></summary>" + purpose("Practice runs on made-up companies that check each "
               "agent still follows the rules.") + dashboard.render_evals(g) + "</details>")
    return "".join(out)


def intake_page(g: dict, pod: Path) -> str:
    opts = "".join(f"<option value='{e(n['ticker'])}'>{e(n['ticker'])}</option>" for n in g["names"])
    inbox = [p.relative_to(pod / "inbox").as_posix() for p, _ in filer.inbox_files(pod)]
    left = ("<h2>Still in inbox/</h2><div class='card'>" + "".join(f"<div><code>{e(x)}</code></div>" for x in inbox) +
            "<p class='small muted'>The pod couldn't tell which name these belong to. Pick the name above and drop them again, or rename them "
            "with the ticker and the type (e.g. <code>CBRS transcript Q3 2026.pdf</code>).</p></div>") if inbox else ""
    log = ""
    fl = pod / "filer_log.csv"
    if fl.exists():
        rows = dashboard.rows(fl)[-15:][::-1]
        log = ("<h2>Recently filed</h2><table><thead><tr><th>Filed on</th><th>Stored as</th><th>Source</th><th>Type</th>"
               "<th>Period</th></tr></thead><tbody>" + "".join(
                   f"<tr><td>{e(r.get('filed_on', ''))}</td><td class='small'><code>{e(r.get('stored_as', ''))}</code></td>"
                   f"<td>{e(r.get('source', ''))}</td><td>{e(r.get('type', ''))}</td><td>{e(r.get('period', ''))}</td></tr>"
                   for r in rows) + "</tbody></table>")
    return ("<h1>Add data</h1><p>Drop filings, transcripts and exports you pulled yourself (PDF, HTML, TXT, CSV, XLSX). "
            "The pod works out which company and what kind of file each one is, stores it in that name's "
            "<code>raw/</code> folder under today's date, and locks it so it can never be edited. Easier: drop files "
            "on the name's own page.</p>"
            "<p>Which name? <select id='hint'><option value=''>Let the Filer work it out from the file</option>"
            f"{opts}</select></p>"
            "<div id='drop'><div style='font:500 20px/1.3 var(--serif)'>Drop files here</div>"
            "<div class='small muted'>Bloomberg and Capital IQ files stay private (house rule 8).</div></div>"
            "<p class='small'><b>Drop folders.</b> Save Bloomberg exports straight into <code>inbox/bloomberg/</code> and "
            "Capital IQ exports into <code>inbox/capiq/</code> (in your pod folder). The app files them within 15 "
            "minutes, whatever they are called, as long as the ticker or company name is in the file name or the "
            "first lines. A file whose name or first lines say consensus or estimates is filed as a consensus model, "
            "so the Valuation table and the estimate trend pick it up.</p>"
            "<pre class='log' id='uplog'></pre>" + left + log)


def cmd_items(g: dict) -> list[dict]:
    items = [{"title": label, "kind": "Tab", "hash": f"#{key}"} for key, label in TABS]
    for n in g["names"]:
        tag = f"{n['status']}{' · held' if n.get('held') else ''}"
        items.append({"title": n["ticker"], "kind": tag, "hash": f"#name-{n['ticker']}"})
    items += [
        {"title": "Refresh prices and positions (Alpaca, read-only)", "kind": "Action", "fn": "refresh"},
        {"title": "Find today's ideas (screens + pitches)", "kind": "Action", "fn": "ideas"},
        {"title": "Log a call", "kind": "Action", "fn": "call"},
        {"title": "Export public scorecard", "kind": "Action", "fn": "scorecard"},
        {"title": "Edit worldview", "kind": "Document", "fn": "edit", "arg": "desk/worldview.md"},
        {"title": "Edit supply-chain map", "kind": "Document", "fn": "edit", "arg": "desk/supply_chain_map.md"},
        {"title": "Edit bottleneck map", "kind": "Document", "fn": "edit", "arg": "desk/bottleneck_map.md"},
    ]
    return items


def check_standing(pod: Path) -> list[dict]:
    """Fire any standing request whose event happened (new filing, big move, its weekday). Never takes the app down."""
    try:
        return standing_requests.check(pod, dt.date.today(), queue_for(pod).add)
    except Exception:
        return []


def standing_loop(pod: Path, minutes: int = 15) -> None:
    """Standing requests are checked every 15 minutes even without Alpaca (new filings come from the daily run)."""
    def tick():
        while True:
            time.sleep(minutes * 60)
            check_standing(pod)
    threading.Thread(target=tick, daemon=True).start()


def dock_themes(pod: Path) -> str:
    try:
        import themes
        return json.dumps([[p.stem, th.get("title") or p.stem] for p, th in themes.load(pod)]).replace("</", "<\\/")
    except Exception:
        return "[]"


def dock_feed(pod: Path, args: dict) -> dict:
    mode, t = str(args.get("mode", "answer")), str(args.get("ticker", "")).upper()
    if mode == "across":
        qs = across.list_questions(pod, 10)
        if not qs:
            return {"ok": True, "kind": "feed", "busy": False, "html": "<div class='dk-empty'>Ask one question across "
                    "many companies, for example: which of my names changed guidance this month? Answers come back "
                    "as one table, every number with its source.</div>"}
        h = "".join(f"<div class='msg you'>{e(q['question'])}</div>{across.table_html(q)}" for q in reversed(qs))
        return {"ok": True, "kind": "feed", "busy": False, "html": h}
    if t and not (TICKER_RE.match(t) and (pod / "names" / t).is_dir()):
        return {"ok": False, "message": "Unknown company."}
    r = ask_box.route(mode, t)
    if r["kind"] == "draft":
        cur, pend = queue_for(pod).snapshot()
        h, busy = dock.feed_html(pod, t, cur, pend)
        return {"ok": True, "kind": "feed", "busy": busy, "html": h}
    chats = [{"id": c["id"], "label": f"{agent_chat.title(c) or 'Untitled'} · {agent_chat.when(c)}"}
             for c in agent_chat.list_chats(pod, agent=r["agent"], ticker=t, limit=40)
             if (c.get("mode") or "") == (r["chat_mode"] or "") and (c.get("ticker") or "") == t
             and (agent_chat.has_you(c) or c.get("status") == "thinking")][:15]
    return {"ok": True, "kind": "chat", "label": r["label"], "chats": chats}


def page(pod: Path, main_only: bool = False) -> str:
    g = dashboard.gather(pod, dt.date.today())
    g["x_links"] = True   # the app may link out to x.com; the static page never does
    have = bool(agent_runner.claude_bin())
    w = walks(g, pod)
    extra = [("today", "Today", today_page(g, pod, w, have)), ("tasks", "Tasks", tasks.render(pod)), ("views", "Calls", calls_page.render(pod, g["as_of"])), ("names", "Names", names_page(g, pod, w, have)),
             ("book", "Book", book_page(g, pod)), ("calendar", "Calendar", calendar_page.render(pod, g, g["as_of"])),
             ("ideas", "Ideas", ideas.render(pod, g["as_of"], have)), ("desk", "Desk", desk_page(g, pod, have)),
             ("workshop", "Workshop", workshop_page(g, pod, have))]
    full = dashboard.render(g, extra_pages=extra, only=TABS,
                            extra_head=(f"{look.HEAD}<style>{APP_CSS}{app_board.CSS}{company_page.CSS}{portfolio.VS_CSS}{morning.CSS}{calendar_page.CSS}{ideas.CSS}{documents.CSS}{theme.CSS}{source_view.CSS}{chart_finder.CSS}{review_queue.CSS}{connections.CSS}{calls_page.CSS}{ask_box.CSS}{articles.CSS}{coverage.CSS}{tasks.CSS}{standing_requests.CSS}{across.CSS}{dock.CSS}{offense.CSS}{look.CSS}{source_links.CSS}</style><script>"
                                        f"{APP_JS.replace('__OLD_TABS__', json.dumps(OLD_TABS))}{company_page.JS}{portfolio.VS_JS}{ideas.JS}{theme_pieces.JS}{morning.JS}{documents.JS}{baskets.JS}{theme.JS}{source_view.JS}{review_queue.JS}{connections.JS}{ask_box.js()}{articles.JS}{coverage.JS}{tasks.JS}{standing_requests.JS}{dock.JS}{offense.JS}var DK_THEMES={dock_themes(pod)};{look.JS}</script>"),
                            footer="Telesto Research · runs on this Mac only (127.0.0.1). Research and alerts only: "
                                   "anything you do in the market you do yourself, in Alpaca.")
    for k, label in TABS:
        full = full.replace(f'<a href="#{k}">{label}</a>', f'<a href="#{k}">{theme.ICONS.get(k, "")}{label}</a>', 1)
    cmd_json = json.dumps(cmd_items(g)).replace("</", "<\\/")
    full = full.replace("</main>", f"<script type='application/json' id='pod-cmd-data'>{cmd_json}</script></main>")
    full = full.replace("</body>", "<button id='cmdk-btn' onclick='openCmdk()' title='Quick jump (Cmd+K)'>Search<span style=\"float:right;opacity:.6\">⌘K</span></button>"
                                   "<div class='live' id='livebadge'>live</div>"
                                   "<span class='live' style='left:150px' id='syncnote' onclick='refresh(true)'>updated · sync</span>"
                                   "<div id='toast' role='status'></div>"
                                   "<div id='cmdk' onclick=\"if(event.target===this)closeCmdk()\"><div class='cmdbox'>"
                                   "<input id='cmdkinp' placeholder='Jump to company, tab, document, or action…' oninput='renderCmdk(this.value)'>"
                                   "<div class='cmdlist' id='cmdklist'></div></div></div>"
                                   "<aside id='drawer'></aside></body>")
    if main_only:
        return full[full.index("<main>") + 6:full.index("</main>")]
    return full


# ---------- page cache (2026-12-11 speed pass) ----------
# Drawing every tab takes 0.4 s to 2.3 s on a real pod. When nothing in the pod changed (the same `stamp`: newest
# file time and file count), nothing queued or running changed, the clock is in the same hour (the greeting and
# market lines) and the code is the same, the page is the same: serve the last one. It is also kept in
# runs/cache/, so opening the app shows the page at once; the first change redraws it as before.
_PAGE_LOCK = threading.Lock()
_PAGES: dict = {}


def page_key(pod: Path, main_only: bool) -> str:
    import memo_cache
    cur, pending = queue_for(pod).snapshot()
    return "|".join([stamp(pod), json.dumps([cur, pending], default=str, sort_keys=True),
                     dt.datetime.now().strftime("%Y-%m-%d %H"), str(bool(agent_runner.claude_bin())),
                     str(main_only), memo_cache.code_signature(Path(__file__).resolve().parent)])


def cached_page(pod: Path, main_only: bool = False) -> str:
    key = page_key(pod, main_only)
    name = "main" if main_only else "page"
    hit = _PAGES.get((str(pod), name))
    if hit and hit[0] == key:
        return hit[1]
    f = pod / "runs" / "cache" / f"{name}.html"
    try:
        head, _, body = f.read_text(encoding="utf-8").partition("\n")
        if head == key:
            _PAGES[(str(pod), name)] = (key, body)
            return body
    except OSError:
        pass
    html = source_links.linkify(page(pod, main_only=main_only))
    if page_key(pod, main_only) == key:   # nothing changed while it was drawn: safe to keep
        _PAGES[(str(pod), name)] = (key, html)
        with _PAGE_LOCK:
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_suffix(".tmp")
                tmp.write_text(key + "\n" + html, encoding="utf-8")
                tmp.replace(f)
            except OSError:
                pass
    return html

# ---------- actions ----------

def safe_name(name: str) -> str | None:
    name = Path(name.replace("\\", "/")).name.strip()
    name = re.sub(r"[^\w .,()&+\-]", "_", name)
    if not name or name.startswith(".") or len(name) > 180:
        return None
    return name


def do_upload(pod: Path, filename: str, data: bytes, ticker: str = "") -> dict:
    name = safe_name(filename)
    if not name:
        return {"ok": False, "message": f"{filename}: not a usable file name"}
    ticker = ticker.upper().strip()
    if ticker:
        if not TICKER_RE.match(ticker) or not (pod / "names" / ticker).is_dir():
            return {"ok": False, "message": f"{name}: names/{ticker}/ doesn't exist"}
        if not re.search(rf"(?<![A-Za-z0-9]){re.escape(ticker)}(?![A-Za-z0-9])", name, re.I):
            name = f"{ticker} {name}"   # so the Filer can tell which name it is
    inbox = pod / "inbox"
    inbox.mkdir(exist_ok=True)
    dest = inbox / name
    if dest.exists():
        return {"ok": False, "message": f"{name}: a file with this name is already waiting in inbox/"}
    dest.write_bytes(data)
    filed, rejected = filer.file_inbox(pod)
    mine = [f for f in filed if f[0] == name]
    if filed:
        try:   # facts only: new files reach the names you linked to this company on your map
            read_throughs.build(pod)
        except Exception:
            pass
    if mine:
        t = mine[0][2].ticker
        problems = raw_guard.verify(pod / "names" / t)
        bad = {k: v for k, v in problems.items() if v}
        lock = "locked by raw_guard" if not bad else f"raw_guard reports problems: {bad}"
        started = maybe_starters(pod)
        if t in started:
            lock += ". The starter pack is drafting Street view, Valuation, Limits and Bear case for it"
        return {"ok": True, "message": f"{name} -> {mine[0][1]} ({lock})"}
    why = next((w for o, w in rejected if o == name), "not filed")
    return {"ok": False, "message": f"{name}: left in inbox/: {why}"}


def resolve_openable(pod: Path, rel: str) -> Path | None:
    """Only files and folders inside the pod that you work on: never anything else on the Mac."""
    rel = (rel or "").strip()
    if not rel or rel.startswith("/") or ".." in Path(rel).parts or not rel.startswith(OPENABLE_ROOTS):
        return None
    p = (pod / rel).resolve()
    try:
        p.relative_to(pod.resolve())
    except ValueError:
        return None
    if p.is_dir() or (p.is_file() and p.suffix.lower() in OPENABLE_SUFFIX):
        return p
    return None


def open_path(pod: Path, rel: str) -> dict:
    """Opens a file in YOUR default text editor (or a folder in Finder). The app itself never edits it."""
    p = resolve_openable(pod, rel)
    if p is None:
        return {"ok": False, "message": f"{rel}: not found, or not a pod file the app may open"}
    if sys.platform == "darwin":
        try:
            subprocess.run(["open", str(p)] if p.is_dir() else ["open", "-t", str(p)], check=True, timeout=20,
                           capture_output=True)
            return {"ok": True, "message": f"Opened {rel}" + ("" if p.is_dir() else " in your editor")}
        except (OSError, subprocess.SubprocessError):
            pass
    return {"ok": True, "message": f"Open this yourself: {p}"}


def create_name(pod: Path, ticker: str, sector: str = "", company: str = "") -> dict:
    t = (ticker or "").strip().upper()
    if not TICKER_RE.match(t):
        return {"ok": False, "message": f"'{ticker}' doesn't look like a ticker"}
    if (pod / "names" / t).exists():
        return {"ok": False, "message": f"names/{t}/ already exists", "ticker": t}
    sector = (sector or "").strip()
    if sector and sector not in sector_pack.available(pod):
        return {"ok": False, "message": f"no sector pack called {sector}"}
    try:
        new_name.create(t, pod / "names", sector or None, pod)
    except SystemExit as ex:
        return {"ok": False, "message": str(ex)}
    company = re.sub(r"[\r\n,;]", " ", company or "").strip()[:80]
    wl = pod / "watchlist.csv"
    if company and wl.exists():
        with open(wl, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
            fields = list(rows[0].keys()) if rows else ["ticker", "company", "aliases", "theme", "core", "sector"]
        found = False
        for r in rows:
            if (r.get("ticker") or "").upper() == t:
                found = True
                r["company"] = r.get("company") or company
                r["aliases"] = r.get("aliases") or company.split(" Inc")[0].split(" Corp")[0].strip()
        if not found:
            rows.append({k: "" for k in fields} | {"ticker": t, "company": company, "aliases": company, "sector": sector})
        with open(wl, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    pend = _starter_pending(pod) | {t}
    _set_starter_pending(pod, pend)
    started = maybe_starters(pod)
    fetching = fetch_first_filings(pod, t) if t not in started else False
    then = ("The starter pack is drafting Street view, Valuation, Limits and Bear case now." if t in started else
            "Fetching its filings from the SEC now; when they're in, the starter pack drafts Street view, Valuation, "
            "Limits and Bear case, so the page never starts blank." if fetching else
            "Once its first filings or a call transcript arrive (drop files in, or set up the SEC contact so the pod "
            "can fetch them), a starter pack drafts Street view, Valuation, Limits and Bear case in one run.")
    return {"ok": True, "ticker": t, "message": f"Added {t}. {then}"}


def fetch_first_filings(pod: Path, ticker: str, days: int = 400) -> bool:
    """Right after you add a company: fetch its recent SEC filings, file them into raw/ and start the starter pack,
    in the background, so you don't need daily.sh first. Read-only, SEC only. False if no SEC contact is set."""
    cfg = collector.load_config(pod)
    if not collector.sec_contact(cfg):
        return False

    def work():
        try:
            collector.sec_filings(pod, cfg, days=days, tickers={ticker})
            filer.file_inbox(pod)
            maybe_starters(pod)
        except Exception as ex:   # a network hiccup must not take the app down; daily.sh tries again
            print(f"fetching {ticker} filings failed: {ex}")
    threading.Thread(target=work, daemon=True).start()
    return True


STARTER_KEY = "starter_pending"
STARTER_FILES = re.compile(r"(?i)_SEC_(10Q|10K|20F|S1|424B|EX99|8K|6K)|TRANSCRIPT|_CALL")


def _starter_pending(pod: Path) -> set[str]:
    return set(collector.load_config(pod).get(STARTER_KEY) or [])


def _set_starter_pending(pod: Path, names: set[str]) -> None:
    p = pod / "pod_config.json"
    try:
        cfg = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return
    cfg[STARTER_KEY] = sorted(names)
    p.write_text(json.dumps(cfg, indent=2) + "\n")


def maybe_starters(pod: Path) -> list[str]:
    """Names added in the app get one starter pack run, once their first filing or call has arrived."""
    pend = _starter_pending(pod)
    if not pend or not agent_runner.claude_bin():
        return []
    started, before = [], set(pend)
    for t in sorted(before):
        raw = pod / "names" / t / "raw"
        if not (pod / "names" / t).is_dir():
            pend.discard(t)
            continue
        if raw.exists() and any(STARTER_FILES.search(p.name) for p in raw.rglob("*") if p.is_file()):
            if queue_for(pod).add({"kind": "agent", "agent": "A15", "ticker": t}) >= 0:
                started.append(t)
            pend.discard(t)
    if pend != before:
        _set_starter_pending(pod, pend)
    return started


CHAT_HELP = {"A0": "Bring a view, a headline or a half-formed idea. It asks what you'd need to believe and argues the "
                   "other side. It never decides for you, never edits your worldview and never talks trades. "
                   "Say 'steelman me', 'harder' or 'log it' any time.",
             "A7": "It asks one question at a time and grades your draft; it never writes a sentence of your memo. "
                   "Answer in your own words. Say 'show progress' any time.",
             "A10": "It asks one question at a time about your map and worldview, like a PM questioning an analyst. "
                    "Answer in your own words, then write what you decide in your map yourself. Say 'fact: ...' to "
                    "have it look something up (with a link), 'who loses?' or 'show progress' any time. It never "
                    "writes your map or tells you the answer.",
             "A14": "A conversation about this company's thesis, one question at a time. It never writes your "
                    "thesis and never talks trades."}


def chat_view(c: dict) -> dict:
    """The chat for the drawer. Agent replies are rendered from markdown here (bold, lists, paragraphs), so the
    panel never shows raw ** or - marks; your own messages stay exactly as typed."""
    msgs = [{**m, "html": dashboard.md(drafts.deplumb(m.get("text") or ""), compact_tags=True)} if m.get("who") == "agent" else m
            for m in c.get("messages", [])]
    return {**c, "messages": msgs, "label": agent_chat.title(c) or agent_chat.label(c),
            "help": CHAT_HELP.get(c["agent"], "")}


def chat_api(pod: Path, action: str, args: dict) -> dict:
    s = lambda k: str(args.get(k, ""))  # noqa: E731
    try:
        if action == "start":
            return {"ok": True, "chat": chat_view(agent_chat.start(pod, s("agent"), s("ticker"), s("mode"),
                                                                    first=s("first")))}
        if action == "rename":
            return {"ok": True, "chat": chat_view(agent_chat.rename(pod, s("id"), s("title")))}
        if action == "send":
            return {"ok": True, "chat": chat_view(agent_chat.send(pod, s("id"), s("text")))}
        if action == "get":
            return {"ok": True, "chat": chat_view(agent_chat.load(pod, s("id")))}
    except agent_chat.ChatError as ex:
        return {"ok": False, "message": str(ex)[:1].upper() + str(ex)[1:] + "."}
    return {"ok": False, "message": "unknown chat action"}


def chats_html(pod: Path) -> str:
    cs = agent_chat.list_chats(pod, limit=8)
    if not cs:
        return ""
    rows = "".join(f"<li><a href='javascript:void(0)' onclick=\"resumeChat('{e(c['id'])}')\">{e(agent_chat.title(c) or agent_chat.label(c))}</a> "
                   f"<span class='muted'>{e(agent_chat.label(c))} · {e(agent_chat.when(c))}</span></li>"
                   for c in cs if agent_chat.has_you(c))
    return f"<h2>Recent conversations</h2><ul class='small'>{rows}</ul>"


# ---------- waits in plain words, and running what a helper needs first ----------

# What each gate reason means, said to Zain: no helper codes, no file paths.
PLAIN_WAIT = [
    ("raw/ is empty", "there are no filings or calls for this company yet (they are fetched from the SEC when you add "
                      "it; you can also drop files on the page)"),
    ("variant_note.md", "it builds on the Street-vs-us view, which needs your own estimates first (Street view "
                        "section: Edit my estimates)"),
    ("estimates.csv", "it needs your own estimates first (Street view section: Edit my estimates)"),
    ("fact_base.md", "it needs the fact base first"),
    ("thesis.md", "it needs your thesis first (a few lines in the Thesis section)"),
    ("bear points have no rebuttal", "some bear points still need your rebuttal"),
    ("no bear panel yet", "it needs the bear panel's draft first"),
    ("valuation assumptions", "it needs your valuation assumptions first (Valuation section: Start my valuation)"),
    ("closed call", "it runs once a call on this company is closed"),
    ("memo.md is not written", "it needs your memo first"),
]
# Missing helper output that the app can make itself, by running that helper first.
MAKES_FIRST = {"fact_base.md": "A2", "variant_note.md": "A3"}


def plain_wait(why: str) -> str:
    """A gate reason in plain words, with no helper codes or file paths."""
    for key, words in PLAIN_WAIT:
        if key in (why or ""):
            return words
    return re.sub(r"\bA\d{1,2}\b ?", "", re.sub(r"\S+/\S+", "", why or "")).strip() or "something it needs is missing"


def plan_chain(pod: Path, d: Path, agent: str, depth: int = 0) -> tuple[list | None, str]:
    """(helpers to queue, in order, ending with `agent`; or None) and the plain reason when it can't start.
    A missing fact base or Street-vs-us note is made first by its own helper; anything only Zain can write
    (estimates, thesis, rebuttals, valuation) stops the chain with a plain reason."""
    ok, why = agent_runner.gate(agent, d.name, pod)
    if ok:
        return [agent], ""
    pre = next((a for f, a in MAKES_FIRST.items() if f in (why or "")), None)
    if pre and depth < 3:
        sub, wait = plan_chain(pod, d, pre, depth + 1)
        if sub is None:
            return None, wait
        if agent in ("A3", "A5") and not gatekeeper.has_estimates(d):
            return None, plain_wait("estimates.csv")
        return sub + [agent], ""
    return None, plain_wait(why)


HOW_Q = re.compile(r"\b(?:how (?:do|should|would|can|could) (?:i|you|we)|how to|where (?:do|should|would) i|"
                   r"what (?:should|do) i do|what(?:'s| is) the (?:best|fastest|quickest) way|re+c+om+end\w*|"
                   r"tips?|advice|suggest\w*|any ideas)\b")
PROCESS_W = re.compile(r"\b(?:sections?|process|workflow|start|begin|this page|the page|the app|work(?:ing)? through|"
                       r"go(?:ing)? through|order|structur\w*|use (?:this|the)|approach|finish(?:ing)? the report|"
                       r"(?:the|my) report|asap|faster|quicker)\b")


def is_how_to(text: str) -> bool:
    """'How do you recommend working through the sections?': a question about using the app, not about the company."""
    low = (text or "").lower()
    return bool(HOW_Q.search(low) and PROCESS_W.search(low))


def how_to_html(d: Path) -> str:
    """A fixed, plain answer on how to work through a company page (no AI, instant)."""
    t = html.escape(d.name)
    return ("<b>How to work through a company page</b><ol style='margin:6px 0 0 18px;padding:0'>"
            "<li><b>Press the research button</b> at the top (Start the research, later Update the research). One press runs every research helper in order: "
            "facts first, then the starter pack (what the street thinks, valuation, limits to growth, bear case), "
            "management, outside signals. Each takes a few minutes and lands in the Drafts tray.</li>"
            "<li><b>Read the drafts, Facts first</b>, because every other section leans on it. Approve, edit, or send "
            "feedback and the helper redoes it.</li>"
            "<li><b>Write your parts</b>: the Thesis in two sentences, Why we differ, and your estimates (Street view "
            "section). Only you write these.</li>"
            "<li><b>Press Update again</b>. With your thesis in, the bear panel attacks it; answer each point.</li>"
            "<li><b>Set your rules</b> under Rules and risk, then log a call if you take the idea.</li></ol>"
            f"<div class='small muted' style='margin-top:6px'>Want to talk it through instead? Switch to Coach and "
            f"ask about {t}.</div>")


def start_run(pod: Path, agent: str, ticker: str, force: bool = False) -> dict:
    agent = agent.upper()
    ticker = ticker.upper()
    if agent not in agent_runner.SKILLS:
        return {"ok": False, "message": f"unknown agent {agent}"}
    if agent in agent_runner.INTERACTIVE:
        return {"ok": False, "message": f"{agent} is a conversation: use its Talk button."}
    if ticker and (not TICKER_RE.match(ticker) or not (pod / "names" / ticker).is_dir()):
        return {"ok": False, "message": f"names/{ticker}/ doesn't exist"}
    ok, why = agent_runner.gate(agent, ticker or None, pod)
    if not ok:
        who = drafts.AGENT_NAME.get(agent, "This helper")
        return {"ok": False, "message": f"The {who.lower()} can't start on {ticker} yet: {plain_wait(why)}."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    same = None if force else agent_runner.unchanged(agent, ticker or None, pod)
    if same:
        return {"ok": False, "skipped": True,
                "message": f"Nothing new for the {drafts.AGENT_NAME.get(agent, 'helper').lower()} on {ticker or 'the desk'} since {same['started'][:16].replace('T', ' ')}: "
                "same inputs as a run that passed its check, so it would give you the same answer."}
    job = {"kind": "agent", "agent": agent, "ticker": ticker}
    if force:
        job["force"] = True
    ahead = queue_for(pod).add(job)
    if ahead < 0:
        return {"ok": False, "message": f"The {drafts.AGENT_NAME.get(agent, 'helper').lower()} is already on {ticker or 'the desk'}."}
    time.sleep(0.3)
    where = "starting now" if ahead == 0 else f"{ahead} job(s) ahead of it"
    return {"ok": True, "message": f"Sent to the {drafts.AGENT_NAME.get(agent, 'helper').lower()} on {ticker or 'the desk'} ({where}). The page updates by itself."}


def name_dir_of(pod: Path, ticker: str) -> Path | None:
    t = (ticker or "").upper()
    return pod / "names" / t if TICKER_RE.match(t) and (pod / "names" / t).is_dir() else None


def ask(pod: Path, ticker: str, text: str, agent: str = "") -> dict:
    """The prompt box (and every 'Ask for...' / next-step button): route the request to an agent and queue it.
    The result comes back as a draft in the company's Drafts tray."""
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    text = (text or "").strip()[:agent_runner.MAX_REQUEST]
    agent = (agent or "").upper()
    picked = bool(agent)
    if agent:
        if agent not in drafts.AGENT_NAME:
            return {"ok": False, "message": "Pick one of the listed helpers."}
        why = "you picked it"
    else:
        if not text:
            return {"ok": False, "message": "Type what you want first."}
        if is_how_to(text):
            return {"ok": False, "guide": how_to_html(d),
                    "message": "Press Update the research first; then read the drafts, Facts first, and write your thesis."}
        agent, why = drafts.route(text, d)
    who = drafts.AGENT_NAME[agent]
    chain, wait = plan_chain(pod, d, agent)
    if chain is None and not picked and agent != "A9":
        alt, _ = plan_chain(pod, d, "A9")
        if alt:
            why = f"the {who.lower()} can't start yet ({wait}), so the signal hunter takes it"
            agent, who, chain = "A9", drafts.AGENT_NAME["A9"], alt
    if chain is None:
        return {"ok": False, "message": f"The {who.lower()} can't start on {d.name} yet: {wait}."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    job = {"kind": "agent", "agent": agent, "ticker": d.name}
    if text:
        job["request"] = text
    elif agent_runner.unchanged(agent, d.name, pod) and len(chain) == 1:
        return {"ok": False, "skipped": True, "message": f"Nothing new for the {who.lower()} since its last run, so it "
                "would give the same answer. Its draft is in the tray (or already in the report). Type a request to "
                "ask it something specific."}
    first = []
    for a in chain[:-1]:     # what it needs first (the fact base, the Street-vs-us note), made by their own helpers
        if not agent_runner.unchanged(a, d.name, pod) and queue_for(pod).add(
                {"kind": "agent", "agent": a, "ticker": d.name}) >= 0:
            first.append(drafts.AGENT_NAME.get(a, a).lower())
    if first:
        why += f"; the {' and the '.join(first)} go{'es' if len(first) == 1 else ''} first, because it builds on their work"
    ahead = queue_for(pod).add(job)
    if ahead < 0:
        return {"ok": False, "message": f"The {who.lower()} is already on it."}
    drafts.log_event(pod, d, f"Asked the {who.lower()}" + (f": {text[:160]}" if text else ""))
    time.sleep(0.2)
    where = "starting now" if ahead == 0 else f"{ahead} job(s) ahead"
    lands = landing(agent, d.name)
    return {"ok": True, "message": f"Sent to the {who.lower()} ({why}; {where}). The answer lands in {lands}.",
            "lands": f"answer lands in {lands}"}


RESEARCH_ORDER = ("A2", "A15", "A4", "A9", "A6", "A16")   # A16 only once you have a valuation file


def update_research(pod: Path, ticker: str) -> dict:
    """The one research button on a company page. Queues, in order: the fact builder, the starter pack (Street
    view, valuation, limits, bear case), the management check, the signal hunter and the bear panel. Helpers with
    nothing new to read since their last run are skipped (same answer, no tokens); helpers that can't start yet
    say why. Every result lands as a draft; nothing enters the report until you approve it."""
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    queued, skipped, waits = [], [], []
    for a in RESEARCH_ORDER:
        if a == "A16" and not (d / "valuation.md").exists():
            continue        # nothing to check until you have written your assumptions
        who = drafts.AGENT_NAME.get(a, a).lower()
        ok, why = agent_runner.gate(a, d.name, pod)
        if not ok:
            waits.append(f"the {who}, because {plain_wait(why)}")
            continue
        if agent_runner.unchanged(a, d.name, pod):
            skipped.append(f"the {who}")
            continue
        if queue_for(pod).add({"kind": "agent", "agent": a, "ticker": d.name}) >= 0:
            queued.append(f"the {who}")
    if queued:
        drafts.log_event(pod, d, "Updated the research: " + ", ".join(queued))
    parts = []
    if queued:
        parts.append(f"Updating {d.name}: {', '.join(queued)}, one after another. Each lands in the Drafts tray")
    else:
        parts.append(f"Nothing to update on {d.name}")
    if skipped:
        parts.append(f"no new files for {', '.join(skipped)}")
    if waits:
        parts.append(f"Later: {'; '.join(waits)}")
    return {"ok": bool(queued), "message": ". ".join(parts) + "."}


def landing(agent: str, ticker: str) -> str:
    """Where an agent's answer shows up, in words: '{T}'s Drafts tray (Risks and bear case)'."""
    if agent == "A16":
        return "the review queue (valuation proposals) and {}'s Valuation section".format(ticker)
    files = [f for f, a in drafts.OUTPUT_AGENT.items() if a == agent]
    sec = drafts.SECTION[drafts.section_for(files[0])]["title"] if files else ""
    return f"{ticker}'s Drafts tray" + (f" ({sec})" if sec else "")


def cost_hint(pod: Path, agent: str) -> str:
    """'Uses about 6% of a typical day's Pro allowance' is unknowable from here; what we know is the API-price
    estimate of past runs, so say that plainly."""
    t = usage.typical(pod, agent)
    if not t:
        return "No past runs to estimate its cost from yet"
    return (f"Its last runs used about ${t['cost_usd']:.2f} of API-priced work each (on Pro this comes out of your "
            "weekly limit, not your wallet)")


def rough_time(pod: Path, agent: str) -> str:
    """How long this agent usually takes, from its past runs on this Mac (median), else a plain default."""
    secs = []
    runs = pod / "runs"
    for d in (sorted(runs.glob(f"*_{agent}_*"), reverse=True)[:12] if runs.exists() else []):
        try:
            r = json.loads((d / "run.json").read_text(encoding="utf-8"))
            a, b = dt.datetime.fromisoformat(r["started"]), dt.datetime.fromisoformat(r["ended"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if r.get("status") == "finished" and b > a:
            secs.append((b - a).total_seconds())
    if not secs:
        return "Usually a few minutes"
    secs.sort()
    m = max(1, round(secs[len(secs) // 2] / 60))
    return f"About {m} minute{'s' if m != 1 else ''}, from its last {len(secs)} run{'s' if len(secs) != 1 else ''} here"


def preview_sources(d: Path, limit: int = 6) -> list[dict]:
    """The newest dated files the agent can draw on (its bundle is built from these), for the confirm card."""
    out = []
    raw = d / "raw"
    for day in (sorted((x for x in raw.glob("20*") if x.is_dir()), reverse=True) if raw.exists() else []):
        for f in sorted(day.iterdir()):
            if f.is_file():
                label = dashboard._compact_src_label(f"{day.name}/{f.name}")
                out.append({"date": dt.date.fromisoformat(day.name).strftime("%-d %b"), "label": label})
            if len(out) >= limit:
                return out
    return out


def ask_preview(pod: Path, ticker: str, text: str, agent: str = "") -> dict:
    """The confirm card before a run: which helper will do it and why, what it can read, and roughly how long.
    Nothing is queued here; Start does that."""
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    text = (text or "").strip()
    agent = (agent or "").upper()
    if agent:
        if agent not in drafts.AGENT_NAME:
            return {"ok": False, "message": "Pick one of the listed helpers."}
        why = "You picked it"
    else:
        if not text:
            return {"ok": False, "message": "Type what you want first."}
        agent, why = drafts.route(text, d)
        why = why[:1].upper() + why[1:]
    chain, wait = plan_chain(pod, d, agent)
    ok = chain is not None
    blocked = "" if ok else f"It can't start on {d.name} yet: {wait}."
    if ok and len(chain) > 1:
        why += ". It runs the " + " and the ".join(drafts.AGENT_NAME.get(a, a).lower() for a in chain[:-1]) + " first"
    if ok and not agent_runner.claude_bin():
        blocked = "Claude Code isn't installed or isn't on PATH, so it can't start."
    return {"ok": True, "agent": agent, "who": drafts.AGENT_NAME[agent], "why": why, "time": rough_time(pod, agent),
            "cost": cost_hint(pod, agent), "lands": f"The answer lands in {landing(agent, d.name)}",
            "sources": preview_sources(d), "blocked": blocked}


def draft_action(pod: Path, action: str, ticker: str, file: str, section: str = "", text: str | None = None) -> dict:
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    try:
        if action == "get":
            p = drafts._agent_file(d, file)
            sec = drafts.section_for(file)
            return {"ok": True, "text": p.read_text(encoding="utf-8", errors="replace"),
                    "title": f"{drafts.SECTION[sec]['title']} ({drafts.AGENT_NAME[drafts.OUTPUT_AGENT[file]]})",
                    "section_title": drafts.SECTION[sec]["title"]}
        if action == "compare":
            p = drafts._agent_file(d, file)
            sec = section if section in drafts.APPROVABLE else drafts.section_for(file)
            new = p.read_text(encoding="utf-8", errors="replace")
            cur = drafts.approved(d, sec)
            left, right = drafts.side_by_side(cur["text"] if cur else "", new)
            k = drafts.changed_numbers(cur["text"] if cur else "", new)
            summary = (("First draft for this section." if not cur else
                        f"{k} number{'s' if k != 1 else ''} in the draft {'are' if k != 1 else 'is'} not in the report now.")
                       + " Hover a source chip to see the full file name.")
            return {"ok": True, "left": left, "right": right, "summary": summary,
                    "who": drafts.AGENT_NAME[drafts.OUTPUT_AGENT[file]], "section_title": drafts.SECTION[sec]["title"]}
        if action == "changes":
            p = drafts._agent_file(d, file)
            hist = drafts.history(d, file)
            if not hist:
                return {"ok": False, "message": "No earlier version of this draft."}
            pick = hist[0]
            if section and section.isdigit() and int(section) < len(hist):
                pick = hist[int(section)]
            new = p.read_text(encoding="utf-8", errors="replace")
            old = pick.read_text(encoding="utf-8", errors="replace")
            left, right = drafts.side_by_side(old, new)
            k = drafts.changed_numbers(old, new)
            return {"ok": True, "left": left, "right": right, "older": drafts.history_when(pick),
                    "versions": [drafts.history_when(h) for h in hist],
                    "summary": f"{k} number{'s' if k != 1 else ''} in the new draft {'are' if k != 1 else 'is'} not in "
                               f"the earlier one. A number that changed between runs deserves a check against the filing.",
                    "who": drafts.AGENT_NAME[drafts.OUTPUT_AGENT[file]]}
        if action == "approve":
            return drafts.approve(pod, d, file, section, text)
        if action == "dismiss":
            return drafts.dismiss(pod, d, file)
        if action == "feedback":
            drafts._agent_file(d, file)
            if not (text or "").strip():
                return {"ok": False, "message": "Write your feedback first."}
            return ask(pod, d.name, drafts.feedback_request(file, text), drafts.OUTPUT_AGENT[file])
    except drafts.Refused as ex:
        return {"ok": False, "message": str(ex)[:1].upper() + str(ex)[1:] + "."}
    return {"ok": False, "message": "unknown draft action"}


def idea_decide(pod: Path, date: str, ticker: str, status: str) -> dict:
    t = (ticker or "").upper()
    if not TICKER_RE.match(t):
        return {"ok": False, "message": "Unknown ticker."}
    r = ideas.decide(pod, date, t, status)
    if r["ok"] and status == "look":
        if not (pod / "names" / t).is_dir():
            made = create_name(pod, t)
            if not made.get("ok"):
                return made
        d = pod / "names" / t
        drafts.log_event(pod, d, f"Started from the idea finder's pitch of {date} (Look closer)")
        r["message"] = f"{t}: company page ready. Ask for a starter fact base there, or drop in filings."
    return r


THEME_TOPIC_MAX = 600


def write_theme(pod: Path, topic: str, mode: str = "", update: str = "") -> dict:
    """Queue the theme writer (A17) on Zain's topic, or on one it picks from his themes, maps and radar.
    mode 'thought' = a thought experiment; update = the file name of an earlier piece to bring up to date."""
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed, so the theme writer can't run."}
    topic = re.sub(r"\s+", " ", topic or "").strip()[:THEME_TOPIC_MAX]
    if update:
        p = theme_pieces.resolve(pod, update)
        if p is None:
            return {"ok": False, "message": "That theme piece isn't on file."}
        topic = (f"Update: desk/ideas/themes/{p.name}. Say what changed since {p.stem[:10]}, whether the theme is "
                 "now early, crowded or late, and how the basket has done.")
    elif mode == "thought":
        topic = "Thought experiment: " + (topic or "pick the scenario from my themes and maps that would hurt the "
                                                    "book most if it came true")
    job = {"kind": "agent", "agent": "A17", "ticker": "", "force": True}
    if topic:
        job["request"] = topic
    ahead = queue_for(pod).add(job)
    if ahead < 0:
        return {"ok": False, "message": "The theme writer is already working."}
    return {"ok": True, "message": "The theme writer is on it" + (f" ({ahead} job(s) ahead)" if ahead else "")
            + ". The piece appears under Theme pieces when done."}


def finish_offense(pod: Path, ticker: str, rid: str) -> dict:
    """Finish this run: queue only the parts of a cut-off offensive run that are missing."""
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    rd = offense.run_dir_of(pod, d.name, rid)
    if rd is None:
        return {"ok": False, "message": "That run isn't on file."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    pr = offense.progress(rd)
    if not pr["can_finish"]:
        return {"ok": False, "message": "That run is still working." if pr["word"] == "working"
                else "Nothing to finish: every part of that run is done."}
    ahead = queue_for(pod).add({"kind": "offense_finish", "ticker": d.name, "id": rid})
    if ahead < 0:
        return {"ok": False, "message": "Finishing that run is already queued."}
    drafts.log_event(pod, d, f"Finishing the offensive research run ({', '.join(pr['missing'])})")
    time.sleep(0.2)
    where = "starting now" if ahead == 0 else f"{ahead} job(s) ahead of it"
    return {"ok": True, "message": f"Finishing the run on {d.name} ({where}). Only these parts are done: "
            f"{', '.join(pr['missing'])}. Progress shows in Tasks."}


def start_offense(pod: Path, ticker: str, thesis: str, stance: str = "thesis", n="") -> dict:
    """The company page's Offensive research card: queue one whole-team run on Zain's thesis."""
    d = name_dir_of(pod, ticker)
    if d is None:
        return {"ok": False, "message": "Unknown company."}
    thesis = (thesis or "").strip()[:offense.MAX_THESIS]
    if len(thesis) < 20:
        return {"ok": False, "message": "Write the thesis to attack first (a few sentences)."}
    if stance not in offense.STANCES:
        return {"ok": False, "message": "Pick a stance."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    try:
        k = max(offense.MIN_SPECIALISTS, min(offense.MAX_SPECIALISTS, int(n or offense.DEFAULT_SPECIALISTS)))
    except (TypeError, ValueError):
        k = offense.DEFAULT_SPECIALISTS
    ahead = queue_for(pod).add({"kind": "offense", "ticker": d.name, "thesis": thesis, "stance": stance,
                                "specialists": k})
    if ahead < 0:
        return {"ok": False, "message": "That run is already queued."}
    drafts.log_event(pod, d, f"Started the offensive research team ({offense.STANCE_LABEL[stance]}, {k} specialists)")
    time.sleep(0.2)
    where = "starting now" if ahead == 0 else f"{ahead} job(s) ahead of it"
    return {"ok": True, "message": f"The research team is on {d.name} ({where}): lead analyst, {k} specialists, short "
            "seller, then the editor. It takes a few hours; progress shows in the card and in Tasks."}


def find_ideas(pod: Path) -> dict:
    """Free screens now, then the pitch writer on the best 1 to 3 (queued like any agent run)."""
    p, n = ideas.save_candidates(pod, dt.date.today())
    if not n:
        return {"ok": True, "message": "Screens done: nothing stood out today, so the pitch writer wasn't started."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": f"Screens done ({n} candidates in {p.name}), but Claude Code isn't installed, "
                "so no pitches."}
    ideas.sync_log(pod)
    job = {"kind": "agent", "agent": "A11", "ticker": "", "force": True}
    if any(x.stem == dt.date.today().isoformat() for x in ideas.pitch_files(pod)):
        job["request"] = "You already pitched today: pick different candidates from the ones in today's idea log."
    ahead = queue_for(pod).add(job)
    if ahead < 0:
        return {"ok": False, "message": "The pitch writer is already working."}
    return {"ok": True, "message": f"Screens found {n} candidate(s). The pitch writer is picking the best 1 to 3"
            f"{' (' + str(ahead) + ' job(s) ahead)' if ahead else ''}; they appear here when done."}


def doc_ask(pod: Path, doc: str, text: str) -> dict:
    """A document's prompt bar: the document helper writes a draft in desk/doc_drafts/, never in the document."""
    if doc not in documents.DOC_BY_PATH:
        return {"ok": False, "message": "Unknown document."}
    text = (text or "").strip()
    if not text:
        return {"ok": False, "message": "Type what you want first."}
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    job = {"kind": "agent", "agent": "A12", "ticker": "", "request": documents.request_text(doc, text)[:agent_runner.MAX_REQUEST]}
    ahead = queue_for(pod).add(job)
    if ahead < 0:
        return {"ok": False, "message": "The document helper is already on it."}
    return {"ok": True, "message": "Sent to the document helper" + (f" ({ahead} job(s) ahead)" if ahead else "")
            + ". Its draft appears above your document; nothing changes in the document until you use it and save."}


def start_all(pod: Path, ticker: str = "") -> dict:
    if not agent_runner.claude_bin():
        return {"ok": False, "message": "Claude Code isn't installed or isn't on PATH."}
    names = [ticker.upper()] if ticker else sorted(p.name for p in (pod / "names").glob("*") if p.is_dir())
    queued = []
    for t in names:
        if not TICKER_RE.match(t) or not (pod / "names" / t).is_dir():
            continue
        steps = pod_steps.walk(pod / "names" / t, pod)
        if any(s.num <= 8 and s.state == "ready" and s.agents for s in steps):
            queue_for(pod).add({"kind": "auto", "ticker": t})
            queued.append(t)
    if not queued:
        return {"ok": False, "message": "Nothing can run: every name is waiting on you, blocked or done."}
    return {"ok": True, "message": f"Queued: {', '.join(queued)}. Each stops at the first step that is yours."}


# ---------- server ----------

class Handler(BaseHTTPRequestHandler):
    pod: Path = POD

    def log_message(self, fmt, *args):  # keep Terminal quiet
        pass

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, code: int, body: str | bytes, ctype: str = "text/html; charset=utf-8", cache: bool = False) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj: dict, code: int = 200, links: bool = True) -> None:
        # Source tags in any HTML we send become links on the words they back (tools/source_links.py)
        self._send(code, json.dumps(source_links.linkify_json(obj) if links else obj), "application/json")

    def do_GET(self):
        if not self._local():
            return self._send(403, "local only")
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/":
                return self._send(200, cached_page(self.pod))
            if path == "/api/main":
                return self._send(200, cached_page(self.pod, main_only=True))
            if path == "/api/stamp":
                cur, pending = queue_for(self.pod).snapshot()
                return self._json({"stamp": stamp(self.pod) + f"-{len(pending)}-{bool(cur)}"})
            if path.startswith("/assets/vendor/"):
                got = look.vendor_file(self.pod, path.rsplit("/", 1)[1])
                if got:
                    return self._send(200, got[0], got[1], cache=True)
            if path.startswith("/assets/brand/"):
                name = path.rsplit("/", 1)[1]
                f = self.pod / "assets" / "brand" / name
                if name in ASSETS and f.is_file():
                    return self._send(200, f.read_bytes(), ASSETS[name], cache=True)
        except Exception as ex:
            import traceback
            try:   # keep the details for a fix; the page tries again by itself (most are a refresh mid-write)
                with open(self.pod / "runs" / "app_errors.log", "a", encoding="utf-8") as f_:
                    f_.write(f"== {dt.datetime.now():%Y-%m-%d %H:%M:%S} {path}\n{traceback.format_exc()}\n")
            except OSError:
                pass
            return self._send(500, "<meta http-equiv='refresh' content='4'><pre>The app hit a problem reading the pod: "
                              f"{e(repr(ex))}\nTrying again in a few seconds. Details: runs/app_errors.log</pre>")
        return self._send(404, "not found")

    def do_POST(self):
        # Only this page may call these: a custom header can't be sent cross-site without a preflight we never answer.
        if not self._local() or self.headers.get("X-Pod") != "1":
            return self._send(403, "local only")
        url = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_UPLOAD:
            return self._json({"ok": False, "message": "file too big (200 MB max)"}, 413)
        body = self.rfile.read(n) if n else b""
        try:
            if url.path == "/api/upload":
                q = urllib.parse.parse_qs(url.query)
                return self._json(do_upload(self.pod, q.get("filename", [""])[0], body, q.get("ticker", [""])[0]))
            args = json.loads(body or b"{}")
            s = lambda k: str(args.get(k, ""))  # noqa: E731
            if url.path == "/api/run":
                return self._json(start_run(self.pod, s("agent"), s("ticker"), args.get("force") is True))
            if url.path == "/api/run-all":
                return self._json(start_all(self.pod, s("ticker")))
            if url.path == "/api/queue/clear":
                return self._json({"ok": True, "message": f"Removed {queue_for(self.pod).clear()} waiting job(s). "
                                   "A run already going finishes."})
            if url.path == "/api/file":
                try:
                    return self._json(editor.load(self.pod, s("path")), links=False)
                except editor.Refused as ex:
                    return self._json({"ok": False, "message": str(ex)})
            if url.path == "/api/save":
                return self._json(editor.save(self.pod, s("path"), str(args.get("text", "")), s("version")))
            if url.path.startswith("/api/chat/"):
                return self._json(chat_api(self.pod, url.path.rsplit("/", 1)[1], args))
            if url.path == "/api/open":
                return self._json(open_path(self.pod, s("path")))
            if url.path == "/api/journal":
                return self._json(save_journal(self.pod, args))
            if url.path == "/api/drill":
                return self._json(answer_drill(self.pod, s("id"), s("pct")))
            if url.path == "/api/seen":
                t = s("ticker").upper()
                if not TICKER_RE.match(t) or not (self.pod / "names" / t).is_dir():
                    return self._json({"ok": False, "message": "unknown name"})
                review.mark_seen(self.pod, t)
                return self._json({"ok": True, "message": ""})
            if url.path == "/api/refresh":
                if not alpaca_keys.have(alpaca_keys.load(self.pod)):
                    return self._json({"ok": False, "message": "Alpaca isn't linked yet: run ./pod setup alpaca in Terminal."})
                started = refresher_for(self.pod).run_now()
                return self._json({"ok": True, "message": "Pulling prices from Alpaca…" if started else "Already refreshing."})
            if url.path == "/api/weekly":
                p = review.save_weekly(self.pod)
                return self._json({"ok": True, "message": f"Weekly review saved: desk/weekly/{p.name}"})
            if url.path == "/api/legacy":
                t = s("ticker").upper()
                if not TICKER_RE.match(t):
                    return self._json({"ok": False, "message": "Unknown ticker."})
                on = args.get("on") is True
                pos.set_legacy(self.pod, t, on)
                return self._json({"ok": True, "message": f"{t} marked as opened before the pod: its first read becomes a "
                                   "retro write-up." if on else f"{t} is no longer marked pre-system."})
            if url.path == "/api/scorecard":
                page_, image = scorecard.save(self.pod, dt.date.today())
                rel = page_.relative_to(self.pod).as_posix()
                opened = open_path(self.pod, "data/scorecard/")   # the folder, in Finder: double-click to view
                return self._json({"ok": True, "message": f"Saved {rel}" + (f" and {image.name}" if image else
                                   " (install matplotlib for a PNG)") + (". Opened the folder." if opened.get("ok") else ".")
                                   + " Read it before you post it."})
            if url.path == "/api/xthread":
                t = s("ticker").upper()
                if not TICKER_RE.match(t) or not (self.pod / "names" / t).is_dir():
                    return self._json({"ok": False, "message": "Unknown ticker."})
                try:
                    out = xthread.build(self.pod / "names" / t, self.pod, dt.date.today())
                except xthread.NotReady as ex:
                    return self._json({"ok": False, "message": f"Not yet: {ex}"})
                rel = out.relative_to(self.pod).as_posix() + "/"
                open_path(self.pod, rel)
                return self._json({"ok": True, "message": f"Saved {rel}thread.md with empty slots for your words, "
                                   "tagged numbers and the charts. Read publish_check.md before you post."})
            if url.path == "/api/primer":
                try:
                    out = primer.build(self.pod, int(args.get("layer") or 0), dt.date.today())
                except primer.NoLayer as ex:
                    return self._json({"ok": False, "message": str(ex)})
                rel = out.relative_to(self.pod).as_posix()
                open_path(self.pod, rel)
                return self._json({"ok": True, "message": f"Saved {rel}: numbers, links and read-throughs for the layer. "
                                   "The write-up is yours."})
            if url.path == "/api/alert":
                return self._json(alert_action(self.pod, s("action"), s("ticker"), s("kind")))
            if url.path == "/api/ask":
                return self._json(ask(self.pod, s("ticker"), s("text"), s("agent")))
            if url.path == "/api/tasks/list":
                cur, pend = queue_for(self.pod).snapshot()
                return self._json(tasks.api_list(self.pod, cur, pend))
            if url.path == "/api/tasks/act":
                return self._json(tasks.act(self.pod, s("id"), s("action")))
            if url.path == "/api/standing/save":
                return self._json(standing_requests.save_request(self.pod, args))
            if url.path == "/api/standing/on":
                return self._json(standing_requests.set_on(self.pod, s("id"), args.get("on") is True))
            if url.path == "/api/standing/delete":
                return self._json(standing_requests.delete(self.pod, s("id")))
            if url.path == "/api/across":
                if s("action") == "chatmsg":
                    txt = across.chat_message(self.pod, s("id"))
                    return self._json({"ok": bool(txt), "text": txt, "message": "" if txt else "That answer is gone."})
                return self._json(across.api(self.pod, s("action"), args))
            if url.path == "/api/dock/feed":
                return self._json(dock_feed(self.pod, args))
            if url.path == "/api/source":
                return self._json(source_view.view(self.pod, s("ticker"), s("ref"), s("near")[:600]), links=False)
            if url.path == "/api/offense/start":
                return self._json(start_offense(self.pod, s("ticker"), s("thesis"), s("stance") or "thesis",
                                                s("specialists")))
            if url.path == "/api/offense/finish":
                return self._json(finish_offense(self.pod, s("ticker"), s("id")))
            if url.path == "/api/offense/view":
                t = s("ticker").upper()
                if not name_dir_of(self.pod, t):
                    return self._json({"ok": False, "message": "Unknown company."})
                return self._json(offense.view(self.pod, t, s("id"), s("file")), links=False)
            if url.path == "/api/update-research":
                return self._json(update_research(self.pod, s("ticker")))
            if url.path == "/api/ask/preview":
                return self._json(ask_preview(self.pod, s("ticker"), s("text"), s("agent")))
            if url.path == "/api/draft":
                return self._json(draft_action(self.pod, s("action"), s("ticker"), s("file"), s("section"),
                                               args.get("text") if isinstance(args.get("text"), str) else None))
            if url.path == "/api/label":
                d = name_dir_of(self.pod, s("ticker"))
                if d is None:
                    return self._json({"ok": False, "message": "Unknown company."})
                try:
                    return self._json(drafts.set_label(self.pod, d, s("label")))
                except drafts.Refused as ex:
                    return self._json({"ok": False, "message": str(ex)})
            if url.path == "/api/setup/contact":
                return self._json(first_run.save_contact(self.pod, s("name"), s("email")))
            if url.path == "/api/articles":
                return self._json(articles.api(self.pod, s("action"), s("text"), s("title"), s("url"), s("path")))
            if url.path == "/api/ask/route":
                return self._json(ask_box.api_route(s("mode"), s("ticker")))
            if url.path == "/api/calls/new":
                return self._json(calls_page.new_call(self.pod))
            if url.path == "/api/links":
                return self._json(connections.api_links(self.pod, s("node")))
            if url.path == "/api/review/list":
                return self._json(review_queue.api_list(self.pod))
            if url.path == "/api/chart":
                return self._json(chart_finder.record(self.pod, s("kind"), s("key"), s("action")))
            if url.path == "/api/setup/hide-first-run":
                return self._json(first_run.hide(self.pod))
            if url.path == "/api/theme/starter":
                return self._json(themes.add_starter(self.pod))
            if url.path == "/api/proposal":
                return self._json(valuation_proposals.api(self.pod, {k: s(k) for k in ("ticker", "id", "action", "value")}))
            if url.path == "/api/model/starter":
                return self._json(unit_econ.add_starter(self.pod))
            if url.path == "/api/evidence/starter":
                return self._json(evidence.add_starters(self.pod))
            if url.path == "/api/basket":
                return self._json(baskets.set_basket(self.pod, s("ticker"), s("basket")))
            if url.path == "/api/desk/dismiss":
                return self._json(morning.dismiss(self.pod, s("key")))
            if url.path == "/api/idea":
                return self._json(idea_decide(self.pod, s("date"), s("ticker"), s("status")))
            if url.path == "/api/ideas/brief":
                return self._json(ideas.save_brief(self.pod, s("text")))
            if url.path == "/api/ideas/screen":
                p_, n_ = ideas.save_candidates(self.pod, dt.date.today())
                return self._json({"ok": True, "message": f"Screens done: {n_} candidate(s). Saved {p_.name}."})
            if url.path == "/api/ideas/find":
                return self._json(find_ideas(self.pod))
            if url.path == "/api/ideas/theme":
                return self._json(write_theme(self.pod, s("topic"), s("mode"), s("update")))
            if url.path == "/api/ideas/theme-act":
                return self._json(theme_pieces.decide(self.pod, s("file"), s("status")))
            if url.path == "/api/doc/ask":
                return self._json(doc_ask(self.pod, s("doc"), s("text")))
            if url.path == "/api/doc/draft":
                if s("action") == "aside":
                    return self._json(documents.set_aside(self.pod, s("file")))
                if s("action") == "body":
                    t_ = documents.draft_body(self.pod, s("file"))
                    return self._json({"ok": bool(t_), "text": t_, "message": "" if t_ else "That draft is gone."})
                return self._json({"ok": False, "message": "unknown action"})
            if url.path == "/api/new-name":
                return self._json(create_name(self.pod, s("ticker"), s("sector"), s("company")))
            if url.path == "/api/estimates/get":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.load_estimates(d) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/estimates/save":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.save_estimates(self.pod, d, args.get("rows") or []) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/rules/get":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.load_rules(self.pod, d) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/rules/save":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.save_rules(self.pod, d, args.get("status") or {}, args.get("rules") or []) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/bear/rebut":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.save_bear_rebuttal(self.pod, d, s("persona"), s("rebuttal")) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/reverse-dcf":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.run_reverse_dcf(self.pod, d, args, save=(args.get("save") is True)) if d else {"ok": False, "message": "Unknown company."})
            if url.path == "/api/calls/add":
                return self._json(structured_forms.add_call(self.pod, args))
            if url.path == "/api/calls/close":
                return self._json(structured_forms.close_call(self.pod, s("call_id"), s("outcome"), s("close_date"), s("process"), s("lesson")))
            if url.path == "/api/earnings-card/save":
                d = name_dir_of(self.pod, s("ticker"))
                return self._json(structured_forms.save_earnings_card(self.pod, d, s("quarter"), args.get("meta") or {}, args.get("lines") or []) if d else {"ok": False, "message": "Unknown company."})
        except Exception as ex:
            return self._json({"ok": False, "message": f"{ex.__class__.__name__}: {ex}"}, 500)
        return self._send(404, "not found")


def alert_action(pod: Path, action: str, ticker: str, kind: str) -> dict:
    t, k = ticker.upper().strip(), kind.upper().strip()
    if not TICKER_RE.match(t) or not re.fullmatch(r"[A-Z0-9 /&()+\-]{2,40}", k):
        return {"ok": False, "message": "Unknown alert."}
    if action == "ack":
        alert_acks.ack(pod, t, k)
        return {"ok": True, "message": f"{t} {k} acknowledged: hidden while it keeps firing. It comes back if it stops and fires again."}
    if action == "snooze":
        e_ = alert_acks.snooze(pod, t, k)
        return {"ok": True, "message": f"{t} {k} snoozed until {e_['until']}."}
    if action == "undo":
        alert_acks.undo(pod, t, k)
        return {"ok": True, "message": f"{t} {k} is back on the list."}
    return {"ok": False, "message": "Unknown action."}


def save_journal(pod: Path, args: dict) -> dict:
    t = str(args.get("ticker", "")).upper()
    if not TICKER_RE.match(t) or not (pod / "names" / t).is_dir():
        return {"ok": False, "message": "Unknown name."}
    try:
        conf = float(str(args.get("confidence", "")).strip().rstrip("%"))
    except ValueError:
        return {"ok": False, "message": "Confidence must be a number from 0 to 100."}
    pm = args.get("premortem") or []
    pm = [str(x) for x in pm] if isinstance(pm, list) else []
    try:
        journal.add(pod / "names" / t, str(args.get("decision", "")), conf, str(args.get("why", "")),
                    str(args.get("mood", "")), pm, str(args.get("call_id", "")))
    except ValueError as ex:
        return {"ok": False, "message": f"Not saved: {ex}."}
    return {"ok": True, "message": f"Saved to names/{t}/notes/journal.md"}


def answer_drill(pod: Path, qid: str, pct: str) -> dict:
    try:
        v = float(pct.strip().rstrip("%"))
    except ValueError:
        return {"ok": False, "message": "Type a probability from 0 to 100."}
    try:
        r = drills.answer(pod, qid, v)
    except ValueError as ex:
        return {"ok": False, "message": str(ex).capitalize() + "."}
    avg = f" Your running average: {r['avg_brier']:.3f}." if r["avg_brier"] is not None else ""
    return {"ok": True, "message": f"Answer: {'YES' if r['outcome'] else 'NO'}. You said {v:g}%, which scores "
            f"{r['brier']:.3f} (Brier accuracy score: 0 is perfect, 0.25 is always saying 50%).{avg}"}


def make_server(pod: Path, port: int) -> ThreadingHTTPServer:
    handler = type("PodHandler", (Handler,), {"pod": pod})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def serve(pod: Path = POD, port: int = 8765, open_browser: bool = True) -> int:
    for sub in ("inbox", "runs", "inbox/bloomberg", "inbox/capiq"):   # the two drop folders for exports
        (pod / sub).mkdir(exist_ok=True)
    stale = pod / "runs" / ".running"
    if stale.exists():
        stale.unlink()   # a run can't survive the app restarting
    for r in agent_runner.list_runs(pod):
        if r.get("status") == "running":
            r["status"], r["message"] = "failed", "the app was closed while this ran"
            agent_runner._save(pod / "runs" / r["id"], r)
    try:
        srv = make_server(pod, port)
    except OSError:
        print(f"Port {port} is busy: the app may already be running. Opening http://127.0.0.1:{port}")
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return 1
    url = f"http://127.0.0.1:{port}"
    print(f"Telesto Research is running at {url}  (this Mac only).\nLeave this window open while you use it; "
          "close it or press Ctrl+C to stop.")
    if alpaca_keys.have(alpaca_keys.load(pod)):
        print("Pulling prices from Alpaca in the background (read-only); again every 15 minutes while this is open.")
        refresher_for(pod).loop()
    standing_loop(pod)
    daily_run.loop(pod)   # new filings, SEC numbers and free data once a day, from 6 AM, no tokens
    threading.Thread(target=check_standing, args=(pod,), daemon=True).start()
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        srv.server_close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args(argv)
    return serve(Path(a.pod), a.port, not a.no_open)


if __name__ == "__main__":
    sys.exit(main())
