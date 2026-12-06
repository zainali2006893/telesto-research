"""Supply-chain map: reads YOUR desk/supply_chain_map.md and answers "who is connected to whom". No AI.

The map is yours alone (house rule 4): this tool only reads it. It never writes, fills in or suggests a link.
It does three mechanical jobs:
  1. parse   the layers, and per company its suppliers, customers, peers, shared bottlenecks and
             unit-economics hooks, exactly as you wrote them
  2. links   for any company, every name on your map that is linked to it, and how
             ("NVDA is a supplier of NBIS (you wrote it under NBIS)"). A link written on one side counts for
             both: NBIS listing NVDA as a supplier means NBIS is one of NVDA's customers. Names that share a
             bottleneck you wrote down are linked through it.
  3. gaps    what is missing or one-sided, as plain lists for you (and the map coach) to look at:
             names on your watchlist that aren't on the map, companies with no suppliers or customers
             written, links written on one side only, bottlenecks only one company depends on, layers
             with nobody in them. It states what is missing; what to do about it is yours.

Format: see templates/desk/supply_chain_map.md.

Usage:
    python3 tools/supply_map.py show              # the map as the pod reads it
    python3 tools/supply_map.py links NVDA        # who is linked to NVDA, and how
    python3 tools/supply_map.py check             # gaps (never edits the file)
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
MAP = "desk/supply_chain_map.md"
FIELDS = {"suppliers": "suppliers", "supplier": "suppliers", "customers": "customers", "customer": "customers",
          "peers": "peers", "peer": "peers", "competitors": "peers",
          "shared bottlenecks": "bottlenecks", "bottlenecks": "bottlenecks",
          "unit-economics hooks": "hooks", "unit economics hooks": "hooks", "hooks": "hooks", "why": "why"}
LIST_FIELDS = ("suppliers", "customers", "peers")
# TW:2330, 2330.TW, or a ticker / name in CAPITALS (letters, digits, . and -)
TOKEN = re.compile(r"\bTW:\d{4,6}\b|\b\d{4,6}\.TWO?\b|\b[A-Z][A-Z0-9]*(?:[.\-][A-Z0-9]+)*\b")
NOT_TICKERS = {"I", "A", "AI", "OK", "TBD", "NA", "N", "TW", "US", "EU", "UK", "AND", "OR", "THE"}
INVERSE = {"suppliers": "customers", "customers": "suppliers", "peers": "peers"}
WORD = {"suppliers": "supplier", "customers": "customer", "peers": "peer"}


@dataclass
class Node:
    ticker: str
    layer: str = ""
    suppliers: list[str] = field(default_factory=list)
    customers: list[str] = field(default_factory=list)
    peers: list[str] = field(default_factory=list)
    bottlenecks: list[str] = field(default_factory=list)
    hooks: list[str] = field(default_factory=list)
    why: str = ""
    line: int = 0


@dataclass
class Link:
    other: str          # the connected company
    relation: str       # what OTHER is to the company asked about: supplier / customer / peer / shares <bottleneck>
    written_under: str  # whose block the link is written in (so you can find it)


def norm(tok: str) -> str:
    """'2330.TW' -> 'TW:2330'; anything else unchanged (upper case)."""
    tok = tok.strip().upper()
    m = re.fullmatch(r"(\d{4,6})\.TWO?", tok)
    return f"TW:{m.group(1)}" if m else tok


def tickers_in(text: str) -> list[str]:
    """Tickers in a field, in order, ignoring words in brackets: 'TW:2382 (Quanta), NVDA' -> ['TW:2382', 'NVDA']."""
    text = re.sub(r"\([^)]*\)", " ", text)
    out = []
    for m in TOKEN.finditer(text):
        t = norm(m.group(0))
        if t in NOT_TICKERS or t in out:
            continue
        out.append(t)
    return out


def items_in(text: str) -> list[str]:
    """Free-text list: 'HBM, grid power; CoWoS' -> ['HBM', 'grid power', 'CoWoS']."""
    return [x.strip() for x in re.split(r"[,;]", text) if x.strip()]


def parse_text(text: str) -> dict:
    """{'layers': [names], 'nodes': {ticker: Node}, 'date': str, 'problems': [str]}."""
    text = re.sub(r"(?s)<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text)
    layers, nodes, problems = [], {}, []
    layer, cur, date = "", None, ""
    for i, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^Date\s*:\s*(\d{4}-\d{2}-\d{2})", s)
        if m and not date:
            date = m.group(1)
            continue
        if s.startswith("### "):
            name = s[4:].strip()
            got = tickers_in(name)
            if not got:
                problems.append(f"line {i}: '### {name}' has no ticker in CAPITALS")
                cur = None
                continue
            t = got[0]
            if t in nodes:
                problems.append(f"line {i}: {t} has two blocks; the second one is read on top of the first")
                cur = nodes[t]
            else:
                cur = nodes[t] = Node(t, layer, line=i)
            continue
        if s.startswith("## "):
            layer = re.sub(r"^\d+[.)]?\s*", "", s[3:].strip())
            if layer.lower() not in ("not placed yet", "change log", "changes"):
                layers.append(layer)
            else:
                layer = ""
            cur = None
            continue
        if s.startswith("# "):
            continue
        m = re.match(r"^[-*]?\s*\**([A-Za-z][A-Za-z \-]+?)\**\s*:\s*(.*)$", s)
        if cur is None or not m:
            continue
        key = FIELDS.get(m.group(1).strip().lower())
        if not key:
            continue
        val = m.group(2).strip()
        if key in LIST_FIELDS:
            for t in tickers_in(val):
                if t != cur.ticker and t not in getattr(cur, key):
                    getattr(cur, key).append(t)
        elif key in ("bottlenecks", "hooks"):
            for x in items_in(val):
                if x.lower() not in [y.lower() for y in getattr(cur, key)]:
                    getattr(cur, key).append(x)
        else:
            cur.why = (cur.why + " " + val).strip()
    return {"layers": layers, "nodes": nodes, "date": date, "problems": problems}


def load(pod: Path = POD) -> dict:
    p = pod / MAP
    if not p.exists():
        return {"layers": [], "nodes": {}, "date": "", "problems": [], "exists": False}
    out = parse_text(p.read_text(encoding="utf-8"))
    out["exists"] = True
    return out


def links(m: dict, ticker: str) -> list[Link]:
    """Everything on the map linked to TICKER, each once per relation."""
    t = norm(ticker)
    out: list[Link] = []
    seen = set()

    def add(other, rel, under):
        if other == t or (other, rel) in seen:
            return
        seen.add((other, rel))
        out.append(Link(other, rel, under))
    me = m["nodes"].get(t)
    if me:
        for k in LIST_FIELDS:
            for o in getattr(me, k):
                add(o, WORD[k], t)
    for o, n in m["nodes"].items():
        if o == t:
            continue
        for k in LIST_FIELDS:
            if t in getattr(n, k):
                add(o, WORD[INVERSE[k]], o)
    if me:
        mine = {b.lower(): b for b in me.bottlenecks}
        for o, n in m["nodes"].items():
            if o == t:
                continue
            for b in n.bottlenecks:
                if b.lower() in mine:
                    add(o, f"shares bottleneck: {mine[b.lower()]}", f"{t} and {o}")
    return out


def watchlist(pod: Path) -> list[str]:
    p = pod / "watchlist.csv"
    out = []
    if p.exists():
        with open(p, newline="", encoding="utf-8-sig") as f:
            out = [(r.get("ticker") or "").strip().upper() for r in csv.DictReader(f)]
    out += [d.name for d in sorted((pod / "names").glob("*")) if d.is_dir()] if (pod / "names").exists() else []
    return sorted({x for x in out if x})


def gaps(m: dict, pod: Path = POD) -> dict[str, list[str]]:
    """What is missing or one-sided. Facts about your map, never a suggestion of what to write."""
    nodes = m["nodes"]
    out: dict[str, list[str]] = {}
    book = watchlist(pod)
    out["Your names that aren't on the map"] = [t for t in book if t not in nodes]
    out["On the map with no suppliers written"] = [t for t, n in nodes.items() if not n.suppliers]
    out["On the map with no customers written"] = [t for t, n in nodes.items() if not n.customers]
    one = []
    for t, n in nodes.items():
        for k in LIST_FIELDS:
            for o in getattr(n, k):
                if o in nodes and t not in getattr(nodes[o], INVERSE[k]):
                    one.append(f"{t} lists {o} as a {WORD[k]}; {o}'s block doesn't list {t} as a {WORD[INVERSE[k]]}")
    out["Links written on one side only"] = one
    mentioned = sorted({o for n in nodes.values() for k in LIST_FIELDS for o in getattr(n, k)} - set(nodes))
    out["Named in a link but with no block of their own"] = mentioned
    count: dict[str, list[str]] = {}
    for t, n in nodes.items():
        for b in n.bottlenecks:
            count.setdefault(b.lower(), []).append(t)
    out["Bottlenecks only one company depends on"] = [f"{b} ({ts[0]})" for b, ts in sorted(count.items()) if len(ts) == 1]
    out["Companies with no unit-economics hook"] = [t for t, n in nodes.items() if not n.hooks]
    used = {n.layer for n in nodes.values()}
    out["Layers with nobody in them"] = [x for x in m["layers"] if x not in used]
    reach = [t for t in nodes if not t.startswith("TW:") and not (pod / "names" / t).is_dir()]
    out["On the map but no names/ folder (their filings can't reach you)"] = reach
    return out


def gaps_md(m: dict, pod: Path = POD) -> str:
    if not m.get("exists"):
        return "No desk/supply_chain_map.md yet: open it from the Desk tab (✎) and start with your own names."
    lines = [f"# Supply-chain map: gaps (mechanical, from tools/supply_map.py; map dated {m['date'] or 'not dated'})", "",
             "What is missing or one-sided. What to do about it is yours.", ""]
    for k, v in gaps(m, pod).items():
        lines.append(f"## {k} ({len(v)})")
        lines += [f"- {x}" for x in v] or ["- none"]
        lines.append("")
    if m["problems"]:
        lines += ["## Lines the parser couldn't read", ""] + [f"- {p}" for p in m["problems"]] + [""]
    return "\n".join(lines)


def scaffold(pod: Path = POD) -> str:
    """The editor's starting text for a map you haven't written yet: the template, plus one EMPTY block per
    name on your watchlist under 'Not placed yet'. Headings only: no links, no words."""
    tp = pod / "templates" / "desk" / "supply_chain_map.md"
    text = tp.read_text(encoding="utf-8") if tp.exists() else "# Supply-chain map\n\nDate: YYYY-MM-DD\n\n## Not placed yet\n"
    blocks = "".join(f"\n### {t}\nSuppliers:\nCustomers:\nPeers:\nShared bottlenecks:\nUnit-economics hooks:\n"
                     for t in watchlist(pod))
    return text.replace("## Not placed yet\n", "## Not placed yet\n" + blocks, 1) if blocks else text


def show(m: dict) -> str:
    if not m.get("exists"):
        return "No desk/supply_chain_map.md yet."
    lines = [f"Supply-chain map (dated {m['date'] or 'not dated'}): {len(m['nodes'])} companies, {len(m['layers'])} layers"]
    for layer in m["layers"] + [""]:
        ns = [n for n in m["nodes"].values() if n.layer == layer]
        if not ns:
            continue
        lines.append(f"\n{layer or '(not placed)'}")
        for n in ns:
            lines.append(f"  {n.ticker}: suppliers {', '.join(n.suppliers) or '-'} | customers {', '.join(n.customers) or '-'}"
                         f" | peers {', '.join(n.peers) or '-'} | bottlenecks {', '.join(n.bottlenecks) or '-'}"
                         f" | hooks {', '.join(n.hooks) or '-'}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show", "links", "check"])
    ap.add_argument("ticker", nargs="?")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    m = load(pod)
    if a.cmd == "show":
        print(show(m))
    elif a.cmd == "links":
        if not a.ticker:
            ap.error("give a ticker")
        ls = links(m, a.ticker)
        print("\n".join(f"{x.other}: {x.relation} (written under {x.written_under})" for x in ls)
              or f"Nothing on your map is linked to {norm(a.ticker)}.")
    else:
        print(gaps_md(m, pod))
    return 0


if __name__ == "__main__":
    sys.exit(main())
