"""Theme groups ("baskets") and side-by-side tables. Plain Python, no AI, no trading.

    groups(pod)            basket -> tickers, from the `basket` column of watchlist.csv (you choose the groups;
                           e.g. AI labs, Neoclouds, Chips, Optical). Names without one sit in "Not grouped yet".
    rotation(pod, as_of)   per basket: the average return of its names against SMH over 1 week and 1 month,
                           and its biggest mover. Shows which part of the value chain money is moving to.
    compare(pod, tickers)  a side-by-side table of the numbers in each company's metrics.csv: rows are metrics
                           two or more of them report under the same name, latest value and date in each cell,
                           with the change since the value before it.
    set_basket(...)        the app's "Edit groups" box: writes only the basket column of watchlist.csv.
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import moves  # noqa: E402
import rules_sheet as rs  # noqa: E402

e = html.escape
NONE = "Not grouped yet"
WINDOWS = (("1 week", 5), ("1 month", 21))


def _watch_rows(pod: Path) -> tuple[list[str], list[dict]]:
    p = pod / "watchlist.csv"
    if not p.exists():
        return ["ticker", "company", "aliases", "theme", "core", "sector", "basket"], []
    with open(p, newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        rows = list(r)
        return list(r.fieldnames or []), rows


def groups(pod: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in _watch_rows(pod)[1]:
        t = (r.get("ticker") or "").strip().upper()
        if t and (pod / "names" / t).is_dir():
            out.setdefault((r.get("basket") or "").strip() or NONE, []).append(t)
    return out


def set_basket(pod: Path, ticker: str, basket: str) -> dict:
    t = (ticker or "").strip().upper()
    b = re.sub(r"[\r\n,;\"]", " ", basket or "").strip()[:40]
    fields, rows = _watch_rows(pod)
    if not rows:
        return {"ok": False, "message": "watchlist.csv is missing."}
    if "basket" not in fields:
        fields.append("basket")
    hit = False
    for r in rows:
        if (r.get("ticker") or "").strip().upper() == t:
            r["basket"] = b
            hit = True
    if not hit:
        return {"ok": False, "message": f"{t} isn't in watchlist.csv."}
    with open(pod / "watchlist.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows([{k: r.get(k, "") for k in fields} for r in rows])
    return {"ok": True, "message": f"{t} is now in {b or NONE}."}


def _ret(pod: Path, t: str, as_of: dt.date, n: int) -> float | None:
    return moves._ret(sorted(book_risk.load_prices(pod, t, as_of).items()), n)


def rotation(pod: Path, as_of: dt.date) -> list[dict]:
    out = []
    bench = {label: _ret(pod, moves.BENCH, as_of, n) for label, n in WINDOWS}
    for name, ts in groups(pod).items():
        row = {"basket": name, "tickers": ts, "vs": {}, "top": None}
        for label, n in WINDOWS:
            rs_ = [x for x in (_ret(pod, t, as_of, n) for t in ts) if x is not None]
            if rs_ and bench[label] is not None:
                row["vs"][label] = sum(rs_) / len(rs_) - bench[label]
        m1 = [(t, _ret(pod, t, as_of, 21)) for t in ts]
        m1 = [x for x in m1 if x[1] is not None]
        if m1:
            row["top"] = max(m1, key=lambda x: abs(x[1]))
        out.append(row)
    out.sort(key=lambda r: (r["basket"] == NONE, -(r["vs"].get("1 month") or -1e9)))
    return out


def _history(pod: Path, t: str, as_of: dt.date) -> dict[str, list[tuple[dt.date, float]]]:
    p = pod / "names" / t / "metrics.csv"
    out: dict[str, list[tuple[dt.date, float]]] = {}
    if not p.exists():
        return out
    with open(p, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                d = dt.date.fromisoformat(row.get("date", "")[:10])
            except ValueError:
                continue
            v = rs.to_number(row.get("value", ""))
            if v is None or d > as_of or not row.get("metric"):
                continue
            out.setdefault(row["metric"].strip().lower(), []).append((d, v))
    for k in out:
        out[k].sort()
    return out


def compare(pod: Path, tickers: list[str], as_of: dt.date) -> tuple[list[str], list[list]]:
    """(metric rows, cells): cells[i][j] = (latest, date, previous) for metric i, company j, or None."""
    hist = {t: _history(pod, t, as_of) for t in tickers}
    count: dict[str, int] = {}
    for h in hist.values():
        for k in h:
            count[k] = count.get(k, 0) + 1
    shared = sorted([k for k, c in count.items() if c >= 2], key=lambda k: (-count[k], k))
    cells = []
    for k in shared:
        row = []
        for t in tickers:
            xs = hist[t].get(k) or []
            row.append((xs[-1][1], xs[-1][0], xs[-2][1] if len(xs) > 1 else None) if xs else None)
        cells.append(row)
    return shared, cells


def _num(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}".rstrip("0").rstrip(".")


def compare_html(pod: Path, tickers: list[str], as_of: dt.date) -> str:
    rows, cells = compare(pod, tickers, as_of)
    if not rows:
        return ("<p class='small muted'>No number is reported under the same name by two of these companies yet. Use "
                "the same metric name in each company's metrics.csv (for example “revenue run-rate usd bn”) and they "
                "line up here.</p>")
    head = "".join(f"<th>{e(t)}</th>" for t in tickers)
    body = []
    for k, row in zip(rows, cells):
        tds = []
        for c in row:
            if not c:
                tds.append("<td class='muted'>–</td>")
                continue
            v, d, prev = c
            ch = ""
            if prev:
                pct = (v / prev - 1) * 100
                ch = f" <span class='small {'good' if pct >= 0 else 'crit'}'>{pct:+.0f}%</span>"
            tds.append(f"<td>{_num(v)}{ch}<div class='small muted'>{d:%d %b %Y}</div></td>")
        body.append(f"<tr><td>{e(k)}</td>{''.join(tds)}</tr>")
    return (f"<div class='scroll'><table><tr><th>Number</th>{head}</tr>{''.join(body)}</table></div>"
            "<p class='small muted'>Latest value from each company's metrics.csv, the date it became public, and the "
            "change since the value before it. Check the definitions match before you compare.</p>")


def render(pod: Path, as_of: dt.date) -> str:
    rot = rotation(pod, as_of)
    if not rot:
        return ""
    trs = []
    for r in rot:
        cells = []
        for label, _ in WINDOWS:
            v = r["vs"].get(label)
            cells.append(f"<td class='{'good' if (v or 0) >= 0 else 'crit'}'>{v:+.1f} pts</td>" if v is not None
                         else "<td class='muted'>–</td>")
        top = f"{e(r['top'][0])} {r['top'][1]:+.1f}%" if r["top"] else "–"
        cmp_ = (f"<details><summary class='small'>Side by side</summary>{compare_html(pod, r['tickers'], as_of)}</details>"
                if len(r["tickers"]) > 1 else "")
        trs.append(f"<tr><td><b>{e(r['basket'])}</b><div class='small muted'>{e(', '.join(r['tickers']))}</div>{cmp_}</td>"
                   f"{''.join(cells)}<td>{top}</td></tr>")
    edit = "".join(f"<label class='small' style='margin-right:10px'>{e(t)} <input data-basket='{e(t)}' value='"
                   f"{e('' if r['basket'] == NONE else r['basket'])}' size='12' onchange='setBasket(this)'></label>"
                   for r in rot for t in r["tickers"])
    return ("<h2>Theme groups</h2><p class='lede small muted'>Your names grouped by where they sit in the value chain. "
            "Each group's average return against semis (SMH): which part of the chain money is moving to.</p>"
            f"<div class='card'><table><tr><th>Group</th><th>1 week vs SMH</th><th>1 month vs SMH</th>"
            f"<th>Biggest mover (1 month)</th></tr>{''.join(trs)}</table><details><summary class='small muted'>Edit groups"
            f"</summary><p class='small'>{edit}</p></details></div>")


JS = r"""
function setBasket(el){api('/api/basket',{ticker:el.dataset.basket,basket:el.value}).then(function(j){toast(j.message)})}
"""
