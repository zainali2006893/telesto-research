"""The 2027 look: a calm workspace instead of a magazine. Loaded last, so it overrides the older styles.

What it changes (Zain approved 2026-12-08, from the research doc sections "Look and feel" and "Motion and
interaction spec"):
    - a left sidebar for the tabs (icons only on narrower screens), so the page gets the full height
    - Inter at 13 to 14 px with tabular numbers (digits line up in columns); serif only inside research reports
    - warm greys with one accent colour, no purple gradients, and a dark mode (button in the sidebar, or D)
    - motion with a job: pages fade in, the inspector slides, buttons press; two curves, nothing over 300 ms,
      only transform and opacity; everything still when the Mac asks for reduced motion
    - TradingView Lightweight Charts for the company price chart (Apache 2.0, credit link on the chart); the
      old drawn chart stays underneath for when JavaScript is off
Fonts and the chart library are vendored in assets/vendor/ so the app still works offline.

No AI, no network. Information only.
"""
from __future__ import annotations

import json
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
VENDOR = {"inter-latin-wght-normal.woff2": "font/woff2",
          "lightweight-charts.standalone.production.js": "application/javascript; charset=utf-8"}


def vendor_file(pod: Path, name: str) -> tuple[bytes, str] | None:
    """A file from assets/vendor/ if it is on the short list, else None."""
    if name not in VENDOR:
        return None
    for root in (pod, POD):
        f = root / "assets" / "vendor" / name
        if f.is_file():
            return f.read_bytes(), VENDOR[name]
    return None


def chart_data(prices, lines: dict, markers=None) -> str:
    """The numbers behind the company price chart, for Lightweight Charts. Embedded as JSON next to the old chart."""
    data = {"px": [[d.isoformat(), round(float(c), 4)] for d, c in prices if c is not None],
            "lines": {k: float(v) for k, v in (lines or {}).items() if v},
            "marks": [[d.isoformat(), str(lab)[:40]] for d, lab in (markers or [])]}
    return ("<script type='application/json' class='lwc-data'>"
            + json.dumps(data).replace("<", "\\u003c") + "</script>")


HEAD = ("<link rel='preload' href='/assets/vendor/inter-latin-wght-normal.woff2' as='font' type='font/woff2' crossorigin>"
        "<script>try{var _t=localStorage.getItem('look');if(_t)document.documentElement.setAttribute('data-theme',_t);}"
        "catch(x){}</script>")

CSS = r"""
@font-face{font-family:"Inter";font-style:normal;font-weight:100 900;font-display:swap;
  src:url('/assets/vendor/inter-latin-wght-normal.woff2') format('woff2')}
:root{--bg:#F7F6F3;--card:#FFFFFF;--card2:#F1EFEA;--line:#E6E3DD;--ink:#1C1B18;--ink2:#4C4943;--muted:#8A867E;
  --accent:#4A47A3;--link:#4A47A3;--good:#2E7D57;--warn:#A86A12;--crit:#C2414D;--info:#5B6577;--brand-red:#C2414D;
  --navy:#17142E;--side:#17142E;--side-ink:#C9C5BC;--side-on:#FFFFFF;--grad:#1B1A18;
  --ease-out:cubic-bezier(.2,.8,.2,1);--ease-io:cubic-bezier(.4,0,.2,1);--t-s:120ms;--t-m:220ms;--t-l:280ms;
  --side-w:216px;color-scheme:light}
html[data-theme=dark]{--bg:#141413;--card:#1C1C1A;--card2:#24231F;--line:#2F2E2A;--ink:#ECEAE4;--ink2:#BDB9B0;
  --muted:#8C887F;--accent:#A5A2F2;--link:#B1AEF5;--good:#5CBB8A;--warn:#D9A24A;--crit:#E8737D;--info:#9AA6BA;
  --brand-red:#E8737D;--side:#100E20;color-scheme:dark}
body{font:13.5px/1.55 "Inter",system-ui,-apple-system,"Helvetica Neue",sans-serif;font-feature-settings:"cv11","ss01";
  font-variant-numeric:tabular-nums;letter-spacing:-.003em;background:var(--bg);color:var(--ink)}
table,td,th,.num,.tile .v,.price,.mkts{font-variant-numeric:tabular-nums}

/* sidebar instead of top tabs */
header.top{position:fixed;left:0;top:0;bottom:0;width:var(--side-w);min-height:0;padding:18px 12px;flex-direction:column;
  align-items:stretch;flex-wrap:nowrap;gap:18px;justify-content:flex-start;padding-right:12px;background:var(--side);border-right:1px solid rgba(255,255,255,.06);z-index:6}
header.top .brand{padding:2px 8px}header.top .brand .wm{font:600 15px/1.2 "Inter",system-ui,sans-serif;letter-spacing:-.01em}
header.top .sub{display:none}
nav.tabs{flex-direction:column;margin:0 !important;gap:1px;align-self:stretch;flex-wrap:nowrap}
nav.tabs a{min-height:34px;padding:0 10px;border-radius:7px;border:0;color:var(--side-ink);font-size:13px;gap:10px}
nav.tabs a:hover{background:rgba(255,255,255,.06);color:var(--side-on)}
nav.tabs a.on{background:rgba(255,255,255,.10);color:var(--side-on);border:0}
main,footer{margin-left:var(--side-w)}main{padding:32px 40px 28px;max-width:none}
#cmdk-btn{z-index:8;left:12px;right:auto;top:auto;bottom:56px;width:calc(var(--side-w) - 24px);min-width:0;background:rgba(255,255,255,.05);
  border:1px solid rgba(255,255,255,.08);color:var(--side-ink);border-radius:8px;font-size:12.5px}
#look-btn{position:fixed;left:12px;bottom:16px;width:calc(var(--side-w) - 24px);z-index:7;background:transparent;border:0;
  color:var(--side-ink);font:500 12.5px/1 "Inter",system-ui,sans-serif;text-align:left;padding:8px 10px;border-radius:7px;cursor:pointer}
#look-btn:hover{background:rgba(255,255,255,.06);color:var(--side-on)}
@media(max-width:1500px){:root{--side-w:60px}header.top .brand>div,nav.tabs a span,#look-btn .lbl{display:none}
  nav.tabs a{justify-content:center;padding:0;font-size:0;gap:0;width:36px;height:36px;min-height:36px;margin:0 auto}
  nav.tabs a svg{width:18px;height:18px;margin:0}
  header.top{padding-left:0;padding-right:0;align-items:center}header.top .brand{padding:2px 0;justify-content:center;gap:0;margin:0 auto}
  #cmdk-btn,#look-btn{left:12px;width:36px;padding:9px 0;text-align:center}
  #cmdk-btn{font-size:0;padding:9px}#cmdk-btn:before{content:"⌘K";font-size:11px}#cmdk-btn span{display:none}}
.lnav{top:0;max-height:100vh}.namecard.on{margin:-32px -40px 0}

/* type: Inter for the app, serif only inside research reports */
h1{font:600 26px/1.2 "Inter",system-ui,sans-serif;letter-spacing:-.022em}
h2{font:600 18px/1.35 "Inter",system-ui,sans-serif;letter-spacing:-.012em}
.tile .v{font:600 22px/1.3 "Inter",system-ui,sans-serif;letter-spacing:-.015em}
.kick{letter-spacing:.06em;font-size:10.5px}
.colhead h2{font:600 18px/1.3 "Inter",system-ui,sans-serif !important;letter-spacing:-.012em}
section.page{scroll-margin-top:40px}
.rep .md,.rep .rsec p,.rep .rsec li,.rep h2.claim{font-family:var(--serif)}
.rep h2.claim{font-weight:400;font-size:22px;letter-spacing:-.01em}
.phead{margin:0 0 24px}.phead h1{font-size:28px;margin:6px 0 6px}.phead .lede{font-size:14px}
.cohead h1{font:600 30px/1.2 "Inter",system-ui,sans-serif;letter-spacing:-.02em;margin:10px 0 8px}.cohead .lede{font-size:14px}
input[type=text],input[type=email],input:not([type]),select{font:inherit;font-size:13px;padding:6px 10px;border:1px solid var(--line);
  border-radius:7px;background:var(--card);color:var(--ink)}
input:focus,select:focus,textarea:focus{outline:2px solid color-mix(in srgb,var(--accent) 35%,transparent);outline-offset:1px}

/* surfaces: flatter, quieter */
.card,.tile,table{border-radius:10px}.card,.tile{box-shadow:none}
th{background:var(--card2);font-size:11px;text-transform:none;letter-spacing:.01em}th,td{padding:8px 12px}
tr:hover td{background:color-mix(in srgb,var(--card2) 55%,transparent)}
.run{border-radius:7px}.hero{background:var(--card2) !important;color:var(--ink) !important}.hero:after{display:none}
html[data-theme=dark] .pill.crit{background:#3A2225}html[data-theme=dark] .pill.warn{background:#3A2E1A}
html[data-theme=dark] .pill.good{background:#1D3326}html[data-theme=dark] .pill.info{background:#252B36}
html[data-theme=dark] .run:not(.ghost),html[data-theme=dark] .rail .debate,html[data-theme=dark] .chips a.on{color:#0E1320 !important}
html[data-theme=dark] .banner{background:#2E2618;color:#E6C48A;border-color:#4A3B22}
html[data-theme=dark] .tag-src{background:#20242E;border-color:#2E3442;color:#AEB8D0}
html[data-theme=dark] input,html[data-theme=dark] select,html[data-theme=dark] textarea{background:var(--card2);color:var(--ink);border-color:var(--line)}

/* motion: explains a change, never decorates */
section.page.on{animation:look-in var(--t-m) var(--ease-out)}
@keyframes look-in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
#drawer.on{animation:look-slide var(--t-m) var(--ease-out)}
@keyframes look-slide{from{transform:translateX(24px);opacity:0}to{transform:none;opacity:1}}
.run,.lchip,nav.tabs a,.rqdot{transition:background-color var(--t-s) var(--ease-io),color var(--t-s) var(--ease-io),
  border-color var(--t-s) var(--ease-io),transform var(--t-s) var(--ease-io)}
.run:active,.lchip:active,.rqdot:active{transform:scale(.97)}
.flashup{animation:look-up 900ms var(--ease-out)}.flashdown{animation:look-down 900ms var(--ease-out)}
@keyframes look-up{from{background:color-mix(in srgb,var(--good) 22%,transparent)}to{background:transparent}}
@keyframes look-down{from{background:color-mix(in srgb,var(--crit) 22%,transparent)}to{background:transparent}}
::view-transition-old(root),::view-transition-new(root){animation-duration:var(--t-m);animation-timing-function:var(--ease-out)}
@media (prefers-reduced-motion: reduce){*,*:before,*:after{animation:none !important;transition:none !important}
  ::view-transition-old(root),::view-transition-new(root){animation:none !important}}

/* the interactive price chart */
.lwc{width:100%;height:300px;margin:8px 0 4px}.lwc-on .chart{display:none}
.lwc-note{font-size:11px;color:var(--muted)}

/* the brand, back in (Zain, 2026-12-09): indigo from the banner as the one accent, the banner's red kept for
   alerts, the serif wordmark in the sidebar, the rings as the "working" mark and on empty states */
header.top{background:linear-gradient(180deg,var(--side) 0%,var(--side) 62%,color-mix(in srgb,var(--side) 82%,#C2414D) 100%)}
header.top .brand .wm{font:500 18px/1.15 Georgia,"Iowan Old Style","Palatino Linotype","Times New Roman",serif;letter-spacing:0}
header.top .brand svg{flex:none}
#today .phead{position:relative;isolation:isolate;margin:-32px -40px 24px;padding:30px 40px 20px;overflow:hidden}
#today .phead:before{content:'';position:absolute;inset:0;z-index:-1;pointer-events:none;opacity:.16;
  background:url('/assets/brand/banner.jpg') right 45%/240% auto no-repeat;
  -webkit-mask-image:linear-gradient(180deg,#000 0%,#000 55%,transparent 100%);mask-image:linear-gradient(180deg,#000 0%,#000 55%,transparent 100%)}
html[data-theme=dark] #today .phead:before{opacity:.34}
.rings{display:inline-block;width:14px;height:14px;border-radius:50%;vertical-align:-2px;flex:none;
  background:repeating-radial-gradient(circle,var(--accent) 0 1px,transparent 1.2px 2.6px)}
.thinking:before,#dock .msg.thinking:before{content:'';display:inline-block;width:14px;height:14px;margin-right:7px;vertical-align:-2px;
  border-radius:50%;background:repeating-radial-gradient(circle,var(--accent) 0 1px,transparent 1.2px 2.6px);
  animation:ringpulse 1.4s var(--ease-io) infinite}
@keyframes ringpulse{0%,100%{transform:scale(.82);opacity:.55}50%{transform:scale(1);opacity:1}}
.empty:before,.dk-empty:before{content:'';display:block;width:26px;height:26px;border-radius:50%;opacity:.35;flex:none;
  background:repeating-radial-gradient(circle,var(--accent) 0 1.2px,transparent 1.5px 3.4px)}
.dk-empty:before{margin:0 auto 10px}
@media (prefers-reduced-motion:reduce){.thinking:before,#dock .msg.thinking:before{animation:none}}
"""

JS = r"""
/* ---------- the 2027 look (tools/look.py) ---------- */
function lookSet(t){ var h=document.documentElement; if(t) h.setAttribute('data-theme',t); else h.removeAttribute('data-theme');
  try{ localStorage.setItem('look',t||''); }catch(x){} var b=document.getElementById('look-btn');
  if(b) b.innerHTML=(t==='dark'?'☀':'☾')+" <span class='lbl'>"+(t==='dark'?'Light mode':'Dark mode')+"</span>";
  document.querySelectorAll('.lwc').forEach(function(el){ if(el._lwcDraw) el._lwcDraw(); }); }
function lookToggle(){ var dark=document.documentElement.getAttribute('data-theme')==='dark'; lookSet(dark?'':'dark'); }
function lookCss(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); }
function lookCharts(){ if(!window.LightweightCharts) return;
  document.querySelectorAll('.lwc-data').forEach(function(s){ var sec=s.parentNode; if(sec.querySelector('.lwc')||!sec.offsetParent) return;
    var d; try{ d=JSON.parse(s.textContent); }catch(x){ return; } if(!d.px||d.px.length<2) return;
    var box=document.createElement('div'); box.className='lwc'; var old=sec.querySelector('.chart'); sec.insertBefore(box, old||s);
    sec.classList.add('lwc-on');
    box._lwcDraw=function(){ box.innerHTML=''; var L=LightweightCharts;
      var ch=L.createChart(box,{autoSize:true,layout:{background:{type:'solid',color:'transparent'},textColor:lookCss('--muted'),
        fontFamily:'Inter, system-ui, sans-serif',fontSize:11,attributionLogo:true},
        grid:{vertLines:{visible:false},horzLines:{color:lookCss('--line')}},rightPriceScale:{borderVisible:false},
        timeScale:{borderVisible:false},crosshair:{mode:0},
        handleScroll:{mouseWheel:false,pressedMouseMove:true,horzTouchDrag:true,vertTouchDrag:false},
        handleScale:{mouseWheel:false,pinch:true,axisPressedMouseMove:true}});
      var ser=ch.addSeries(L.LineSeries,{color:lookCss('--accent'),lineWidth:2,priceLineVisible:false});
      ser.setData(d.px.map(function(p){ return {time:p[0],value:p[1]}; }));
      var tone={'Entry':'--muted','Target':'--good','Review':'--warn','Exit':'--crit'};
      Object.keys(d.lines||{}).forEach(function(k){ var key=Object.keys(tone).filter(function(t){return k.indexOf(t)===0;})[0];
        ser.createPriceLine({price:d.lines[k],color:lookCss(key?tone[key]:'--info'),lineWidth:1,lineStyle:2,axisLabelVisible:true,title:k}); });
      var last=d.px[d.px.length-1][0];
      var mk=(d.marks||[]).filter(function(m){ return m[0]<=last && m[0]>=d.px[0][0]; }).map(function(m,i){
        return {time:m[0],position:'aboveBar',color:lookCss('--crit'),shape:'circle',text:String(i+1)}; });
      if(mk.length&&L.createSeriesMarkers) L.createSeriesMarkers(ser,mk);
      ch.timeScale().fitContent(); };
    box._lwcDraw(); }); }
function lookInit(){
  if(!document.getElementById('look-btn')){ var b=document.createElement('button'); b.id='look-btn'; b.onclick=lookToggle;
    b.title='Dark mode (D)'; document.body.appendChild(b); }
  lookSet(document.documentElement.getAttribute('data-theme')||'');
  if(!window.LightweightCharts&&!document.getElementById('lwc-js')){ var s=document.createElement('script'); s.id='lwc-js';
    s.src='/assets/vendor/lightweight-charts.standalone.production.js'; s.onload=lookCharts; document.head.appendChild(s); }
  else lookCharts();
  if(window.show&&!window.show._look&&document.startViewTransition){ var old=window.show;
    window.show=function(){ var a=arguments, self=this;
      if(matchMedia('(prefers-reduced-motion: reduce)').matches) return old.apply(self,a);
      var r; document.startViewTransition(function(){ r=old.apply(self,a); }); return r; }; window.show._look=1; }
}
document.addEventListener('DOMContentLoaded',lookInit);
var lookMO=0; new MutationObserver(function(ms){
  for(var i=0;i<ms.length;i++){ var t=ms[i].target; if(t.closest&&t.closest('.lwc')) continue;
    if(!lookMO) lookMO=setTimeout(function(){ lookMO=0; lookCharts(); },250); return; }
}).observe(document.documentElement,{childList:true,subtree:true});
window.addEventListener('hashchange',function(){ setTimeout(lookCharts,60); });
document.addEventListener('keydown',function(ev){ if(ev.metaKey||ev.ctrlKey||ev.altKey) return;
  if(typeof typing==='function'&&typing()) return; if(typeof drawerOpen==='function'&&drawerOpen()) return;
  if(ev.key==='d'||ev.key==='D'){ lookToggle(); } });
"""
