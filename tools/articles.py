"""Article drop: paste an article, get a pre-mortem, then decide whether it becomes one of your calls. No AI here.

Why (research doc idea 5, Zain approved 2026-12-08): the spark for a thesis usually comes from something he reads
(his CBRS story started with an article on inference speed). Until now there was nowhere to put that article, so the
spark never reached the pod. The flow is:

    1. Drop: paste the article (and its link). It is saved word for word in desk/articles/YYYY-MM-DD_<slug>.md, dated
       the day it arrived, and never changed afterwards (a second paste of the same title gets its own file).
    2. Pre-mortem: the sparring partner reads it in a conversation (A0, mode "premortem") and assumes the article's
       main claim has turned out WRONG a year from now. It lists the likeliest reasons, each with numbered steps,
       says what the market may be missing, and which of your calls, themes and companies it touches. It argues;
       it never writes your view.
    3. Make this a call? One button adds an empty call file (calls_page.STARTER) with a `Source:` line pointing at
       the article. Every other word in it is yours to write.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
FOLDER = "desk/articles"
MAX_CHARS = 200_000     # a long report fits; anything bigger is not an article
SEND_CHARS = 16_000     # what goes into the first chat message (chat max is 20,000)
URL_RE = re.compile(r"^https?://[^\s<>\"']{3,500}$")


def folder(pod: Path = POD) -> Path:
    return pod / FOLDER


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return (s[:60].rstrip("-")) or "article"


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:120]
    return ""


def save(pod: Path, text: str, title: str = "", url: str = "", today: dt.date | None = None) -> dict:
    """Saves the article word for word. Returns {ok, message, path}."""
    text = (text or "").replace("\r\n", "\n").strip()
    url = (url or "").strip()
    if url and not URL_RE.match(url):
        return {"ok": False, "message": "That link doesn't look like a web address (it should start with https://)."}
    if len(text) < 200:
        return {"ok": False, "message": "Paste the article's text (at least a paragraph). The pod doesn't fetch "
                                        "links, so the words have to come from you."}
    if len(text) > MAX_CHARS:
        return {"ok": False, "message": f"That is over {MAX_CHARS:,} characters. Paste the article itself."}
    title = " ".join((title or "").split())[:160] or _first_line(text)
    day = today or dt.date.today()
    f = folder(pod)
    f.mkdir(parents=True, exist_ok=True)
    base = f"{day.isoformat()}_{slug(title)}"
    p, n = f / f"{base}.md", 2
    while p.exists():
        p, n = f / f"{base}-{n}.md", n + 1
    head = f"# {title}\nAdded: {day.isoformat()}\n" + (f"Link: {url}\n" if url else "") + "\n"
    p.write_text(head + text + "\n", encoding="utf-8")
    rel = p.relative_to(pod).as_posix()
    return {"ok": True, "message": f"Saved to {rel}.", "path": rel, "title": title}


def resolve(pod: Path, rel: str) -> Path | None:
    """Only a file inside desk/articles/."""
    rel = (rel or "").strip()
    if not rel.startswith(FOLDER + "/") or ".." in Path(rel).parts or not rel.endswith(".md"):
        return None
    p = (pod / rel).resolve()
    try:
        p.relative_to(folder(pod).resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def meta(p: Path) -> dict:
    title, added, link = p.stem, "", ""
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[:4]:
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("Added: "):
            added = line[7:].strip()
        elif line.startswith("Link: "):
            link = line[6:].strip()
    return {"title": title, "added": added, "link": link}


def listing(pod: Path = POD, limit: int = 20) -> list[dict]:
    f = folder(pod)
    if not f.is_dir():
        return []
    out = []
    for p in sorted(f.glob("*.md"), reverse=True)[:limit]:
        out.append(dict(meta(p), path=p.relative_to(pod).as_posix()))
    return out


def premortem_message(pod: Path, rel: str) -> str:
    """The first message of the pre-mortem conversation: the task, then the article (cut to fit)."""
    p = resolve(pod, rel)
    if p is None:
        raise ValueError("unknown article")
    body = p.read_text(encoding="utf-8", errors="replace")
    cut = ""
    if len(body) > SEND_CHARS:
        body, cut = body[:SEND_CHARS], f"\n\n[The article goes on; the first {SEND_CHARS:,} characters are above.]"
    return ("Pre-mortem on an article I dropped (" + rel + "). Assume its main claim has turned out wrong a year "
            "from now. Say its claim in one line, then the likeliest reasons it was wrong, what the market may be "
            "missing, and which of my calls, themes and companies it touches. Then ask me one question.\n\n"
            "---\n" + body + cut)


def make_call(pod: Path, rel: str) -> dict:
    """An empty call (calls_page.STARTER) whose only filled line is Source: the article. The rest is Zain's."""
    import calls_page
    p = resolve(pod, rel)
    if p is None:
        return {"ok": False, "message": "That article isn't in desk/articles/."}
    r = calls_page.new_call(pod)
    if not r.get("ok"):
        return r
    target = pod / r["path"]
    text = target.read_text(encoding="utf-8")
    m = meta(p)
    text = text.replace("Tickers:\n", f"Tickers:\nSource: {rel} ({m['title']}, {m['added']})\n", 1)
    target.write_text(text, encoding="utf-8")
    r["message"] = (f"Added {r['path']} with the article as its source. Write the call in your words: open it in "
                    "Documents > Themes and press Edit.")
    return r


def api(pod: Path, action: str, text: str = "", title: str = "", url: str = "", path: str = "") -> dict:
    if action == "save":
        return save(pod, text, title, url)
    if action == "premortem":
        try:
            return {"ok": True, "message": premortem_message(pod, path)}
        except ValueError:
            return {"ok": False, "message": "That article isn't in desk/articles/."}
    if action == "call":
        return make_call(pod, path)
    if action == "list":
        return {"ok": True, "items": listing(pod)}
    return {"ok": False, "message": "Unknown action."}


JS = r"""
/* ---------- Article drop (tools/articles.py) ---------- */
function openArticle(){ drawer("<div class='head'><h2>Drop an article</h2><button class='run ghost' onclick='closeDrawer()' aria-label='Close'>&#x2715; Close</button></div>"+
  "<div class='help'>Paste something you read. The pod saves it word for word, the sparring partner runs a pre-mortem on it "+
  "(what if its main claim is wrong?), and you decide whether it becomes one of your calls.</div>"+
  "<input id='arttitle' placeholder='Title (optional)' style='width:100%;margin-top:8px'>"+
  "<input id='arturl' placeholder='Link (optional, https://...)' style='width:100%;margin-top:8px'>"+
  "<textarea class='say' id='arttext' style='margin-top:8px;min-height:220px' placeholder='Paste the article text here'></textarea>"+
  "<div class='foot'><button class='run' onclick='artSave()'>Save and run the pre-mortem</button> <span class='small muted' id='artmsg'></span></div>"+
  "<div id='artlist' class='small' style='margin-top:14px'></div>");
  api('/api/articles',{action:'list'}).then(function(j){ if(!j.ok||!j.items.length) return;
    document.getElementById('artlist').innerHTML="<div class='muted'>Earlier articles</div>"+j.items.map(function(a){
      return "<div class='artrow'>"+esc(a.added)+" · "+esc(a.title)+" <button class='run ghost' onclick=\"artPre('"+esc(a.path)+"')\">Pre-mortem</button>"+
        " <button class='run ghost' onclick=\"artCall('"+esc(a.path)+"')\">Make this a call</button></div>"; }).join(''); });
  setTimeout(function(){ var t=document.getElementById('arttext'); if(t) t.focus(); },50); }
function artSave(){ var v=function(i){return document.getElementById(i).value;};
  api('/api/articles',{action:'save',text:v('arttext'),title:v('arttitle'),url:v('arturl')}).then(function(j){
    if(!j.ok){ document.getElementById('artmsg').textContent=j.message; return; } toast(j.message); artPre(j.path); }); }
function artPre(path){ api('/api/articles',{action:'premortem',path:path}).then(function(m){ if(!m.ok){toast(m.message);return;}
  api('/api/chat/start',{agent:'A0',ticker:'',mode:'premortem'}).then(function(j){ if(!j.ok){toast(j.message);return;}
    var go=function(){ api('/api/chat/send',{id:j.chat.id,text:m.message}).then(function(k){ if(!k.ok){toast(k.message);return;}
      k.chat.artpath=path; showChat(k.chat); }); };
    showChat(j.chat); var w=function(){ api('/api/chat/get',{id:j.chat.id}).then(function(g){ if(g.ok&&g.chat.status==='thinking') setTimeout(w,1500); else go(); }); }; w(); }); }); }
function artCall(path){ api('/api/articles',{action:'call',path:path}).then(after); }
"""

CSS = ".artrow{display:flex;align-items:center;gap:6px;padding:4px 0;border-bottom:1px solid var(--line,#e5e2dc)}"


def main(argv=None) -> int:
    for a in listing(POD):
        print(f"{a['added']}  {a['title']}  ({a['path']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
