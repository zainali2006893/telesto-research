"""X thread kit: one chart and an empty 5-post thread for a name, once the variant step is done.

It writes no sentences of its own (house rule 4: the words are yours). It does three mechanical jobs:
    1. Chart: your estimate against what the company reported, for each metric that is in both
       estimates.csv and metrics.csv, plus the share price against the benchmarks (needs matplotlib).
    2. Thread skeleton: 5 numbered posts, each an empty [your words] slot with the 280-character limit,
       and the chart placed where it goes.
    3. Numbers you can use, each with a hard source tag so live prices, filings and your own estimates never
       get mixed up in public:  [SEC: 10-Q 2026Q3]   [Feed: Alpaca 2026-12-05]   [Est: your estimate FY2027].
       Bloomberg and Capital IQ numbers are left out (house rule 8) and listed in publish_check.md.

If companies linked to this name on your supply-chain map have filed or printed, their newest read-through
numbers are listed too, re-tagged [SEC]/[Call]/[Tracker] for public use.

Available once agents/variant_note.md exists (step 4), so a single-chart post can go out on a name that
stays on Watch. Output: names/TICKER/substack/x/YYYY-MM-DD/ (thread.md, chart_NN.png, publish_check.md).

Usage:
    python3 tools/xthread.py names/CBRS [--as-of DATE]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exhibits  # noqa: E402
import read_throughs  # noqa: E402
import monitor  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
POSTS = 5


class NotReady(Exception):
    pass


def ready(name_dir: Path) -> tuple[bool, str]:
    if not (name_dir / "agents" / "variant_note.md").exists():
        return False, "the X kit opens after the variant step (agents/variant_note.md)"
    return True, "variant step done"


def sec_tag(src: str) -> str:
    """Hard source tag for a metrics.csv source."""
    nice = exhibits.nice_source(src)
    if "_SEC_" in src or " 10-Q" in nice or " 10-K" in nice or " 8-K" in nice:
        return f"[SEC: {nice}]"
    if "TRANSCRIPT" in src:
        return f"[Call: {nice}]"
    if "tracker" in src.lower():
        return f"[Tracker: {nice}]"
    return f"[Source: {nice}]"


def estimates(name_dir: Path) -> list[dict]:
    p = name_dir / "estimates.csv"
    if not p.exists():
        return []
    out = []
    with open(p, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            v = rs.to_number(r.get("value", ""))
            if r.get("metric") and v is not None:
                out.append({"metric": r["metric"], "period": r.get("period", ""), "value": v,
                            "pct": r.get("value", "").endswith("%")})
    return out


def est_chart(plt, metric: str, pts, est: list[dict], out: Path, ticker: str) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    labels = [d.isoformat() for d, *_ in pts] + [f"your {x['period']}" for x in est]
    vals = [v for _, v, *_ in pts] + [x["value"] for x in est]
    colors = [exhibits.COLORS[0]] * len(pts) + [exhibits.COLORS[1]] * len(est)
    pct = (pts[-1][3] if pts else False) or any(x["pct"] for x in est)
    bars = ax.bar(labels, vals, color=colors, width=0.55, edgecolor="white", linewidth=2)
    for b, v in zip(bars, vals):
        ax.annotate(f"{v:g}{'%' if pct else ''}", (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, 4), textcoords="offset points", ha="center", fontsize=9, color=exhibits.INK)
    exhibits._style(ax)
    ax.set_title(f"{ticker}: {metric}, reported vs your estimate", loc="left", fontsize=12, color=exhibits.INK,
                 fontweight="bold")
    ax.set_xlabel("blue: reported (date it became public) · orange: your estimate", fontsize=9, color=exhibits.INK2)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


RT_SRC = re.compile(r"\[src:\s*([A-Z0-9.\-]+):(\d{4}-\d{2}-\d{2})/([^\]]+)\]")
RT_TRACKER = re.compile(r"\[tracker:\s*(\S+)\s+(\d{4}-\d{2}-\d{2})\]")


def public_tag(line: str) -> str:
    """Read-through log tags -> the public kinds: [SEC: NVDA 10Q, filed 2026-11-20], [Call: ...], [Tracker: ...]."""
    def src(m):
        kind = read_throughs.file_kind(m.group(3), m.group(1))
        if kind.startswith("SEC"):
            return f"[SEC: {m.group(1)} {kind[4:]}, {m.group(2)}]"
        if "TRANSCRIPT" in kind or "CALL" in kind:
            return f"[Call: {m.group(1)} call, {m.group(2)}]"
        return f"[Source: {m.group(1)} {kind.lower()}, {m.group(2)}]"
    line = RT_SRC.sub(src, line)
    return RT_TRACKER.sub(lambda m: f"[Tracker: {m.group(1)}, {m.group(2)}]", line)


def read_through_numbers(name_dir: Path, pod: Path, entries: int = 3, per_entry: int = 4) -> list[str]:
    """The newest read-through entries for this name, their numbers re-tagged for public use. Licensed files and
    numbers whose source isn't a raw/ file are left out."""
    p = name_dir / "agents" / read_throughs.OUT_NAME
    if not p.exists():
        return []
    out = []
    for sec in re.split(r"(?m)^## ", p.read_text(encoding="utf-8"))[1:entries + 1]:
        head = sec.splitlines()[0].strip()
        facts = [ln[2:].strip() for ln in sec.splitlines() if ln.startswith("- ") and "[" in ln
                 and "not a raw/ file" not in ln and not read_throughs.LICENSED.search(ln)][:per_entry]
        if facts:
            out.append(f"- {head}")
            out += [f"  - {public_tag(f)}" for f in facts]
    return out


def build(name_dir: Path, pod: Path, as_of: dt.date, out_dir: Path | None = None) -> Path:
    ok, why = ready(name_dir)
    if not ok:
        raise NotReady(why)
    t = name_dir.name.upper()
    out = out_dir or name_dir / "substack" / "x" / as_of.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    series, left_out = exhibits.metric_series(name_dir, as_of)
    est = estimates(name_dir)
    plt = exhibits._plt()
    charts, numbers = [], []
    for metric in sorted({x["metric"] for x in est} & set(series)) or []:
        mine = [x for x in est if x["metric"] == metric]
        pts = series[metric][-6:]
        if plt:
            f = out / f"chart_{len(charts) + 1:02d}.png"
            est_chart(plt, metric, pts, mine, f, t)
            charts.append((f.name, f"{t}: {metric}, reported vs your estimate"))
        d, v, src, pct = pts[-1]
        numbers.append(f"- {metric}: {v:g}{'%' if pct else ''} reported, public {d.isoformat()} {sec_tag(src)}")
        numbers += [f"- {metric}: {x['value']:g}{'%' if x['pct'] else ''} {x['period']} [Est: your estimate {x['period']}]"
                    for x in mine]
    for metric in sorted(set(series) - {x["metric"] for x in est}):
        d, v, src, pct = series[metric][-1]
        numbers.append(f"- {metric}: {v:g}{'%' if pct else ''}, public {d.isoformat()} {sec_tag(src)}")
    benches = ["SPY", "QQQ", "SMH"]
    px = exhibits.price_series(pod, t, benches, as_of - dt.timedelta(days=180), as_of)
    if px and plt:
        f = out / f"chart_{len(charts) + 1:02d}.png"
        exhibits.price_chart(plt, px, t, f)
        charts.append((f.name, f"{t} against {', '.join(b for b in benches if b in px)} (indexed to 100)"))
    last = monitor.load_prices(pod / "data" / "prices" / f"{t}.csv", as_of)
    if last:
        numbers.append(f"- {t} last close {last[-1][1]:,.2f} on {last[-1][0].isoformat()} [Feed: Alpaca {last[-1][0].isoformat()}]")
    lines = [f"# {t}: X thread kit ({as_of.isoformat()})", "",
             "The words are yours. Each slot is empty on purpose; keep each post under 280 characters.",
             "Every number you use must keep its tag in your head: [SEC] and [Call] are reported, [Feed] is a market",
             "price on that date, [Est] is YOUR estimate and must say so in the post.", ""]
    for i in range(1, POSTS + 1):
        lines += [f"## Post {i}/{POSTS}", "", "[your words]", ""]
        if i == 1 and charts:
            lines += [f"Attach: {charts[0][0]} ({charts[0][1]})", ""]
        if i == 2 and len(charts) > 1:
            lines += [f"Attach: {charts[1][0]} ({charts[1][1]})", ""]
    lines += ["## Numbers you can use (with their tags)", ""] + (numbers or ["- (none yet: add metrics.csv rows)"])
    rts = read_through_numbers(name_dir, pod)
    if rts:
        lines += ["", "## Read-throughs you can use (from companies you linked on your map; facts only)", ""] + rts
    if not plt:
        lines += ["", "Charts need matplotlib: `python3 -m pip install matplotlib`, then run this again."]
    (out / "thread.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    chk = [f"# Before you post: {t} X thread", "",
           "- [ ] Every number in the thread carries the right kind: reported [SEC]/[Call], price [Feed], yours [Est].",
           "- [ ] No Bloomberg or Capital IQ numbers (house rule 8).",
           "- [ ] Nothing that reads as a buy or sell instruction to readers.", ""]
    chk += ["## Left out (licensed data)", ""] + ([f"- {x}" for x in left_out] or ["- nothing"])
    (out / "publish_check.md").write_text("\n".join(chk) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    try:
        out = build(Path(a.name_dir), Path(a.pod), as_of)
    except NotReady as ex:
        print(f"Not yet: {ex}")
        return 1
    print(f"Saved {out}/thread.md (and the charts). The words are yours.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
