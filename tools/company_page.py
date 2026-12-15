"""The Companies tab: one research report per name, the fund's view. No AI, no trading.

Each page reads top to bottom like an institutional research memo:
    Where we stand   status, label, position, P/L from entry, alert, linked call, one next step
    Section rail     sticky jump bar with filled / draft / empty status
    Report sections  Thesis, What the street thinks (+ Consensus vs You + Base rates), Why we differ,
                     Facts (+ metrics.csv), Valuation (+ interactive Reverse DCF), Limits to growth,
                     Management track record, Sentiment and positioning, Signals and read-throughs,
                     Risks and bear case (structured cards + inline rebuttals), How to express it,
                     Signposts and exit rules (+ structured rule builder), Earnings playbook, Log
    Side column      "Ask for something" (prompt box), the Drafts tray
The A-codes of the agents never show: agents just fill sections, as drafts Zain approves.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comps  # noqa: E402
import credit  # noqa: E402
import dashboard  # noqa: E402
import drafts  # noqa: E402
import earnings  # noqa: E402
import limits  # noqa: E402
import models  # noqa: E402
import moves  # noqa: E402
import pie  # noqa: E402
import read_throughs  # noqa: E402
import review  # noqa: E402
import structured_forms as sf  # noqa: E402
import theme  # noqa: E402
import thesis_lights  # noqa: E402
import valuation  # noqa: E402

e = html.escape

CSS = """
.co-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:10px;margin-bottom:12px}
.co-head .lbl,.co .lbl{font-size:11px;letter-spacing:.01em;color:var(--muted);font-weight:600}
.co-head h1{font-size:36px;margin:2px 0 0;letter-spacing:-.01em}
.stand{border:1px solid rgba(181,53,68,.65);border-radius:12px;background:linear-gradient(135deg,var(--card) 0%,#1E1639 100%);padding:14px 18px;margin-bottom:12px}
.stand .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px 18px;margin-top:8px}
.stand .k{font-size:11px;letter-spacing:.01em;color:var(--muted)}.stand .v{font:600 20px/1.3 var(--serif)}
.secnav{position:sticky;top:62px;z-index:2;display:flex;flex-wrap:wrap;gap:4px;background:var(--bg);
border:1px solid var(--line);border-radius:10px;padding:6px 8px;margin-bottom:14px}
.secnav a{font-size:11.5px;color:var(--ink2);text-decoration:none;padding:4px 8px;border-radius:6px;display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.secnav a:hover{background:var(--card2);color:var(--ink)}
.secnav i.dot{width:6px;height:6px;border-radius:9px;background:var(--line);display:inline-block}
.secnav a.has i.dot{background:var(--good)}.secnav a.wait i.dot{background:var(--warn)}
.co{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}
.co .main{flex:999 1 600px;min-width:0;display:flex;flex-direction:column;gap:12px}
.co .side{flex:1 1 330px;display:flex;flex-direction:column;gap:12px;position:sticky;top:114px}
@media(max-width:1050px){.co .side{position:static}}
.sec .body h1,.sec .body h2,.sec .md h1,.sec .md h2{font-size:17px;margin:14px 0 5px}.sec .body h3,.sec .md h3{font-size:15px}
.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;scroll-margin-top:112px}
.sec .top{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap;padding-bottom:6px}
.sec h3{font:500 20px/1.3 var(--serif);margin:0}.by{font-size:12px;color:var(--muted)}
.sec .body{margin-top:10px;line-height:1.6}
.sec .body p{margin:8px 0}
.empty{display:flex;flex-wrap:wrap;gap:10px;justify-content:space-between;align-items:center;border:1px dashed var(--line);
border-radius:10px;padding:10px 12px;margin-top:10px;color:var(--muted)}
.draft{border-top:1px solid var(--line);padding-top:10px;margin-top:10px}.draft:first-of-type{border-top:0;margin-top:0;padding-top:0}
.draft .snip{font-size:13px;color:var(--ink2);margin:4px 0}
.draft details{margin:4px 0}.draft details .md{max-height:420px;overflow:auto;background:var(--card2);border-radius:8px;padding:8px 10px}
.next{background:var(--card2);border-radius:10px;padding:8px 10px;margin-top:8px}
.askbox{display:flex;flex-direction:column;gap:6px}.askbox textarea{min-height:64px}
.labelpick select{padding:3px 6px}
.subpanel{margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
.rdcf{background:var(--card2);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin-top:10px}
.rdcf-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin:8px 0}
.rdcf-grid label{display:block;font-size:11px;color:var(--muted);margin-bottom:2px}
.rdcf-grid input{width:100%;font:12.5px 'JetBrains Mono',ui-monospace,monospace;padding:5px 7px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
.formtable{width:100%;border-collapse:collapse;margin:8px 0}.formtable th,.formtable td{padding:5px 6px;border-bottom:1px solid var(--line)}
.formtable input,.formtable select{width:100%;font-size:12.5px;padding:5px 6px}
.bearcard{background:var(--card2);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.bearcard.rebutted{border-color:#BFDCCB}
.sens-hit{background:#EFEAF6;font-weight:700}
.rsec.todo{border-style:dashed}
"""

JS = r"""
function ask(t){ var b=document.getElementById('ask_'+t), w=document.getElementById('askwho_'+t);
  if(!b||!b.value.trim()){toast('Type what you want first.');return;}
  api('/api/ask',{ticker:t,text:b.value,agent:w?w.value:''}).then(function(j){ if(j.ok) b.value=''; after(j); }); }
function askPreview(t){ var b=document.getElementById('ask_'+t), w=document.getElementById('askwho_'+t), box=document.getElementById('askconfirm_'+t);
  if(!b||!box) return; if(!b.value.trim()&&!(w&&w.value)){toast('Type what you want first.');return;}
  api('/api/ask/preview',{ticker:t,text:b.value,agent:w?w.value:''}).then(function(j){
    if(!j.ok){ toast(j.message); return; }
    var chips=(j.sources||[]).map(function(s){return "<span class='srcchip'><b>"+esc(s.date)+"</b> "+esc(s.label)+"</span>";}).join('')||"<span class='small muted'>No dated files yet: it works from what the pod already holds.</span>";
    box.innerHTML="<div class='confirm'><div class='kick'>Ready to start</div><h4>"+esc(j.who)+"</h4>"+
      "<div class='why'>"+esc(j.why)+". "+esc(j.time)+".</div>"+
      "<div class='why small'>"+esc(j.lands||'')+(j.cost?'. '+esc(j.cost)+'.':'')+"</div><div class='srcchips'>"+chips+"</div>"+
      (j.blocked?"<div class='small warn'>"+esc(j.blocked)+"</div>":"")+
      "<button class='run' onclick=\"askGo('"+t+"','"+j.agent+"')\""+(j.blocked?' disabled':'')+">Start</button>"+
      "<button class='run ghost' onclick=\"document.getElementById('askconfirm_"+t+"').innerHTML=''\">Cancel</button></div>";
  }); }
function askGo(t,a){ var b=document.getElementById('ask_'+t), box=document.getElementById('askconfirm_'+t);
  api('/api/ask',{ticker:t,text:b?b.value:'',agent:a}).then(function(j){ if(j.ok){ if(b) b.value=''; if(box) box.innerHTML='';
    railTab(t,'drafts'); } after(j); }); }
function reviewDraft(t,f){ var s=document.getElementById('dsec_'+t+'_'+f.replace('.','_'));
  api('/api/draft',{action:'compare',ticker:t,file:f,section:s?s.value:''}).then(function(j){ if(!j.ok){toast(j.message);return;}
  DR={t:t,f:f};
  drawer("<div class='head'><h2>"+esc(j.section_title)+": review the draft</h2>"+
  "<button class='run' onclick=\"draftAct('"+t+"','"+f+"','approve');closeDrawerClean()\">Approve</button>"+
  "<button class='run ghost' onclick=\"editDraft('"+t+"','"+f+"')\">Edit it myself</button>"+
  "<button class='run ghost' onclick=\"feedbackDraft('"+t+"','"+f+"')\">Comment</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
  "<div class='help'>"+esc(j.who)+" · "+esc(j.summary)+"</div>"+
  "<div class='sbskey'><span><i style='background:#FBECEE'></i>Taken out</span><span><i style='background:#E9F4EE'></i>New</span>"+
  "<span><i style='background:#FFE9A8'></i>Changed words or numbers</span></div>"+
  "<div class='sbs'><div><div class='kick' style='margin-bottom:10px'>In the report now</div>"+j.left+"</div>"+
  "<div class='prop'><div class='kick' style='margin-bottom:10px'>Proposed by the agent</div>"+j.right+"</div></div>"); document.body.classList.add('drawer-wide'); }); }
function changesDraft(t,f){ api('/api/draft',{action:'changes',ticker:t,file:f}).then(function(j){ if(!j.ok){toast(j.message);return;}
  drawer("<div class='head'><h2>What changed since the last run</h2><button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
  "<div class='help'>"+esc(j.who)+" · "+esc(j.summary)+"</div>"+
  "<div class='sbskey'><span><i style='background:#FBECEE'></i>Gone</span><span><i style='background:#E9F4EE'></i>New</span>"+
  "<span><i style='background:#FFE9A8'></i>Changed words or numbers</span></div>"+
  "<div class='sbs'><div><div class='kick' style='margin-bottom:10px'>Earlier run · "+esc(j.older)+"</div>"+j.left+"</div>"+
  "<div class='prop'><div class='kick' style='margin-bottom:10px'>Latest run</div>"+j.right+"</div></div>"); document.body.classList.add('drawer-wide'); }); }
function addModel(inp,t){ var f=inp.files&&inp.files[0]; if(!f) return;
  var name=t+'_BBG_consensus_model_'+f.name.replace(/[^\w .\-]/g,'_');
  fetch('/api/upload?filename='+encodeURIComponent(name)+'&ticker='+encodeURIComponent(t),{method:'POST',headers:{'X-Pod':'1'},body:f})
   .then(function(r){return r.json()}).then(function(j){ toast(j.message); if(j.ok) refresh(true); }); inp.value=''; }
function updateResearch(t){ api('/api/update-research',{ticker:t}).then(function(j){ after(j); if(j.ok) railTab(t,'drafts'); }); }
function openPosition(t){ var tp=document.getElementById('pos-'+t); if(!tp) return;
  drawer("<div class='head'><h2>Rules and risk: "+esc(t)+"</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div>"+
  "<div class='help'>About the position, so it sits outside the research report. Only you write the rules.</div>"+tp.innerHTML);
  document.body.classList.add('drawer-wide'); }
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
  if(j.ok){DR=null; closeDrawerClean();} after(j); }); }
function feedbackDraft(t,f){ DR={t:t,f:f}; drawer("<div class='head'><h2>Send feedback</h2><button class='run' onclick='sendFeedback()'>Send</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>Say what to change. The agent revises its draft and it comes back here.</div>"+
  "<textarea class='say' id='fbtext' placeholder='e.g. the second fact has no page number; drop the guidance section'></textarea>"); }
function sendFeedback(){ if(!DR) return; var v=document.getElementById('fbtext').value; if(!v.trim()){toast('Write your feedback first.');return;}
  api('/api/draft',{action:'feedback',ticker:DR.t,file:DR.f,text:v}).then(function(j){ if(j.ok){DR=null; closeDrawerClean();} after(j); }); }
function setLabel(t,v){ api('/api/label',{ticker:t,label:v}).then(after); }
function talkIt(t){ openAsk('coach',t); }

/* ---------- Structured Bear Rebuttal ---------- */
var RB=null;
function rebutBear(t,persona,cur){
  RB={t:t,p:persona};
  drawer("<div class='head'><h2>Rebut bear: "+esc(persona)+"</h2><button class='run' onclick='saveRebuttal()'>Save rebuttal</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
    "<div class='help'>Your own counter-argument (at least 5 words). If you can't answer a bear point, turn it into a kill rule or pass on the idea.</div>"+
    "<textarea class='say' id='rbtext' style='min-height:140px' placeholder='Why the bear is wrong, or what evidence settles it...'>"+esc(cur||'')+"</textarea>");
  var el=document.getElementById('rbtext'); if(el) el.focus();
}
function saveRebuttal(){ if(!RB) return;
  api('/api/bear/rebut',{ticker:RB.t,persona:RB.p,rebuttal:document.getElementById('rbtext').value}).then(function(j){
    toast(j.message); if(j.ok){RB=null; closeDrawerClean(); refresh(true);} }); }

/* ---------- Structured Estimates Editor ---------- */
var EST=null;
function openEstimates(t){
  api('/api/estimates/get',{ticker:t}).then(function(j){
    if(!j.ok){toast(j.message);return;}
    EST={t:t,street:j.street||[]};
    var stRows=(j.street||[]).slice(0,12).map(function(s){
      return "<tr><td>"+esc(s.metric_key)+"</td><td>"+esc(s.period)+"</td><td class='mono'>"+esc(s.value)+"</td></tr>";
    }).join('');
    var stHtml=stRows?("<details style='margin-top:8px'><summary class='small muted'>Street consensus loaded ("+esc(j.street_source||'consensus')+")</summary>"+
      "<table><thead><tr><th>Metric</th><th>Period</th><th>Street</th></tr></thead><tbody>"+stRows+"</tbody></table></details>"):"<div class='small muted'>No Street consensus file loaded yet (consensus.csv or BBG EE / CIQ EST in raw/).</div>";
    drawer("<div class='head'><h2>"+esc(t)+" estimates (your numbers)</h2><button class='run' onclick='saveEstimates()'>Save estimates</button>"+
      "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
      "<div class='help'>Saves directly to <code>names/"+esc(t)+"/estimates.csv</code>. Match consensus metric names and periods (e.g. <code>revenue $m</code>, <code>FY2027</code>).</div>"+
      "<div style='flex:1;overflow:auto'><table class='formtable'><thead><tr><th>Metric</th><th>Period</th><th>Your value</th><th>Reasoning</th><th></th></tr></thead>"+
      "<tbody id='est_rows'></tbody></table>"+
      "<button class='run ghost' onclick='addEstRow()'>+ Add row</button>"+stHtml+"</div><div id='est_msg' class='small'></div>");
    (j.rows&&j.rows.length?j.rows:[{metric:'revenue $m',period:'FY2027',value:'',reasoning:''}]).forEach(addEstRow);
  });
}
function addEstRow(r){ r=r||{metric:'',period:'',value:'',reasoning:''};
  var tb=document.getElementById('est_rows'); if(!tb) return;
  var tr=document.createElement('tr');
  tr.innerHTML="<td><input class='txt' data-k='metric' value='"+esc(r.metric)+"' placeholder='revenue $m'></td>"+
    "<td><input class='txt' data-k='period' value='"+esc(r.period)+"' placeholder='FY2027'></td>"+
    "<td><input class='txt mono' data-k='value' value='"+esc(r.value)+"' placeholder='4900'></td>"+
    "<td><input class='txt' data-k='reasoning' value='"+esc(r.reasoning)+"' placeholder='Driver behind your gap'></td>"+
    "<td><button class='run ghost' onclick='this.closest(\"tr\").remove()'>×</button></td>";
  tb.appendChild(tr);
}
function saveEstimates(){ if(!EST) return;
  var rows=[].map.call(document.querySelectorAll('#est_rows tr'),function(tr){
    var o={}; tr.querySelectorAll('input').forEach(function(i){o[i.dataset.k]=i.value;}); return o;
  });
  api('/api/estimates/save',{ticker:EST.t,rows:rows}).then(function(j){
    var m=document.getElementById('est_msg'); if(m) m.textContent=j.message;
    toast(j.message); if(j.ok){ closeDrawerClean(); refresh(true); }
  });
}

/* ---------- Structured Rules & Status Builder ---------- */
var RUL=null;
function openRules(t){
  api('/api/rules/get',{ticker:t}).then(function(j){
    if(!j.ok){toast(j.message);return;}
    RUL={t:t,metrics:j.metrics||[]};
    var st=j.status||{};
    var statusOpts=['Radar','Watch','Long','Short','Avoid','Closed'].map(function(x){
      return "<option value='"+x+"'"+((st.Status||'Watch').toLowerCase()===x.toLowerCase()?' selected':'')+">"+x+"</option>";
    }).join('');
    var dirOpts=['','long','short'].map(function(x){
      return "<option value='"+x+"'"+((st.Direction||'').toLowerCase()===x?' selected':'')+">"+(x||'blank')+"</option>";
    }).join('');
    var styleOpts=['directional','pair'].map(function(x){
      return "<option value='"+x+"'"+((st.Style||'directional').toLowerCase()===x?' selected':'')+">"+x+"</option>";
    }).join('');
    var horOpts=['trade','investment'].map(function(x){
      return "<option value='"+x+"'"+((st.Horizon||'trade').toLowerCase()===x?' selected':'')+">"+x+"</option>";
    }).join('');
    var dlOpts=RUL.metrics.map(function(m){return "<option value='"+esc(m)+"'>";}).join('');
    drawer("<div class='head'><h2>"+esc(t)+" rules &amp; status</h2><button class='run' onclick='saveRules()'>Save rules</button>"+
      "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
      "<div class='help'>Saves directly to <code>names/"+esc(t)+"/rules_sheet.md</code>, keeping your risk lines intact. Every rule needs metric, comparison, value, and deadline.</div>"+
      "<div style='flex:1;overflow:auto'><datalist id='rul_metrics'>"+dlOpts+"</datalist>"+
      "<div class='rdcf-grid'>"+
      "<div><label>Status</label><select id='rs_Status'>"+statusOpts+"</select></div>"+
      "<div><label>Direction</label><select id='rs_Direction'>"+dirOpts+"</select></div>"+
      "<div><label>Style</label><select id='rs_Style'>"+styleOpts+"</select></div>"+
      "<div><label>Pair other leg</label><input id='rs_Pair_other_leg' value='"+esc(st['Pair other leg']||'')+"'></div>"+
      "<div><label>Entry date</label><input id='rs_Entry_date' placeholder='YYYY-MM-DD' value='"+esc(st['Entry date']||'')+"'></div>"+
      "<div><label>Entry price</label><input id='rs_Entry_price' value='"+esc(st['Entry price']||'')+"'></div>"+
      "<div><label>Position size (%)</label><input id='rs_Position_size' value='"+esc(st['Position size (% of book)']||'')+"'></div>"+
      "<div><label>Target price</label><input id='rs_Target_price' value='"+esc(st['Target price']||'')+"'></div>"+
      "<div><label>Horizon</label><select id='rs_Horizon'>"+horOpts+"</select></div>"+
      "<div><label>Timeframe (mo)</label><input id='rs_Timeframe' value='"+esc(st['Timeframe (months)']||'3')+"'></div>"+
      "<div><label>Main catalyst date</label><input id='rs_Main_catalyst_date' placeholder='YYYY-MM-DD' value='"+esc(st['Main catalyst date']||'')+"'></div>"+
      "<div><label>Linked call_id</label><input id='rs_Linked_call_id' value='"+esc(st['Linked call_id']||'')+"'></div>"+
      "</div><h3 style='margin:10px 0 4px'>Rules</h3>"+
      "<table class='formtable'><thead><tr><th>Type</th><th>Metric</th><th>Cmp</th><th>Value</th><th>Deadline</th><th></th></tr></thead>"+
      "<tbody id='rul_rows'></tbody></table><button class='run ghost' onclick='addRuleRow()'>+ Add rule</button></div><div id='rul_msg' class='small'></div>");
    (j.rules&&j.rules.length?j.rules:[{type:'signpost',metric:'',comparison:'>=',value:'',deadline:'any time'}]).forEach(addRuleRow);
  });
}
function addRuleRow(r){ r=r||{type:'signpost',metric:'',comparison:'>=',value:'',deadline:'any time'};
  var tb=document.getElementById('rul_rows'); if(!tb) return;
  var tOpts=['signpost','kill','upgrade','review'].map(function(x){
    return "<option value='"+x+"'"+(r.type===x?' selected':'')+">"+x+"</option>";
  }).join('');
  var cOpts=['>','>=','<','<=','='].map(function(x){
    return "<option value='"+esc(x)+"'"+(r.comparison===x?' selected':'')+">"+esc(x)+"</option>";
  }).join('');
  var tr=document.createElement('tr');
  tr.innerHTML="<td><select data-k='type'>"+tOpts+"</select></td>"+
    "<td><input class='txt' list='rul_metrics' data-k='metric' value='"+esc(r.metric)+"' placeholder='gross margin'></td>"+
    "<td><select data-k='comparison'>"+cOpts+"</select></td>"+
    "<td><input class='txt mono' data-k='value' value='"+esc(r.value)+"' placeholder='35%'></td>"+
    "<td><input class='txt' data-k='deadline' value='"+esc(r.deadline||'any time')+"' placeholder='YYYY-MM-DD or any time'></td>"+
    "<td><button class='run ghost' onclick='this.closest(\"tr\").remove()'>×</button></td>";
  tb.appendChild(tr);
}
function saveRules(){ if(!RUL) return;
  var g=function(id){var el=document.getElementById(id); return el?el.value:'';};
  var status={Ticker:RUL.t, Status:g('rs_Status'), Direction:g('rs_Direction'), Style:g('rs_Style'),
    'Pair other leg':g('rs_Pair_other_leg'), 'Entry date':g('rs_Entry_date'), 'Entry price':g('rs_Entry_price'),
    'Position size (% of book)':g('rs_Position_size'), 'Target price':g('rs_Target_price'),
    'Timeframe (months)':g('rs_Timeframe'), Horizon:g('rs_Horizon'),
    'Main catalyst date':g('rs_Main_catalyst_date'), 'Linked call_id':g('rs_Linked_call_id')};
  var rules=[].map.call(document.querySelectorAll('#rul_rows tr'),function(tr){
    var o={}; tr.querySelectorAll('input,select').forEach(function(i){o[i.dataset.k]=i.value;}); return o;
  });
  api('/api/rules/save',{ticker:RUL.t,status:status,rules:rules}).then(function(j){
    var m=document.getElementById('rul_msg'); if(m) m.textContent=j.message+(j.problems&&j.problems.length?' Warnings: '+j.problems.join('; '):'');
    toast(j.message); if(j.ok){ closeDrawerClean(); refresh(true); }
  });
}

/* ---------- Interactive Reverse DCF ---------- */
function runRdcf(t,save){
  var box=document.getElementById('rdcf_'+t); if(!box) return;
  var p={ticker:t,save:!!save};
  box.querySelectorAll('input[data-k]').forEach(function(i){p[i.dataset.k]=i.value;});
  api('/api/reverse-dcf',p).then(function(j){
    var out=document.getElementById('rdcf_out_'+t); if(!out) return;
    if(!j.ok){ out.innerHTML="<span class='warn small'>"+esc(j.message)+"</span>"; return; }
    var your=j.your?(" · At "+esc((j.your.growth*100).toFixed(1))+"% growth: <b>$"+esc(j.your.per_share.toFixed(2))+"</b> ("+
      (j.your.upside_pct>=0?'+':'')+esc(j.your.upside_pct.toFixed(1))+"% vs price)"):"";
    var hdr="<th>Discount rate \\ end margin</th>"+j.margins.map(function(m){return "<th>"+m+"%</th>";}).join('');
    var rows=j.rates.map(function(r,ri){
      return "<tr><th>"+r+"%</th>"+j.grid[ri].map(function(c,ci){
        var mid=(ri===2&&ci===2)?" class='sens-hit'":"";
        return "<td"+mid+" class='mono'>"+esc(c)+"</td>";
      }).join('')+"</tr>";
    }).join('');
    out.innerHTML="<div style='margin-top:8px'><div>Enterprise value <b>$"+esc(Math.round(j.ev).toLocaleString())+"m</b> · Market implies <b>"+
      esc(j.implied_growth_pct.toFixed(1))+"%/yr</b> revenue growth"+your+"</div>"+
      "<details style='margin-top:6px'><summary class='small muted'>The same answer if the discount rate or the end margin is different</summary>"+
      "<div class='scroll'><table><thead><tr>"+hdr+"</tr></thead><tbody>"+rows+"</tbody></table></div></details></div>";
    if(save) toast(j.message);
  });
}

/* ---------- Call Logger & Closer ---------- */
function openCallModal(t){
  var pick='';
  if(!t){ var opts=(loadCmdItems()||[]).filter(function(x){return x.hash&&x.hash.indexOf('#name-')===0;})
      .map(function(x){return "<option>"+esc(x.title)+"</option>";}).join('');
    pick="<div><label>Company</label><select id='cl_t'>"+opts+"</select></div>"; }
  drawer("<div class='head'><h2>Log a call"+(t?" · "+esc(t):"")+"</h2><button class='run' onclick='submitCall(\""+esc(t||'')+"\")'>Save call</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
    "<div class='help'>Your call, in your words, saved to <code>calls/call_log.csv</code>. When you close it, the pod scores how well your confidence matched what happened. Information only.</div>"+
    "<div class='form'><div class='rdcf-grid'>"+pick+
    "<div><label>Direction</label><select id='cl_dir'><option value='long'>long</option><option value='short'>short</option></select></div>"+
    "<div><label>Style</label><select id='cl_style'><option value='directional'>directional</option><option value='pair'>pair</option></select></div>"+
    "<div><label>Confidence %</label><input id='cl_conf' value='65' placeholder='0-100'></div>"+
    "<div><label>Horizon (months)</label><input id='cl_hor' value='3'></div>"+
    "<div><label>Catalyst date</label><input id='cl_cat' placeholder='YYYY-MM-DD'></div></div>"+
    "<label>One-line thesis (falsifiable)</label><textarea class='say' id='cl_th' placeholder='What must happen and by when?'></textarea>"+
    "<label>Notes (optional)</label><input class='txt w' id='cl_notes' placeholder='Key assumption or pair leg'></div>");
}
function submitCall(t){
  var g=function(id){return document.getElementById(id).value;};
  if(!t){ var sel=document.getElementById('cl_t'); t=sel?sel.value:''; }
  api('/api/calls/add',{ticker:t,direction:g('cl_dir'),style:g('cl_style'),confidence_pct:g('cl_conf'),
    horizon_months:g('cl_hor'),catalyst_date:g('cl_cat'),thesis:g('cl_th'),notes:g('cl_notes')}).then(function(j){
    toast(j.message); if(j.ok){ closeDrawerClean(); refresh(true); }
  });
}
function closeCallModal(cid,t){
  drawer("<div class='head'><h2>Close call · "+esc(cid)+" ("+esc(t)+")</h2><button class='run' onclick='submitCloseCall(\""+esc(cid)+"\")'>Close &amp; score</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
    "<div class='help'>Says whether the call was right, scores your confidence (Brier score: 0 is perfect, 0.25 is a coin flip) and records whether the process was good or you got lucky. The tag and lesson go in the call's notes.</div>"+
    "<div class='form'><div class='rdcf-grid'>"+
    "<div><label>Outcome</label><select id='cc_out'><option value='right'>right</option><option value='wrong'>wrong</option></select></div>"+
    "<div><label>Close date</label><input id='cc_dt' value='"+new Date().toISOString().slice(0,10)+"'></div>"+
    "<div style='grid-column:span 2'><label>Process vs. outcome</label><select id='cc_proc'>"+
    "<option value='good_right'>Good process · Right</option>"+
    "<option value='lucky_right'>Lucky · Right (right for wrong reason)</option>"+
    "<option value='bad_luck_wrong'>Bad luck · Wrong (sound process)</option>"+
    "<option value='error_wrong'>Process error · Wrong</option></select></div></div>"+
    "<label>Lesson learned (one line)</label><textarea class='say' id='cc_les' placeholder='What did this teach you about your thesis, sizing, or catalyst timing?'></textarea></div>");
}
function submitCloseCall(cid){
  var g=function(id){return document.getElementById(id).value;};
  api('/api/calls/close',{call_id:cid,outcome:g('cc_out'),close_date:g('cc_dt'),process:g('cc_proc'),lesson:g('cc_les')}).then(function(j){
    toast(j.message); if(j.ok){ closeDrawerClean(); refresh(true); }
  });
}

/* ---------- New Earnings Card ---------- */
function openCardModal(t){
  drawer("<div class='head'><h2>Earnings playbook · "+esc(t)+"</h2><button class='run' onclick='saveCard(\""+esc(t)+"\")'>Save card</button>"+
    "<button class='run ghost' onclick='closeDrawer()'>Close</button></div>"+
    "<div class='help'>Fill in before the print. Saves to <code>names/"+esc(t)+"/earnings_cards/&lt;quarter&gt;.md</code>. Line names should match metrics.csv.</div>"+
    "<div style='flex:1;overflow:auto'><div class='rdcf-grid'>"+
    "<div><label>Quarter</label><input id='ec_q' placeholder='2027Q1'></div>"+
    "<div><label>Print date</label><input id='ec_pd' placeholder='YYYY-MM-DD'></div>"+
    "<div><label>Implied move</label><input id='ec_im' placeholder='±8%'></div>"+
    "<div><label>Move I expect</label><input id='ec_my' placeholder='±12%'></div>"+
    "<div><label>Kill trigger</label><input id='ec_kt' placeholder='gross margin < 35%'></div></div>"+
    "<label class='small muted'>If it beats (your plan)</label><input class='txt w' id='ec_b' placeholder='What confirms thesis'>"+
    "<label class='small muted' style='display:block;margin-top:6px'>If it misses (your plan)</label><input class='txt w' id='ec_m' placeholder='What breaks thesis'>"+
    "<table class='formtable'><thead><tr><th>Metric line</th><th>Market expects</th><th>I need to see</th><th>Cmp</th></tr></thead>"+
    "<tbody id='ec_rows'></tbody></table><button class='run ghost' onclick='addEcRow()'>+ Add line</button></div>");
  [{line:'revenue $m',expects:'',need:'',op:'>='},{line:'gross margin',expects:'',need:'',op:'>='}].forEach(addEcRow);
}
function addEcRow(r){ r=r||{line:'',expects:'',need:'',op:'>='};
  var tb=document.getElementById('ec_rows'); if(!tb) return;
  var ops=['>=','>','<=','<'].map(function(x){return "<option value='"+esc(x)+"'"+(r.op===x?' selected':'')+">"+esc(x)+"</option>";}).join('');
  var tr=document.createElement('tr');
  tr.innerHTML="<td><input class='txt' data-k='line' value='"+esc(r.line)+"'></td>"+
    "<td><input class='txt mono' data-k='expects' value='"+esc(r.expects)+"'></td>"+
    "<td><input class='txt mono' data-k='need' value='"+esc(r.need)+"'></td>"+
    "<td><select data-k='op'>"+ops+"</select></td>";
  tb.appendChild(tr);
}
function saveCard(t){
  var g=function(id){return document.getElementById(id).value;};
  var lines=[].map.call(document.querySelectorAll('#ec_rows tr'),function(tr){
    var o={}; tr.querySelectorAll('input,select').forEach(function(i){o[i.dataset.k]=i.value;}); return o;
  });
  api('/api/earnings-card/save',{ticker:t,quarter:g('ec_q'),meta:{print_date:g('ec_pd'),implied_move:g('ec_im'),my_move:g('ec_my'),
    kill_trigger:g('ec_kt'),if_beats:g('ec_b'),if_misses:g('ec_m')},lines:lines}).then(function(j){
    toast(j.message); if(j.ok){ closeDrawerClean(); refresh(true); }
  });
}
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
        return ("This page is still blank. One press reads the filings and drafts every section: facts first, then "
                "what the street thinks, valuation, limits to growth, the bear case, management and outside signals.",
                update_button(t, "Start the research"))
    if not drafts.zain_filled(name_dir, "thesis.md"):
        return ("Write your thesis in a few lines.",
                f"<button class='run' onclick=\"editFile('names/{e(t)}/thesis.md')\">Write my thesis</button>")
    if not drafts.zain_filled(name_dir, "notes/why_we_differ.md"):
        return ("Write why your view differs from the street's.",
                f"<button class='run' onclick=\"editFile('names/{e(t)}/notes/why_we_differ.md')\">Write my view</button>")
    return "Nothing urgent. Ask for something below, or let the daily checks raise an alert.", ""


# ---------- the report's own little markdown extras ----------

_REASON = re.compile(r"(?i)^\s*\**\s*reasoning\s*:?\s*\**\s*$")
_STEP = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")


def report_md(text: str) -> str:
    """Markdown for the report, with each 'Reasoning:' block folded under a 'Why this claim?' link.
    The numbered steps stay word for word; the last 'Weakest link' step is set apart."""
    lines = drafts.deplumb(text or "").splitlines()
    out, blocks, i = [], [], 0
    while i < len(lines):
        if _REASON.match(lines[i]):
            steps, j = [], i + 1
            while j < len(lines):
                m = _STEP.match(lines[j])
                if m:
                    steps.append(m.group(2).strip())
                elif lines[j].strip() and steps and lines[j].startswith((" ", "\t")):
                    steps[-1] += " " + lines[j].strip()
                elif lines[j].strip() and steps and lines[j].strip().lower().startswith("weakest link"):
                    steps.append(lines[j].strip())
                elif lines[j].strip() or not steps:
                    if lines[j].strip():
                        break
                else:
                    if j + 1 < len(lines) and _STEP.match(lines[j + 1]):
                        j += 1
                        continue
                    break
                j += 1
            if steps:
                blocks.append(steps)
                out += ["", f"WHYBLOCK{len(blocks) - 1}X", ""]
                i = j
                continue
        out.append(lines[i])
        i += 1
    html_ = dashboard.md("\n".join(out), compact_tags=True)
    for k, steps in enumerate(blocks):
        items = []
        for s_ in steps:
            if s_.lower().startswith("weakest link"):
                rest = re.sub(r"(?i)^weakest link\s*:?\s*", "", s_)
                items.append(f"<li class='weak'><b>Weakest link:</b> {dashboard.inline(rest, True)}</li>")
            else:
                items.append(f"<li>{dashboard.inline(s_, True)}</li>")
        det = f"<details class='why'><summary>Why this claim?</summary><ol>{''.join(items)}</ol></details>"
        html_ = re.sub(rf"<p>\s*WHYBLOCK{k}X\s*</p>", det, html_)
        html_ = html_.replace(f"WHYBLOCK{k}X", f"</p>{det}<p>")
    return html_.replace("<p></p>", "")


def split_headline(text: str, title: str, ticker: str) -> tuple[str, str]:
    """(headline, rest): a section opens with its own first heading when that heading makes a point.
    A label-like heading ('FAKECO fact base', 'Thesis') is dropped and the section title is used instead."""
    lines = re.sub(r"(?s)<!--.*?-->", "", text or "").splitlines()
    for k, ln in enumerate(lines):
        s_ = ln.strip()
        if not s_:
            continue
        if not s_.startswith("#"):
            return title, "\n".join(lines)
        head = s_.lstrip("#").strip().strip("*").strip()
        low = head.lower()
        rest = "\n".join(lines[k + 1:])
        generic = (not head or low.startswith(ticker.lower()) or title.lower() in low
                   or re.search(r"(?i)\b(fact base|bear panel|variant note|credibility card|links|expression note|"
                                r"limits|post[- ]mortem|draft|report|rules sheet|signposts?)\b", head)
                   or len(head.split()) < 3)
        return (title if generic else head), rest
    return title, ""


# ---------- pieces of the page ----------

def watch_info(pod: Path, t: str) -> dict:
    for r in dashboard.rows(pod / "watchlist.csv"):
        if (r.get("ticker") or "").upper() == t:
            return r
    return {}


def stand_bits(n: dict, g: dict, name_dir: Path) -> dict:
    t = n["ticker"]
    row = held_row(g, t)
    pl = pl_from_entry(n, row)
    st = drafts.load_state(name_dir)
    opts = "".join(f"<option value='{x}'{' selected' if st.get('label') == x else ''} title='{e(drafts.LABEL_HELP[x])}'>"
                   f"{x}</option>" for x in drafts.LABELS)
    label = (f"<select aria-label='Idea label' onchange=\"setLabel('{e(t)}',this.value)\">"
             f"<option value=''>Not labelled</option>{opts}</select>")
    size = f"{row['pct_of_book']:.1f}% weight" if row and row.get("pct_of_book") is not None else ""
    plh = (f"<span class='{'good' if pl >= 0 else 'crit'}'>{pl:+.1f}%</span>" if pl is not None else "")
    call = n.get("call")
    if call and not (call.get("outcome") or "").strip():
        cid = call.get("call_id", "")
        call_btn = (f"<button class='run ghost' onclick=\"closeCallModal('{e(cid)}','{e(t)}')\" title='"
                    f"{e(call.get('direction', ''))} · {e(call.get('confidence_pct', ''))}% confidence'>Close my call</button>")
    else:
        call_btn = f"<button class='run ghost' onclick=\"openCallModal('{e(t)}')\">Log a call</button>"
    return {"size": size, "pl": plh, "label": label, "call_btn": call_btn, "held": bool(row)}


def next_catalyst(g: dict, t: str, as_of: dt.date) -> str:
    for day, tk, ev, _ in g.get("upcoming") or []:
        if (tk or "").upper() == t:
            return f"{ev} · {(day - as_of).days} days"
    return ""


def last_worked(name_dir: Path) -> str:
    rows = drafts.log_entries(name_dir, 1)
    return _when(rows[0]["when"]) if rows else ""


def _context_banners(n: dict, pod: Path, as_of: dt.date) -> str:
    """Read-throughs since you last looked, new raw files and thesis drift, under the company's header."""
    t = n["ticker"]
    out = []
    rep = n["dir"] / "report"
    raw = n["dir"] / "raw"
    dr = review.drift(n["dir"], as_of)
    if dr:
        out.append(f"<div class='banner'>Thesis drift: {e(dr)}</div>")
    try:
        import conflicts
        out.append(conflicts.html_block(conflicts.find(n["dir"], pod, as_of)))
    except Exception:   # a flag must never take the page down
        pass
    seen = review.last_seen(pod, t)
    since = seen.date() if seen else as_of - dt.timedelta(days=14)
    rts = read_throughs.for_name(pod, t, since)
    if rts:
        rows = "".join(
            f"<li><b>{e(r['source'])}</b> ({e(r['date'])}): {e(r['headline'])} "
            f"<span class='muted'>· {e(r['relation'])}</span><div class='muted'>"
            f"{e(read_throughs.meaning(r['relation'], r.get('kind', ''))[0])}</div></li>" for r in rts[:4]
        )
        rows += f"<li class='muted' style='list-style:none'>{e(read_throughs.meaning('')[1])}</li>"
        out.append(f"<details class='card new' id='rt-{e(t)}' style='margin-top:14px'><summary><b>Supply chain: "
                   f"{len(rts)} read-through{'' if len(rts) == 1 else 's'}</b> <span class='small muted'>since "
                   f"{since:%d %b}</span></summary><ul class='small'>{rows}</ul></details>")
    if seen:
        items = review.changes_since(n["dir"], pod, seen)
        if items:
            out.append(f"<div class='new small' style='margin-top:14px'><b>New since you last looked</b> "
                       f"({seen:%d %b %H:%M}): {e('; '.join(items[:6]))}</div>")
    out.append(_linked_themes(pod, t, as_of))
    return "".join(out)


def _competition_line(pod: Path, t: str, as_of: dt.date) -> str:
    try:
        import competition
        return competition.company_line(pod, t, as_of)
    except Exception:
        return ""


def _linked_themes(pod: Path, t: str, as_of: dt.date) -> str:
    """The themes this company sits in, each with how its leading indicators read, plus one folded 'What's new'
    stream from every part of the app (the same stream the theme page shows)."""
    try:
        import evidence_log
        import themes as themes_mod
    except Exception:
        return ""
    parts = []
    inds = []
    for p, th in themes_mod.load(pod):
        if t not in th["tickers"]:
            continue
        inds += th["indicators"]
        parts.append(f"<a href='#docs' onclick=\"setTimeout(()=>pickDoc&&pickDoc('themes'),50)\">{e(th['title'] or p.stem)}</a>")
    try:
        items = evidence_log.stream(pod, [t], as_of, indicators=inds)
    except Exception:
        items = []
    try:
        import connections
        linked = connections.linked_line(pod, t.upper())
    except Exception:
        linked = ""
    if not parts and not items:
        return linked
    head = f"<b>In your themes:</b> {' · '.join(parts)}" if parts else ""
    if not items:
        return f"<div class='small' style='margin-top:12px'>{head}</div>" + linked
    body = evidence_log.html_list(items, show=8, title="What's new")
    return (f"<details class='card' style='margin-top:14px'><summary class='small'>{head + ' · ' if head else ''}"
            f"<b>What's new</b> <span class='muted'>({len(items)} in the last {evidence_log.DAYS} days)</span>"
            f"</summary>{body}</details>" + linked)


def _frame(t: str, key: str, num: int, title: str, headline: str, by: str, body: str, tools: str = "",
           wait: bool = False) -> str:
    waitnote = (f"<a class='waitnote' href='#drafts-{e(t)}'><i></i>A new draft for this section is waiting in Drafts</a>"
                if wait else "")
    return (f"<div class='rsec' id='sec-{e(t)}-{key}'>{theme.kicker(title, num)}<h2 class='claim'>{e(headline)}</h2>"
            f"<div class='tools'>{f'<span class=by>{by}</span>' if by else ''}{tools}</div>{waitnote}{body}</div>")


def _zain_section(s: dict, t: str, name_dir: Path, num: int) -> str:
    rel = f"names/{t}/{s['file']}"
    p = name_dir / s["file"]
    extra = (f"<button class='run ghost' onclick=\"openRules('{e(t)}')\">Edit rules &amp; status</button>"
             if s["key"] == "rules" else "")
    if not drafts.zain_filled(name_dir, s["file"]):
        body = (f"<div class='empty'><span>{e(s['empty'])}</span><div>{extra}"
                f"<button class='run' onclick=\"editFile('{e(rel)}')\">{e(s['btn'])}</button></div></div>")
        return _frame(t, s["key"], num, s["title"], s["title"], "Only you write this", body)
    text = p.read_text(encoding="utf-8", errors="replace")
    headline, rest = split_headline(text, s["title"], t)
    edit = f"{extra}<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button>"
    return _frame(t, s["key"], num, s["title"], headline, f"Your words · {_mtime(p)}",
                  f"<div class='body'>{report_md(rest)}</div>", edit)


def _ai_section(s: dict, t: str, name_dir: Path, waiting_in: set, num: int, extra: str = "") -> str:
    a = drafts.approved(name_dir, s["key"])
    wait = s["key"] in waiting_in
    if a:
        headline, rest = split_headline(a["text"], s["title"], t)
        return _frame(t, s["key"], num, s["title"], headline, f"{e(a['by'])} · {e(_when(a['when']))}",
                      f"<div class='body'>{report_md(rest)}</div>{extra}", wait=wait)
    if wait:
        return _frame(t, s["key"], num, s["title"], s["title"], "", extra, wait=True)
    return _frame(t, s["key"], num, s["title"], s["title"], "", extra)


def update_button(t: str, label: str = "Update the research", ghost: bool = False) -> str:
    """The one research button on a company page: every helper that has something new to read runs, in order."""
    return (f"<button class='run{' ghost' if ghost else ''}' onclick=\"updateResearch('{e(t)}')\">{e(label)}</button>")


# Sections that are about the position, not the company: they live in the Rules and risk panel, not the report.
POSITION_KEYS = ("expression", "rules")


def _is_empty_ai(s: dict, name_dir: Path, waiting_in: set) -> bool:
    return s["who"] == "ai" and not drafts.approved(name_dir, s["key"]) and s["key"] not in waiting_in


def todo_card(t: str, names: list[str], filled: int = 0) -> str:
    """One quiet line for every section nobody has researched yet, instead of a button per section, with how far
    the page has come (research sections with something in them, out of all of them)."""
    if not names:
        return ""
    total = filled + len(names)
    bar = (f"<div class='small' style='margin-top:8px'><b>{filled} of {total} research sections have something in them"
           f"</b><div style='height:6px;background:var(--card2);border-radius:3px;margin-top:4px'><div style='height:6px;"
           f"width:{round(filled / total * 100)}%;background:var(--accent, #C8102E);border-radius:3px'></div></div></div>")
    return (f"<div class='rsec todo' id='sec-{e(t)}-todo'>{theme.kicker('Not researched yet')}{bar}"
            f"<p class='small muted' style='margin:8px 0 10px'>{e(', '.join(names))}. "
            + ("Start the research at the top of the page fills them all as drafts, in order.</p>" if not filled else
               f"One update fills them all as drafts, in order.</p>{update_button(t, ghost=True)}") + "</div>")


def _street_extra(n: dict, as_of: dt.date) -> str:
    t = n["ticker"]
    nums = dashboard.render_numbers(n, as_of)
    btn = f"<button class='run ghost' onclick=\"openEstimates('{e(t)}')\">Edit my estimates</button>"
    if not nums:
        return f"<div class='subpanel small muted'>No estimates of yours yet. {btn}</div>"
    return f"<div class='subpanel'>{nums}<div style='margin-top:6px'>{btn}</div></div>"


def implied_tiles(n: dict, pod: Path) -> str:
    """'Implied by today's price' (worked out by the pod) next to 'Your estimate' (a box only you fill in)."""
    t = n["ticker"]
    last = n["prices"][-1][1] if n.get("prices") else None
    d = sf.load_reverse_dcf(pod, n["dir"], last)
    implied, how = None, "Fill in the reverse DCF inputs below once, and the pod works out what growth today's price assumes."
    if (n["dir"] / "reverse_dcf.json").exists():
        r = sf.run_reverse_dcf(pod, n["dir"], d, save=False)
        if r.get("ok"):
            implied = r["implied_growth_pct"]
            how = (f"Revenue growth a year for {int(d.get('years') or 5)} years that today's price of "
                   f"${float(d['price']):,.2f} already assumes [calc]")
    yours = d.get("your_growth")
    yv = (f"<div class='v'>{float(yours) * 100:.1f}% a year</div>" if yours not in (None, "") else
          "<div class='v none'>Not filled in</div>")
    return (f"<div class='vtiles'><div class='vtile'>{theme.kicker('Implied by today’s price')}"
            f"<div class='v'>{'–' if implied is None else f'{implied:.1f}% a year'}</div>"
            f"<div class='s'>{dashboard.inline(how, True)}</div></div>"
            f"<div class='vtile yours'>{theme.kicker('Your estimate')}{yv}"
            f"<div class='s'>Only you fill this in (the “Your growth” box in the reverse DCF). Agents never write it."
            f"</div></div></div>")


def _rdcf_widget(n: dict, pod: Path) -> str:
    t = n["ticker"]
    last = n["prices"][-1][1] if n.get("prices") else None
    d = sf.load_reverse_dcf(pod, n["dir"], last)
    return (
        f"<details class='subpanel' id='rdcf_{e(t)}'><summary class='subhead' style='cursor:pointer'>Reverse DCF inputs "
        f"<span class='small muted' style='font-weight:400'>· what yearly revenue growth does today's price assume? "
        f"Money in $m, shares in millions, rates as decimals (0.15 = 15%).</span></summary>"
        f"<div class='rdcf'><div class='rdcf-grid'>"
        f"<div><label>Price ($)</label><input data-k='price' value='{e(str(d.get('price', '')))}'></div>"
        f"<div><label>Diluted shares (m)</label><input data-k='shares' value='{e(str(d.get('shares', '')))}' placeholder='e.g. 300'></div>"
        f"<div><label>Net debt ($m; net cash is negative)</label><input data-k='net_debt' value='{e(str(d.get('net_debt', 0)))}'></div>"
        f"<div><label>Last 12 months revenue ($m)</label><input data-k='revenue' value='{e(str(d.get('revenue', '')))}' placeholder='e.g. 1500'></div>"
        f"<div><label>Free cash flow margin now</label><input data-k='margin_now' value='{e(str(d.get('margin_now', 0.15)))}'></div>"
        f"<div><label>Margin it reaches</label><input data-k='margin_target' value='{e(str(d.get('margin_target', 0.25)))}'></div>"
        f"<div><label>Years</label><input data-k='years' value='{e(str(d.get('years', 5)))}'></div>"
        f"<div><label>Discount rate</label><input data-k='discount' value='{e(str(d.get('discount', 0.10)))}'></div>"
        f"<div><label>Your growth (yours alone)</label><input data-k='your_growth' value='{e(str(d.get('your_growth', '')))}' placeholder='0.25'></div>"
        f"</div><div><button class='run' onclick=\"runRdcf('{e(t)}',false)\">Work out implied growth</button>"
        f"<button class='run ghost' onclick=\"runRdcf('{e(t)}',true)\">Save my inputs</button></div>"
        f"<div id='rdcf_out_{e(t)}'></div></div></details>"
    )


def _facts_extra(n: dict, as_of: dt.date) -> str:
    if not n.get("metrics"):
        return ""
    rows = []
    for k, (d, v, src) in sorted(n["metrics"].items()):
        old = (as_of - d).days > dashboard.STALE_METRIC_DAYS
        rows.append(f"<tr{' class=stale' if old else ''}><td>{e(k)}</td><td class='mono'>{v:g}</td>"
                    f"<td>{d.isoformat()}</td><td class='small'>{dashboard.src_cell(src)}</td></tr>")
    return (f"<details class='subpanel' id='metrics-{e(n['ticker'])}'><summary class='subhead' style='cursor:pointer'>"
            f"Reported numbers <span class='small muted' style='font-weight:400'>· {len(n['metrics'])} in metrics.csv"
            f"</span></summary><div class='scroll'><table><thead><tr><th>Metric</th>"
            f"<th>Value</th><th>Public on</th><th>Source</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>")


def _bear_cards(n: dict) -> str:
    bears = n.get("bear") or []
    if not bears:
        return ""
    t = n["ticker"]
    done = sum(b["rebutted"] for b in bears)
    cards = []
    for b in bears:
        state = ("<span class='stag good'>Rebutted</span>" if b["rebutted"] else
                 "<span class='stag crit'>Needs rebuttal</span>")
        steps = ""
        if b.get("reasoning"):
            items = []
            for x in b["reasoning"]:
                if x.lower().startswith("weakest link"):
                    rest = re.sub(r"(?i)^weakest link[:\s]*", "", x)
                    items.append(f"<li class='weak'><b>Weakest link:</b> {dashboard.inline(rest, True)}</li>")
                else:
                    items.append(f"<li>{dashboard.inline(x, True)}</li>")
            steps = f"<details class='why'><summary>Why this claim?</summary><ol>{''.join(items)}</ol></details>"
        reb_val = "" if not b["rebutted"] else b["rebuttal"]
        btn_lbl = "Edit my rebuttal" if b["rebutted"] else "Write my rebuttal"
        cards.append(
            f"<div class='bearcard{' rebutted' if b['rebutted'] else ''}'>"
            f"<div class='row' style='align-items:center'>{state}<span class='small muted'>{e(b['probability'])}</span></div>"
            f"<h4 style='margin:10px 0 4px'>{e(b['persona'])}</h4>"
            f"<p class='small' style='margin:6px 0'>{dashboard.inline(b['argument'], True)}</p>{steps}"
            f"<p class='small muted'><b>What would prove it:</b> {dashboard.inline(b['test'], True)}</p>"
            + (f"<p class='small' style='margin:6px 0'><b>Your rebuttal:</b> {dashboard.inline(b['rebuttal'])}</p>" if b["rebutted"] else "")
            + f"<button class='run{' ghost' if b['rebutted'] else ''}' onclick=\"rebutBear('{e(t)}',{e(json.dumps(b['persona']))},"
              f"{e(json.dumps(reb_val))})\">{btn_lbl}</button></div>"
        )
    return (f"<div class='subpanel'><div class='row' style='margin-bottom:10px'><div class='subhead'>The bear panel and "
            f"your rebuttals</div><span class='small muted'>{done} of {len(bears)} rebutted</span></div>"
            f"<div class='grid2'>{''.join(cards)}</div></div>")


def _earnings_body(n: dict, as_of: dt.date) -> tuple[str, str]:
    t = n["ticker"]
    cards = [c for c in (n.get("cards") or []) if not c.stem.endswith("_score")]
    btn = f"<button class='run ghost' onclick=\"openCardModal('{e(t)}')\">New earnings card</button>"
    if not cards:
        return ("", f"<div class='empty'><span>Before a print: what the market expects, the lines you need to see, the "
                    f"options-implied move, and your plan if it beats or misses.</span>{btn}</div>")
    parts = []
    for card in reversed(cards):
        inner = [f"<details open><summary><b>{e(card.stem)}</b></summary>{dashboard.md(dashboard.read(card), compact_tags=True)}"]
        try:
            pb = earnings.playbook(card, as_of=as_of)
            if pb["print_date"] and pb["print_date"] <= as_of.isoformat():
                inner.append(f"<div class='card'>{dashboard.md(earnings.score_card(card, as_of=as_of))}</div>")
            if pb["move"] is not None or pb["trigger_fired"] is not None or pb["problems"] or pb["implied"] is not None:
                inner.append(f"<div class='card'>{dashboard.md(earnings.render_playbook(pb))}</div>")
        except Exception as ex:
            inner.append(f"<p class='warn small'>Couldn't score this card: {e(str(ex))}</p>")
        inner.append("</details>")
        parts.append("".join(inner))
    return btn, f"<div class='body'>{''.join(parts)}</div>"


def _sentiment_body(t: str, name_dir: Path, pod: Path) -> tuple[str, str]:
    parts = [x for x in [_insider_part(name_dir)] if x]
    sp = name_dir / "packet" / "short_panel.md"
    if sp.exists():
        parts.append(f"<details><summary>Short interest, borrow cost, insider sales <span class='by'>· {_mtime(sp)}"
                     f"</span></summary>{dashboard.md(sp.read_text(encoding='utf-8', errors='replace'), compact_tags=True)}</details>")
    im = [r for r in dashboard.rows(pod / "data" / "options" / "implied_moves.csv") if r.get("ticker", "").upper() == t]
    if im:
        r = im[-1]
        parts.append(f"<p>Options: the market expects about <b>±{e(r.get('implied_move_pct', '?'))}%</b> "
                     f"on {e(r.get('event', 'the next print'))} ({e(r.get('event_date', r.get('date', '')))}).</p>")
    if not parts:
        return "", f"<div class='empty'><span>{e(drafts.SECTION['sentiment']['empty'])}</span></div>"
    parts.append("<p class='small muted'>X chatter isn't tracked per name yet.</p>")
    return "Fills itself", f"<div class='body'>{''.join(parts)}</div>"


def _limits_body(body_html: str, name_dir: Path) -> str:
    lims = limits.for_name(name_dir)
    if not lims:
        return body_html
    return (limits.cards_html(lims) + "<details class='why'><summary>The full text with the reasoning</summary>"
            + body_html + "</details>")


def _changes_extra(name_dir: Path) -> str:
    """The mechanical 'what changed' list (tools/changes.py) under Management: facts and counts, no judgement."""
    ch = name_dir / "packet" / "changes.md"
    if not ch.exists():
        return ""
    text = ch.read_text(encoding="utf-8", errors="replace").split("\n", 1)[-1]
    return (f"<details class='subpanel'><summary class='subhead' style='cursor:pointer'>What changed: calls, reports, "
            f"footnotes, insiders <span class='small muted' style='font-weight:400'>· facts, automatic · {_mtime(ch)}"
            f"</span></summary>{dashboard.md(text, compact_tags=True)}</details>")


def _insider_part(name_dir: Path) -> str:
    """The insider-trade part of packet/changes.md, for the Sentiment section."""
    ch = name_dir / "packet" / "changes.md"
    if not ch.exists():
        return ""
    text = ch.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^## Insider trades.*?(?=^## |\Z)", text, re.S | re.M)
    if not m or "**" not in m.group(0):
        return ""
    return (f"<details open><summary>Insider flags <span class='by'>· {_mtime(ch)}</span></summary>"
            f"{dashboard.md(m.group(0).split(chr(10), 1)[-1], compact_tags=True)}</details>")


def _signals_extra(name_dir: Path) -> str:
    rt = name_dir / "agents" / "read_throughs.md"
    if not rt.exists():
        return ""
    return (f"<details class='subpanel'><summary class='subhead' style='cursor:pointer'>Read-throughs from linked "
            f"companies <span class='small muted' style='font-weight:400'>· facts, automatic · {_mtime(rt)}</span>"
            f"</summary>{dashboard.md(rt.read_text(encoding='utf-8', errors='replace'), compact_tags=True)}</details>")


def _rules_table(n: dict) -> str:
    if not n.get("rules"):
        return ""
    rows = []
    for r in n["rules"]:
        rule = r["rule"]
        dl = str(getattr(rule, "deadline", "") or "")
        if r["met"]:
            tag = "<span class='stag crit'>Fired</span>"
        elif r["latest"] == "no data":
            tag = "<span class='stag'>No data</span>"
        elif rule.metric in ("drawdown from entry", "gain from entry", "price", "days held"):
            tag = "<span class='stag good'>Watching</span>"
        elif not dl or dl.lower() in ("any time", "anytime", "none"):
            tag = "<span class='stag warn'>No deadline</span>"
        else:
            tag = "<span class='stag good'>OK</span>"
        when = f"by {rule.deadline.isoformat()}" if getattr(rule, "deadline", None) else "any time"
        words = f"{rule.metric_text} {rule.comparison} {rule.value_text} ({when})"
        rows.append(f"<tr><td>{tag}</td><td>{e(rule.type)}</td><td>{e(words)}"
                    f"</td><td class='small'>{e(r['latest'])}</td></tr>")
    return ("<div class='subpanel'><div class='subhead'>Each rule against the latest number</div><table><thead><tr>"
            f"<th>Status</th><th>Type</th><th>Rule</th><th>Latest</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def _activity(pod: Path, t: str, name_dir: Path, limit: int = 14) -> str:
    """A plain timeline: what you approved or set aside, what agents ran and read, files that arrived."""
    items = []
    for r in drafts.log_entries(name_dir, 30):
        w = r.get("what", "")
        cls = "ok" if w.startswith(("Approved", "Edited and approved")) else "no" if w.startswith("Set aside") else ""
        items.append((r.get("when", ""), cls, e(w)))
    runs = pod / "runs"
    if runs.exists():
        for d in sorted(runs.glob(f"*_{t}"), reverse=True)[:12]:
            try:
                rec = json.loads((d / "run.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            who = drafts.AGENT_NAME.get(rec.get("agent", ""), "An agent")
            st = rec.get("status", "")
            words = {"finished": "finished", "running": "is working", "skipped": "had nothing new",
                     "blocked": "couldn't start", "failed": "failed"}.get(st, st)
            chk = rec.get("check", "")
            note = (" · sources check passed" if chk == "PASS" else
                    f" · check found {len(rec.get('problems') or [])} problem(s)" if chk == "FAIL" else
                    " · no draft" if chk == "NO OUTPUT" else "")
            asked = f": “{e(rec['request'][:90])}”" if rec.get("request") else ""
            items.append((rec.get("started", ""), "no" if st == "failed" else "", f"{e(who)} {e(words)}{asked}{note}"))
    if (name_dir / "raw").exists():
        for p in sorted((x for x in (name_dir / "raw").glob("20*") if x.is_dir()), reverse=True)[:4]:
            k = sum(1 for f in p.iterdir() if f.is_file())
            items.append((p.name + "T00:00", "", f"{k} file{'s' if k != 1 else ''} added to raw/ (dated, locked)"))
    items.sort(key=lambda x: x[0], reverse=True)
    if not items:
        return "<p class='small muted'>Nothing has happened here yet.</p>"
    lis = "".join(f"<li class='{c}'><span class='d'>{e(_when(w))}</span>{txt}</li>" for w, c, txt in items[:limit])
    return f"<ul class='tl'>{lis}</ul>"


def outline_html(n: dict, name_dir: Path, waiting_in: set) -> str:
    t = n["ticker"]
    links = []
    for s in drafts.SECTIONS:
        k = s["key"]
        if s.get("hide_empty") and not drafts.approved(name_dir, k):
            continue
        if k in POSITION_KEYS:
            continue
        if s["who"] == "zain":
            filled = drafts.zain_filled(name_dir, s["file"])
        elif k == "sentiment":
            filled = (name_dir / "packet" / "short_panel.md").exists()
        elif k == "log":
            continue
        else:
            filled = bool(drafts.approved(name_dir, k))
        short = {"What the street thinks": "Consensus vs us", "Management track record": "Management",
                 "Sentiment and positioning": "Sentiment", "Signals and read-throughs": "Signals",
                 "Risks and bear case": "Bear case", "How to express it": "How to express it",
                 "Signposts and exit rules": "Rules & signposts"}.get(s["title"], s["title"])
        cls = "wait" if k in waiting_in else "" if filled else "blank"
        target = k if (filled or k in waiting_in or s["who"] != "ai" or k in ("valuation", "street")) else "todo"
        links.append(f"<a class='{cls}' href='#sec-{e(t)}-{target}'><i></i>{e(short)}</a>")
    if n.get("cards"):
        links.append(f"<a href='#sec-{e(t)}-earnings'><i></i>Earnings playbook</a>")
    return f"<nav class='outline' aria-label='On this page'>{''.join(links)}</nav>"


def _append_inside(block: str, extra: str) -> str:
    """Put extra HTML just before the section's own closing tag (once, at the end)."""
    head, sep, tail = block.rpartition("</div>")
    return head + extra + sep + tail if sep else block + extra


def sections_html(n: dict, name_dir: Path, pod: Path, waiting: list = (), as_of: dt.date | None = None) -> str:
    """The report: only what is written or waiting. Empty research sections collapse into one line at the end;
    rules, risk lines and how to express it sit in the Rules and risk panel (position_html)."""
    t = n["ticker"]
    as_of = as_of or dt.date.today()
    waiting_in = {d["section"] for d in waiting}
    out, num, empty, filled = [], 0, [], 0
    for s in drafts.SECTIONS:
        k = s["key"]
        if k == "log" or k in POSITION_KEYS:
            continue
        if s.get("hide_empty") and not drafts.approved(name_dir, k) and k not in waiting_in:
            continue
        if _is_empty_ai(s, name_dir, waiting_in) and k not in ("valuation", "street", "risks"):
            empty.append(s["title"])
            continue
        num += 1
        if s["who"] == "zain":
            out.append(_zain_section(s, t, name_dir, num))
            if k == "thesis":
                try:
                    card = thesis_lights.html_block(thesis_lights.score(name_dir, pod, as_of))
                except Exception:   # an odd rules sheet must not break the page
                    card = ""
                if card:
                    out[-1] = _append_inside(out[-1], card)
                one = dashboard.one_liner(n.get("thesis_md") or "")
                if one:
                    out[-1] = _append_inside(out[-1], f"<div class='oneline'>{theme.kicker('The view in one line')}"
                                                       f"<p>{e(one)}</p></div>")
            continue
        if k == "sentiment":
            by, body = _sentiment_body(t, name_dir, pod)
            out.append(_frame(t, k, num, s["title"], s["title"], by, body))
            continue
        extra = ""
        if k == "street":
            extra = _street_extra(n, as_of)
        elif k == "valuation":
            extra = (pie.html_block(pod, name_dir, as_of, valuation.yours(name_dir))
                     + credit.html_block(pod, name_dir, as_of)
                     + valuation.html_block(pod, name_dir, as_of) + comps.html_block(pod, t, as_of) + _competition_line(pod, t, as_of) + models.render(name_dir, as_of, t)
                     + _rdcf_widget(n, pod))
        elif k == "facts":
            extra = _facts_extra(n, as_of)
        elif k == "risks":
            extra = _bear_cards(n)
        elif k == "signals":
            extra = _signals_extra(name_dir)
        elif k == "management":
            extra = _changes_extra(name_dir)
        if _is_empty_ai(s, name_dir, waiting_in) and not extra.strip():
            empty.append(s["title"])
            num -= 1
            continue
        block = _ai_section(s, t, name_dir, waiting_in, num, extra)
        filled += 1
        if k == "limits":
            block = re.sub(r"<div class='body'>(.*?)</div>(?=</div>)",
                           lambda m: _limits_body(f"<div class='body'>{m.group(1)}</div>", name_dir), block, flags=re.S)
        out.append(block)
    if n.get("cards"):
        num += 1
        btn, body = _earnings_body(n, as_of)
        out.append(_frame(t, "earnings", num, "Earnings playbook", "Earnings playbook",
                          f"{len([c for c in (n.get('cards') or []) if not c.stem.endswith('_score')])} card(s)"
                          if btn else "", body, btn))
    out.append(todo_card(t, empty, filled))
    return "".join(out)


def position_html(n: dict, name_dir: Path, waiting: list = (), as_of: dt.date | None = None) -> str:
    """The Rules and risk panel (opens over the page, X to close): your rules sheet with each rule against the
    latest number, the risk line (size and loss lines), how to express it, and the earnings playbook button."""
    t = n["ticker"]
    as_of = as_of or dt.date.today()
    waiting_in = {d["section"] for d in waiting}
    parts = []
    s = drafts.SECTION["rules"]
    parts.append(_append_inside(_zain_section(s, t, name_dir, 1), _rules_table(n)))
    x = drafts.SECTION["expression"]
    if drafts.approved(name_dir, "expression") or "expression" in waiting_in:
        parts.append(_ai_section(x, t, name_dir, waiting_in, 2))
    if not n.get("cards"):
        btn, body = _earnings_body(n, as_of)
        parts.append(_frame(t, "earnings", 3, "Earnings playbook", "Earnings playbook", "", body, btn))
    return "".join(parts).replace(" id='sec-", " id='pos-sec-")


def next_html(t: str, agent: str) -> str:
    """One quiet 'then' line under a draft: the logical next step (and Talk it through when it could change the view)."""
    steps = drafts.NEXT.get(agent, [])
    btns = []
    if agent == "A6":
        btns.append(f"<a class='run ghost' href='#sec-{e(t)}-risks'>Write your rebuttals</a>")
    elif steps:
        label, a, req = steps[0]
        btns.append(f"<button class='run ghost' onclick=\"askAgent('{e(t)}','{a}',{e(json.dumps(req))})\">{e(label)} →</button>")
    if agent in drafts.TALK_WORTHY:
        btns.append(f"<button class='run ghost' onclick=\"talkIt('{e(t)}')\" title='Shown because this could change "
                    f"the thesis or how you see the position'>Talk it through</button>")
    if not btns:
        return ""
    return f"<div class='next'><div class='kick'>Then</div>{''.join(btns)}</div>"


def _age(when: dt.datetime) -> str:
    mins = int((dt.datetime.now() - when).total_seconds() // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min ago"
    if mins < 24 * 60:
        return f"{mins // 60} h ago"
    return f"{when:%-d %b}"


def n_dir_of(d: dict) -> Path:
    return d["dir"]


def drafts_html(t: str, waiting: list) -> str:
    if not waiting:
        return ("<p class='small muted'>No drafts waiting. New research lands here.</p>")
    out = []
    for d in waiting:
        sid = f"dsec_{t}_{d['file'].replace('.', '_')}"
        opts = "".join(f"<option value='{k}'{' selected' if k == d['section'] else ''}>{e(drafts.SECTION[k]['title'])}</option>"
                       for k in drafts.APPROVABLE)
        check = ""
        if d["check"] == "FAIL":
            check = (f"<div class='small warn' style='margin-bottom:8px'>The pod's check found {len(d['problems'])} "
                     f"problem(s): {e('; '.join(d['problems'][:2]))}</div>")
        asked = f"<div class='asked'>You asked: {e(d['request'][:200])}</div>" if d["request"] else ""
        verdict = drafts.verdict_line(d["text"])
        if verdict:
            asked += f"<div class='verdict'>{e(verdict)}</div>"
        hist = drafts.history(n_dir_of(d), d["file"]) if d.get("dir") else []
        if hist:
            asked += (f"<div class='small'><a href='#' onclick=\"changesDraft('{e(t)}','{e(d['file'])}');return false\">"
                      f"What changed since the run of {e(drafts.history_when(hist[0]))}</a>"
                      f"{f' · {len(hist)} earlier versions kept' if len(hist) > 1 else ''}</div>")
        out.append(
            f"<div class='dcard'><div class='top'><span class='kick'>{e(drafts.SECTION[d['section']]['title'])}</span>"
            f"<span class='when'>{e(_age(d['when']))}</span></div>"
            f"<h4>{e(d['who'])}{' · revised' if d['revision'] else ''}</h4>{asked}{check}"
            f"<p class='snip'>{e(_snip(drafts.deplumb(d['text']), 140))}</p>"
            f"<button class='run' onclick=\"reviewDraft('{e(t)}','{e(d['file'])}')\">Review side by side</button>"
            f"<button class='run ghost' onclick=\"draftAct('{e(t)}','{e(d['file'])}','approve')\">Approve</button>"
            f"<button class='run ghost' onclick=\"feedbackDraft('{e(t)}','{e(d['file'])}')\">Comment</button>"
            f"<div class='goes'>Goes into <select id='{e(sid)}' aria-label='Section'>{opts}</select> · "
            f"<a href='#' onclick=\"draftAct('{e(t)}','{e(d['file'])}','dismiss');return false\">Not useful</a></div>"
            f"{next_html(t, d['agent'])}</div>")
    return "".join(out)


def ask_html(t: str, have: bool, busy: str) -> str:
    """The prompt box at the top of the report. Send shows a confirm card first (who runs, what it reads, how long)."""
    warn = ("" if have else "<div class='small warn' style='margin-top:6px'>Claude Code isn't installed or signed in, "
                            "so requests can't run.</div>")
    spark = ("<svg class='spark' width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
             "stroke-width='1.6'><path d='M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z'/>"
             "<path d='M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z'/></svg>")
    send = ("<svg width='17' height='17' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' "
            "stroke-linejoin='round'><path d='M22 2L11 13M22 2l-7 20-4-9-9-4z'/></svg>")
    return (f"<div class='askwrap' id='askwrap_{e(t)}'><div class='askbar'>{spark}"
            f"<input id='ask_{e(t)}' placeholder='Ask Telesto to research, compare or update…' "
            f"onkeydown=\"if(event.key==='Enter')askPreview('{e(t)}')\" aria-label='Ask for something'>"
            f"<button class='go' onclick=\"askPreview('{e(t)}')\"{'' if have else ' disabled'} title='Send'>{send}</button>"
            f"</div><div id='askconfirm_{e(t)}'></div>"
            f"<div class='asknote'>The result comes back as a draft on the right. Nothing enters the report until you "
            f"approve it.</div>{warn}</div>")


def busy_line(t: str, cur: dict | None, pending: list) -> str:
    jobs = ([cur] if cur else []) + list(pending)
    mine = [j for j in jobs if j and j.get("ticker") == t]
    if not mine:
        return ""
    words = [f"{'The offensive research team' if j.get('kind') == 'offense' else drafts.AGENT_NAME.get(j.get('agent', ''), 'An agent')} "
             f"{'working now' if j is cur else 'waiting'}"
             for j in mine]
    return "In progress: " + ", ".join(words) + "."


_TOOL_LINE = re.compile(r"^\s*\[([A-Za-z]+)\]\s*(.*)$")


def plain_progress(lines: list[str]) -> str:
    """The run log in one plain line: what the helper is doing now and how much it has read. No paths, no tool names."""
    reads = searches = 0
    now = ""
    for ln in lines:
        m = _TOOL_LINE.match(ln)
        if not m:
            continue
        tool, what = m.group(1), m.group(2)
        if tool == "Read":
            reads += 1
            now = ("reading its research pack" if "/inputs/" in what else "reading a filing" if "/raw/" in what
                   else "reading its notes")
        elif tool in ("Grep", "Glob"):
            searches += 1
            now = "searching the filings"
        elif tool in ("Write", "Edit", "MultiEdit"):
            now = "writing the draft"
        elif tool == "Bash":
            now = "checking its sources" if "check_agent_output" in what else "doing a sum"
        elif tool in ("WebSearch", "WebFetch"):
            searches += 1
            now = "searching the web"
    if not now:
        return ""
    bits = [f"{reads} read{'s' if reads != 1 else ''}"] + ([f"{searches} search{'es' if searches != 1 else ''}"]
                                                          if searches else [])
    return f"Now {now} ({', '.join(bits)} so far)."


def _running_card(pod: Path, t: str, cur: dict | None, pending: list) -> str:
    """Quiet progress in the rail while an agent works: plain steps, and the last lines it wrote."""
    jobs = ([cur] if cur else []) + list(pending)
    mine = [j for j in jobs if j and j.get("ticker") == t]
    if not mine:
        return ""
    out = []
    for j in mine:
        if j.get("kind") == "offense":   # its own card shows the team's progress
            out.append(f"<div class='quietrun'><div class='kick'>{'Working now' if j is cur else 'Waiting its turn'}"
                       f"</div><h4 style='margin:8px 0 0'>Offensive research team</h4><div class='small muted'>"
                       f"Progress is in the Offensive research card below.</div></div>")
            continue
        who = drafts.AGENT_NAME.get(j.get("agent", ""), "An agent")
        if j is not cur:
            out.append(f"<div class='quietrun'><div class='kick'>Waiting its turn</div><h4 style='margin:8px 0 0'>"
                       f"{e(who)}</h4></div>")
            continue
        tail, started = "", ""
        runs = pod / "runs"
        live = sorted(runs.glob(f"*_{j.get('agent', '')}_{t}"), reverse=True)[:1] if runs.exists() else []
        if live and (live[0] / "log.txt").exists():
            lines = [ln for ln in (live[0] / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()
                     if ln.strip() and not ln.startswith("$ ")]
            tail = plain_progress(lines)
            try:
                started = json.loads((live[0] / "run.json").read_text(encoding="utf-8")).get("started", "")
            except (OSError, ValueError):
                started = ""
        reading = bool(live)
        steps = (f"<li class='done'>Checked it may start and gathered what it may read</li>"
                 f"<li class='{'now' if reading else ''}'>Reading the sources and writing the draft</li>"
                 f"<li>The pod checks every source tag</li><li>The draft lands in Drafts</li>")
        out.append(f"<div class='quietrun'><div class='kick'>Running quietly{(' · since ' + e(_when(started))) if started else ''}"
                   f"</div><h4 style='margin:8px 0 0'>{e(who)}</h4><ol>{steps}</ol>"
                   + (f"<div class='small muted' style='margin-top:8px'>{e(tail)}</div>" if tail else "") + "</div>")
    return "".join(out)


def rail_html(pod: Path, t: str, name_dir: Path, waiting: list, have: bool, cur=None, pending=()) -> str:
    """Drafts and Activity, folded into the report under the header. The chat lives only in the dock on the right
    (Zain, 2026-12-09: one chat window, not two); its Debate mode is the thesis debate."""
    k = len(waiting)
    running = _running_card(pod, t, cur, list(pending))
    tabs = (f"<div class='rtabs'><button data-k='drafts' onclick=\"railTab('{e(t)}','drafts')\">Drafts{f' · {k}' if k else ''}"
            f"</button><button data-k='activity' onclick=\"railTab('{e(t)}','activity')\">Activity</button></div>")
    label = (f"{k} draft{'s' if k != 1 else ''} waiting for you" if k else
             "Working on it now" if running else "Drafts and activity")
    return (f"<details class='rail tray' id='rail-{e(t)}'{' open' if (k or running) else ''}>"
            f"<summary><span>{e(label)}</span><span class='muted small'>Nothing enters the report until you approve "
            f"it</span></summary>{tabs}"
            f"<div class='rpane' data-k='drafts' id='drafts-{e(t)}'>{running}{drafts_html(t, waiting)}</div>"
            f"<div class='rpane' data-k='activity'>{_activity(pod, t, name_dir)}</div></details>")


def head_html(n: dict, g: dict, pod: Path, name_dir: Path, waiting: list, busy: bool, in_book: bool) -> str:
    t = n["ticker"]
    as_of = g.get("as_of") or dt.date.today()
    w = watch_info(pod, t)
    bits = stand_bits(n, g, name_dir)
    where = "In the book" if in_book else "Working on"
    sub = " · ".join(x for x in (where, bits["size"], n["status"], "pre-system" if n.get("legacy") else "",
                                 "held" if n.get("held") and not in_book else "") if x)
    px = ""
    if n.get("prices"):
        last = n["prices"][-1][1]
        chg = ""
        if len(n["prices"]) > 1 and n["prices"][-2][1]:
            pct = (last / n["prices"][-2][1] - 1) * 100
            chg = f"<span class='{'good' if pct >= 0 else 'crit'}'>{pct:+.1f}% last close</span>"
        px = f"<div class='px'><b>${last:,.2f}</b>{chg}</div>"
    lede = w.get("theme") or ""
    meta = [f"<span><b>Label</b>{bits['label']}</span>"]
    if bits["pl"]:
        meta.append(f"<span><b>From entry</b>{bits['pl']}</span>")
    vs = moves.vs_semis(pod, t, as_of)
    if vs and t != moves.BENCH:
        short = " · ".join(f"<span class='{'good' if r['gap'] >= 0 else 'crit'}'>{r['gap']:+.1f} pts</span> {e(r['label'])}"
                           for r in vs if r["label"] in ("today", "1 month"))
        meta.append(f"<span title='{e(moves.vs_line(vs))}. Points better or worse than the semis ETF (SMH) over the same "
                    f"days: shows whether the stock moved on its own or with the sector.'><b>Against semis</b>{short}</span>")
    lw = last_worked(name_dir)
    if lw:
        meta.append(f"<span><b>Last worked</b>{e(lw)}</span>")
    nc = next_catalyst(g, t, as_of)
    if nc:
        meta.append(f"<span><b>Next catalyst</b>{e(dashboard.strip_tags(nc))}</span>")
    if n["alerts"]:
        a = n["alerts"][0]
        meta.append(f"<span><b>Alert</b><span class='stag {dashboard.ALERT_TONE.get(a.kind, 'info')}' "
                    f"title='{e(dashboard.ALERT_MEANING.get(a.kind, a.message))}'>{e(a.kind)}</span></span>")
    words, btn = next_step(n, name_dir, waiting, busy)
    pos = (f"<button class='run ghost' onclick=\"openPosition('{e(t)}')\" title='Your rules sheet, risk line, "
           f"how to express it and the earnings playbook'>Rules and risk</button>")
    nextbar = (f"<div class='nextbar'><div class='w'><b>Next:</b> {e(words)}</div><div>{btn}{bits['call_btn']}{pos}</div></div>")
    return (f"<div class='cohead'><div><span class='tkbadge'>{e(t)}</span><span class='kick' style='display:inline'>"
            f"{e(sub)}</span><h1>{e(w.get('company') or t)}</h1>"
            + (f"<p class='lede'>{e(lede)}</p>" if lede else "") + f"</div>{px}</div>"
            f"<div class='meta'>{''.join(meta)}</div>{nextbar}")


def chart_markers(pod: Path, n: dict, as_of: dt.date) -> list[tuple[dt.date, str]]:
    """Dated events for the price chart: your calendar rows for this name (lock-ups, earnings...), the main
    catalyst in your rules sheet and the estimated next earnings, from a year back to 90 days ahead."""
    t = n["ticker"]
    lo, hi = as_of - dt.timedelta(days=365), as_of + dt.timedelta(days=90)
    out = []
    cal = pod / "desk" / "calendar.csv"
    if cal.exists():
        import csv as _csv
        with open(cal, newline="", encoding="utf-8") as f:
            for r in _csv.DictReader(f):
                if (r.get("ticker") or "").strip().upper() != t:
                    continue
                try:
                    d = dt.date.fromisoformat((r.get("date") or "")[:10])
                except ValueError:
                    continue
                if lo <= d <= hi:
                    out.append((d, dashboard.strip_tags(r.get("event") or "")[:70]))
    sh = n.get("sheet")
    cd = sh.date("main catalyst date") if sh else None
    if cd and lo <= cd <= hi:
        out.append((cd, "Main catalyst (your rules sheet)"))
    try:
        import earnings_dates
        for d, tk, _ in earnings_dates.upcoming(pod, {t}, as_of, 90):
            if not any("earn" in lab.lower() or "results" in lab.lower() for _, lab in out):
                out.append((d, "Earnings (estimated date)"))
    except Exception:
        pass
    seen, uniq = set(), []
    for d, lab in sorted(out):
        if (d, lab) not in seen:
            seen.add((d, lab))
            uniq.append((d, lab))
    return uniq[:10]


def _offense_card(pod: Path, t: str, have: bool) -> str:
    """The offensive research card (tools/offense.py). A broken run folder must never break the company page."""
    try:
        import offense
        return offense.card_html(pod, t, have)
    except Exception:
        return ""


def render(n: dict, g: dict, pod: Path, have: bool, cur=None, pending=(), extra_bottom: str = "",
           head_extra: str = "", left: str = "", in_book: bool = False) -> str:
    """One company: left = companies + 'On this page', middle = the report (Drafts and Activity folded under the header); the docked chat is on the right.
    left: the company chips (the same for every company); the outline is added here."""
    t = n["ticker"]
    name_dir = n["dir"]
    as_of = g.get("as_of") or dt.date.today()
    waiting = drafts.pending(pod, name_dir)
    waiting_in = {d["section"] for d in waiting}
    busy = busy_line(t, cur, list(pending))
    price = ""
    if n.get("prices"):
        import look
        _mk = chart_markers(pod, n, as_of)
        price = (f"<div class='rsec pricesec' id='sec-{e(t)}-price'>{theme.kicker('Price')}<h2 class='claim'>Price, with "
                 f"your lines and the dates that matter</h2>"
                 f"{dashboard.price_chart(n['prices'][-260:], n['lines'], markers=_mk)}"
                 f"{look.chart_data(n['prices'][-260:], n['lines'], _mk)}</div>")
    lnav = (f"<nav class='lnav' aria-label='Companies'>{left}<div class='kick'>On this page</div>"
            f"{outline_html(n, name_dir, waiting_in)}<a class='addco' href='#newname' "
            f"onclick=\"var d=document.getElementById('newname');if(d)d.open=true\">+ Add a company</a></nav>")
    return (f"<div class='namecard' id='name-{e(t)}'>{lnav}<div class='rep'>"
            + ask_html(t, have, busy)
            + head_html(n, g, pod, name_dir, waiting, bool(busy), in_book)
            + rail_html(pod, t, name_dir, waiting, have, cur, pending)
            + _offense_card(pod, t, have)
            + _context_banners(n, pod, as_of) + price
            + sections_html(n, name_dir, pod, waiting, as_of=as_of)
            + (f"<div class='rsec'>{theme.kicker('Files and journal')}<div style='margin-top:14px'>{head_extra}</div>"
               f"{extra_bottom}</div>" if extra_bottom or head_extra else "")
            + f"<template id='pos-{e(t)}'>{position_html(n, name_dir, waiting, as_of)}</template>"
            + "</div></div>")


CSS += limits.CSS
