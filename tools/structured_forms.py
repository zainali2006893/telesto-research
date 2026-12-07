"""Structured in-app forms that read and write the pod's canonical Markdown/CSV/JSON files.

Plain Python, no AI, no trading. Every save writes a backup in runs/edits/ and updates saves.jsonl
so agent file guards preserve Zain's edits.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drafts  # noqa: E402
import models  # noqa: E402
import editor  # noqa: E402
import reverse_dcf  # noqa: E402
import rules_sheet as rs  # noqa: E402
import score_calls  # noqa: E402
import variant_table  # noqa: E402

STATUS_KEYS = [
    "Ticker", "Status", "Direction", "Style", "Pair other leg", "Entry date", "Entry price",
    "Position size (% of book)", "Target price", "Timeframe (months)", "Horizon",
    "Main catalyst date", "Last add date", "Last add price", "Re-underwrite note", "Linked call_id",
]
PROCESS_OUTCOMES = {
    "good_right": "Good process · Right",
    "lucky_right": "Lucky · Right (right for wrong reason)",
    "bad_luck_wrong": "Bad luck · Wrong (sound process)",
    "error_wrong": "Process error · Wrong",
}


def _safe_write(pod: Path, p: Path, text: str, now: dt.datetime | None = None) -> None:
    now = now or dt.datetime.now()
    editor.backup(pod, p.relative_to(pod).as_posix(), p, now)
    drafts._write(pod, p, text)


def _metric_suggestions(pod: Path, name_dir: Path) -> list[str]:
    out = ["drawdown from entry"]
    seen = set(out)
    mp = name_dir / "metrics.csv"
    if mp.exists():
        with mp.open(newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                m = (r.get("metric") or "").strip()
                if m and m.lower() not in seen:
                    seen.add(m.lower())
                    out.append(m)
    ep = name_dir / "estimates.csv"
    if ep.exists():
        with ep.open(newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                m = (r.get("metric") or "").strip()
                if m and m.lower() not in seen:
                    seen.add(m.lower())
                    out.append(m)
    t = name_dir.name.upper()
    out += [f"tracker:short:{t}:days_to_cover", f"tracker:short:{t}:short_pct_float"]
    return out


# ---------- estimates.csv ----------

def load_estimates(name_dir: Path) -> dict:
    rows = []
    p = name_dir / "estimates.csv"
    if p.exists():
        with p.open(newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                m = (r.get("metric") or "").strip()
                per = (r.get("period") or "").strip()
                val = (r.get("value") or "").strip()
                reas = (r.get("reasoning") or "").strip()
                if m or per or val or reas:
                    rows.append({"metric": m, "period": per, "value": val, "reasoning": reas})
    street, src = variant_table.load_consensus(name_dir)
    street_list = [{"metric_key": k[0], "period": k[1], "value": v} for k, v in sorted(street.items())]
    return {"ok": True, "ticker": name_dir.name, "rows": rows, "street": street_list, "street_source": src}


def save_estimates(pod: Path, name_dir: Path, rows: list[dict]) -> dict:
    clean = []
    for i, r in enumerate(rows, 1):
        m = str(r.get("metric", "")).strip()
        per = str(r.get("period", "")).strip()
        val = str(r.get("value", "")).strip()
        reas = str(r.get("reasoning", "")).strip()
        if not (m or per or val or reas):
            continue
        if not m or not per or not val:
            return {"ok": False, "message": f"Row {i}: metric, period and value are required."}
        if rs.to_number(val) is None:
            return {"ok": False, "message": f"Row {i} ({m}): '{val}' does not look like a number (e.g. 4900 or 38%)."}
        clean.append({"metric": m, "period": per, "value": val, "reasoning": reas})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["metric", "period", "value", "reasoning"])
    w.writeheader()
    w.writerows(clean)
    _safe_write(pod, name_dir / "estimates.csv", buf.getvalue())
    models.snapshot_ours(name_dir)   # a dated copy, so your past numbers stay on record
    drafts.log_event(pod, name_dir, f"Updated estimates.csv ({len(clean)} row(s))")
    return {"ok": True, "message": f"Saved {len(clean)} estimate row(s) to estimates.csv."}


# ---------- rules_sheet.md ----------

def load_rules(pod: Path, name_dir: Path) -> dict:
    p = name_dir / "rules_sheet.md"
    if not p.exists():
        text = editor.template_text(pod, f"names/{name_dir.name}/rules_sheet.md", "rules_sheet.md")
        p.write_text(text, encoding="utf-8")
    sh = rs.parse(p)
    status = {k: sh.get(k.lower(), "") for k in STATUS_KEYS}
    if not status["Ticker"]:
        status["Ticker"] = name_dir.name
    rules = [{
        "type": r.type,
        "metric": r.metric_text,
        "comparison": r.comparison,
        "value": r.value_text,
        "deadline": r.deadline.isoformat() if r.deadline else "any time",
    } for r in sh.rules]
    calls = [c["call_id"] for c in load_calls(pod, name_dir.name) if c.get("call_id")]
    return {
        "ok": True,
        "ticker": name_dir.name,
        "status": status,
        "rules": rules,
        "problems": sh.problems,
        "metrics": _metric_suggestions(pod, name_dir),
        "calls": calls,
    }


def _replace_md_section_table(text: str, heading: str, new_table: str) -> str:
    pat = re.compile(rf"(?ms)(^##\s+{re.escape(heading)}\s*\n)(.*?)(?=^##\s|\Z)")
    m = pat.search(text)
    if not m:
        return text.rstrip() + f"\n\n## {heading}\n\n{new_table}\n"
    body = m.group(2)
    comments = "\n".join(re.findall(r"(?s)<!--.*?-->", body))
    head = m.group(1) + (f"\n{comments}\n\n" if comments else "\n")
    return text[:m.start()] + head + new_table.rstrip() + "\n\n" + text[m.end():].lstrip("\n")


def _cell(v: str) -> str:
    return " ".join(str(v or "").replace("|", "/").splitlines()).strip()


def save_rules(pod: Path, name_dir: Path, status: dict, rules: list[dict]) -> dict:
    p = name_dir / "rules_sheet.md"
    if not p.exists():
        p.write_text(editor.template_text(pod, f"names/{name_dir.name}/rules_sheet.md", "rules_sheet.md"), encoding="utf-8")
    text = p.read_text(encoding="utf-8")
    status_lines = ["| Field | Value |", "|---|---|"]
    for k in STATUS_KEYS:
        val = name_dir.name if k == "Ticker" and not str(status.get(k, "")).strip() else _cell(status.get(k, ""))
        status_lines.append(f"| {k} | {val} |")

    rule_lines = ["| Type | Metric | Comparison | Value | Deadline |", "|---|---|---|---|---|"]
    for i, r in enumerate(rules, 1):
        tp = _cell(r.get("type", "")).lower()
        met = _cell(r.get("metric", ""))
        cmp_ = _cell(r.get("comparison", ""))
        val = _cell(r.get("value", ""))
        dl = _cell(r.get("deadline", "")) or "any time"
        if not (tp or met or val):
            continue
        if tp not in rs.TYPES:
            return {"ok": False, "message": f"Rule {i}: type must be signpost, kill, upgrade, or review."}
        if not met or cmp_ not in rs.COMPARISONS or rs.to_number(val) is None:
            return {"ok": False, "message": f"Rule {i}: needs metric, comparison (> >= < <= =), and numeric value."}
        if dl.lower() != "any time":
            try:
                dt.date.fromisoformat(dl)
            except ValueError:
                return {"ok": False, "message": f"Rule {i}: deadline '{dl}' must be YYYY-MM-DD or 'any time'."}
        rule_lines.append(f"| {tp} | {met} | {cmp_} | {val} | {dl} |")

    out = _replace_md_section_table(text, "Status", "\n".join(status_lines))
    out = _replace_md_section_table(out, "Rules", "\n".join(rule_lines))
    _safe_write(pod, p, out)
    parsed = rs.parse(p)
    drafts.log_event(pod, name_dir, f"Updated rules sheet ({parsed.get('status') or 'Watch'}, {len(parsed.rules)} rule(s))")
    return {"ok": True, "message": f"Saved rules_sheet.md ({len(parsed.rules)} rule(s)).", "problems": parsed.problems}


# ---------- Bear Panel rebuttals ----------

def _set_rebuttal(text: str, persona: str, reb: str) -> str | None:
    """Put Zain's rebuttal on the persona's `Rebuttal:` line (replacing any old one, continuation lines too)."""
    pat = re.compile(rf"(?ms)(^##\s+{re.escape(persona)}\s*\n)(.*?)(?=^##\s|\Z)")
    m = pat.search(text)
    if not m:
        return None
    body = m.group(2)
    line = re.compile(r"(?im)^(\s*\**\s*Rebuttal\s*\**\s*:\**).*(?:\n(?!\s*\**[A-Za-z ]+\**\s*:|\s*$|##).*)*")
    if line.search(body):
        new_body = line.sub(lambda x: f"{x.group(1)} {reb}", body, count=1)
    else:
        new_body = body.rstrip("\n") + f"\nRebuttal: {reb}\n\n"
    return text[:m.start()] + m.group(1) + new_body + text[m.end():]


def save_bear_rebuttal(pod: Path, name_dir: Path, persona: str, rebuttal: str) -> dict:
    """Zain's own rebuttal under one bear point. The words are his, saved as typed (on one line).

    The bear panel is an agent draft, so writing into it would make it look like a new draft from the agent.
    To avoid that, an approved (or set-aside) panel stays approved, and the approved copy in the report gets
    the same rebuttal, so the report and the Gatekeeper agree."""
    p = name_dir / "agents" / "bear_panel.md"
    if not p.exists():
        return {"ok": False, "message": "No bear panel yet. Ask for one first."}
    persona = (persona or "").strip()
    reb = " ".join((rebuttal or "").split())
    if not persona:
        return {"ok": False, "message": "Pick a bear point."}
    if len(reb.split()) < 5:
        return {"ok": False, "message": "Write at least 5 words: a real counter-argument, not a placeholder."}
    old = p.read_text(encoding="utf-8", errors="replace")
    updated = _set_rebuttal(old, persona, reb)
    if updated is None:
        return {"ok": False, "message": f"Could not find the bear point '{persona}'."}
    st = drafts.load_state(name_dir)
    seen = st["files"].get(p.name, {})
    old_h, new_h = drafts.sha(old), drafts.sha(updated)
    _safe_write(pod, p, updated)
    changed = False
    for k in ("approved", "dismissed"):
        if seen.get(k) == old_h:
            seen[k] = new_h
            changed = True
    if changed:
        st["files"][p.name] = seen
        drafts.save_state(pod, name_dir, st)
    rp = drafts.report_dir(name_dir) / "risks.md"
    if rp.exists():
        rtext = rp.read_text(encoding="utf-8", errors="replace")
        r_new = _set_rebuttal(rtext, persona, reb)
        if r_new is not None and r_new != rtext:
            _safe_write(pod, rp, r_new)
    drafts.log_event(pod, name_dir, f"Wrote your rebuttal to the bear point '{persona}'")
    return {"ok": True, "message": f"Saved your rebuttal to '{persona}'."}


# ---------- Reverse DCF ----------

def load_reverse_dcf(pod: Path, name_dir: Path, latest_price: float | None = None) -> dict:
    p = name_dir / "reverse_dcf.json"
    cfg = {}
    if p.exists():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            cfg = {}
    defaults = {
        "price": latest_price or "",
        "shares": "",
        "net_debt": 0,
        "revenue": "",
        "margin_now": 0.15,
        "margin_target": 0.25,
        "years": 5,
        "discount": 0.10,
        "terminal_growth": 0.03,
        "your_growth": "",
    }
    defaults.update({k: v for k, v in cfg.items() if v is not None})
    if not defaults["price"] and latest_price:
        defaults["price"] = round(latest_price, 2)
    return defaults


def run_reverse_dcf(pod: Path, name_dir: Path, params: dict, save: bool = False) -> dict:
    try:
        inp = reverse_dcf.Inputs(
            price=float(params["price"]),
            shares=float(params["shares"]),
            net_debt=float(params.get("net_debt") or 0),
            revenue=float(params["revenue"]),
            margin_now=float(params["margin_now"]),
            margin_target=float(params["margin_target"]),
            years=int(params.get("years") or 5),
            discount=float(params.get("discount") or 0.10),
            terminal_growth=float(params.get("terminal_growth") or 0.03),
        )
        if inp.price <= 0 or inp.shares <= 0 or inp.revenue <= 0:
            return {"ok": False, "message": "Price, diluted shares and revenue must be positive."}
        g = reverse_dcf.implied_growth(inp)
        rates, margins, grid = reverse_dcf.sensitivity(inp)
    except (KeyError, TypeError, ValueError) as ex:
        return {"ok": False, "message": str(ex)}

    your_val = None
    yg = params.get("your_growth")
    if yg not in (None, ""):
        try:
            d = reverse_dcf.dcf_value(inp, float(yg))
            your_val = {
                "growth": float(yg),
                "per_share": reverse_dcf.per_share(inp, d["ev"]),
                "ev": d["ev"],
                "upside_pct": (reverse_dcf.per_share(inp, d["ev"]) / inp.price - 1) * 100,
                "terminal_share_pct": d["terminal_share"] * 100,
            }
        except ValueError as ex:
            return {"ok": False, "message": str(ex)}

    if save:
        clean = {
            "price": inp.price, "shares": inp.shares, "net_debt": inp.net_debt,
            "revenue": inp.revenue, "margin_now": inp.margin_now, "margin_target": inp.margin_target,
            "years": inp.years, "discount": inp.discount, "terminal_growth": inp.terminal_growth,
        }
        if yg not in (None, ""):
            clean["your_growth"] = float(yg)
        _safe_write(pod, name_dir / "reverse_dcf.json", json.dumps(clean, indent=2) + "\n")
        drafts.log_event(pod, name_dir, f"Saved reverse_dcf.json (implied {g * 100:.1f}%/yr)")

    return {
        "ok": True,
        "ev": inp.enterprise_value,
        "implied_growth_pct": g * 100,
        "rates": [round(r * 100, 1) for r in rates],
        "margins": [round(m * 100, 1) for m in margins],
        "grid": grid,
        "your": your_val,
        "message": f"Market prices {g * 100:.1f}% annual revenue growth over {inp.years}y" + (" (saved)." if save else "."),
    }


# ---------- Call log (calls/call_log.csv) ----------

def _calls_path(pod: Path) -> Path:
    return pod / "calls" / "call_log.csv"


def load_calls(pod: Path, ticker: str = "") -> list[dict]:
    p = _calls_path(pod)
    if not p.exists():
        return []
    rows = score_calls.load(p)
    if ticker:
        t = ticker.upper()
        rows = [r for r in rows if (r.get("ticker") or "").upper() == t]
    return rows


def _write_calls(pod: Path, rows: list[dict]) -> None:
    p = _calls_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=score_calls.COLUMNS)
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in score_calls.COLUMNS})
    _safe_write(pod, p, buf.getvalue())


def _next_call_id(rows: list[dict], ticker: str, day: dt.date) -> str:
    prefix = f"{ticker.upper()}-{day:%Y%m}"
    n = sum(1 for r in rows if (r.get("call_id") or "").startswith(prefix)) + 1
    cid = f"{prefix}-{n:02d}"
    used = {r.get("call_id") for r in rows}
    while cid in used:
        n += 1
        cid = f"{prefix}-{n:02d}"
    return cid


def add_call(pod: Path, data: dict, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    t = str(data.get("ticker", "")).strip().upper()
    if not t or not (pod / "names" / t).is_dir():
        return {"ok": False, "message": "Pick a company on your board."}
    direction = str(data.get("direction", "")).strip().lower()
    style = str(data.get("style", "")).strip().lower() or "directional"
    if direction not in ("long", "short"):
        return {"ok": False, "message": "Direction must be long or short."}
    try:
        conf = float(str(data.get("confidence_pct", "")).strip().rstrip("%"))
        if not 0 <= conf <= 100:
            raise ValueError
    except ValueError:
        return {"ok": False, "message": "Confidence % must be between 0 and 100."}
    try:
        horizon = float(str(data.get("horizon_months", "3")).strip())
    except ValueError:
        return {"ok": False, "message": "Horizon (months) must be a number."}
    thesis = " ".join(str(data.get("thesis", "")).splitlines()).strip()
    if not thesis:
        return {"ok": False, "message": "Write a one-line thesis for the call."}
    cat = str(data.get("catalyst_date", "")).strip()
    if cat:
        try:
            dt.date.fromisoformat(cat)
        except ValueError:
            return {"ok": False, "message": "Catalyst date must be YYYY-MM-DD."}

    rows = load_calls(pod)
    cid = _next_call_id(rows, t, today)
    rows.append({
        "call_id": cid, "ticker": t, "status": "open", "direction": direction, "style": style,
        "open_date": today.isoformat(), "confidence_pct": f"{conf:g}", "horizon_months": f"{horizon:g}",
        "catalyst_date": cat, "thesis": thesis, "close_date": "", "outcome": "", "brier": "",
        "notes": " ".join(str(data.get("notes", "")).splitlines()).strip(),
    })
    _write_calls(pod, rows)
    drafts.log_event(pod, pod / "names" / t, f"Logged call {cid} ({direction}, {conf:g}% conf)")
    return {"ok": True, "call_id": cid, "message": f"Logged call {cid} ({t} {direction}, {conf:g}% confidence)."}


def close_call(pod: Path, call_id: str, outcome: str, close_date: str = "",
               process: str = "", lesson: str = "") -> dict:
    cid = (call_id or "").strip()
    out = score_calls.parse_outcome(outcome)
    if out is None:
        return {"ok": False, "message": "Outcome must be right or wrong."}
    cdate = (close_date or "").strip() or dt.date.today().isoformat()
    try:
        dt.date.fromisoformat(cdate)
    except ValueError:
        return {"ok": False, "message": "Close date must be YYYY-MM-DD."}
    rows = load_calls(pod)
    row = next((r for r in rows if r.get("call_id") == cid), None)
    if row is None:
        return {"ok": False, "message": f"Call '{cid}' not found."}
    conf = float(str(row.get("confidence_pct", "50")).strip().rstrip("%"))
    b = score_calls.brier(conf, out)
    row["status"] = "closed"
    row["close_date"] = cdate
    row["outcome"] = "right" if out == 1 else "wrong"
    row["brier"] = f"{b:.4f}"
    tag = PROCESS_OUTCOMES.get(process, process.strip())
    extra = " · ".join(x for x in (tag, " ".join((lesson or "").splitlines()).strip()) if x)
    if extra:
        prev = (row.get("notes") or "").strip()
        row["notes"] = f"{prev} | {extra}".strip(" |") if prev else extra
    _write_calls(pod, rows)
    t = (row.get("ticker") or "").upper()
    if t and (pod / "names" / t).is_dir():
        drafts.log_event(pod, pod / "names" / t, f"Closed call {cid}: {row['outcome']} (Brier {b:.3f})")
    return {"ok": True, "message": f"Closed {cid} as {row['outcome']} (Brier {b:.3f})."}


# ---------- Earnings cards ----------

def save_earnings_card(pod: Path, name_dir: Path, quarter: str, meta: dict, lines: list[dict]) -> dict:
    q = re.sub(r"[^A-Za-z0-9._-]", "", (quarter or "").strip())
    if not q:
        return {"ok": False, "message": "Quarter is required (e.g. 2027Q1)."}
    pd_str = str(meta.get("print_date", "")).strip()
    if pd_str:
        try:
            dt.date.fromisoformat(pd_str)
        except ValueError:
            return {"ok": False, "message": "Print date must be YYYY-MM-DD."}
    t = name_dir.name.upper()
    out = [
        f"# {t} earnings card",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Ticker | {t} |",
        f"| Quarter | {_cell(q)} |",
        f"| Print date | {_cell(pd_str)} |",
        f"| Implied move | {_cell(meta.get('implied_move', ''))} |",
        f"| My expected move | {_cell(meta.get('my_move', ''))} |",
        f"| Kill trigger | {_cell(meta.get('kill_trigger', ''))} |",
        f"| If it beats | {_cell(meta.get('if_beats', ''))} |",
        f"| If it misses | {_cell(meta.get('if_misses', ''))} |",
        "",
        "| Line | Market expects | I need to see | Comparison |",
        "|---|---|---|---|",
    ]
    kept = 0
    for ln in lines:
        name = _cell(ln.get("line", ""))
        if not name:
            continue
        op = _cell(ln.get("op", ">=")) or ">="
        if op not in (">=", ">", "<=", "<"):
            return {"ok": False, "message": f"Comparison for '{name}' must be >=, >, <=, or <."}
        out.append(f"| {name} | {_cell(ln.get('expects', ''))} | {_cell(ln.get('need', ''))} | {op} |")
        kept += 1
    if not kept:
        out += ["| revenue $m | | | >= |", "| gross margin | | | >= |"]
    dest = name_dir / "earnings_cards" / f"{q}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    _safe_write(pod, dest, "\n".join(out) + "\n")
    drafts.log_event(pod, name_dir, f"Saved earnings card {q}")
    return {"ok": True, "message": f"Saved earnings_cards/{q}.md."}
