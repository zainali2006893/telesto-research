"""Telesto's look: the light report style from Zain's Figma design (2026-12-07). No AI, no trading.

One place for the shared pieces every tab uses, so the pages read as one system:
    page_head()   small grey kicker, big serif title, one plain line under it
    kicker()      the small "01 · THESIS" label above a section headline
    CSS           the components: desk cards, dark one-line callout, three-column company page, right rail,
                  confirm card, side-by-side draft review, "Why this claim?", status tags, valuation tiles
The colours live in tools/dashboard.py (:root variables); this file only adds components on top.
"""
from __future__ import annotations

import html

e = html.escape


def kicker(text: str, num: int | None = None) -> str:
    n = f"{num:02d} · " if num is not None else ""
    return f"<div class='kick'>{e(n)}{e(text.upper())}</div>"


def page_head(kick: str, title: str, lede: str = "", right: str = "") -> str:
    """The top of every tab: kicker, serif title, one line. right: optional small text on the right."""
    return (f"<div class='phead'><div><div class='kick'>{e(kick.upper())}</div><h1>{e(title)}</h1>"
            + (f"<p class='lede'>{lede}</p>" if lede else "") + "</div>"
            + (f"<div class='phead-r'>{right}</div>" if right else "") + "</div>")


# Small line icons for the tabs (drawn, so the app needs no image files).
_I = ("<svg width='15' height='15' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' "
      "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>{}</svg>")
ICONS = {
    "tasks": _I.format("<path d='M9 6h11M9 12h11M9 18h11'/><path d='M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2'/>"),
    "views": _I.format("<circle cx='12' cy='12' r='9'/><circle cx='12' cy='12' r='5'/><circle cx='12' cy='12' r='1'/>"),
    "today": _I.format("<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4"
                       "M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>"),
    "names": _I.format("<rect x='4' y='3' width='16' height='18' rx='1.5'/><path d='M9 7h1M14 7h1M9 11h1M14 11h1"
                       "M9 15h1M14 15h1M10 21v-3h4v3'/>"),
    "book": _I.format("<path d='M3 5h18v12H8l-5 4z'/>"),
    "calendar": _I.format("<rect x='3' y='5' width='18' height='16' rx='1.5'/><path d='M3 10h18M8 3v4M16 3v4'/>"),
    "ideas": _I.format("<path d='M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.8.8 1 1.5 1 2.5h6c0-1 .2-1.7 1-2.5A6 6 0 0 0 12 3z'/>"),
    "desk": _I.format("<path d='M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z'/><path d='M14 3v5h5M9 13h6M9 17h6'/>"),
    "workshop": _I.format("<path d='M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z'/>"),
}

CSS = """
header.top{justify-content:space-between;padding-right:250px}header.top .sub{display:none}
.live{left:auto;right:16px;bottom:8px}#syncnote{left:auto!important;right:110px}
nav.tabs a svg{margin-right:8px;opacity:.85}
main{padding-top:44px}
.kick{font:600 11px/1.4 Inter,system-ui,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.phead{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:12px;margin:0 0 34px}
.phead h1{font-size:52px;margin:8px 0 10px}.phead .lede{font-size:16px;color:var(--ink2);margin:0;max-width:760px}
.phead-r{color:var(--muted);font-size:13px}
.purpose{color:var(--ink2);max-width:860px}
h2.serif,.serif{font-family:var(--serif);font-weight:400}
/* ---------- Morning ---------- */
.mgrid{display:grid;grid-template-columns:minmax(0,1fr) 400px;gap:44px;align-items:start}
@media(max-width:1100px){.mgrid{grid-template-columns:1fr}}
.colhead{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 14px}
.colhead h2{margin:0;font-size:28px}.colhead span{color:var(--muted);font-size:13px}
.desk{background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.ditem{display:grid;grid-template-columns:44px minmax(0,1fr);gap:4px 10px;padding:26px 34px 26px 26px;border-top:1px solid var(--line)}
.desk-more{border-top:1px solid var(--line)}.desk-more>summary{cursor:pointer;padding:14px 26px;color:var(--ink2);font-size:14px}.desk-more>summary:hover{color:var(--ink)}
.ditem:first-child{border-top:0}
.ditem .answer{border-left:3px solid var(--brand-red,#B83A48);background:var(--card2);border-radius:8px;padding:10px 14px;margin:8px 0 12px}.ditem .answer p{margin:6px 0 0;font-weight:500}
.ditem .num{font:400 19px/1.3 var(--serif);color:var(--muted);padding-top:20px}
.ditem .dt{display:flex;align-items:center;gap:8px;font:600 11px/1.4 Inter,system-ui,sans-serif;letter-spacing:.01em;color:var(--ink2)}
.ditem .dt i{width:7px;height:7px;border-radius:9px;background:var(--muted);display:inline-block}
.ditem .dt i.newidea{background:#6B4FA8}.ditem .dt i.ai{background:var(--brand-red)}.ditem .dt i.move{background:#2D6CA8}
.ditem .dt i.alert{background:var(--crit)}.ditem .dt i.limit{background:var(--warn)}
.ditem h3{font:500 21px/1.35 Inter,system-ui,sans-serif;margin:8px 0 6px;letter-spacing:-.01em}
.ditem p.say{color:var(--ink2);font-size:15.5px;line-height:1.65;margin:0 0 14px;max-width:880px}
.ditem details.files{margin:-4px 0 14px;font-size:13.5px;color:var(--ink2)}.ditem details.files summary{cursor:pointer;color:var(--link)}
.ditem details.files ul{margin:8px 0 0}
.ditem ul{color:var(--ink2);margin:0 0 12px;padding-left:18px}
.ditem.quiet{opacity:.65}
.desk-empty{padding:40px;text-align:center;color:var(--muted)}
.mkts{display:grid;grid-template-columns:repeat(3,1fr);background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-bottom:22px}
.mkts>div{padding:18px 20px;border-left:1px solid var(--line)}.mkts>div:first-child{border-left:0}
.mkts .k{font:600 10.5px/1.4 Inter,system-ui,sans-serif;letter-spacing:.01em;color:var(--muted)}
.mkts .v{font:400 26px/1.3 var(--serif);margin-top:6px}.mkts .s{font-size:12px;color:var(--muted)}
.darkcard{background:var(--grad);color:#EDE9F5;border-radius:14px;padding:26px 30px;margin-bottom:22px}
.darkcard .kick{color:#B6AECB}.darkcard h3{font:400 27px/1.3 var(--serif);color:#fff;margin:12px 0 12px}
.darkcard p,.darkcard li{color:#D9D3E6;line-height:1.65}.darkcard a{color:#fff}
.darkcard .rowline{display:flex;justify-content:space-between;padding:10px 0;border-top:1px solid rgba(255,255,255,.12)}
.darkcard .muted{color:#A9A2BD}
.plain{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 24px;margin-bottom:22px}
.plain ul{padding-left:0;list-style:none;margin:8px 0}.plain li{padding:8px 0;border-top:1px solid var(--line)}.plain li:first-child{border-top:0}
/* ---------- the dark one-line callout (once per page) ---------- */
.oneline{background:var(--grad);color:#fff;border-radius:12px;padding:24px 30px;margin:22px 0 8px}
.oneline .kick{color:#B6AECB}.oneline p{font:400 23px/1.45 var(--serif);margin:10px 0 0;color:#fff}
.scorecard{margin:18px 0 6px}.scorecard .light{padding:8px 0;border-top:1px solid var(--line,#e6e3ec)}
.scorecard .light .tag{display:inline-block;min-width:104px;font-size:12px}.scorecard .light.ok .tag{color:#1f7a4d}
.scorecard .light.warn .tag{color:#a86400}.scorecard .light.bad .tag{color:#b3261e}.scorecard .why{margin:4px 0 0 108px}
/* ---------- Companies: three columns ---------- */
.namecard.on{display:grid;grid-template-columns:230px minmax(0,1fr);gap:0;margin:-44px -48px 0}
@media(max-width:1200px){.namecard.on{grid-template-columns:200px minmax(0,1fr)}}
@media(max-width:980px){.namecard.on{display:block;margin:0}}
.lnav{border-right:1px solid var(--line);padding:30px 0 30px 30px;position:sticky;top:64px;align-self:start;max-height:calc(100vh - 64px);overflow:auto}
.lnav .kick{margin:22px 0 12px}.lnav .kick:first-child{margin-top:4px}
.lnav .chips{gap:7px;margin:0;padding-right:20px}
.lnav .chips a small{font-weight:500;color:var(--brand-red);margin-left:3px}
.outline a{display:flex;align-items:center;gap:8px;padding:9px 12px 9px 0;color:var(--ink2);text-decoration:none;font-size:14px;border-right:0}
.outline a{padding-left:0}.outline a:hover{color:var(--ink)}
.outline a.cur{color:var(--ink);font-weight:600;background:var(--card2);box-shadow:inset 3px 0 0 var(--brand-red);padding-left:12px;margin-left:-12px}
.outline a i{width:6px;height:6px;border-radius:9px;background:transparent;display:inline-block;flex:none}
.outline a.wait i{background:var(--brand-red)}.outline a.blank{color:var(--muted)}
.lnav .addco{display:block;margin-top:22px;font-size:13px;color:var(--muted)}
.rep{padding:36px 56px 60px;min-width:0}
@media(max-width:1300px){.rep{padding:32px 34px 60px}}
.rail.tray{border:1px solid var(--line);border-radius:12px;background:var(--card);padding:0 20px;margin:20px 0 8px}
.rail.tray>summary{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;padding:14px 0;cursor:pointer;font-weight:600;list-style:none}
.rail.tray>summary::-webkit-details-marker{display:none}.rail.tray>summary>span:first-child:before{content:'▸';color:var(--muted);margin-right:8px}
.rail.tray[open]>summary>span:first-child:before{content:'▾'}.rail.tray[open]{padding-bottom:16px}
.rail.tray .rtabs{margin:0 0 14px}
.askbar{display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px 8px 8px 16px;box-shadow:0 1px 2px rgba(28,21,48,.04)}
.askbar .spark{color:var(--muted);flex:none}
.askbar input{flex:1;border:0;outline:0;font:15px Inter,system-ui,sans-serif;background:transparent;color:var(--ink);padding:8px 0;min-width:120px}
.askbar select{border:0;background:var(--card2);font-size:12px;padding:6px 8px;color:var(--ink2)}
.askbar .go{width:38px;height:38px;border-radius:9px;border:0;background:var(--accent);color:#fff;cursor:pointer;display:flex;align-items:center;justify-content:center;flex:none}
.askbar .go[disabled]{opacity:.4;cursor:not-allowed}
.asknote{font-size:12px;color:var(--muted);margin:8px 2px 0}
.confirm{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-top:12px;box-shadow:0 8px 24px rgba(28,21,48,.07)}
.confirm h4{font:500 17px/1.4 Inter,system-ui,sans-serif;margin:6px 0 4px}.confirm .why{color:var(--ink2);font-size:13px}
.srcchips{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
.srcchip{font:500 11.5px/1.5 Inter,system-ui,sans-serif;background:var(--card2);border:1px solid var(--line);border-radius:6px;padding:3px 8px;color:var(--ink2)}
.srcchip b{font-weight:600;color:var(--ink)}
.cohead{display:flex;justify-content:space-between;gap:20px;align-items:flex-start;margin:34px 0 0}
.cohead .tkbadge{display:inline-block;background:var(--accent);color:#fff;font:600 12px/1 Inter,system-ui,sans-serif;letter-spacing:.04em;padding:7px 9px;border-radius:6px;margin-right:10px}
.cohead h1{font-size:54px;margin:14px 0 12px}.cohead .lede{font-size:17px;color:var(--ink2);margin:0}
.cohead .px{text-align:right;white-space:nowrap}.cohead .px b{display:block;font:400 34px/1.2 var(--serif)}
.meta{display:flex;flex-wrap:wrap;gap:10px 34px;margin:26px 0 0;padding-bottom:28px;border-bottom:1px solid var(--line);font-size:14px;color:var(--muted)}
.meta b{color:var(--ink);font-weight:600;margin-right:6px}
.meta select{font-size:13px;padding:2px 6px;border:1px solid var(--line);border-radius:6px;background:var(--card)}
.nextbar{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;justify-content:space-between;border:1px solid var(--line);border-radius:12px;background:var(--card);padding:14px 18px;margin:26px 0 0}
.nextbar .w{color:var(--ink2);font-size:14px}.nextbar .w b{color:var(--ink)}
.rsec{padding:52px 0 8px;scroll-margin-top:72px;border-top:1px solid transparent}
.rsec h2.claim{font:400 34px/1.25 var(--serif);margin:10px 0 18px;letter-spacing:-.012em;max-width:900px}
.rsec .by{font-size:12.5px;color:var(--muted)}
.rsec .body{font-size:16px;line-height:1.75;color:#3E3953;max-width:900px}
.rsec .body p{margin:10px 0}.rsec .body h3{font:600 15px/1.4 Inter,system-ui,sans-serif;color:var(--ink);margin:22px 0 6px}
.rsec .body h4{font-size:14px;margin:16px 0 4px}
.rsec .body table{font-size:13.5px}
.rsec .tools{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:-6px 0 6px}
.rsec .empty{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;align-items:center;border:1px dashed #D5CFDF;
border-radius:12px;padding:18px 20px;color:var(--ink2);background:transparent;font-size:14.5px}
.waitnote{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:var(--brand-red);margin:0 0 8px}
.waitnote i{width:7px;height:7px;border-radius:9px;background:var(--brand-red)}
details.why{margin:6px 0 14px}details.why summary{cursor:pointer;color:var(--link);font-size:13px;list-style:none;display:inline-block}
details.why summary:before{content:"+ ";}details.why[open] summary:before{content:"− "}
details.why ol{margin:8px 0 0;padding:12px 16px 12px 36px;background:var(--card2);border-radius:10px;font-size:14px;line-height:1.6;color:var(--ink2)}
details.why li{margin:4px 0}details.why li.weak{color:var(--ink);list-style:none;margin-left:-20px;margin-top:10px;padding-top:8px;border-top:1px solid var(--line)}
details.why li.weak b{color:var(--brand-red)}
.subpanel{margin-top:22px;padding-top:18px;border-top:1px solid var(--line)}
.subhead{font:600 15px/1.4 Inter,system-ui,sans-serif;margin:0 0 4px}
/* status tags */
.stag{display:inline-block;font:600 12px/1 Inter,system-ui,sans-serif;letter-spacing:.01em;padding:5px 8px;border-radius:5px;background:var(--card2);color:var(--ink2);white-space:nowrap}
.stag.good{background:#E3F1E9;color:var(--good)}.stag.warn{background:#F8EEDC;color:var(--warn)}.stag.crit{background:#F8E6E8;color:var(--crit)}
.stag.info{background:#E9ECF3;color:var(--info)}.stag.dark{background:var(--accent);color:#fff}
/* valuation */
.vtiles{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:18px 0}
@media(max-width:800px){.vtiles{grid-template-columns:1fr}}
.vtile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px}
.vtile .v{font:400 36px/1.2 var(--serif);margin:10px 0 6px}.vtile .s{font-size:13px;color:var(--ink2)}
.vtile.yours{border:1.5px dashed #B9B1C8;background:transparent}
.vtile.yours .v.none{color:var(--muted);font-size:20px;font-family:Inter,system-ui,sans-serif}
table.model{font-size:13.5px;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;border-collapse:separate;border-spacing:0}
table.model th,table.model td{padding:10px 14px}table.model td.n{text-align:right;font-variant-numeric:tabular-nums}
table.model td.gap{font-weight:600}table.model tr.big td{background:#FBF7FC}
table.model td.ours{border-left:2px dashed #CFC8DB}
/* right rail */
.rail .debate{width:100%;display:flex;align-items:center;justify-content:center;gap:8px;padding:14px;border-radius:10px;border:0;
background:var(--accent);color:#fff;font:600 14px/1 Inter,system-ui,sans-serif;cursor:pointer}
.rail .debate[disabled]{opacity:.45;cursor:not-allowed}
.rtabs{display:flex;gap:2px;margin:24px 0 16px;border-bottom:1px solid var(--line)}
.rtabs button{flex:1;background:transparent;border:0;border-bottom:2px solid transparent;padding:10px 4px;font:600 11px/1 Inter,system-ui,sans-serif;
letter-spacing:.01em;color:var(--muted);cursor:pointer;margin-bottom:-1px}
.rtabs button.on{color:var(--ink);border-bottom-color:var(--brand-red)}
.rpane{display:none}.rpane.on{display:block}
.dcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px}
.dcard .top{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.dcard h4{font:600 15px/1.4 Inter,system-ui,sans-serif;margin:10px 0 6px}
.dcard .snip{font-size:13.5px;color:var(--ink2);line-height:1.6;margin:0 0 10px}
.dcard .asked{font-size:12.5px;color:var(--ink2);background:var(--card2);border-radius:8px;padding:6px 9px;margin:0 0 8px}
.dcard button.run,.dcard a.run{padding:7px 11px;font-size:12px}
.dcard .when{font-size:11px;letter-spacing:.01em;color:var(--muted)}
.dcard .goes{font-size:12px;color:var(--muted);margin-top:8px}.dcard .goes select{font-size:12px;padding:3px 6px}
.dcard .next{margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}
.quietrun{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px}
.quietrun ol{list-style:none;padding:0;margin:10px 0 0;font-size:13px;color:var(--ink2)}
.quietrun li{padding:4px 0 4px 22px;position:relative}
.quietrun li:before{content:"";position:absolute;left:2px;top:9px;width:9px;height:9px;border-radius:9px;border:1.5px solid #C9C2D6}
.quietrun li.done:before{background:var(--good);border-color:var(--good)}
.quietrun li.now:before{border-color:var(--brand-red);animation:blink 1.2s infinite}
.quietrun .tail{font:12px/1.5 'JetBrains Mono',ui-monospace,monospace;color:var(--muted);margin-top:8px;white-space:pre-wrap;max-height:90px;overflow:hidden}
.tl{list-style:none;margin:0;padding:0 0 0 14px;border-left:1px solid var(--line)}
.tl li{position:relative;padding:0 0 18px 12px;font-size:13.5px;color:var(--ink2)}
.tl li:before{content:"";position:absolute;left:-19px;top:5px;width:9px;height:9px;border-radius:9px;background:var(--card);border:1.5px solid #B9B1C8}
.tl li.ok:before{background:var(--good);border-color:var(--good)}.tl li.no:before{background:var(--crit);border-color:var(--crit)}
.tl .d{display:block;font-size:11px;letter-spacing:.01em;color:var(--muted);margin-bottom:2px}
/* side-by-side review (in the drawer) */
body.drawer-wide #drawer{width:min(1180px,96vw)}
.sbs{display:grid;grid-template-columns:1fr 1fr;gap:18px;flex:1;overflow:auto;margin-top:10px}
.sbs>div{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;overflow:auto;font-size:14px;line-height:1.65}
.sbs>div.prop{border-color:#CFC8DB;box-shadow:inset 0 3px 0 var(--accent)}
.dcard .verdict{font-weight:600;margin:6px 0;padding:6px 10px;border-left:3px solid var(--brand-red,#B83A48);background:var(--card2);border-radius:6px}
details.conflicts{cursor:pointer}details.conflicts ol{margin:8px 0 4px;padding-left:20px;font-weight:400}details.conflicts li{margin:4px 0}
.sbs .ln{margin:0 0 8px}.sbs .ln.tr{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:10px;margin:0;padding:5px 0;border-bottom:1px solid var(--line,#e5e2da);font-size:13px}.sbs .ln.tr span{overflow-wrap:anywhere}.sbs .ln.h{font-weight:600;color:var(--ink);margin-top:14px}
.sbs .ln.del{background:#FBECEE;text-decoration:line-through;text-decoration-color:rgba(184,58,72,.45);border-radius:4px;padding:1px 4px}
.sbs .ln.ins{background:#E9F4EE;border-radius:4px;padding:1px 4px}
.sbs mark{background:#FFE9A8;color:inherit;border-radius:3px;padding:0 1px}
.sbs .reason{font-size:13px;color:var(--ink2);background:var(--card2);border-radius:8px;padding:8px 12px;margin:-2px 0 10px}
.sbs .empty{color:var(--muted);font-style:italic}
/* Nothing in the report yet: the draft gets the whole width, the note sits above it as one short line. Table rows keep
   each column at least a few words wide (the box scrolls sideways instead) and break only words too long for a column. */
.sbs:has(>div:first-child>.empty){grid-template-columns:1fr}
.sbs>div:first-child:has(>.empty){display:flex;gap:14px;align-items:baseline;padding:12px 20px}
.sbs>div:first-child:has(>.empty) .kick{margin:0!important}
.sbs .ln.tr{grid-auto-columns:minmax(6.5em,1fr)!important}.sbs .ln.tr span{overflow-wrap:break-word!important;min-width:0}
.sbskey{display:flex;gap:14px;font-size:12px;color:var(--muted);margin-top:6px}
.sbskey i{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-2px;margin-right:4px}
/* list pages: numbered link cards */
.lcards{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:18px;margin-bottom:28px}
.lcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:22px 24px;text-decoration:none;color:var(--ink);display:block}
.lcard:hover{border-color:#C9C2D6}.lcard .kick{margin-bottom:24px}
.lcard .t{display:flex;justify-content:space-between;font-size:16px}.lcard .t:after{content:"→";color:var(--muted)}
"""

JS = r"""
function railTab(t,k){ var box=document.getElementById('rail-'+t); if(!box) return; if(box.tagName==='DETAILS') box.open=true;
  box.querySelectorAll('.rtabs button').forEach(function(b){b.classList.toggle('on',b.dataset.k===k)});
  box.querySelectorAll('.rpane').forEach(function(p){p.classList.toggle('on',p.dataset.k===k)});
  try{localStorage.setItem('railtab',k);}catch(x){} }
function railInit(){ var k=null; try{k=localStorage.getItem('railtab');}catch(x){}
  document.querySelectorAll('.rail').forEach(function(r){ var t=r.id.slice(5); var want=k;
    if(location.hash.indexOf('#drafts-')===0) want='drafts';
    if(!want||!r.querySelector('.rpane[data-k="'+want+'"]')) want='drafts'; railTab(t,want); }); }
document.addEventListener('DOMContentLoaded',railInit);
window.addEventListener('hashchange',function(){ if(location.hash.indexOf('#drafts-')===0){ var t=location.hash.slice(8);
  location.hash='#name-'+t; setTimeout(function(){railTab(t,'drafts');},30);} });
/* outline follows the scroll */
function outlineSpy(){ var card=document.querySelector('.namecard.on'); if(!card) return;
  var secs=card.querySelectorAll('.rsec'), cur=null;
  secs.forEach(function(s){ if(s.getBoundingClientRect().top<160) cur=s.id; });
  if(!cur&&secs.length) cur=secs[0].id;
  if(cur===card._spy) return; card._spy=cur;   // only touch the outline when the section changes
  card.querySelectorAll('.outline a').forEach(function(a){a.classList.toggle('cur',a.getAttribute('href')==='#'+cur)}); }
window.addEventListener('scroll',function(){ if(window.__spy) return; window.__spy=1; requestAnimationFrame(function(){window.__spy=0; outlineSpy();}); },{passive:true});
document.addEventListener('DOMContentLoaded',function(){ setTimeout(outlineSpy,50); });
window.addEventListener('hashchange',function(){ setTimeout(outlineSpy,60); });
"""
