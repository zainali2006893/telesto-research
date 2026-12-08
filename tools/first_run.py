"""First run: the five steps from a fresh install to a first useful page, shown on Morning until done. No AI.

The design review found a new user lands on "Nothing needs you" and "No companies yet" with setup only possible
from Terminal. This card lists what to do, ticks each step off by itself (it checks the pod's files), and goes
away once every step is done or you hide it.

    1. Your name and email for the SEC (saved in pod_config.json from a small form here; sent only to sec.gov)
    2. Market data from Alpaca (free; keys stay out of the browser: one Terminal command)
    3. Your first company
    4. The first research drafts on it
    5. Your first market call, written as a theme

Usage:
    python3 tools/first_run.py          # print the steps and which are done
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
e = html.escape


def _cfg(pod: Path) -> dict:
    p = pod / "pod_config.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def _companies(pod: Path) -> list[Path]:
    d = pod / "names"
    return [p for p in sorted(d.iterdir()) if p.is_dir() and not p.name.startswith((".", "_"))] if d.exists() else []


def steps(pod: Path) -> list[dict]:
    import alpaca_keys
    import collector
    cfg = _cfg(pod)
    names = _companies(pod)
    try:
        market = alpaca_keys.have(alpaca_keys.load(pod))
    except Exception:
        market = False
    drafts_done = any((n / "agents").exists() and any(p.suffix == ".md" and p.name != "README.md"
                                                       for p in (n / "agents").glob("*.md"))
                      or ((n / "report").exists() and any((n / "report").glob("*.md"))) for n in names)
    themes_dir = pod / "desk" / "themes"
    theme_done = False
    for p in sorted(themes_dir.glob("*.md")) if themes_dir.exists() else []:
        q = re.search(r"(?im)^Question\s*:\s*(.+)$", p.read_text(encoding="utf-8", errors="replace"))
        if q and q.group(1).strip() not in ("", "?"):
            theme_done = True
    return [
        {"key": "contact", "title": "Your name and email for the SEC",
         "why": "The SEC asks every program that reads its filings to say who is calling. Sent only to sec.gov.",
         "done": bool(collector.sec_contact(cfg))},
        {"key": "market", "title": "Market data (Alpaca, free)",
         "why": "Prices, your positions and the Book page. Your keys never go through the browser.",
         "done": market},
        {"key": "company", "title": "Add your first company",
         "why": "Any US-listed ticker. Its filings start downloading straight away.", "done": bool(names)},
        {"key": "research", "title": "Get the first research drafts",
         "why": "Open the company and press Update the research. Drafts come back for you to approve.",
         "done": drafts_done},
        {"key": "theme", "title": "Write your first market call as a theme",
         "why": "One question in your words, the tickers it touches, and the numbers that would move first.",
         "done": theme_done},
    ]


def done(pod: Path) -> bool:
    return all(s["done"] for s in steps(pod)) or bool(_cfg(pod).get("first_run_hidden"))


def _action(key: str) -> str:
    if key == "contact":
        return ("<form class='fr-contact' onsubmit=\"event.preventDefault();api('/api/setup/contact',"
                "{name:this.name.value,email:this.email.value}).then(after)\">"
                "<input name='name' placeholder='Your name' required style='width:160px'> "
                "<input name='email' type='email' placeholder='you@domain.com' required style='width:200px'> "
                "<button class='run'>Save</button></form>")
    if key == "market":
        return ("<div class='small'>In a <b>new</b> Terminal window (not the one running the app), paste:"
                "<pre style='margin:6px 0'>cd ~/Documents/pod\n./pod setup alpaca</pre>It asks for your paper-account "
                "keys from alpaca.markets and saves them in a private file. This card ticks itself once they work.</div>")
    if key == "company":
        return "<button class='run' onclick=\"location.hash='#companies'\">Go to Companies</button>"
    if key == "research":
        return "<button class='run ghost' onclick=\"location.hash='#companies'\">Open a company</button>"
    if key == "theme":
        return ("<button class='run' onclick=\"api('/api/theme/starter',{}).then(r=>{after(r);location.hash='#docs';"
                "setTimeout(()=>window.pickDoc&&pickDoc('themes'),300)})\">Start a theme</button>")
    return ""


def card_html(pod: Path) -> str:
    if done(pod):
        return ""
    ss = steps(pod)
    n_done = sum(s["done"] for s in ss)
    nxt = next(i for i, s in enumerate(ss) if not s["done"])
    rows = []
    for i, s in enumerate(ss):
        mark = "✓" if s["done"] else str(i + 1)
        body = (f"<div class='small muted'>{e(s['why'])}</div><div style='margin-top:8px'>{_action(s['key'])}</div>"
                if i == nxt else "")
        rows.append(f"<li style='margin:8px 0;{'opacity:.55' if s['done'] else ''}'><b>{mark}</b> "
                    f"{'<s>' if s['done'] else ''}{e(s['title'])}{'</s>' if s['done'] else ''}{body}</li>")
    return (f"<div class='card' id='firstrun' style='margin-bottom:16px'><div class='top'><b>Getting started</b> "
            f"<span class='small muted'>Step {nxt + 1} of {len(ss)} · {n_done} done</span>"
            f"<button class='run ghost' style='float:right' onclick=\"api('/api/setup/hide-first-run',{{}}).then(after)\">"
            f"Hide</button></div><ol style='list-style:none;padding-left:0'>{''.join(rows)}</ol></div>")


def save_contact(pod: Path, name: str, email: str) -> dict:
    """Same check and file as `collector.py setup`: pod_config.json sec_user_agent = 'Name email', your_name = Name."""
    import collector
    name, email = (name or "").strip(), (email or "").strip()
    if (not name or len(name) > 80 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
            or collector.PLACEHOLDER.search(f"{name} {email}")):
        return {"ok": False, "message": "Not saved: give a real name and an email like you@domain.com."}
    path = pod / "pod_config.json"
    cfg = _cfg(pod)
    if not cfg and (pod / "templates" / "pod_config.json").exists():
        cfg = json.loads((pod / "templates" / "pod_config.json").read_text(encoding="utf-8"))
    cfg["sec_user_agent"] = f"{name} {email}"
    cfg["your_name"] = name
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "message": "Saved. Filings for your companies will download with the next refresh."}


def hide(pod: Path) -> dict:
    path = pod / "pod_config.json"
    cfg = _cfg(pod)
    cfg["first_run_hidden"] = True
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "message": "Hidden. Everything it pointed to is still on its own tab."}


def main(argv=None) -> int:
    for i, s in enumerate(steps(POD), 1):
        print(f"{'done' if s['done'] else 'todo'}  {i}. {s['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
