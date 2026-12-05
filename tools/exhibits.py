"""Exhibits: lay out a Substack post draft, exhibit first, from a name's numbers and YOUR memo text.

It writes no opinions and no sentences of its own. It does three mechanical jobs:
    1. Charts: one exhibit per reported metric (from metrics.csv) and a price exhibit against
       SPY, QQQ and the sector pack's ETFs, indexed to 100 (needs matplotlib; without it you get tables).
    2. Layout: numbered exhibits, each with its source line and a [placeholder] for your takeaway,
       then the memo sections you choose, copied word for word, with [src: ...] tags turned into
       numbered source notes and [mine]/[calc]/[skip] tags dropped.
    3. Licensed data guard (house rule 8): anything sourced from Bloomberg or Capital IQ (BBG, CIQ,
       consensus exports) is LEFT OUT of the charts and the text, and listed in publish_check.md.

Output: names/TICKER/substack/YYYY-MM-DD/
    post.md              the draft: paste into Substack, upload the PNGs where they sit
    exhibit_NN.png       one chart per exhibit
    publish_check.md     what was left out and why, and what to look at before you press publish

Usage:
    python3 tools/exhibits.py names/CBRS
    python3 tools/exhibits.py names/CBRS --sections 2,8,12 --metrics "gross margin,revenue"
    python3 tools/exhibits.py names/CBRS --as-of 2027-03-01      # only numbers public by then
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitor  # noqa: E402
import rules_sheet as rs  # noqa: E402

POD = Path(__file__).resolve().parent.parent
LICENSED = re.compile(r"(?i)\b(BBG|CIQ|bloomberg|capital\s*iq|capiq|factset|refinitiv)\b|_(BBG|CIQ)_|_EE_|[_-]consensus")
TAG = re.compile(r"\s*\[(src|mine|calc|skip|macro|tracker|mark)(?:\s*:\s*([^\]]*))?\]", re.I)
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2"]   # fixed categorical order (validated palette)
INK, INK2, GRID = "#191919", "#666666", "#E5E7EB"


def licensed(text: str) -> bool:
    return bool(LICENSED.search(text or ""))


# ---------- data ----------

def metric_series(name_dir: Path, as_of: dt.date) -> tuple[dict[str, list[tuple[dt.date, float, str, bool]]], list[str]]:
    """{metric: [(date, value, source, is_percent)]} from public, non-licensed rows; plus what was left out."""
    series, left_out = {}, []
    path = name_dir / "metrics.csv"
    if not path.exists():
        return series, left_out
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            try:
                d = dt.date.fromisoformat(row.get("date", "")[:10])
            except ValueError:
                continue
            v = rs.to_number(row.get("value", ""))
            if v is None or d > as_of or not row.get("metric"):
                continue
            if licensed(row.get("source", "")):
                left_out.append(f"metrics.csv: {row['metric']} on {d.isoformat()} (source: {row['source']})")
                continue
            series.setdefault(row["metric"], []).append((d, v, row.get("source", ""), row.get("value", "").endswith("%")))
    return {k: sorted(v) for k, v in series.items()}, left_out


def nice_source(src: str) -> str:
    """'2026-11-04/FAKECO_SEC_10Q_2026Q3.txt (FAKE)' -> 'FAKECO 10-Q 2026Q3 (FAKE)'."""
    s = re.sub(r"^\d{4}-\d{2}-\d{2}/", "", src.strip())
    m = re.match(r"([A-Z0-9.]+)_(SEC|TRANSCRIPT|RELEASE|XLOG)_(?:([A-Z0-9-]+)_)?([0-9]{4}Q[1-4]|[0-9A-Z]+)", s)
    if m:
        kind = {"SEC": (m.group(3) or "filing").replace("10Q", "10-Q").replace("10K", "10-K").replace("8K", "8-K"),
                "TRANSCRIPT": "earnings call", "RELEASE": "press release", "XLOG": "post on X"}[m.group(2)]
        rest = re.sub(r"\.[a-z]+", "", s[m.end():]).strip()
        return f"{m.group(1)} {kind} {m.group(4)}{(' ' + rest) if rest else ''}"
    return s


# ---------- memo text ----------

def memo_sections(memo: str) -> list[tuple[str, str, str]]:
    """[(number, heading, body)] for each '## N. Heading' section of the 12-part memo."""
    memo = re.sub(r"(?s)<!--.*?-->", "", memo)
    out = []
    for m in re.finditer(r"(?ms)^##\s+((\d+)\.?\s*(.*?))\n(.*?)(?=^##\s|\Z)", memo):
        out.append((m.group(2), m.group(1).strip(), m.group(4).strip()))
    return out


def convert_tags(text: str, notes: list[str]) -> str:
    """[src: file] -> [n] numbered source notes; [mine], [calc], [skip] and other tags dropped."""
    def sub(m):
        if m.group(1).lower() == "src" and m.group(2):
            nums = []
            for part in re.split(r"[;,]\s*", m.group(2)):
                label = nice_source(part)
                if label not in notes:
                    notes.append(label)
                nums.append(str(notes.index(label) + 1))
            return " [" + ", ".join(nums) + "]"
        return ""
    return TAG.sub(sub, text)


def clean_body(body: str, notes: list[str], left_out: list[str], heading: str) -> str:
    """Drop every line (or table row) that leans on licensed data, then convert tags."""
    kept = []
    for line in body.splitlines():
        cites = [g for g in re.findall(r"\[src:\s*([^\]]*)\]", line, re.I)]
        if any(licensed(c) for c in cites) or licensed(" ".join(re.findall(r"\[(?:mark|tracker):[^\]]*\]", line))):
            left_out.append(f"memo '{heading}': {line.strip()[:140]}")
            if line.strip().startswith("|"):
                continue
            kept.append("[Removed: this line uses licensed data (Bloomberg/Capital IQ). Rewrite it from public sources or leave it out.]")
            continue
        kept.append(convert_tags(line, notes))
    # a table whose every data row was removed keeps only its header: drop it and say so
    out, i = [], 0
    while i < len(kept):
        if (kept[i].strip().startswith("|") and i + 1 < len(kept) and re.fullmatch(r"\|?[\s:|-]+\|?", kept[i + 1].strip())
                and (i + 2 >= len(kept) or not kept[i + 2].strip().startswith("|"))):
            out.append("[Removed: this table only held licensed data. Rebuild it from public sources or leave it out.]")
            i += 2
            continue
        out.append(kept[i])
        i += 1
    return "\n".join(out)


# ---------- charts ----------

def _plt():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        return plt
    except ImportError:
        return None


def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def metric_chart(plt, metric: str, pts, out: Path, ticker: str) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    labels = [d.isoformat() for d, *_ in pts]
    vals = [v for _, v, *_ in pts]
    pct = pts[-1][3]
    bars = ax.bar(labels, vals, color=COLORS[0], width=0.55, edgecolor="white", linewidth=2)
    for b, v in zip(bars, vals):  # direct labels: few bars, so every value is readable
        ax.annotate(f"{v:g}{'%' if pct else ''}", (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, 4), textcoords="offset points", ha="center", fontsize=9, color=INK)
    _style(ax)
    ax.set_title(f"{ticker}: {metric}", loc="left", fontsize=12, color=INK, fontweight="bold")
    ax.set_xlabel("date the number became public", fontsize=9, color=INK2)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def price_series(pod: Path, ticker: str, benchmarks: list[str], start: dt.date | None, as_of: dt.date):
    """Each series indexed to 100 on the first date every series has a price."""
    raw = {t: monitor.load_prices(pod / "data" / "prices" / f"{t}.csv", as_of) for t in [ticker] + benchmarks}
    raw = {t: p for t, p in raw.items() if p}
    if ticker not in raw or len(raw[ticker]) < 2:
        return {}
    first = max([start or raw[ticker][0][0]] + [p[0][0] for p in raw.values()])
    out = {}
    for t, p in raw.items():
        p = [(d, c) for d, c in p if d >= first]
        if len(p) >= 2:
            out[t] = [(d, c / p[0][1] * 100) for d, c in p]
    return out


def price_chart(plt, series: dict, ticker: str, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    ends = []
    for i, (t, pts) in enumerate(series.items()):
        xs, ys = [d for d, _ in pts], [v for _, v in pts]
        ax.plot(xs, ys, color=COLORS[i % len(COLORS)], linewidth=2 if t == ticker else 1.5, label=t)
        ends.append([ys[-1], ys[-1], t, xs[-1]])
    allv = [v for pts in series.values() for _, v in pts]
    gap = (max(allv) - min(allv) or 1) * 0.06
    ends.sort()
    for a, b in zip(ends, ends[1:]):  # nudge end labels apart so they never overlap
        if b[1] - a[1] < gap:
            b[1] = a[1] + gap
    for real, shown, t, x in ends:
        ax.annotate(f"{t} {real:.0f}", (x, real), xytext=(6, shown), textcoords=("offset points", "data"), va="center",
                    fontsize=9, color=INK, annotation_clip=False)
    ax.margins(x=0.12)
    ax.axhline(100, color=INK2, linewidth=0.8, linestyle=(0, (4, 3)))
    _style(ax)
    ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=len(series))
    ax.set_title(f"{ticker} against benchmarks (indexed to 100)", loc="left", fontsize=12, color=INK, fontweight="bold")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


# ---------- build ----------

def build(name_dir: Path, pod: Path, as_of: dt.date, sections: list[str] | None = None,
          metrics: list[str] | None = None, out_dir: Path | None = None) -> Path:
    t = name_dir.name.upper()
    sheet = rs.parse(name_dir / "rules_sheet.md") if (name_dir / "rules_sheet.md").exists() else None
    out_dir = out_dir or name_dir / "substack" / as_of.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    plt = _plt()
    series, left_out = metric_series(name_dir, as_of)
    if metrics:
        wanted = {m.strip().lower() for m in metrics}
        series = {k: v for k, v in series.items() if k.lower() in wanted}
    notes: list[str] = []
    post = ["# [YOUR TITLE]", "", "*[Your subtitle]*", "",
            f"<!-- Laid out by tools/exhibits.py on {as_of.isoformat()}. Every sentence here is either copied from your "
            "memo.md or a [placeholder] for you. Delete this comment before publishing. -->", ""]
    n = 0

    try:
        import sector_pack
        bench = sector_pack.load(_sector(pod, t), pod)["benchmarks"]
    except Exception:
        bench = ["SPY", "QQQ"]
    start = sheet.entry_date() if sheet else None
    ps = price_series(pod, t, bench, start, as_of)
    if ps:
        n += 1
        last = ps[t][-1]
        post += [f"## Exhibit {n}: {t} against {', '.join(k for k in ps if k != t)} since {ps[t][0][0].isoformat()}", ""]
        if plt:
            price_chart(plt, ps, t, out_dir / f"exhibit_{n:02d}.png")
            post += [f"![Exhibit {n}](exhibit_{n:02d}.png)", ""]
        post += ["| Series | Indexed level on " + last[0].isoformat() + " |", "|---|---|"]
        post += [f"| {k} | {v[-1][1]:.1f} |" for k, v in ps.items()]
        post += ["", "*Source: daily closing prices, indexed to 100 on the first date shown.*", "",
                 "[Your one-line takeaway for this exhibit]", ""]
    for metric, pts in series.items():
        if len(pts) < 2:
            continue
        n += 1
        pct = "%" if pts[-1][3] else ""
        post += [f"## Exhibit {n}: {t} {metric}", ""]
        if plt:
            metric_chart(plt, metric, pts, out_dir / f"exhibit_{n:02d}.png", t)
            post += [f"![Exhibit {n}](exhibit_{n:02d}.png)", ""]
        post += ["| Public on | " + metric + " |", "|---|---|"] + [f"| {d.isoformat()} | {v:g}{pct} |" for d, v, *_ in pts]
        srcs = sorted({nice_source(s) for *_, s, _ in pts if s})
        post += ["", f"*Source: {'; '.join(srcs) or 'metrics.csv'}.*", "", "[Your one-line takeaway for this exhibit]", ""]
    if n == 0:
        post += ["[No exhibits: add prices in data/prices/ and at least two dated values per metric in metrics.csv]", ""]

    memo_path = name_dir / "memo.md"
    if memo_path.exists():
        chosen = memo_sections(memo_path.read_text(encoding="utf-8"))
        if sections:
            chosen = [s for s in chosen if s[0] in sections]
        if chosen:
            post += ["---", "", "[Your words: bridge from the exhibits to the argument]", ""]
        for num, heading, body in chosen:
            title = re.sub(r"^\d+\.?\s*", "", heading)
            post += [f"## {title}", "", clean_body(body, notes, left_out, heading), ""]
    if notes:
        post += ["---", "", "**Sources**", ""] + [f"{i}. {s}" for i, s in enumerate(notes, 1)] + [""]
    post += ["[Your disclaimer]", ""]
    (out_dir / "post.md").write_text("\n".join(post), encoding="utf-8")

    check = [f"# Before you publish: {t}, {as_of.isoformat()}", "",
             "## Left out (licensed data, house rule 8)", ""]
    check += [f"- {x}" for x in left_out] or ["- nothing"]
    remaining = [line for line in (out_dir / "post.md").read_text().splitlines() if licensed(line)]
    check += ["", "## Still mentions a licensed source (check by hand)", ""] + ([f"- {x}" for x in remaining] or ["- nothing"])
    check += ["", "## Look at before publishing", "",
              "- Fill every [placeholder]; delete the comment at the top.",
              "- Numbers you tagged [mine] in the memo are your estimates: say so in the text.",
              "- Charts are dated by the day each number became public; check the latest print is in metrics.csv.",
              f"- Exhibits made: {n}" + ("" if plt else " (tables only: install matplotlib for charts: python3 -m pip install matplotlib)")]
    (out_dir / "publish_check.md").write_text("\n".join(check) + "\n", encoding="utf-8")
    return out_dir


def _sector(pod: Path, ticker: str) -> str | None:
    wl = pod / "watchlist.csv"
    if wl.exists():
        with open(wl, newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("ticker") or "").upper() == ticker:
                    return (r.get("sector") or "").strip() or None
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name_dir", help="e.g. names/CBRS")
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--as-of")
    ap.add_argument("--sections", help="memo section numbers to include, e.g. 2,8,12 (default: all)")
    ap.add_argument("--metrics", help="metric names to chart, comma separated (default: all with 2+ values)")
    ap.add_argument("--out", help="output folder")
    a = ap.parse_args(argv)
    as_of = dt.date.fromisoformat(a.as_of) if a.as_of else dt.date.today()
    out = build(Path(a.name_dir), Path(a.pod), as_of,
                [s.strip() for s in a.sections.split(",")] if a.sections else None,
                a.metrics.split(",") if a.metrics else None, Path(a.out) if a.out else None)
    print(f"Draft laid out in {out}/ (post.md, exhibit PNGs, publish_check.md). Read publish_check.md first.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
