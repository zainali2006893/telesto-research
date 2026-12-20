"""Build the case set for the earnings judgement lab from lab/cache/ (made by fetch.py). No AI.

The task copies Implied's Market Lab knowledge test: given the results press release, will the stock
beat or lag the market (SPY) over the first trading session that reacts to it?

Timing comes from the SEC's acceptance time of the results 8-K, in New York time:
  * before 09:30  -> reacts the same day: last close before the release vs that day's close
  * after 16:00, or on a non-trading day -> reacts the next session: last close vs next close
  * between 09:30 and 16:00 -> dropped (we can't tell when the news reached the market)
Moves within 1 point of SPY are dropped (Implied's rule). Each half (October = learning half,
November = test half) is then balanced to the same number of ups and downs by a seeded random draw.

Writes:
  lab/cases/<ID>.md        what an agent sees: company, timing, price run-up, this quarter's and
                           last quarter's press release. Never the outcome.
  lab/cases/index.csv      id, half, ticker, release time, industry (no outcomes)
  lab/sealed/outcomes.sealed   the outcomes (sealed, see seal.py)
  lab/sealed/season.sealed     "season so far" peer reactions per case (holds other cases' outcomes)
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from seal import seal  # noqa: E402

NY = ZoneInfo("America/New_York")
MIN_MOVE = 1.0          # percentage points vs SPY; smaller moves are dropped
CUR_CAP = 60000         # characters of this quarter's release kept
PREV_CAP = 20000        # characters of last quarter's release kept
SEED = 20261216
OPEN, CLOSE = dt.time(9, 30), dt.time(16, 0)

# Industry groups from the SEC's industry code (SIC), so "season so far" can find peers.
GROUPS = [
    ("Semiconductors and equipment", lambda s: s in {3674, 3559, 3672, 3825, 3827, 3679}),
    ("Computers, storage and networking hardware", lambda s: 3570 <= s <= 3579 or s in {3576, 3661, 3663, 3669, 3577}),
    ("Software and internet services", lambda s: 7370 <= s <= 7379),
    ("Telecom and media", lambda s: 4800 <= s <= 4899 or s in {7812, 7841, 2711, 7900, 7990}),
    ("Retail, travel and consumer internet", lambda s: 5000 <= s <= 5999 or 7000 <= s <= 7099 or s in {4700, 4724}),
    ("Financial technology and data", lambda s: 6000 <= s <= 6799 or s in {7320, 7389}),
    ("Power, energy and electrical equipment", lambda s: 4900 <= s <= 4999 or 3600 <= s <= 3629 or s in {3690, 1000}),
    ("Industrials, autos, aerospace and defence", lambda s: True),
]


def group(sic) -> str:
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return GROUPS[-1][0]
    return next(name for name, test in GROUPS if test(s))


def load_prices(path: Path) -> list[tuple[str, float]]:
    rows = []
    for r in csv.DictReader(path.open()):
        rows.append((r["date"], float(r["close"])))
    return rows


def timing(accepted_utc: str) -> tuple[dt.datetime, str]:
    t = dt.datetime.fromisoformat(accepted_utc.replace("Z", "+00:00")).astimezone(NY)
    if t.time() < OPEN:
        return t, "before the market opened"
    if t.time() >= CLOSE:
        return t, "after the market closed"
    return t, "during market hours"


def reaction_window(release: dt.datetime, when: str, days: list[str]) -> tuple[str, str] | None:
    """(base close date, reaction close date) on the SPY trading calendar, or None if not traded yet."""
    d = release.date().isoformat()
    before = [x for x in days if x < d]
    after = [x for x in days if x > d]
    if not before:
        return None
    if d in days and when == "before the market opened":
        return before[-1], d
    if d in days and when == "after the market closed":
        return (d, after[0]) if after else None
    if d not in days:   # weekend or holiday filing
        return (before[-1], after[0]) if after else None
    return None


def ret(px: dict, a: str, b: str) -> float | None:
    if a in px and b in px and px[a]:
        return (px[b] / px[a] - 1) * 100
    return None


def runup(px: dict, spy: dict, days: list[str], base: str, n: int) -> str:
    i = days.index(base)
    if i - n < 0:
        return "n/a"
    a = days[i - n]
    s, m = ret(px, a, base), ret(spy, a, base)
    if s is None or m is None:
        return "n/a"
    return f"stock {s:+.1f}%, SPY {m:+.1f}%, difference {s - m:+.1f} pts"


def tidy(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\| *(\| *)+", " | ", text)
    lines = [ln.strip(" |") for ln in text.splitlines()]
    lines = [ln for ln in lines if ln.strip() and not re.fullmatch(r"[\s|$%()\-]*", ln)]
    return "\n".join(lines)


def release_text(sec_dir: Path, filing: dict, cap: int) -> str:
    acc = filing["accession"].replace("-", "")
    parts = []
    for ex in filing.get("exhibits", []):
        p = sec_dir / f"{acc}_{ex['doc']}.txt"
        if not p.exists():
            continue
        body = tidy(p.read_text(errors="replace"))
        if len(body) < 400:
            continue
        parts.append(f"[{ex['type']}]\n{body}")
    text = "\n\n".join(parts)
    if len(text) > cap:
        text = text[:cap] + "\n[... cut here: the rest of the exhibit is tables already summarised above ...]"
    return text


def case_id(t: str, acc: str) -> str:
    return "C" + hashlib.sha1(f"{t}|{acc}".encode()).hexdigest()[:6].upper()


def build(cache: Path = LAB / "cache", out: Path = LAB, min_move: float = MIN_MOVE, seed: int = SEED) -> dict:
    index = json.loads((cache / "sec_index.json").read_text())
    spy_rows = load_prices(cache / "prices" / "SPY.csv")
    days = [d for d, _ in spy_rows]
    spy = dict(spy_rows)
    cands, dropped = [], {"intraday": 0, "no prices": 0, "small move": 0, "no release text": 0}
    for t, rec in index.items():
        cur = rec["current"]
        release, when = timing(cur["accepted"])
        if when == "during market hours":
            dropped["intraday"] += 1
            continue
        pp = cache / "prices" / f"{t}.csv"
        if not pp.exists():
            dropped["no prices"] += 1
            continue
        px = dict(load_prices(pp))
        win = reaction_window(release, when, days)
        if not win or not win[1]:
            dropped["no prices"] += 1
            continue
        base, react = win
        s, m = ret(px, base, react), ret(spy, base, react)
        if s is None or m is None:
            dropped["no prices"] += 1
            continue
        sec_dir = cache / "sec" / t
        text = release_text(sec_dir, cur, CUR_CAP)
        if len(text) < 1500:
            dropped["no release text"] += 1
            continue
        prev_text = release_text(sec_dir, rec["previous"], PREV_CAP) if rec.get("previous") else ""
        cid = case_id(t, cur["accession"])
        cands.append({
            "id": cid, "ticker": t, "name": rec["name"], "sic": rec["sic"], "sic_desc": rec["sic_desc"],
            "group": group(rec["sic"]), "accession": cur["accession"],
            "release_ny": release.strftime("%Y-%m-%d %H:%M"), "when": when, "base": base, "react": react,
            "half": "oct" if release.date().month == 10 else "nov",
            "stock_ret": round(s, 3), "spy_ret": round(m, 3), "excess": round(s - m, 3),
            "runup": {n: runup(px, spy, days, base, n) for n in (5, 21, 63)},
            "text": text, "prev_text": prev_text,
            "prev_filed": (rec.get("previous") or {}).get("filed"),
        })
    # season so far: peers whose reaction was complete before this release (uses all candidates)
    for c in cands:
        peers = [p for p in cands if p["group"] == c["group"] and p["id"] != c["id"]
                 and p["react"] < c["release_ny"][:10]]
        peers.sort(key=lambda p: p["react"])
        c["season"] = [{"ticker": p["ticker"], "name": p["name"], "released": p["release_ny"],
                        "excess": p["excess"]} for p in peers]
    kept = [c for c in cands if abs(c["excess"]) >= min_move]
    dropped["small move"] = len(cands) - len(kept)
    rng = random.Random(seed)
    final = []
    for half in ("oct", "nov"):
        h = [c for c in kept if c["half"] == half]
        ups = sorted([c for c in h if c["excess"] > 0], key=lambda c: c["id"])
        downs = sorted([c for c in h if c["excess"] < 0], key=lambda c: c["id"])
        n = min(len(ups), len(downs))
        final += rng.sample(ups, n) + rng.sample(downs, n)
    final.sort(key=lambda c: (c["release_ny"], c["id"]))
    write(final, out)
    stats = {"candidates": len(cands), "dropped": dropped, "kept_after_move_rule": len(kept),
             "final": len(final), "oct": sum(c["half"] == "oct" for c in final),
             "nov": sum(c["half"] == "nov" for c in final)}
    (out / "cases" / "build_stats.json").write_text(json.dumps(stats, indent=1))
    return stats


def case_markdown(c: dict) -> str:
    r = c["runup"]
    prev = c["prev_text"] or "(not available)"
    return f"""# Case {c['id']}

Company: {c['name']} (ticker {c['ticker']})
Industry (SEC code {c['sic']}): {c['sic_desc']}
Results released: {c['release_ny']} New York time, {c['when']}.
The question: will the stock beat or lag the S&P 500 (SPY) from the close on {c['base']} (the last close before the release) to the close on {c['react']} (the first session that trades on it)?

How the stock traded going in (closing prices up to {c['base']}):
- last 5 trading days: {r[5]}
- last 21 trading days (about a month): {r[21]}
- last 63 trading days (about three months): {r[63]}

What you are not given: no analyst consensus estimates, no call transcript, no news. Do not assume or invent consensus numbers; if a judgement needs them, say what you would infer and why.

## This quarter's results press release (filed with the SEC, 8-K Item 2.02)

{c['text']}

## Last quarter's results press release (filed {c['prev_filed'] or 'n/a'}), for context only

{prev}
"""


def season_markdown(c: dict) -> str:
    if not c["season"]:
        return "No company in the same industry group has reported and traded on its results yet this season."
    lines = [f"How companies in the same industry group ({c['group']}) traded on their results earlier this season "
             f"(first reacting session, stock minus SPY):"]
    for p in c["season"][-25:]:
        lines.append(f"- {p['name']} ({p['ticker']}), released {p['released']}: {p['excess']:+.1f} pts")
    ups = sum(p["excess"] > 0 for p in c["season"])
    lines.append(f"So far {ups} of {len(c['season'])} beat the market on the day.")
    return "\n".join(lines)


def write(final: list[dict], out: Path) -> None:
    cdir = out / "cases"
    cdir.mkdir(parents=True, exist_ok=True)
    for old in cdir.glob("C*.md"):
        old.unlink()
    with (cdir / "index.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "half", "ticker", "name", "group", "release_ny", "when", "base", "react"])
        for c in final:
            w.writerow([c["id"], c["half"], c["ticker"], c["name"], c["group"], c["release_ny"], c["when"],
                        c["base"], c["react"]])
            (cdir / f"{c['id']}.md").write_text(case_markdown(c))
    seal({c["id"]: {k: c[k] for k in ("ticker", "stock_ret", "spy_ret", "excess", "base", "react", "half")}
          for c in final}, out / "sealed" / "outcomes.sealed")
    seal({c["id"]: season_markdown(c) for c in final}, out / "sealed" / "season.sealed")


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
