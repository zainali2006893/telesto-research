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
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import drafts  # noqa: E402
import earnings  # noqa: E402
import limits  # noqa: E402
import read_throughs  # noqa: E402
import review  # noqa: E402
import structured_forms as sf  # noqa: E402

e = html.escape

CSS = """
.co-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:10px;margin-bottom:12px}
.co-head .lbl,.co .lbl{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:600}
.co-head h1{font-size:36px;margin:2px 0 0;letter-spacing:-.01em}
.stand{border:1px solid rgba(181,53,68,.65);border-radius:12px;background:linear-gradient(135deg,var(--card) 0%,#1E1639 100%);padding:14px 18px;margin-bottom:12px}
.stand .g{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px 18px;margin-top:8px}
.stand .k{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}.stand .v{font:600 20px/1.3 var(--serif)}
.secnav{position:sticky;top:62px;z-index:2;display:flex;flex-wrap:wrap;gap:4px;background:rgba(18,13,34,.92);backdrop-filter:blur(8px);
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
.sec .top{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap;padding-bottom:6px;border-bottom:1px solid rgba(47,39,84,.55)}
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
.bearcard.rebutted{border-color:rgba(79,209,165,.4)}
.sens-hit{background:rgba(147,166,255,.16);font-weight:700}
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
  if(j.ok){DR=null; closeDrawerClean();} after(j); }); }
function feedbackDraft(t,f){ DR={t:t,f:f}; drawer("<div class='head'><h2>Send feedback</h2><button class='run' onclick='sendFeedback()'>Send</button>"+
  "<button class='run ghost' onclick='closeDrawer()'>Close</button></div><div class='help'>Say what to change. The agent revises its draft and it comes back here.</div>"+
  "<textarea class='say' id='fbtext' placeholder='e.g. the second fact has no page number; drop the guidance section'></textarea>"); }
function sendFeedback(){ if(!DR) return; var v=document.getElementById('fbtext').value; if(!v.trim()){toast('Write your feedback first.');return;}
  api('/api/draft',{action:'feedback',ticker:DR.t,file:DR.f,text:v}).then(function(j){ if(j.ok){DR=null; closeDrawerClean();} after(j); }); }
function setLabel(t,v){ api('/api/label',{ticker:t,label:v}).then(after); }
function talkIt(t){ openChat('A0',t); }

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
  api('/api/earnings-card/save',{ticker:t,quarter:g('ec_q'),meta:{print_date:g('ec_pd'),implied_move:g('ec_im'),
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
    call = n.get("call")
    if call and not (call.get("outcome") or "").strip():
        cid = call.get("call_id", "")
        call_box = (f"<div class='small'>{e(call.get('direction', ''))} · {e(call.get('confidence_pct', ''))}% conf</div>"
                    f"<button class='run ghost' onclick=\"closeCallModal('{e(cid)}','{e(t)}')\">Close call</button>")
    else:
        call_box = f"<button class='run ghost' onclick=\"openCallModal('{e(t)}')\">Log call</button>"
    words, btn = next_step(n, name_dir, waiting, busy)
    return (f"<div class='stand'><div class='lbl'>Where we stand</div><div class='g'>"
            f"<div><div class='k'>Position</div><div class='v'>{e(size)}</div></div>"
            f"<div><div class='k'>Profit or loss from entry</div><div class='v'>{plh}</div></div>"
            f"<div><div class='k'>Alert</div><div class='small'>{alert}</div></div>"
            f"<div><div class='k'>Label (yours)</div><div>{label}</div></div>"
            f"<div><div class='k'>Thesis call</div><div>{call_box}</div></div>"
            f"<div style='grid-column:span 2'><div class='k'>One next step</div><div class='small'>{e(words)}</div>{btn}</div>"
            f"</div></div>")


def _context_banners(n: dict, pod: Path, as_of: dt.date) -> str:
    """Restore read-throughs since last look, new raw files, and thesis drift warnings at the top of the company page."""
    t = n["ticker"]
    out = []
    dr = review.drift(n["dir"], as_of)
    if dr:
        out.append(f"<div class='banner'>Thesis drift: {e(dr)}</div>")
    seen = review.last_seen(pod, t)
    since = seen.date() if seen else as_of - dt.timedelta(days=14)
    rts = read_throughs.for_name(pod, t, since)
    if rts:
        rows = "".join(
            f"<li><b>{e(r['source'])}</b> ({e(r['date'])}): {e(r['headline'])} "
            f"<span class='muted'>· {e(r['relation'])}</span></li>" for r in rts[:4]
        )
        out.append(f"<details class='card new' id='rt-{e(t)}'><summary><b>Supply chain: {len(rts)} read-through"
                   f"{'' if len(rts) == 1 else 's'}</b> <span class='small muted'>since {since:%d %b}</span></summary>"
                   f"<ul class='small'>{rows}</ul></details>")
    if seen:
        items = review.changes_since(n["dir"], pod, seen)
        if items:
            out.append(f"<div class='new small' style='margin-bottom:8px'><b>New since you last looked</b> "
                       f"({seen:%d %b %H:%M}): {e('; '.join(items[:6]))}</div>")
    return "".join(out)


def _zain_section(s: dict, t: str, name_dir: Path) -> str:
    rel = f"names/{t}/{s['file']}"
    p = name_dir / s["file"]
    extra_btn = (f"<button class='run ghost' onclick=\"openRules('{e(t)}')\">Edit rules &amp; status</button> "
                 if s["key"] == "rules" else "")
    edit = f"{extra_btn}<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button>"
    if not drafts.zain_filled(name_dir, s["file"]):
        return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Only you write this {extra_btn}</span></div>"
                f"<div class='empty'><span>{e(s['empty'])}</span><div>{extra_btn}"
                f"<button class='run' onclick=\"editFile('{e(rel)}')\">{e(s['btn'])}</button></div></div>")
    text = p.read_text(encoding="utf-8", errors="replace")
    return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Zain · {_mtime(p)} {edit}</span></div>"
            f"<div class='body'>{dashboard.md(text, compact_tags=True)}</div>")


def _ai_section(s: dict, t: str, name_dir: Path, waiting_in: set) -> str:
    a = drafts.approved(name_dir, s["key"])
    tray = (f"<div class='small warn' style='margin-top:6px'>A new draft for this section is waiting in the "
            f"<a href='#drafts-{e(t)}'>Drafts tray</a>.</div>") if s["key"] in waiting_in else ""
    if a:
        return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>{e(a['by'])} · {e(_when(a['when']))}</span></div>"
                f"{tray}<div class='body'>{dashboard.md(a['text'], compact_tags=True)}</div>")
    if tray:
        return f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Draft waiting</span></div>{tray}"
    btn = (f"<button class='run' onclick=\"askAgent('{e(t)}','{s['agent']}',{e(json.dumps(s.get('request', '')))})\">"
           f"{e(s['btn'])}</button>") if s.get("btn") else ""
    return (f"<div class='top'><h3>{e(s['title'])}</h3><span class='by'>Empty</span></div>"
            f"<div class='empty'><span>{e(s['empty'])}</span>{btn}</div>")


def _street_extra(n: dict, as_of: dt.date) -> str:
    t = n["ticker"]
    nums = dashboard.render_numbers(n, as_of)
    btn = f"<button class='run ghost' onclick=\"openEstimates('{e(t)}')\">Edit my estimates</button>"
    if not nums:
        return f"<div class='subpanel small muted'>No estimates entered yet. {btn}</div>"
    return f"<div class='subpanel'>{nums}<div style='margin-top:6px'>{btn}</div></div>"


def _rdcf_widget(n: dict, pod: Path) -> str:
    t = n["ticker"]
    last = n["prices"][-1][1] if n.get("prices") else None
    d = sf.load_reverse_dcf(pod, n["dir"], last)
    return (
        f"<div class='rdcf' id='rdcf_{e(t)}'><div class='row' style='align-items:center'>"
        f"<b>Interactive Reverse DCF</b><span class='small muted'>What yearly revenue growth does today's price already assume? Money in $m, shares in millions, rates as decimals (0.15 = 15%).</span></div>"
        f"<div class='rdcf-grid'>"
        f"<div><label>Price ($)</label><input data-k='price' value='{e(str(d.get('price', '')))}'></div>"
        f"<div><label>Diluted shares (m)</label><input data-k='shares' value='{e(str(d.get('shares', '')))}' placeholder='e.g. 300'></div>"
        f"<div><label>Net debt ($m; net cash is negative)</label><input data-k='net_debt' value='{e(str(d.get('net_debt', 0)))}'></div>"
        f"<div><label>LTM revenue ($m)</label><input data-k='revenue' value='{e(str(d.get('revenue', '')))}' placeholder='e.g. 1500'></div>"
        f"<div><label>Free cash flow margin now</label><input data-k='margin_now' value='{e(str(d.get('margin_now', 0.15)))}'></div>"
        f"<div><label>Margin it reaches</label><input data-k='margin_target' value='{e(str(d.get('margin_target', 0.25)))}'></div>"
        f"<div><label>Years</label><input data-k='years' value='{e(str(d.get('years', 5)))}'></div>"
        f"<div><label>Discount rate</label><input data-k='discount' value='{e(str(d.get('discount', 0.10)))}'></div>"
        f"<div><label>Your growth (optional)</label><input data-k='your_growth' value='{e(str(d.get('your_growth', '')))}' placeholder='0.25'></div>"
        f"</div><div><button class='run' onclick=\"runRdcf('{e(t)}',false)\">Calculate implied growth</button>"
        f"<button class='run ghost' onclick=\"runRdcf('{e(t)}',true)\">Save assumptions</button></div>"
        f"<div id='rdcf_out_{e(t)}'></div></div>"
    )


def _facts_extra(n: dict, as_of: dt.date) -> str:
    if not n.get("metrics"):
        return ""
    rows = []
    for k, (d, v, src) in sorted(n["metrics"].items()):
        old = (as_of - d).days > dashboard.STALE_METRIC_DAYS
        rows.append(f"<tr{' class=stale' if old else ''}><td>{e(k)}</td><td class='mono'>{v:g}</td>"
                    f"<td>{d.isoformat()}</td><td class='small'>{e(src)}</td></tr>")
    return (f"<details class='subpanel' id='metrics-{e(n['ticker'])}'><summary class='small'><b>Reported metrics "
            f"(metrics.csv · {len(n['metrics'])})</b></summary><div class='scroll'><table><thead><tr><th>Metric</th>"
            f"<th>Value</th><th>Public on</th><th>Source</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>")


def _bear_cards(n: dict) -> str:
    bears = n.get("bear") or []
    if not bears:
        return ""
    t = n["ticker"]
    done = sum(b["rebutted"] for b in bears)
    cards = []
    for b in bears:
        state = '<span class="pill good">rebutted</span>' if b["rebutted"] else '<span class="pill warn">needs rebuttal</span>'
        steps = (f"<details><summary class='small'>Reasoning ({len(b['reasoning'])} steps)</summary><ol class='small'>"
                 + "".join(f"<li>{dashboard.inline(x, True)}</li>" for x in b["reasoning"]) + "</ol></details>"
                 if b.get("reasoning") else "")
        reb_val = "" if not b["rebutted"] else b["rebuttal"]
        btn_lbl = "Edit rebuttal" if b["rebutted"] else "Write rebuttal"
        cards.append(
            f"<div class='bearcard{' rebutted' if b['rebutted'] else ''}'>"
            f"<div class='row'><b>{e(b['persona'])}</b><span class='mono small'>{e(b['probability'])}</span></div>"
            f"<p class='small' style='margin:6px 0'>{dashboard.inline(b['argument'], True)}</p>{steps}"
            f"<p class='small muted'><b>Falsification:</b> {dashboard.inline(b['test'], True)}</p>"
            f"<div class='row' style='align-items:center'>{state}"
            f"<button class='run ghost' onclick=\"rebutBear('{e(t)}',{e(json.dumps(b['persona']))},{e(json.dumps(reb_val))})\">"
            f"{btn_lbl}</button></div>"
            + (f"<p class='small' style='margin:6px 0 0'><b>Your rebuttal:</b> {dashboard.inline(b['rebuttal'])}</p>" if b["rebutted"] else "")
            + "</div>"
        )
    return (f"<div class='subpanel'><div class='row' style='margin-bottom:8px'><b>Bear panel &amp; your rebuttals</b>"
            f"<span class='small muted'>{done} of {len(bears)} rebutted</span></div>"
            f"<div class='grid2'>{''.join(cards)}</div></div>")


def _earnings_section(n: dict, as_of: dt.date) -> str:
    t = n["ticker"]
    cards = [c for c in (n.get("cards") or []) if not c.stem.endswith("_score")]
    btn = f"<button class='run ghost' onclick=\"openCardModal('{e(t)}')\">New earnings card</button>"
    if not cards:
        return (f"<div class='top'><h3>Earnings playbook</h3><span class='by'>Empty</span></div>"
                f"<div class='empty'><span>Track consensus expectations, your must-see lines, options implied move, and "
                f"your pre-print plan before earnings.</span>{btn}</div>")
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
    return f"<div class='top'><h3>Earnings playbook</h3><span class='by'>{len(cards)} card(s) {btn}</span></div><div class='body'>{''.join(parts)}</div>"


def _sentiment(t: str, name_dir: Path, pod: Path) -> str:
    parts = []
    sp = name_dir / "packet" / "short_panel.md"
    if sp.exists():
        parts.append(f"<details><summary>Short interest, borrow cost, insider sales <span class='by'>· {_mtime(sp)}"
                     f"</span></summary>{dashboard.md(sp.read_text(encoding='utf-8', errors='replace'), compact_tags=True)}</details>")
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
            f"<span class='by'>· {_mtime(rt)}</span></summary>"
            f"{dashboard.md(rt.read_text(encoding='utf-8', errors='replace'), compact_tags=True)}</details>")


def _log(name_dir: Path) -> str:
    rows = drafts.log_entries(name_dir, 12)
    raw = sorted((p.name for p in (name_dir / "raw").glob("20*") if p.is_dir()), reverse=True)[:3] \
        if (name_dir / "raw").exists() else []
    items = [f"<li>{e(_when(r['when']))} · {e(r['what'])}</li>" for r in rows]
    items += [f"<li>{e(d)} · Files added to raw/</li>" for d in raw]
    body = f"<ul class='small'>{''.join(items)}</ul>" if items else \
        f"<div class='empty'><span>{e(drafts.SECTION['log']['empty'])}</span></div>"
    return f"<div class='top'><h3>Log</h3><span class='by'>Automatic</span></div>{body}"


def _section_nav(n: dict, name_dir: Path, waiting_in: set) -> str:
    t = n["ticker"]
    links = []
    for s in drafts.SECTIONS:
        k = s["key"]
        if s.get("hide_empty") and not drafts.approved(name_dir, k):
            continue
        if s["who"] == "zain":
            filled = drafts.zain_filled(name_dir, s["file"])
        elif k == "sentiment":
            filled = (name_dir / "packet" / "short_panel.md").exists()
        elif k == "log":
            filled = bool(drafts.log_entries(name_dir, 1))
        else:
            filled = bool(drafts.approved(name_dir, k))
        cls = "wait" if k in waiting_in else "has" if filled else ""
        short = {"What the street thinks": "Street", "Management track record": "Mgmt",
                 "Sentiment and positioning": "Sentiment", "Signals and read-throughs": "Signals",
                 "Risks and bear case": "Bears", "How to express it": "Express",
                 "Signposts and exit rules": "Rules", "Limits to growth": "Limits"}.get(s["title"], s["title"])
        links.append(f"<a class='{cls}' href='#sec-{e(t)}-{k}'><i class='dot'></i>{e(short)}</a>")
    links.append(f"<a class='{'has' if n.get('cards') else ''}' href='#sec-{e(t)}-earnings'><i class='dot'></i>Earnings</a>")
    return f"<nav class='secnav' aria-label='Report sections'>{''.join(links)}</nav>"


def sections_html(n: dict, name_dir: Path, pod: Path, waiting: list = (), as_of: dt.date | None = None) -> str:
    t = n["ticker"]
    as_of = as_of or dt.date.today()
    waiting_in = {d["section"] for d in waiting}
    out = []
    for s in drafts.SECTIONS:
        if s["who"] == "zain":
            inner = _zain_section(s, t, name_dir)
            if s["key"] == "rules" and n.get("rules"):
                rows = "".join(f"<tr><td>{e(r['rule'].type)}</td><td>{e(r['rule'].text if hasattr(r['rule'], 'text') else str(r['rule']))}"
                               f"</td><td>{e(r['latest'])}</td><td>{'<b class=crit>hit</b>' if r['met'] else ''}</td></tr>"
                               for r in n["rules"])
                inner += (f"<details open><summary>Each rule against the latest number</summary><table><tr><th>Type</th>"
                          f"<th>Rule</th><th>Latest</th><th></th></tr>{rows}</table></details>")
        elif s["key"] == "sentiment":
            inner = _sentiment(t, name_dir, pod)
        elif s["key"] == "log":
            inner = _log(name_dir)
        else:
            if s.get("hide_empty") and not drafts.approved(name_dir, s["key"]):
                continue
            inner = _ai_section(s, t, name_dir, waiting_in)
            if s["key"] == "street":
                inner += _street_extra(n, as_of)
            if s["key"] == "valuation":
                inner += _rdcf_widget(n, pod)
            if s["key"] == "facts":
                inner += _facts_extra(n, as_of)
            if s["key"] == "risks":
                inner += _bear_cards(n)
            if s["key"] == "signals":
                inner += _signals_extra(name_dir)
            if s["key"] == "limits":
                inner = _limits_section(inner, name_dir)
        out.append(f"<div class='sec' id='sec-{e(t)}-{s['key']}'>{inner}</div>")
        if s["key"] == "rules":
            out.append(f"<div class='sec' id='sec-{e(t)}-earnings'>{_earnings_section(n, as_of)}</div>")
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
        btns.insert(0, f"<a class='run ghost' style='text-decoration:none' href='#sec-{e(t)}-risks'>"
                       "Write your rebuttals</a>")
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
            f"<details><summary>Read it all</summary><div class='md'>{dashboard.md(d['text'], compact_tags=True)}</div></details>"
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
    as_of = g.get("as_of") or dt.date.today()
    waiting = drafts.pending(pod, name_dir)
    waiting_in = {d["section"] for d in waiting}
    busy = busy_line(t, cur, list(pending))
    tags = "".join(f"<span class='pill'>{e(x)}</span> " for x in
                   ([n["status"]] + (["held"] if n.get("held") else []) + (["pre-system"] if n.get("legacy") else [])))
    price = ""
    if n.get("prices"):
        price = (f"<div class='sec'><details open><summary><b>Price, with your entry and loss lines</b></summary>"
                 f"{dashboard.price_chart(n['prices'], n['lines'])}</details></div>")
    return (f"<div class='namecard' id='name-{e(t)}'>"
            f"<div class='co-head'><div><div class='lbl'>Company page · the fund's view</div><h1>{e(t)}</h1></div>"
            f"<div>{tags}</div></div>{head_extra}"
            + _context_banners(n, pod, as_of)
            + stand_html(n, g, name_dir, waiting, bool(busy))
            + _section_nav(n, name_dir, waiting_in)
            + "<div class='co'><div class='main'>" + sections_html(n, name_dir, pod, waiting, as_of=as_of) + price + extra_bottom + "</div>"
            + "<div class='side'>" + ask_html(t, have, busy)
            + f"<div class='sec' id='drafts-{e(t)}'><div class='lbl'>Drafts tray"
            f"{f' · {len(waiting)} waiting' if waiting else ''}</div>{drafts_html(t, waiting)}</div>"
            + "</div></div></div>")


CSS += limits.CSS
