"""One door out: every draft from every company in one review queue, worked through with the keyboard. No AI.

Why (Zain, 2026-12-08, user-flow pass): drafts landed in a separate Drafts tray on each company page, so reviewing a
night's work meant visiting every company in turn. The queue puts them all in one place, in a sensible order:
    1. answers to something you asked (the draft's run carries your request)
    2. drafts on names you hold
    3. the rest, newest first
Each draft opens side by side with what the report says now (the same view as the company page), and the keys are:
    J / K   next / previous draft          A   approve into the report
    E       edit it myself, then approve     C   comment (the helper revises it)
    S       set aside                        Esc close
Nothing changes in how approval works: a draft enters the report only when you approve it (house rule 1).

Usage:
    python3 tools/review_queue.py      # print the queue
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import drafts  # noqa: E402

POD = Path(__file__).resolve().parent.parent


def _held(pod: Path) -> set[str]:
    try:
        import positions
        return set(positions.load_latest(pod, dt.date.today())[1])
    except Exception:
        return set()


def items(pod: Path = POD) -> list[dict]:
    """Every pending draft across the pod, in review order."""
    held = _held(pod)
    out = []
    names = pod / "names"
    for nd in sorted(names.iterdir()) if names.exists() else []:
        if not nd.is_dir() or not (nd / "agents").exists():
            continue
        for d in drafts.pending(pod, nd):
            t = nd.name.upper()
            asked = bool((d.get("request") or "").strip())
            rank = 0 if asked else (1 if t in held else 2)
            out.append({"ticker": nd.name, "file": d["file"], "who": d["who"],
                        "section": drafts.SECTION[d["section"]]["title"] if d["section"] in drafts.SECTION else d["section"],
                        "when": d["when"].strftime("%a %d %b %H:%M"), "ts": d["when"].timestamp(),
                        "verdict": drafts.verdict_line(d["text"], fallback=True),
                        "asked": (d.get("request") or "").strip()[:200], "held": t in held,
                        "revision": d["revision"], "problems": len(d.get("problems") or []), "rank": rank})
    try:   # proposed changes to your valuation assumptions, one item each (tools/valuation_proposals.py)
        import valuation_proposals
        for p in valuation_proposals.all_pending(pod):
            c = valuation_proposals.card(p)
            c["held"] = p["ticker"].upper() in held
            c["rank"] = 1 if c["held"] else 2
            out.append(c)
    except Exception:
        pass
    out.sort(key=lambda x: (x["rank"], -x["ts"]))
    return out


def api_list(pod: Path = POD) -> dict:
    xs = items(pod)
    return {"ok": True, "items": xs, "message": f"{len(xs)} draft{'s' if len(xs) != 1 else ''} to review."}


def count(pod: Path = POD) -> int:
    return len(items(pod))


JS = r"""
/* ---------- One review queue (tools/review_queue.py) ---------- */
var RQ=null;
function openReview(){ api('/api/review/list',{}).then(function(j){ if(!j.ok){toast(j.message);return;}
  if(!j.items.length){ toast('Nothing to review.'); return; }
  RQ={items:j.items,i:0}; rqShow(); }); }
function rqWhy(x){ var bits=[];
  if(x.asked) bits.push('You asked: '+x.asked);
  else if(x.held) bits.push('A name you hold');
  if(x.revision) bits.push('a new version of a draft you saw before');
  if(x.problems) bits.push(x.problems+' check warning'+(x.problems>1?'s':''));
  return bits.join(' · '); }
function rqList(){ return RQ.items.map(function(y,k){ return "<button class='rqdot"+(k===RQ.i?' on':'')+"' title='"+
    esc(y.ticker+' · '+y.section)+"' onclick='RQ.i="+k+";rqShow()'>"+esc(y.ticker)+" · "+esc(y.section)+"</button>"; }).join(''); }
function rqProposal(x){
  var steps=(x.reasoning||[]).map(function(s){ return '<li>'+esc(s)+'</li>'; }).join('');
  drawer("<div class='head rqhead'><h2>Review queue <span class='muted'>· "+(RQ.i+1)+" of "+RQ.items.length+"</span></h2>"+
    "<button class='run' onclick=\"rqAct('approve')\">Approve <kbd>A</kbd></button>"+
    "<button class='run ghost' onclick=\"rqAct('edit')\">Use my number <kbd>E</kbd></button>"+
    "<button class='run ghost' onclick=\"rqAct('dismiss')\">Reject <kbd>S</kbd></button>"+
    "<button class='run ghost' onclick='rqClose()' aria-label='Close'>&#x2715; <kbd>Esc</kbd></button></div>"+
    "<div class='rqlist'>"+rqList()+"</div>"+
    "<div class='rqtitle'><b>"+esc(x.ticker)+" · "+esc(x.section)+"</b> <span class='small muted'>"+esc(x.who)+" · "+esc(x.when)+"</span></div>"+
    "<p class='rqverdict'>"+esc(x.verdict)+"</p>"+
    "<div class='vtiles'><div class='vtile'><div class='kicker'>Your value now</div><div class='v'>"+esc(x.value_before||'–')+"</div></div>"+
    "<div class='vtile yours'><div class='kicker'>If you approve</div><div class='v'>"+esc(x.value_after||'–')+"</div></div>"+
    "<div class='vtile'><div class='kicker'>Priced in</div><div class='v'>"+esc(x.priced||'–')+"</div><div class='s'>"+esc(x.toward||'')+"</div></div>"+
    "<div class='vtile'><div class='kicker'>Today's price</div><div class='v'>"+esc(x.price||'–')+"</div></div></div>"+
    "<p class='small'><b>Fact:</b> "+(x.fact_html||esc(x.fact))+"</p><p class='small'><b>Arithmetic:</b> "+esc(x.arithmetic)+"</p>"+
    "<ol class='small reasoning'>"+steps+"</ol>"+
    "<div class='small'>Your own number instead: <input id='rqval' size='8' placeholder='"+esc(x.new)+"'> then <kbd>E</kbd>. "+
    "Only the Value cell of that row changes; your reason stays as you wrote it, and the log keeps the fact.</div>");
  document.body.classList.add('drawer-wide'); document.getElementById('drawer').classList.add('rq'); }
function rqShow(){ if(!RQ) return; var x=RQ.items[RQ.i]; if(!x){ rqDone(); return; }
  if(x.kind==='proposal'){ rqProposal(x); return; }
  api('/api/draft',{action:'compare',ticker:x.ticker,file:x.file,section:''}).then(function(j){
  if(!RQ) return; if(!j.ok){ toast(j.message); return; }
  var n=RQ.items.length, list=RQ.items.map(function(y,k){ return "<button class='rqdot"+(k===RQ.i?' on':'')+"' title='"+
    esc(y.ticker+' · '+y.section)+"' onclick='RQ.i="+k+";rqShow()'>"+esc(y.ticker)+" · "+esc(y.section)+"</button>"; }).join('');
  drawer("<div class='head rqhead'><h2>Review queue <span class='muted'>· "+(RQ.i+1)+" of "+n+"</span></h2>"+
    "<button class='run' onclick=\"rqAct('approve')\">Approve <kbd>A</kbd></button>"+
    "<button class='run ghost' onclick=\"rqAct('edit')\">Edit <kbd>E</kbd></button>"+
    "<button class='run ghost' onclick=\"rqAct('comment')\">Comment <kbd>C</kbd></button>"+
    "<button class='run ghost' onclick=\"rqAct('dismiss')\">Set aside <kbd>S</kbd></button>"+
    "<button class='run ghost' onclick='rqClose()' aria-label='Close'>&#x2715; <kbd>Esc</kbd></button></div>"+
    "<div class='rqlist'>"+list+"</div>"+
    "<div class='rqtitle'><b>"+esc(x.ticker)+" · "+esc(x.section)+"</b> <span class='small muted'>"+esc(x.who)+" · "+esc(x.when)+"</span></div>"+
    (x.verdict?"<p class='rqverdict'>"+esc(x.verdict)+"</p>":"")+
    (rqWhy(x)?"<div class='small muted'>"+esc(rqWhy(x))+"</div>":"")+
    "<div class='help'>"+esc(j.summary)+" <span class='rqkeys'><kbd>J</kbd> next · <kbd>K</kbd> previous</span></div>"+
    "<div class='sbskey'><span><i style='background:#FBECEE'></i>Taken out</span><span><i style='background:#E9F4EE'></i>New</span>"+
    "<span><i style='background:#FFE9A8'></i>Changed words or numbers</span></div>"+
    "<div class='sbs'><div><div class='kick' style='margin-bottom:10px'>In the report now</div>"+j.left+"</div>"+
    "<div class='prop'><div class='kick' style='margin-bottom:10px'>Proposed</div>"+j.right+"</div></div>");
  document.body.classList.add('drawer-wide'); document.getElementById('drawer').classList.add('rq'); }); }
function rqDone(){ rqClose(); toast('All drafts reviewed.'); refresh(true); }
function rqClose(){ RQ=null; var d=document.getElementById('drawer'); if(d) d.classList.remove('rq'); closeDrawerClean(); }
function rqMove(k){ if(!RQ) return; RQ.i=Math.max(0,Math.min(RQ.items.length-1,RQ.i+k)); rqShow(); }
function rqAct(act){ if(!RQ) return; var x=RQ.items[RQ.i]; if(!x) return;
  if(x.kind==='proposal'){
    if(act==='comment'){ toast('For a proposal: approve it, use your own number, or reject it.'); return; }
    var v=(document.getElementById('rqval')||{}).value||'';
    if(act==='edit'&&!v.trim()){ var el=document.getElementById('rqval'); if(el) el.focus(); toast('Type your number first.'); return; }
    api('/api/proposal',{action:act==='dismiss'?'reject':act,ticker:x.ticker,id:x.id,value:v}).then(function(j){
      toast(j.message); if(!j.ok||!RQ) return; RQ.items.splice(RQ.i,1);
      if(RQ.i>=RQ.items.length) RQ.i=RQ.items.length-1;
      if(!RQ.items.length){ rqDone(); return; } rqShow(); });
    return; }
  if(act==='edit'){ RQ=null; editDraft(x.ticker,x.file); return; }
  if(act==='comment'){ RQ=null; feedbackDraft(x.ticker,x.file); return; }
  api('/api/draft',{action:act,ticker:x.ticker,file:x.file,section:''}).then(function(j){
    toast(j.message||(act==='approve'?'Approved.':'Set aside.'));
    if(!j.ok||!RQ) return; RQ.items.splice(RQ.i,1);
    if(RQ.i>=RQ.items.length) RQ.i=RQ.items.length-1;
    if(!RQ.items.length){ rqDone(); return; } rqShow(); }); }
document.addEventListener('keydown',function(ev){
  if(RQ&&ev.target&&ev.target.id==='rqval'){ if(ev.key==='Enter'){ ev.preventDefault(); rqAct('edit'); } return; }
  if(ev.metaKey||ev.ctrlKey||ev.altKey||typing()) return;
  var k=ev.key.toLowerCase();
  if(!RQ){ if(k==='r'&&!drawerOpen()){ ev.preventDefault(); openReview(); } return; }
  if(k==='j'){ ev.preventDefault(); rqMove(1); }
  else if(k==='k'){ ev.preventDefault(); rqMove(-1); }
  else if(k==='a'){ ev.preventDefault(); rqAct('approve'); }
  else if(k==='e'){ ev.preventDefault(); rqAct('edit'); }
  else if(k==='c'){ ev.preventDefault(); rqAct('comment'); }
  else if(k==='s'){ ev.preventDefault(); rqAct('dismiss'); }
  else if(k==='escape'){ RQ=null; var d=document.getElementById('drawer'); if(d) d.classList.remove('rq'); }
});
"""

CSS = (".rqhead{flex-wrap:wrap;gap:8px}.rqhead kbd,.rqkeys kbd{font:11px/1 ui-monospace,monospace;border:1px solid var(--line);"
       "border-radius:4px;padding:2px 5px;margin-left:4px;opacity:.75}.rqlist{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 12px}"
       ".rqdot{font-size:12px;padding:3px 8px;border-radius:999px;border:1px solid var(--line);background:transparent;cursor:pointer}"
       ".rqdot.on{background:var(--accent);border-color:var(--accent);color:#fff}.rqtitle{font-size:15px;margin:4px 0}"
       ".rqverdict{font-size:15px;line-height:1.45;margin:6px 0 8px}.rqkeys{margin-left:8px;white-space:nowrap}")


def main(argv=None) -> int:
    xs = items(POD)
    if not xs:
        print("Nothing to review.")
        return 0
    for i, x in enumerate(xs, 1):
        tag = "you asked" if x["asked"] else ("held" if x["held"] else "")
        print(f"{i:>2}. {x['ticker']} · {x['section']} ({x['who']}, {x['when']}){' · ' + tag if tag else ''}")
        if x["verdict"]:
            print(f"    {x['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
