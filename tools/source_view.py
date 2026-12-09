"""Click a number, see where it came from. No AI, no trading.

Every number in a report carries a source tag like [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]. In the app the
tag is a small chip; clicking it (or the number in front of it) opens that raw file in an overlay, scrolled to
the sentence or number it came from, highlighted. Close it with X (or Esc) and you are back where you were.

    view(pod, ticker, ref, near)  ->  {"ok", "title", "file", "date", "html", "found", "where"}

ref   the tag's text after "src:" (a path under names/<T>/raw/, a file name, "OTHER:date/file" for a linked
      company, or a packet/ file).
near  the words just before the tag: a quoted sentence or a number. The pod looks for the quote first, word for
      word (spaces and quote marks ignored), then the number, then gives up and shows the top of the file.
Only files inside names/<T>/ (raw/ and packet/, plus metrics.csv) are ever opened.
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rawtext  # noqa: E402

e = html.escape
WINDOW = 7000          # characters shown either side of the match
TICKER_RE = re.compile(r"^[A-Z0-9.\-]{1,12}$")
NUM_RE = re.compile(r"[-+]?\$?\d[\d,]*(?:\.\d+)?\s?%?")


def _candidates(name_dir: Path) -> list[Path]:
    out = []
    for sub in ("raw", "packet"):
        base = name_dir / sub
        if base.is_dir():
            out += [p for p in base.rglob("*") if p.is_file() and not p.name.startswith(".")]
    for f in ("metrics.csv",):
        if (name_dir / f).is_file():
            out.append(name_dir / f)
    return out


def resolve(pod: Path, ticker: str, ref: str) -> Path | None:
    """The raw file a source tag points at, or None. Never leaves names/<T>/. Looks in this company first,
    then in the others (a read-through tag names its own company: "OTHER:date/file")."""
    ref = (ref or "").split(";")[0].strip().strip("`'\"")
    if not ref or ref.startswith("http"):
        return None
    who, sep, rest = ref.partition(":")
    if sep and TICKER_RE.match(who) and who.isupper():
        ticker, ref = who, rest.strip()
    ref = re.sub(r"^(names/[A-Z0-9.\-]+/)?(raw/)?", "", ref)
    names = pod / "names"
    if not names.is_dir():
        return None
    first = [ticker.upper()] if ticker and TICKER_RE.match(ticker.upper()) else []
    order = first + [d.name for d in sorted(names.iterdir()) if d.is_dir() and d.name not in first]
    base = ref.rsplit("/", 1)[-1]
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", base.split("__", 1)[0])
    for t in order:
        home = names / t
        files = _candidates(home)
        rels = {p: p.relative_to(home).as_posix() for p in files}
        tests = (lambda p: rels[p] == "raw/" + ref, lambda p: rels[p] == ref, lambda p: p.name == base,
                 lambda p: len(stem) >= 6 and p.name.startswith(stem))
        for test in tests:
            hit = sorted((p for p in files if test(p)), key=lambda p: rels[p], reverse=True)
            if hit and home.resolve() in hit[0].resolve().parents:
                return hit[0]
    return None


def _quote_of(near: str) -> str:
    near = (near or "").strip()
    m = re.findall(r"[\"“]([^\"”]{12,})[\"”]", near)
    return m[-1].strip() if m else ""


def _number_of(near: str) -> str:
    nums = [n.strip() for n in NUM_RE.findall(near or "") if re.search(r"\d", n)]
    return nums[-1] if nums else ""


def locate(text: str, near: str) -> tuple[int, int, str]:
    """(start, end, how) of the best match for `near` in text; (-1, -1, '') if none."""
    q = _quote_of(near)
    if not q and len((near or "").split()) >= 6:
        q = near.strip().strip("\"“”").split("\n")[-1][-220:]
    if q:
        words = [w for w in re.split(r"\s+", q.replace("…", " ").replace("...", " ")) if w]
        clean = [w.strip("\"“”'’‘()") for w in words]
        clean = [w for w in clean if w]
        tries = [clean, clean[:12], clean[-12:], clean[:7], clean[-7:]]
        for part in tries:
            if len(part) < 4 and len(clean) >= 4:
                continue
            pat = r"[\s\"“”'’‘()]+".join(re.escape(w) for w in part)
            m = re.search(pat, text, re.I) if pat else None
            if m:
                return m.start(), m.end(), "quote"
    n = _number_of(near)
    if n:
        core = n.replace("$", "").replace("%", "").strip()
        variants = [core, core.replace(",", "")]
        for v in variants:
            m = re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d])", text)
            if m:
                return m.start(), m.end(), "number"
    return -1, -1, ""


def ledger_quote(pod: Path, path: Path, near: str) -> str:
    """The checked quote behind a number, from the evidence ledger (data/facts/ledger.db), when the words near the
    link are the agent's own and only the number is known. '' when the ledger has nothing that fits."""
    db = pod / "data" / "facts" / "ledger.db"
    n = _number_of(near).replace("$", "").replace(",", "").replace("%", "").strip()
    if not db.is_file() or not n:
        return ""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        rows = con.execute("SELECT quote, value FROM facts WHERE status='checked' AND source LIKE ? AND quote != ''",
                           ("%" + path.name.split("__", 1)[0][:60] + "%",)).fetchall()
        con.close()
    except sqlite3.Error:
        return ""
    for quote, value in rows:
        v = (value or "").replace("$", "").replace(",", "").replace("%", "").strip()
        if v == n or re.search(r"(?<![\d.])" + re.escape(n) + r"(?!\d)", (quote or "").replace(",", "")):
            return quote
    return ""


def view(pod: Path, ticker: str, ref: str, near: str = "") -> dict:
    p = resolve(pod, ticker, ref)
    if p is None:
        return {"ok": False, "message": f"Couldn't find the file this number came from ({ref[:80]}). It may have been "
                                        "cited by name only; look in the company's raw/ folder."}
    try:
        text = rawtext.read_text(p)
    except rawtext.UnreadableFile as ex:
        return {"ok": False, "message": str(ex)}
    text = re.sub(r"[ \t\xa0]{2,}", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    s, en, how = locate(text, near)
    if how != "quote":            # the evidence ledger may know the exact sentence behind this number
        q = ledger_quote(pod, p, near)
        if q:
            s2, en2, how2 = locate(text, '"' + q + '"')
            if how2 == "quote":
                s, en, how = s2, en2, how2
    if s < 0:
        a, b = 0, min(len(text), 2 * WINDOW)
        body = e(text[a:b])
    else:
        a, b = max(0, s - WINDOW), min(len(text), en + WINDOW)
        ls = text.rfind("\n", 0, s) + 1                  # the whole line it sits on gets a soft band
        le = text.find("\n", en)
        le = len(text) if le < 0 else le
        ls, le = max(ls, a), min(le, b)
        body = (e(text[a:ls]) + "<span class='srcline'>" + e(text[ls:s]) + f"<mark id='srcmark'>{e(text[s:en])}</mark>"
                + e(text[en:le]) + "</span>" + e(text[le:b]))
    if a > 0:
        body = "<span class='muted'>… (earlier part of the file)</span>\n" + body
    if b < len(text):
        body += "\n<span class='muted'>… (rest of the file)</span>"
    rel = p.relative_to(pod).as_posix() if pod in p.parents else p.name
    date = next((x for x in p.parts if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)), "")
    line = text[:s].count("\n") + 1 if s >= 0 else 0
    where = ({"quote": f"The quoted words, line {line} of {text.count(chr(10)) + 1}",
              "number": f"First place this number appears, line {line} of {text.count(chr(10)) + 1}"}.get(how)
             or "The pod couldn't find the exact words, so this is the top of the file")
    import dashboard   # here: dashboard imports a lot
    return {"ok": True, "title": dashboard._compact_src_label(rel.split("/raw/")[-1]), "file": rel, "date": date,
            "html": body, "found": s >= 0, "where": where}


CSS = """
.srclink{cursor:pointer}.srcnum{border-bottom:1px dotted var(--muted)}.srcnum:hover{color:var(--accent);border-color:var(--accent)}.srclink:hover{border-color:var(--accent);color:var(--accent)}
#srcview{position:fixed;inset:0;z-index:80;display:none;background:rgba(20,16,36,.38)}
#srcview.on{display:flex;justify-content:center;align-items:flex-start;padding:4vh 3vw}
#srcview .box{background:var(--card);border-radius:14px;box-shadow:0 20px 60px rgba(0,0,0,.25);width:min(980px,100%);
max-height:92vh;display:flex;flex-direction:column}
#srcview .hd{display:flex;gap:12px;align-items:flex-start;justify-content:space-between;padding:16px 20px;border-bottom:1px solid var(--line)}
#srcview .hd h2{font:500 22px/1.3 var(--serif);margin:0}#srcview .hd .small{margin-top:4px}
#srcview pre{margin:0;padding:18px 22px;overflow:auto;white-space:pre-wrap;font:13px/1.65 Inter,system-ui,sans-serif;color:var(--ink2)}
#srcview .srcline{background:color-mix(in srgb,#FFE58F 38%,transparent);box-shadow:-10px 0 0 color-mix(in srgb,#FFE58F 38%,transparent),10px 0 0 color-mix(in srgb,#FFE58F 38%,transparent);border-radius:2px}
#srcview mark{background:#FFE58F;color:var(--ink);padding:1px 2px;border-radius:3px}
"""

JS = r"""
function srcNear(el){ if(el.hasAttribute('data-near')) return el.getAttribute('data-near')||el.textContent;
  if(el.classList.contains('srcnum')) return el.textContent; var p=el.parentNode, t=''; if(!p) return '';
  for(var i=0;i<p.childNodes.length;i++){ var n=p.childNodes[i]; if(n===el) break; t+=n.textContent; }
  if(!t.trim()){ var cell=el.closest('td'); var row=cell&&cell.parentNode; if(row){ var c=row.children, k=[].indexOf.call(c,cell);
    for(var j=k-1;j>=0;j--){ if(c[j].textContent.trim()){ t=c[j].textContent; break; } } } }
  return t.slice(-400); }
function srcTicker(el){ var n=el.closest('[id^="name-"]'); if(n) return n.id.slice(5);
  if(window.DR&&DR.t) return DR.t; var h=location.hash.match(/^#(?:name|sec|drafts)-([A-Z0-9.\-]+)/); return h?h[1]:''; }
function openSource(el){ var ref=el.getAttribute('data-ref')||''; if(!ref) return;
  api('/api/source',{ticker:srcTicker(el),ref:ref,near:srcNear(el)}).then(function(j){
    if(!j.ok){ toast(j.message); return; }
    var v=document.getElementById('srcview'); if(!v){ v=document.createElement('div'); v.id='srcview'; document.body.appendChild(v);
      v.addEventListener('click',function(ev){ if(ev.target===v) closeSource(); }); }
    v.innerHTML="<div class='box' role='dialog' aria-label='Source'><div class='hd'><div><div class='kick'>Source"+(j.date?' · arrived '+esc(j.date):'')+
      "</div><h2>"+esc(j.title)+"</h2><div class='small muted'>"+esc(j.where)+" · "+esc(j.file)+"</div></div>"+
      "<button class='run ghost' onclick='closeSource()' aria-label='Close'>&#x2715; Close</button></div><pre>"+j.html+"</pre></div>";
    v.classList.add('on'); var m=document.getElementById('srcmark'); if(m) m.scrollIntoView({block:'center'}); }); }
function closeSource(){ var v=document.getElementById('srcview'); if(v) v.classList.remove('on'); }
function srcOpen(){ var v=document.getElementById('srcview'); return v&&v.classList.contains('on'); }
document.addEventListener('click',function(ev){ var el=ev.target.closest&&ev.target.closest('.srclink'); if(el){ ev.preventDefault(); openSource(el); } });
document.addEventListener('keydown',function(ev){ var el=ev.target.closest&&ev.target.closest('.srclink');
  if(el&&(ev.key==='Enter'||ev.key===' ')){ ev.preventDefault(); openSource(el); } },false);
document.addEventListener('keydown',function(ev){ if(ev.key==='Escape'&&srcOpen()){ ev.stopImmediatePropagation(); closeSource(); } },true);
"""
