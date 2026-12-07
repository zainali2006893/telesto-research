"""Unit-economics calculator: your assumptions, Python's arithmetic. No AI, no trading.

Each model is a plain text file in desk/models/ that YOU write (agents never edit it). The pod only does the
sums, shows every step in words, and lists which companies each result touches. When an input points at a
tracker series (for example a GPU rental price), the newest tracker value is used and the page says so.

File format (one line each; anything else is free text for you):

    # Cost to serve a million tokens on rented GPUs
    input gpu_hour = 2.10 $/GPU-hour        | my guess from GPU rental quotes
    input gpu_hour = tracker:gpu:h100-median $/GPU-hour     (uses the newest tracker value instead)
    input tokens_per_sec = 3000 tokens/s    | why I chose it
    calc tokens_per_hour = tokens_per_sec * 3600            tokens
    calc cost_per_m = gpu_hour / tokens_per_hour * 1000000  $/million tokens | what it means
    exposed NBIS: rents GPUs by the hour, so gpu_hour is its price
    exposed CRWV: same business model

An input with no number yet ("input x = ? units") is shown as missing and nothing that depends on it is worked out.
Allowed in a calc: numbers, names already defined above, + - * / ** and brackets. Nothing else runs.
"""
from __future__ import annotations

import ast
import datetime as dt
import html
import operator
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trackers  # noqa: E402

e = html.escape
LINE = re.compile(r"^(input|calc)\s+([a-z_][a-z0-9_]*)\s*=\s*(.+)$", re.I)
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


class Bad(Exception):
    pass


def safe_eval(expr: str, names: dict[str, float]) -> float:
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in names:
                raise Bad(f"'{n.id}' has no value yet")
            return names[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        raise Bad("only numbers, names and + - * / ** are allowed")
    try:
        return ev(ast.parse(expr, mode="eval"))
    except ZeroDivisionError:
        raise Bad("divides by zero")
    except SyntaxError:
        raise Bad("can't read the sum")


def parse(text: str) -> dict:
    m = {"title": "", "lines": [], "exposed": []}
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("# ") and not m["title"]:
            m["title"] = s[2:].strip()
            continue
        x = re.match(r"(?i)^exposed\s+([A-Z0-9.:\-]+)\s*:\s*(.+)$", s)
        if x:
            m["exposed"].append((x.group(1).upper(), x.group(2).strip()))
            continue
        x = LINE.match(s)
        if not x:
            continue
        kind, name, rest = x.group(1).lower(), x.group(2), x.group(3)
        rest, _, note = rest.partition("|")
        rest = rest.strip()
        if kind == "input":
            v, _, unit = rest.partition(" ")
            m["lines"].append({"kind": kind, "name": name, "value": v.strip(), "unit": unit.strip(), "note": note.strip()})
        else:
            parts = re.split(r"\s{2,}", rest, maxsplit=1)
            m["lines"].append({"kind": kind, "name": name, "expr": parts[0].strip(),
                               "unit": parts[1].strip() if len(parts) > 1 else "", "note": note.strip()})
    return m


def compute(m: dict, pod: Path, as_of: dt.date) -> list[dict]:
    names: dict[str, float] = {}
    tv = None
    out = []
    for ln in m["lines"]:
        r = dict(ln)
        if ln["kind"] == "input":
            v = ln["value"]
            if v.lower().startswith("tracker:"):
                tv = tv if tv is not None else trackers.load_all(pod, as_of)
                pts = tv.get(v[8:])
                if pts:
                    r["result"], r["from"] = pts[-1][1], f"tracker {v[8:]} on {pts[-1][0].isoformat()}"
                else:
                    r["error"] = f"no data yet for tracker {v[8:]}"
            else:
                try:
                    r["result"], r["from"] = float(v.replace(",", "")), "your number"
                except ValueError:
                    r["error"] = "no number yet"
        else:
            try:
                r["result"] = safe_eval(ln["expr"], names)
            except Bad as ex:
                r["error"] = str(ex)
        if "result" in r:
            names[ln["name"]] = r["result"]
        out.append(r)
    return out


def _fmt(v: float) -> str:
    if abs(v) >= 1e6:
        return f"{v:,.0f}"
    if abs(v) >= 100:
        return f"{v:,.1f}"
    return f"{v:,.4g}"


def models(pod: Path) -> list[Path]:
    d = pod / "desk" / "models"
    return sorted(d.glob("*.md")) if d.exists() else []


def render(pod: Path, as_of: dt.date | None = None) -> str:
    as_of = as_of or dt.date.today()
    files = models(pod)
    intro = ("<p class='small muted'>Your assumptions, the pod's arithmetic. Each step is shown in words so the chain "
             "is easy to check. Every number you see here is either yours or a tracker reading.</p>")
    if not files:
        return intro + ("<div class='empty'><span>No models yet. Start from the example (cost to serve a million tokens "
                        "on rented GPUs): every assumption is left blank for you.</span>"
                        "<button class='run' onclick=\"api('/api/model/starter',{}).then(after)\">Start from the example"
                        "</button></div>")
    out = [intro]
    for p in files:
        m = parse(p.read_text(encoding="utf-8", errors="replace"))
        rows = compute(m, pod, as_of)
        steps = []
        for i, r in enumerate(rows, 1):
            what = (f"{e(r['name'])} = {e(r['value'])}" if r["kind"] == "input" else f"{e(r['name'])} = {e(r['expr'])}")
            val = (f"<b>{_fmt(r['result'])}</b> {e(r['unit'])}" if "result" in r else f"<span class='warn'>{e(r['error'])}</span>")
            src = f" <span class='small muted'>({e(r['from'])})</span>" if r.get("from") else ""
            note = f"<div class='small muted'>{e(r['note'])}</div>" if r["note"] else ""
            steps.append(f"<li><code>{what}</code> → {val}{src}{note}</li>")
        exp = "".join(f"<li><b>{e(t)}</b>: {e(w)}</li>" for t, w in m["exposed"])
        rel = p.relative_to(pod).as_posix()
        out.append(f"<div class='sec'><div class='top'><b>{e(m['title'] or p.stem)}</b><span class='by'>Yours · "
                   f"<button class='run ghost' onclick=\"editFile('{e(rel)}')\">Edit</button></span></div><ol>{''.join(steps)}"
                   f"</ol>{'<div class=small><b>Companies it touches</b><ul>' + exp + '</ul></div>' if exp else ''}</div>")
    return "".join(out)


STARTER = """# Cost to serve a million tokens on rented GPUs
Starter model: the sums are set up, every assumption is yours to fill in (replace each ?).

input gpu_hour = ? $/GPU-hour                     | rental price for one GPU for an hour (or tracker:<series>)
input tokens_per_sec = ? tokens/s                 | output tokens one GPU serves per second for this model
input utilisation = ? share of hours busy (0-1)   | how much of the time the GPU is actually serving
calc tokens_per_hour = tokens_per_sec * 3600 * utilisation  tokens per paid GPU-hour
calc cost_per_m = gpu_hour / tokens_per_hour * 1000000  $ per million tokens | the cost floor for an API price
input api_price = ? $/million tokens              | the price a lab charges (OpenRouter list price, say)
calc gross_margin = (api_price - cost_per_m) / api_price  share of the price kept before other costs

exposed TICKER: write which result touches which company, and how
"""


def add_starter(pod: Path) -> dict:
    p = pod / "desk" / "models" / "cost_per_million_tokens.md"
    if p.exists():
        return {"ok": False, "message": "The example model is already there."}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(STARTER, encoding="utf-8")
    return {"ok": True, "message": "Added desk/models/cost_per_million_tokens.md. Every assumption is blank (?): "
            "fill them in with Edit."}
