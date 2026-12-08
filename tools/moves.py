"""Why a stock moved, and how it did against semis (SMH). Plain Python, no AI, no trading.

    explain(pod, t, as_of, files)  a short plain-English reading of today's move with its full chain of reasoning:
                                   1. the move, 2. what semis did and how much of that this stock usually follows
                                   (beta), 3. the part left over (its own move), 4. whether any filing that
                                   arrived could matter, 5. whether a linked company on your supply-chain map moved,
                                   ending with the weakest link in the reading.
    vs_semis(pod, t, as_of)        the stock's return next to SMH's over 1 day, 1 month and 3 months.

"Beta" here means: when SMH moves 1%, how much this stock has tended to move on the same day, over the last
60 trading days. It is a habit, not a law, which is why the reading always says how sure it is.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import book_risk  # noqa: E402
import read_throughs  # noqa: E402
import supply_map  # noqa: E402

BENCH = "SMH"
LINKED_MOVE = 3.0   # % a linked company has to move before it counts as a possible read-through
WINDOWS = (("today", 1), ("1 month", 21), ("3 months", 63))

# Raw file kinds, split by whether they usually move a share price. Checked against the start of the file name.
MATERIAL = [(r"_(?:SEC_)?8-?K", "an 8-K company announcement"), (r"_(?:SEC_)?EX99", "a press release"),
            (r"_(?:SEC_)?10-?Q", "a quarterly report"), (r"_(?:SEC_)?10-?K", "an annual report"),
            (r"(?i)transcript|_CALL_", "an earnings call transcript"), (r"_(?:SEC_)?13D", "a 13D (an activist or "
            "large holder saying it may push for change)"), (r"_(?:SEC_)?(S-?1|424B|S-?3)", "a share sale document")]
ROUTINE = [(r"_(?:SEC_)?13G", "13G passive ownership filings"), (r"_(?:SEC_)?FORM\s?4", "Form 4 insider trades"),
           (r"_(?:SEC_)?FORM\s?144", "Form 144 planned insider sales"), (r"_(?:SEC_)?FORM\s?3", "Form 3 new insider forms")]


def _series(pod: Path, t: str, as_of: dt.date) -> list[tuple[dt.date, float]]:
    return sorted(book_risk.load_prices(pod, t, as_of).items())


def _ret(px: list[tuple[dt.date, float]], n: int) -> float | None:
    if len(px) <= n or not px[-1 - n][1]:
        return None
    return (px[-1][1] / px[-1 - n][1] - 1) * 100


def vs_semis(pod: Path, t: str, as_of: dt.date) -> list[dict]:
    """[{label, own, bench, gap}] for today, 1 month and 3 months (in % points). Empty if prices are missing."""
    a, b = _series(pod, t, as_of), _series(pod, BENCH, as_of)
    out = []
    for label, n in WINDOWS:
        ra, rb = _ret(a, n), _ret(b, n)
        if ra is not None and rb is not None:
            out.append({"label": label, "own": ra, "bench": rb, "gap": ra - rb})
    return out


def vs_line(rows: list[dict]) -> str:
    """'-8.0% today, 5.2 points worse than semis' style one-liner for the company page header."""
    if not rows:
        return ""
    bits = []
    for r in rows:
        side = "better" if r["gap"] >= 0 else "worse"
        bits.append(f"{r['label']}: {r['own']:+.1f}% vs SMH {r['bench']:+.1f}% ({abs(r['gap']):.1f} pts {side})")
    return " · ".join(bits)


def semis_beta(pod: Path, t: str, as_of: dt.date) -> float | None:
    return book_risk.beta(*book_risk.returns(book_risk.load_prices(pod, t, as_of),
                                             book_risk.load_prices(pod, BENCH, as_of)))


def classify_files(files: list[tuple[dt.date, str]]) -> tuple[list[str], list[str]]:
    """(material kinds, routine kinds) among files that arrived, plain words, each kind once."""
    mat, rout = [], []
    for _, name in files:
        base = name.split("__", 1)[0].upper()
        hit = next((w for p, w in MATERIAL if re.search(p, base, re.I)), None)
        if hit:
            if hit not in mat:
                mat.append(hit)
            continue
        hit = next((w for p, w in ROUTINE if re.search(p, base, re.I)), None)
        if hit and hit not in rout:
            rout.append(hit)
    return mat, rout


def linked_moves(pod: Path, t: str, day_moves: dict, as_of: dt.date) -> list[str]:
    """Linked companies (your supply-chain map) that moved a lot today, or sent a read-through in the last 3 days."""
    out = []
    try:
        m = supply_map.load(pod)
        links = supply_map.links(m, t)
    except Exception:
        links = []
    for ln in links:
        mv = day_moves.get(ln.other)
        if mv is not None and abs(mv[0]) >= LINKED_MOVE:
            out.append(f"{ln.other} ({ln.relation.split(':')[0]} on your map) moved {mv[0]:+.1f}%")
    for r in read_throughs.for_name(pod, t, as_of - dt.timedelta(days=3))[:2]:
        out.append(f"read-through from {r['source']}: {r['headline'][:110]}")
    return out


def explain(pod: Path, t: str, as_of: dt.date, files: list[tuple[dt.date, str]] | None = None,
            day_moves: dict | None = None, files_say: str = "", day_word: str = "today") -> dict:
    """A reading of today's move. Keys: say (2-3 plain sentences), steps (numbered reasoning), own (pts or None).
    files_say: the caller's plain sentence about the files (e.g. '3 new files in the pod since ...')."""
    day_moves = day_moves or {}
    files = files or []
    px = _series(pod, t, as_of)
    move = day_moves.get(t, (None,))[0]
    if move is None:
        move = _ret(px, 1)
    smh = day_moves.get(BENCH, (None,))[0]
    if smh is None:
        smh = _ret(_series(pod, BENCH, as_of), 1)
    b = semis_beta(pod, t, as_of)
    steps, say = [], []
    own = None
    if move is None:
        return {"say": "No price for today yet, so there is nothing to explain.", "steps": [], "own": None}
    steps.append(f"{t} moved {move:+.1f}% {day_word}.")
    if smh is None:
        steps.append(f"There is no SMH price for that day, so the pod can't split the move into semis and the stock itself.")
        verdict = f"{t} moved {move:+.1f}%; the semis comparison is missing."
    else:
        if b is None:
            b, b_note = 1.0, "there isn't enough shared price history to measure how closely it follows semis, so 1.0 is assumed"
        else:
            b_note = f"over the last 60 trading days it has moved about {b:.1f}x as much as SMH on the same day (beta {b:.2f})"
        expected = b * smh
        own = move - expected
        steps.append(f"Semis (SMH) moved {smh:+.1f}%, and {b_note}.")
        steps.append(f"So semis alone would explain about {expected:+.1f}%; the rest, {own:+.1f} points, is the stock's own move.")
        if abs(own) < max(1.0, 0.35 * abs(move)):
            verdict = (f"{t} {move:+.1f}% mostly moved with semis (SMH {smh:+.1f}%): only {own:+.1f} points is its own.")
        else:
            verdict = (f"{t} {move:+.1f}% moved on its own: semis explain about {expected:+.1f}%, leaving {own:+.1f} points.")
    say.append(verdict)
    mat, rout = classify_files(files)
    if mat:
        steps.append(f"Files that came in during the last 3 days include {', '.join(mat)}: these often move a share price.")
        say.append((files_say + " " if files_say else f"New in the pod: {', '.join(mat)}. ")
                   + f"Start with {mat[0]}: that kind of filing often moves a price.")
    elif rout:
        steps.append(f"Only routine filings came in ({', '.join(rout)}); these rarely move a price on their own.")
        say.append((files_say + " " if files_say else "") + "These are routine filings that rarely move a price "
                   "on their own.")
    else:
        steps.append("No new filings arrived for this name in the last 3 days.")
    links = linked_moves(pod, t, day_moves, as_of)
    if links:
        steps.append(f"Linked companies: {'; '.join(links[:3])}.")
        say.append(f"Linked: {'; '.join(links[:2])}.")
    else:
        steps.append("No linked company on your supply-chain map moved more than 3% or sent a read-through.")
    weak = ("Weakest link: beta is a 60-day habit, and news can hit a stock and semis on the same day, so an 'own move' "
            "can still be sector news; and the pod only sees files and prices it has collected, not the newswire.")
    steps.append(weak)
    return {"say": " ".join(say), "steps": steps, "own": own}
