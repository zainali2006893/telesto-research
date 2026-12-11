"""Calibration drills: two minutes a day of forecasts on real past events, scored with the Brier score. No AI.

Practising probabilities on questions whose answer is already known (but not to you, in the moment) is the
fastest way to learn whether your 70% really means 70%. Questions come from two places:

  price   built from your own price files (data/prices/*.csv), only from dates at least 60 days ago:
          "X closed at 41.20 on 2026-03-02. Was it higher 30 days later?" / "...did it move more than 10%
          either way within 30 days?" The context shows only what was known on that date.
  bank    resolved prediction-market questions saved in data/drills/bank.csv
          (`python3 tools/drills.py fetch` pulls recently resolved Polymarket markets: free, no key).

Your answers go to desk/drills.csv (date, id, question, your %, outcome, Brier). Three a day by default.
Lower Brier is better: 0 is perfect, 0.25 is what always saying 50% scores.

Usage:
    python3 tools/drills.py next          # today's next question
    python3 tools/drills.py answer ID 70  # your probability, in %
    python3 tools/drills.py score         # your Brier score and calibration so far
    python3 tools/drills.py fetch         # add resolved Polymarket questions to the bank
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import random
import sys
import urllib.request
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
PER_DAY = 3
MIN_AGE_DAYS = 60
HORIZON_DAYS = 30
BIG_MOVE_PCT = 10
ANSWER_FIELDS = ["date", "id", "question", "your_pct", "outcome", "brier", "source"]
BANK_FIELDS = ["id", "question", "context", "outcome", "resolved_on", "source"]


def _prices(pod: Path) -> dict[str, list[tuple[dt.date, float]]]:
    out = {}
    import memo_cache
    for p in sorted((pod / "data" / "prices").glob("*.csv")):
        rows = memo_cache.price_rows(p)   # read once per file change
        if len(rows) >= 10:
            out[p.stem.upper()] = rows
    return out


def price_questions(pod: Path, today: dt.date) -> list[dict]:
    """Every price question the files allow, each with a fixed id so it is never asked twice."""
    import memo_cache
    files = sorted((pod / "data" / "prices").glob("*.csv"))
    return [dict(q) for q in memo_cache.cached(("price_questions", str(pod), today), memo_cache.signature(files),
                                               lambda: _price_questions(pod, today))]


def _price_questions(pod: Path, today: dt.date) -> list[dict]:
    qs = []
    for t, rows in _prices(pod).items():
        for i, (d, c) in enumerate(rows):
            if d > today - dt.timedelta(days=MIN_AGE_DAYS):
                break
            later = next(((d2, c2) for d2, c2 in rows[i:] if d2 >= d + dt.timedelta(days=HORIZON_DAYS)), None)
            if not later or later[0] > today:
                continue
            window = [c2 for d2, c2 in rows[i:] if d2 <= later[0]]
            prior = next((c0 for d0, c0 in reversed(rows[:i]) if d0 <= d - dt.timedelta(days=HORIZON_DAYS)), None)
            ctx = f"{t} closed at {c:,.2f} on {d.isoformat()}."
            if prior:
                ctx += f" Over the 30 days before, it had moved {(c - prior) / prior * 100:+.1f}%."
            src = f"data/prices/{t}.csv"
            qs.append({"id": f"px-up-{t}-{d.isoformat()}", "question": f"Was {t} higher {HORIZON_DAYS} days later?",
                       "context": ctx, "outcome": int(later[1] > c), "resolved_on": later[0].isoformat(), "source": src})
            big = any(abs(x - c) / c * 100 > BIG_MOVE_PCT for x in window)
            qs.append({"id": f"px-big-{t}-{d.isoformat()}",
                       "question": f"Did {t} move more than {BIG_MOVE_PCT}% either way (from that close) at any "
                                   f"close in the next {HORIZON_DAYS} days?",
                       "context": ctx, "outcome": int(big), "resolved_on": later[0].isoformat(), "source": src})
    return qs


def bank_questions(pod: Path) -> list[dict]:
    p = pod / "data" / "drills" / "bank.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        out = []
        for r in csv.DictReader(f):
            if r.get("id") and r.get("outcome") in ("0", "1"):
                out.append({**r, "outcome": int(r["outcome"])})
        return out


def answers(pod: Path) -> list[dict]:
    p = pod / "desk" / "drills.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def next_question(pod: Path, today: dt.date | None = None, per_day: int = PER_DAY) -> dict | None:
    """None when today's drills are done or there is nothing to ask. Same order all day (seeded by date)."""
    today = today or dt.date.today()
    done = answers(pod)
    if sum(1 for a in done if a.get("date") == today.isoformat()) >= per_day:
        return None
    asked = {a.get("id") for a in done}
    pool = [q for q in bank_questions(pod) + price_questions(pod, today) if q["id"] not in asked]
    if not pool:
        return None
    seed = int(hashlib.sha256(today.isoformat().encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    bank = [q for q in pool if not q["id"].startswith("px-")]
    # mix: a prediction-market question first if there is one, then price questions
    pool.sort(key=lambda q: q["id"])
    rng.shuffle(pool)
    if bank and not any(not a.get("id", "").startswith("px-") for a in done if a.get("date") == today.isoformat()):
        rng.shuffle(bank)
        return bank[0]
    return pool[0]


def brier(p: float, outcome: int) -> float:
    return (p / 100 - outcome) ** 2


def answer(pod: Path, qid: str, pct: float, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    if not 0 <= pct <= 100:
        raise ValueError("give a probability from 0 to 100")
    if any(a.get("id") == qid for a in answers(pod)):
        raise ValueError("already answered")
    q = next((x for x in bank_questions(pod) + price_questions(pod, today) if x["id"] == qid), None)
    if q is None:
        raise ValueError("no such question")
    b = brier(pct, q["outcome"])
    p = pod / "desk" / "drills.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ANSWER_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"date": today.isoformat(), "id": qid, "question": q["question"], "your_pct": f"{pct:g}",
                    "outcome": q["outcome"], "brier": f"{b:.4f}", "source": q.get("source", "")})
    s = score(pod)
    return {"question": q, "your_pct": pct, "outcome": q["outcome"], "brier": b, "avg_brier": s["brier"],
            "last": s.get("last", 0), "today": s.get("today", 0)}


def score(pod: Path, last: int = 30) -> dict:
    rows = [a for a in answers(pod) if a.get("brier")]
    recent = rows[-last:]
    if not recent:
        return {"n": 0, "brier": None, "said": None, "right": None, "buckets": []}
    buckets = []
    for lo in range(0, 100, 20):
        xs = [a for a in rows if lo <= float(a["your_pct"]) < lo + 20 or (lo == 80 and float(a["your_pct"]) == 100)]
        if xs:
            buckets.append({"range": f"{lo}-{lo + 20}%", "n": len(xs),
                            "said": sum(float(a["your_pct"]) for a in xs) / len(xs),
                            "right": sum(int(a["outcome"]) for a in xs) / len(xs) * 100})
    return {"n": len(rows), "brier": sum(float(a["brier"]) for a in recent) / len(recent), "last": len(recent),
            "today": sum(1 for a in rows if a.get("date") == dt.date.today().isoformat()), "buckets": buckets}


# ---------- prediction-market bank ----------

def polymarket_resolved(fetch=None, limit: int = 100) -> list[dict]:
    """Recently resolved yes/no Polymarket markets (free public API, no key)."""
    url = f"https://gamma-api.polymarket.com/markets?closed=true&limit={limit}&order=endDate&ascending=false"
    if fetch is None:
        req = urllib.request.Request(url, headers={"User-Agent": "pod-research-drills/1.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    else:
        data = json.loads(fetch(url))
    out = []
    for m in data if isinstance(data, list) else []:
        outcomes = m.get("outcomes")
        prices = m.get("outcomePrices")
        outcomes = json.loads(outcomes) if isinstance(outcomes, str) else (outcomes or [])
        prices = json.loads(prices) if isinstance(prices, str) else (prices or [])
        if [str(o).lower() for o in outcomes] != ["yes", "no"] or len(prices) != 2:
            continue
        try:
            yes = float(prices[0])
        except (TypeError, ValueError):
            continue
        if yes not in (0.0, 1.0) and not (yes > 0.99 or yes < 0.01):
            continue  # not cleanly resolved
        end = (m.get("endDate") or m.get("closedTime") or "")[:10]
        out.append({"id": f"pm-{m.get('slug') or m.get('id')}", "question": (m.get("question") or "").strip(),
                    "context": f"Prediction market question; it closed on {end}." if end else "Prediction market question.",
                    "outcome": int(yes > 0.5), "resolved_on": end,
                    "source": f"polymarket.com/market/{m.get('slug', '')}"})
    return [q for q in out if q["question"]]


def add_to_bank(pod: Path, qs: list[dict]) -> int:
    p = pod / "data" / "drills" / "bank.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    have = {q["id"] for q in bank_questions(pod)}
    new = [q for q in qs if q["id"] not in have]
    first = not p.exists()
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=BANK_FIELDS, extrasaction="ignore")
        if first:
            w.writeheader()
        w.writerows(new)
    return len(new)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("next")
    a_ans = sub.add_parser("answer")
    a_ans.add_argument("id")
    a_ans.add_argument("pct", type=float)
    sub.add_parser("score")
    sub.add_parser("fetch")
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "next":
        q = next_question(pod)
        if not q:
            print("No drill right now (done for today, or no questions: add price files or run fetch).")
            return 0
        print(f"[{q['id']}] {q['context']}\n{q['question']}\nAnswer with: python3 tools/drills.py answer {q['id']} <your %>")
    elif a.cmd == "answer":
        try:
            r = answer(pod, a.id, a.pct)
        except ValueError as ex:
            print(f"Not saved: {ex}")
            return 1
        print(f"Answer: {'YES' if r['outcome'] else 'NO'}. You said {a.pct:g}%: Brier {r['brier']:.3f}. "
              f"Your last {r['last']}: {r['avg_brier']:.3f}")
    elif a.cmd == "score":
        s = score(pod)
        if not s["n"]:
            print("No drills answered yet.")
        else:
            print(f"{s['n']} answered. Brier (last {s['last']}): {s['brier']:.3f} (0 is perfect, 0.25 = always 50%)")
            for b in s["buckets"]:
                print(f"  said {b['range']}: {b['n']} question(s), right {b['right']:.0f}% of the time (said {b['said']:.0f}%)")
    else:
        n = add_to_bank(pod, polymarket_resolved())
        print(f"Added {n} resolved question(s) to data/drills/bank.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
