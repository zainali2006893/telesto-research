"""Token log: what each agent run and chat turn used, and which runs were skipped because nothing changed.

No AI. Claude Code prints a "result" line at the end of every `claude -p` run with the token counts
(input, output, cache reads, cache writes), the number of turns and an API-price estimate (total_cost_usd).
On the Pro plan you pay nothing extra: the estimate is only a yardstick for how much of your weekly limit
a run eats. This file keeps one line per run in runs/usage.jsonl and draws the Workshop table.

Usage:
    python3 tools/usage.py            # last 7 days, per agent
    python3 tools/usage.py --days 30
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent


def log_path(pod: Path) -> Path:
    return pod / "runs" / "usage.jsonl"


def from_result(event: dict) -> dict:
    """The numbers we keep from a stream-json / json "result" event."""
    u = event.get("usage") or {}

    def n(k):
        try:
            return int(u.get(k) or 0)
        except (TypeError, ValueError):
            return 0
    try:
        cost = float(event.get("total_cost_usd") or 0)
    except (TypeError, ValueError):
        cost = 0.0
    return {"input": n("input_tokens"), "output": n("output_tokens"), "cache_read": n("cache_read_input_tokens"),
            "cache_write": n("cache_creation_input_tokens"), "turns": int(event.get("num_turns") or 0),
            "seconds": round((event.get("duration_ms") or 0) / 1000), "cost_usd": round(cost, 4)}


def count_tools(event: dict, counts: dict) -> None:
    """Add one stream-json event's tool calls to `counts`: per tool name, plus 'checks' (runs of the output
    check) and 'searches' (grep/rg/find/sed/awk/cat/head/tail shell calls). Turns drive the cost, and these say
    which kind of turn a run spends them on."""
    if event.get("type") != "assistant":
        return
    for b in (event.get("message") or {}).get("content", []) or []:
        if b.get("type") != "tool_use":
            continue
        name = str(b.get("name") or "?")
        counts[name] = counts.get(name, 0) + 1
        cmd = str((b.get("input") or {}).get("command") or "")
        if "check_agent_output" in cmd or "check_memo" in cmd:
            counts["checks"] = counts.get("checks", 0) + 1
        elif name == "Bash" and cmd.lstrip().split(" ")[0] in ("grep", "rg", "find", "sed", "awk", "cat", "head", "tail"):
            counts["searches"] = counts.get("searches", 0) + 1


CAP_HIT = ("error_max_turns", "error_max_budget_usd", "error_max_budget")


def record(pod: Path, kind: str, agent: str, ticker: str | None, numbers: dict | None = None, note: str = "") -> None:
    """kind: run | chat | skipped. Never raises: the log must not break a run."""
    row = {"at": dt.datetime.now().isoformat(timespec="seconds"), "kind": kind, "agent": agent,
           "ticker": ticker or "", **(numbers or {})}
    if note:
        row["note"] = note
    try:
        p = log_path(pod)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def rows(pod: Path, days: int = 7, today: dt.date | None = None) -> list[dict]:
    p = log_path(pod)
    if not p.exists():
        return []
    since = (today or dt.date.today()) - dt.timedelta(days=days - 1)
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
            if dt.date.fromisoformat(r["at"][:10]) >= since:
                out.append(r)
        except (ValueError, KeyError, TypeError):
            continue
    return out


def typical(pod: Path, agent: str, days: int = 30) -> dict | None:
    """Median API-price estimate and turns of this agent's last runs, for the hint before a run. None if no runs."""
    xs = [r for r in rows(pod, days) if r.get("agent") == agent and r.get("kind") in ("run", "chat")
          and r.get("cost_usd") is not None]
    if not xs:
        return None
    costs = sorted(float(r.get("cost_usd") or 0) for r in xs)
    return {"cost_usd": costs[len(costs) // 2], "runs": len(xs)}


def summary(pod: Path, days: int = 7, today: dt.date | None = None) -> list[dict]:
    """One row per agent: runs, chat turns, skipped, tokens, API-price estimate. Biggest first."""
    by: dict[str, dict] = {}
    for r in rows(pod, days, today):
        s = by.setdefault(r.get("agent", "?"), {"agent": r.get("agent", "?"), "runs": 0, "chats": 0, "skipped": 0,
                                                 "fresh": 0, "cache_read": 0, "output": 0, "cost_usd": 0.0,
                                                 "turns": 0, "checks": 0, "searches": 0, "cap_hits": 0})
        kind = r.get("kind")
        if kind == "skipped":
            s["skipped"] += 1
            continue
        s["runs" if kind == "run" else "chats"] += 1
        s["fresh"] += int(r.get("input", 0)) + int(r.get("cache_write", 0))
        s["cache_read"] += int(r.get("cache_read", 0))
        s["output"] += int(r.get("output", 0))
        s["cost_usd"] += float(r.get("cost_usd", 0))
        if kind == "run":
            s["turns"] += int(r.get("turns", 0))
            t = r.get("tools") or {}
            s["checks"] += int(t.get("checks", 0))
            s["searches"] += int(t.get("searches", 0))
            s["cap_hits"] += 1 if r.get("cap_hit") else 0
    return sorted(by.values(), key=lambda s: -s["cost_usd"])


def _per(r: dict, key: str) -> str:
    return f"{r[key] / r['runs']:.0f}" if r["runs"] else ""


def _k(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(n)


def html_table(pod: Path, days: int = 7) -> str:
    rs = summary(pod, days)
    if not rs:
        return ("<p class='small muted'>No token numbers yet. Each agent run and chat turn adds a line here from now on.</p>")
    body = "".join(
        f"<tr><td>{html.escape(r['agent'])}</td><td>{r['runs']}</td><td>{r['chats']}</td><td>{r['skipped']}</td>"
        f"<td>{_k(r['fresh'])}</td><td>{_k(r['cache_read'])}</td><td>{_k(r['output'])}</td>"
        f"<td>{r['cost_usd']:.2f}</td><td>{_per(r, 'turns')}</td><td>{_per(r, 'checks')}</td>"
        f"<td>{_per(r, 'searches')}</td><td>{r['cap_hits'] or ''}</td></tr>" for r in rs)
    tot = sum(r["cost_usd"] for r in rs)
    skipped = sum(r["skipped"] for r in rs)
    return (f"<table><thead><tr><th>Agent</th><th>Runs</th><th>Chat turns</th><th>Skipped (no new inputs)</th>"
            "<th>New tokens in</th><th>Cache reads</th><th>Tokens out</th><th>API-price $</th>"
            "<th title='Steps per run: each step re-reads the whole conversation, so steps drive the cost'>Steps a run</th>"
            "<th title='Times a run checked its own output'>Checks a run</th>"
            "<th title='Shell searches (grep, cat...) a run'>Searches a run</th><th>Hit its cap</th></tr></thead>"
            f"<tbody>{body}</tbody></table><p class='small muted'>Last {days} days. API-price $ {tot:.2f} is what the same "
            "work would cost on the paid API: on Pro you pay nothing extra, so read it as a share of your weekly limit. "
            f"{skipped} run(s) were skipped because their inputs hadn't changed since a run that passed its check.</p>")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    rs = summary(Path(a.pod), a.days)
    if not rs:
        print("No token numbers yet.")
        return 0
    print(f"{'agent':6} {'runs':>5} {'chats':>6} {'skipped':>8} {'new in':>8} {'cache rd':>9} {'out':>7} {'API $':>7}")
    for r in rs:
        print(f"{r['agent']:6} {r['runs']:>5} {r['chats']:>6} {r['skipped']:>8} {_k(r['fresh']):>8} "
              f"{_k(r['cache_read']):>9} {_k(r['output']):>7} {r['cost_usd']:>7.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
