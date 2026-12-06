"""Public scorecard: your track record as one page you can post, with every dollar amount left out.

No AI, no trading. It shows only percentages and calibration:
    - return since the account opened (time-weighted) against SPY, QQQ and SMH, as a chart
    - open positions: ticker, side, % of book, P/L % (no quantities, costs, prices or dollar values)
    - closed calls: hit rate, Brier score, calibration verdict

What it never shows: account value, cash, dollar P/L, share counts, average costs, Bloomberg or Capital IQ
data (house rule 8), anything from notes/ or your memo. Read the page before you post it: it is your call.

Output: data/scorecard/YYYY-MM-DD.html (self-contained, the chart is inline SVG) and, if matplotlib is
installed, data/scorecard/YYYY-MM-DD.png for X. data/ is gitignored.

Usage:
    python3 tools/scorecard.py [--as-of DATE]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portfolio  # noqa: E402
import score_calls  # noqa: E402

POD = Path(__file__).resolve().parent.parent
e = html.escape
MONEY = re.compile(r"\$\s?\d")

CSS = """body{background:#120D22;color:#F4F1EA;font:15px/1.5 Inter,system-ui,sans-serif;max-width:980px;margin:30px auto;padding:0 20px}
h1{font:500 30px/1.2 Georgia,serif;margin:0}h2{font:500 20px/1.3 Georgia,serif;margin:26px 0 8px}
.sub{color:#B9B3CC;font-size:13px}.tiles{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}
.tile{border:1px solid #2E2650;border-radius:12px;padding:10px 14px;min-width:130px}.tile .k{font-size:12px;color:#B9B3CC}
.tile .v{font:500 22px/1.3 Georgia,serif}.good{color:#7BD8A6}.crit{color:#FF8A8A}
table{border-collapse:collapse;width:100%}td,th{padding:6px 8px;border-bottom:1px solid #2E2650;text-align:left}
th{font-size:12px;color:#B9B3CC}.mono{font-family:ui-monospace,monospace}
.chart{width:100%;height:auto}.chart .grid{stroke:#2E2650}.chart .axis,.chart .label{fill:#B9B3CC;font-size:12px}
.chart .label.strong{fill:#F4F1EA;font-weight:600}.chart .ref-entry{stroke:#5A527A;stroke-dasharray:3 3}
.chart polyline{fill:none}.chart .series{stroke:#93A6FF;stroke-width:2.5}.chart .bench1{stroke:#8C86A3;stroke-width:1.5;stroke-dasharray:5 3}
.chart .bench2{stroke:#6FC3FF;stroke-width:1.5;stroke-dasharray:2 3}.chart .bench3{stroke:#F5B454;stroke-width:1.5;stroke-dasharray:8 3 2 3}
.chart .hit{fill:transparent}.foot{color:#8C86A3;font-size:12px;margin-top:28px}"""


def calls(pod: Path, as_of: dt.date) -> dict | None:
    p = pod / "calls" / "call_log.csv"
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return score_calls.score(rows, as_of) if rows else None


def build(pod: Path, as_of: dt.date) -> dict:
    """Everything the page shows, already stripped of money. Returns the numbers so tests can check them."""
    s = portfolio.summary(pod, as_of)
    series = {}
    if s["growth"]:
        start, end = s["growth"][0][0], s["growth"][-1][0]
        series = {"Your book": s["growth"], **{b: portfolio.bench(pod, b, start, end) for b in portfolio.BENCHMARKS}}
    rel = {b: (s["growth"][-1][1] - v[-1][1]) for b, v in series.items() if b != "Your book" and v} if s["growth"] else {}
    positions = [{"ticker": r["ticker"], "side": r["side"], "pct": r["pct"], "pl_pct": r["pl_pct"]} for r in s["rows"]]
    return {"as_of": as_of, "since_start": s["since_start"], "start": s["start"], "series": series, "vs": rel,
            "positions": positions, "calls": calls(pod, as_of)}


def render(d: dict) -> str:
    def tile(k, v, tone=""):
        return f"<div class='tile'><div class='k'>{e(k)}</div><div class='v {tone}'>{v}</div></div>"
    tone = lambda v: "good" if v and v > 0 else "crit" if v and v < 0 else ""  # noqa: E731
    pct = lambda v: f"{v:+.1f}%" if isinstance(v, (int, float)) else "-"  # noqa: E731
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Telesto Research scorecard "
           f"{d['as_of'].isoformat()}</title><style>{CSS}</style></head><body>",
           "<h1>Telesto Research: track record</h1>",
           f"<div class='sub'>As of {d['as_of'].strftime('%d %B %Y')}"
           + (f" · since {d['start'].strftime('%d %B %Y')}" if d["start"] else "") + " · percentages only</div>",
           "<div class='tiles'>", tile("Return since start", pct(d["since_start"]), tone(d["since_start"]))]
    for b, v in d["vs"].items():
        out.append(tile(f"vs {b}", f"{v:+.1f} pts", tone(v)))
    o = (d["calls"] or {}).get("overall") if d["calls"] else None
    if o:
        out += [tile("Closed calls", str(o["n"])), tile("Hit rate", f"{o['hit_rate']:.0f}%"),
                tile("Brier score", f"{o['brier']:.3f}")]
    out.append("</div>")
    if d["series"]:
        out.append("<h2>Return against the market</h2>" + portfolio.growth_chart(d["series"]) +
                   "<p class='sub'>Time-weighted: money added or taken out doesn't count as return. SMH is the "
                   "semiconductor ETF, so the gap to it is return above sector beta.</p>")
    if d["positions"]:
        out.append("<h2>Open positions</h2><table><thead><tr><th>Ticker</th><th>Side</th><th>% of book</th>"
                   "<th>P/L %</th></tr></thead><tbody>" + "".join(
                       f"<tr><td><b>{e(p['ticker'])}</b></td><td>{e(p['side'])}</td><td class='mono'>"
                       f"{(format(p['pct'], '.1f') + '%') if isinstance(p['pct'], (int, float)) else '-'}</td>"
                       f"<td class='mono {tone(p['pl_pct'])}'>{pct(p['pl_pct'])}</td></tr>" for p in d["positions"])
                   + "</tbody></table>")
    if o:
        out.append(f"<h2>Calibration</h2><p>{e(score_calls.verdict(o))}. Brier 0 is perfect, 0.25 is a coin flip.</p>")
    out.append("<p class='foot'>Research, not advice. Built by Telesto Research from a read-only copy of the account. "
               "No dollar amounts are shown.</p></body></html>\n")
    page = "".join(out)
    assert not MONEY.search(re.sub(r"<style>.*?</style>", "", page, flags=re.S)), "a dollar amount slipped in"
    return page


def png(d: dict, path: Path) -> Path | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    if not d["series"]:
        return None
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=150)
    fig.patch.set_facecolor("#120D22")
    ax.set_facecolor("#120D22")
    style = {"Your book": ("#93A6FF", 2.6, "-"), "SPY": ("#8C86A3", 1.4, "--"), "QQQ": ("#6FC3FF", 1.4, ":"),
             "SMH": ("#F5B454", 1.4, "-.")}
    for name, s in d["series"].items():
        if len(s) < 2:
            continue
        c, w, ls = style.get(name, ("#B9B3CC", 1.2, "-"))
        ax.plot([x for x, _ in s], [v for _, v in s], color=c, lw=w, ls=ls, label=f"{name} {s[-1][1]:+.1f}%")
    ax.axhline(0, color="#5A527A", lw=0.8, ls=":")
    for sp in ax.spines.values():
        sp.set_color("#2E2650")
    ax.tick_params(colors="#B9B3CC")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:+.0f}%"))
    ax.legend(frameon=False, labelcolor="#F4F1EA", loc="upper left")
    ax.set_title(f"Telesto Research: return since start, as of {d['as_of'].isoformat()}", color="#F4F1EA", loc="left")
    fig.tight_layout()
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def save(pod: Path, as_of: dt.date) -> tuple[Path, Path | None]:
    d = build(pod, as_of)
    out = pod / "data" / "scorecard"
    out.mkdir(parents=True, exist_ok=True)
    page = out / f"{as_of.isoformat()}.html"
    page.write_text(render(d), encoding="utf-8")
    return page, png(d, out / f"{as_of.isoformat()}.png")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    page, image = save(Path(a.pod), as_of)
    print(f"Saved {page}" + (f" and {image}" if image else " (install matplotlib for a PNG too)"))
    print("Read it before you post it. It has no dollar amounts, but it is your track record.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
