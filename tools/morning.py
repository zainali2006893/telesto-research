"""The Morning tab: what to look at first. No AI, no trading, no clutter.

    Top        greeting, and how the US market is trading (SPY and QQQ's last trade against the last close)
    To-do      big moves in names you hold (click one: what we know about why, and a button to find out),
               new idea pitches, drafts waiting (one quiet line), alerts that need a look
    Asia       optional: overnight facts from Taiwan and other companies on your supply-chain map
Calendar, runs and the rest live on their own tabs.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard  # noqa: E402
import drafts  # noqa: E402
import ideas  # noqa: E402
import limits  # noqa: E402
import market  # noqa: E402
import moves as move_reading  # noqa: E402
import read_throughs  # noqa: E402
import risk_flags  # noqa: E402

e = html.escape
BIG_MOVE = 3.0          # % move in a day that makes the to-do list
INDEX = (("SPY", "S&P 500"), ("QQQ", "Nasdaq 100"))


def day_moves(pod: Path) -> dict[str, tuple[float, str]]:
    """{ticker: (% vs previous close, time of the last trade)} from data/prices/latest.json."""
    lat = (market.latest(pod) or {}).get("prices", {})
    out = {}
    for t, p in lat.items():
        try:
            pc, px = float(p.get("prev_close") or 0), float(p.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if pc > 0 and px > 0:
            out[t.upper()] = ((px / pc - 1) * 100, p.get("time", ""))
    return out


def big_moves(pod: Path, held: list[str], moves: dict) -> list[tuple[str, float]]:
    out = [(t, moves[t][0]) for t in held if t in moves and abs(moves[t][0]) >= BIG_MOVE]
    return sorted(out, key=lambda x: -abs(x[1]))


# Plain words for the raw file kinds the collector brings in (checked in this order).
FILE_KINDS = [
    (r"_(?:SEC_)?13D", "13D", "13D ownership filing", "13D ownership filings"),
    (r"_(?:SEC_)?13G", "13G", "13G ownership filing", "13G ownership filings"),
    (r"_(?:SEC_)?FORM\s?144", "Form 144", "Form 144 planned insider sale", "Form 144 planned insider sales"),
    (r"_(?:SEC_)?FORM\s?4", "Form 4", "Form 4 insider trade", "Form 4 insider trades"),
    (r"_(?:SEC_)?EX99", "Press release", "press release", "press releases"),
    (r"_(?:SEC_)?8-?K", "8-K", "8-K company announcement", "8-K company announcements"),
    (r"_(?:SEC_)?10-?Q", "10-Q", "quarterly report (10-Q)", "quarterly reports (10-Q)"),
    (r"_(?:SEC_)?10-?K", "10-K", "annual report (10-K)", "annual reports (10-K)"),
    (r"(?i)transcript|_CALL_", "Call", "call transcript", "call transcripts"),
    (r"_SEC_", "SEC", "other SEC filing", "other SEC filings"),
]
NUM_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}


def file_kind(name: str) -> tuple[str, str, str]:
    """(short form, one, many) for a raw file name."""
    base = name.split("__", 1)[0].upper()
    for pat, short, one, many in FILE_KINDS:
        if re.search(pat, base, re.I):
            return short, one, many
    return "File", "other file", "other files"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def new_files(pod: Path, t: str, as_of: dt.date, days: int = 3) -> list[tuple[dt.date, str]]:
    """(day it arrived, file name) for raw files that came in during the last few days, newest first."""
    since = as_of - dt.timedelta(days=days)
    out = []
    raw = pod / "names" / t / "raw"
    if raw.exists():
        for d in sorted(raw.glob("20*"), reverse=True):
            try:
                day = dt.date.fromisoformat(d.name[:10])
            except ValueError:
                continue
            if day < since or day > as_of:
                continue
            out += [(day, p.name) for p in sorted(d.iterdir()) if p.is_file() and not p.name.startswith(".")]
    return out


BACKFILL_DAYS = 7


def doc_date(name: str) -> dt.date | None:
    """The date a file was filed or published, from its name ('filed_2026-11-05', or the period date)."""
    m = re.search(r"filed[_ ](\d{4}-\d{2}-\d{2})", name) or re.search(r"(\d{4}-\d{2}-\d{2})", name.split("__", 1)[0])
    try:
        return dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None


def is_backfill(day: dt.date, name: str) -> bool:
    """A file that arrived in the pod more than a week after it was published: background, not news."""
    d = doc_date(name)
    return bool(d and (day - d).days > BACKFILL_DAYS)


def split_news(files: list[tuple[dt.date, str]]) -> tuple[list, list]:
    """(news, backfill): files published around when they arrived, and older files added later."""
    news = [f for f in files if not is_backfill(*f)]
    return news, [f for f in files if is_backfill(*f)]


def files_sentence(files: list[tuple[dt.date, str]]) -> str:
    """'3 new files since Sat 5 Dec: two 13G/13D ownership filings and a Form 4 insider trade.' Never raw file names.
    Older filings that only just reached the pod (a backfill) are counted apart: they are background, not news."""
    if not files:
        return ""
    news, old = split_news(files)
    tail = (f" {str(NUM_WORDS.get(len(old), len(old))).capitalize()} older filing{'s' if len(old) != 1 else ''} also reached "
            f"the pod (published more than a week before {'they' if len(old) != 1 else 'it'} arrived): background, "
            "not news." if old else "")
    if not news:
        return "No new filings." + tail
    files = news
    counts: dict = {}
    for _, name in files:
        _, one, many = file_kind(name)
        counts.setdefault((one, many), 0)
        counts[(one, many)] += 1
    parts = [(("an " if one[0] in "aeiou8" else "a ") + one) if n == 1 else f"{NUM_WORDS.get(n, n)} {many}"
             for (one, many), n in sorted(counts.items(), key=lambda kv: -kv[1])]
    first = min(d for d, _ in files)
    n = len(files)
    return f"{n} new file{'s' if n != 1 else ''} in the pod since {first:%a} {first.day} {first:%b}: {_join(parts)}." + tail


def file_labels(files: list[tuple[dt.date, str]]) -> list[str]:
    """Short labels for the click-through list: '8-K 2026-10-27 (arrived 5 Dec)'."""
    out = []
    for day, name in files:
        short, one, _ = file_kind(name)
        m = re.search(r"(\d{4}-\d{2}-\d{2}|20\d{2}Q[1-4])", name.split("__", 1)[0])
        out.append(f"{one[0].upper() + one[1:]}{', dated ' + m.group(1) if m else ''} (in the pod since {day.day} {day:%b})")
    return out


def why_known(pod: Path, t: str, as_of: dt.date) -> list[str]:
    """What the pod already knows that might explain a move, in plain sentences: new raw files and read-throughs
    in the last 3 days."""
    out = []
    s = files_sentence(new_files(pod, t, as_of))
    if s:
        out.append(s)
    for r in read_throughs.for_name(pod, t, as_of - dt.timedelta(days=3))[:3]:
        out.append(f"{r['source']}: {r['headline']}")
    return out


_strip = dashboard.strip_tags


def _time(s: str) -> str:
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d.astimezone().strftime("%a %H:%M")
    except (ValueError, AttributeError):
        return ""


def index_tiles(moves: dict) -> str:
    tiles = []
    for sym, name in INDEX:
        if sym not in moves:
            continue
        pct, when = moves[sym]
        tiles.append(f"<div class='stat' title='{e(sym)} last trade {e(_time(when))}, against the last close. Futures "
                     f"aren&#39;t in the free data, so this is the fund that tracks the index.'><b class='"
                     f"{'good' if pct > 0 else 'crit' if pct < 0 else ''}'>{pct:+.1f}%</b><span>{e(name)} ({e(sym)}"
                     f"{', ' + e(_time(when)) if _time(when) else ''})</span></div>")
    return "".join(tiles)


def markets_html(moves: dict, book_pct: float | None = None) -> str:
    """The Markets strip: S&P 500 and Nasdaq 100 (the funds that track them) and your book, today."""
    cells = []
    for sym, name in INDEX:
        if sym in moves:
            pct, when = moves[sym]
            cells.append(f"<div title='{e(sym)} last trade {e(_time(when))}, against the last close. Futures aren&#39;t "
                         f"in the free data, so this is the fund that tracks the index.'><div class='k'>{e(name)}</div>"
                         f"<div class='v {'good' if pct > 0 else 'crit' if pct < 0 else ''}'>{pct:+.2f}%</div>"
                         f"<div class='s'>{e(sym)}{', ' + e(_time(when)[4:]) if _time(when) else ''}</div></div>")
        else:
            cells.append(f"<div><div class='k'>{e(name)}</div><div class='v muted'>–</div><div class='s'>no price yet</div></div>")
    if book_pct is not None:
        cells.append(f"<div class='book' onclick=\"location.hash='#book'\" title='Open Book'><div class='k'>Your book</div>"
                     f"<div class='v {'good' if book_pct > 0 else 'crit' if book_pct < 0 else ''}'>{book_pct:+.2f}%</div>"
                     f"<div class='s'>today</div></div>")
    else:
        cells.append("<div><div class='k'>Your book</div><div class='v muted'>–</div><div class='s'>link Alpaca</div></div>")
    return f"<div class='mkts'>{''.join(cells)}</div>"


def _item(kind: str, cls: str, title: str, say: str, primary: str, quiet: list[str], extra: str = "",
          key: str = "") -> dict:
    say = (say[:1].upper() + say[1:]) if say else say
    return {"kind": kind, "cls": cls, "title": title, "say": say, "primary": primary, "quiet": quiet, "extra": extra,
            "key": key}


# ---------- dismissing a desk card (the x on a move, a risk-flag line or a limit) ----------

DISMISS_DAYS = 30   # a dismissed card's key is forgotten after this; keys carry their day, so it can't come back sooner


def _dismiss_path(pod: Path) -> Path:
    return pod / "alerts" / "desk_dismissed.json"


def dismissed(pod: Path) -> dict:
    try:
        return json.loads(_dismiss_path(pod).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def dismiss(pod: Path, key: str, today: dt.date | None = None) -> dict:
    """Hide one desk card for good (display only: alerts, logs and the evidence stream keep everything)."""
    key = (key or "").strip()
    if not key or len(key) > 200:
        return {"ok": False, "message": "Nothing to dismiss."}
    today = today or dt.date.today()
    keep = {k: d for k, d in dismissed(pod).items()
            if (today - dt.date.fromisoformat(d)).days <= DISMISS_DAYS}
    keep[key] = today.isoformat()
    p = _dismiss_path(pod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(keep, indent=1), encoding="utf-8")
    return {"ok": True, "message": "Dismissed. It won't come back to your desk."}


def why_steps_html(steps: list[str]) -> str:
    """The numbered chain behind a reading, folded under 'Why this reading?'. The last step is the weakest link."""
    if not steps:
        return ""
    body = "".join(f"<li>{e(x)}</li>" for x in steps[:-1])
    return (f"<details class='files why'><summary>Why this reading?</summary><ol>{body}</ol>"
            f"<p class='small muted'>{e(steps[-1])}</p></details>")


def answer_ready(pod: Path, g: dict, t: str, move_day: dt.date) -> dict | None:
    """The signal hunter's answer to 'why did it move', if it was written after the move and still waits in Drafts:
    {'when', 'verdict'} with the one-line verdict from the top of the draft."""
    n = next((x for x in g.get("names", []) if x["ticker"] == t), None)
    if not n:
        return None
    for d in drafts.pending(pod, n["dir"]):
        if d["agent"] == "A9" and d["when"].date() >= move_day:
            return {"when": f"{d['when']:%a %H:%M}", "verdict": drafts.verdict_line(d["text"], fallback=True) or
                    "The answer is in the Drafts tray."}
    return None


def desk_items(pod: Path, g: dict, held: list[str], moves: dict, as_of: dt.date, alerts=None) -> list[dict]:
    """Everything that deserves a look this morning, most urgent first. Each has ONE obvious next step."""
    items = []
    for a in alerts or []:
        t = a.ticker
        items.append(_item("Alert", "alert", f"{t}: {a.kind.title()}", a.message,
                           f"<a class='run' href='#name-{e(t)}'>Open {e(t)}</a>",
                           [f"<button class='run ghost' onclick=\"alertAct('ack','{e(t)}','{e(a.kind)}')\" title='Hide while "
                            f"it keeps firing; it comes back if it stops and fires again'>Acknowledge</button>",
                            f"<button class='run ghost' onclick=\"alertAct('snooze','{e(t)}','{e(a.kind)}')\">Snooze 7 days</button>"]))
    held_set = {t.upper() for t in held}
    watch = [n["ticker"] for n in g.get("names", []) if n["ticker"] not in held_set
             and n.get("status") not in ("Avoid", "Closed")]
    for group, kind in ((big_moves(pod, held, moves), "Move in a held name"),
                        (big_moves(pod, watch, moves), "Move on your watchlist")):
        for t, pct in group:
            files = new_files(pod, t, as_of)
            day_word, move_day = move_when(moves.get(t, (None, ""))[1], as_of)
            reading = move_reading.explain(pod, t, as_of, split_news(files)[0], moves, files_sentence(files),
                                           day_word=day_word)
            say = reading["say"]
            labels = file_labels(files)
            extra = why_steps_html(reading["steps"]) + ((
                f"<details class='files'><summary>Show the {len(labels)} file{'s' if len(labels) != 1 else ''}"
                f"</summary><ul>{''.join(f'<li>{e(x)}</li>' for x in labels[:12])}"
                f"{'<li>…</li>' if len(labels) > 12 else ''}</ul></details>") if labels else "")
            req = (f"Why did {t} move {pct:+.1f}% on {move_day:%a %d %b %Y}? Find the news or filing behind it and "
                   "explain it in plain English, with sources, and say whether it touches the thesis.")
            primary = f"<button class='run' onclick=\"askAgent('{e(t)}','A9',{e(json.dumps(req))})\">Find out why</button>"
            ans = answer_ready(pod, g, t, move_day)
            if ans:
                extra += (f"<div class='answer'><div class='kick'>Answer from the signal hunter · {e(ans['when'])}</div>"
                          f"<p>{e(ans['verdict'])}</p></div>")
                primary = f"<a class='run' href='#drafts-{e(t)}'>Read the full answer</a>"
            items.append(_item(kind, "move", f"{t} {pct:+.1f}% {day_word}", say, primary,
                               [f"<a class='run ghost' href='#name-{e(t)}'>Open company page</a>"], extra,
                               key=f"move|{t}|{move_day.isoformat()}"))
    try:
        flags = risk_flags.all_flags(pod, as_of)
    except Exception:
        flags = []
    fresh = new_flags(pod, flags, as_of)
    if fresh:   # a standing flag shows once, the day it first fires; after that it lives on Book
        f = fresh[0]
        more = f" and {len(fresh) - 1} more" if len(fresh) > 1 else ""
        title = f["title"] if len(fresh) == 1 else f"{len(fresh)} new risk flags: " + ", ".join(
            sorted({x["ticker"] for x in fresh}))
        items.append(_item(f["kind"] if len(fresh) == 1 else "Risk flags", "alert", title, f["steps"][0] + more + ".",
                           "<a class='run' href='#book'>See them on Book</a>", [],
                           why_steps_html(f["steps"]) if len(fresh) == 1 else "", key=f"flags|{as_of.isoformat()}"))
    for r in [r for r in ideas.load_log(pod) if r.get("status") == "new"][:3]:
        t = r.get("ticker", "")
        side = (r.get("side") or "").lower()
        items.append(_item("New idea", "newidea", f"{t}{(' · ' + side) if side else ''}: {r.get('idea', '')[:90]}",
                           "From the idea finder. A short analyst-to-PM pitch is ready to read; it never says buy or sell.",
                           "<a class='run' href='#ideas'>Open the pitch</a>",
                           [f"<button class='run ghost' onclick=\"ideaAct('{e(r.get('date', ''))}','{e(t)}','later')\">Later</button>",
                            f"<button class='run ghost' onclick=\"ideaAct('{e(r.get('date', ''))}','{e(t)}','pass')\">Pass</button>"]))
    ready = []
    for n in g.get("names", []):
        waiting = drafts.pending(pod, n["dir"])
        if waiting:
            ready.append((n["ticker"], len(waiting)))
    if ready:   # one line for all AI work, however many companies
        total = sum(k for _, k in ready)
        t0 = ready[0][0]
        links = "".join(f"<a class='run ghost' href='#drafts-{e(t)}'>{e(t)} · {k}</a>" for t, k in ready[1:])
        items.append(_item("AI work ready", "ai", f"{total} draft{'s' if total > 1 else ''} to review: "
                           + ", ".join(f"{t} ({k})" for t, k in ready),
                           "Nothing enters a report until you approve it. Press R to open the queue; J and K move, A approves.",
                           "<button class='run' onclick='openReview()'>Review all drafts</button>",
                           [f"<a class='run ghost' href='#drafts-{e(t0)}'>{e(t0)} · {ready[0][1]}</a>" + links]))
    for t, x in limits.alerts(g.get("names", [])):
        items.append(_item("Limits to growth", "limit", f"{t}: {x['title']} is {limits.STATUS_WORD[x['status']].lower()}",
                           f"{limits._fmt(x['value'])} {x['metric']}; it bites at {x['bites_at']}. "
                           f"{limits.STATUS_HELP[x['status']]}",
                           f"<a class='run' href='#sec-{e(t)}-limits'>Open the limits</a>", [],
                           key=f"limit|{t}|{x['title']}|{x['status']}"))
    gone = dismissed(pod)
    return [x for x in items if not x.get("key") or x["key"] not in gone]


DESK_MAX = 3   # the desk shows the three most urgent things; the rest wait behind "More"


def new_flags(pod: Path, flags: list[dict], as_of: dt.date) -> list[dict]:
    """Risk flags that first fired today (or that changed). Remembers first-seen dates in alerts/flags_seen.json."""
    path = pod / "alerts" / "flags_seen.json"
    try:
        seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        seen = {}
    out, keep = [], {}
    for f in flags:
        key = f"{f.get('ticker', '')}|{f.get('kind', '')}|{f.get('title', '')}"
        first = seen.get(key, as_of.isoformat())
        keep[key] = first
        if first == as_of.isoformat():
            out.append(f)
    if keep != seen:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(keep, indent=1), encoding="utf-8")
        except OSError:
            pass
    return out


def _row(i: int, x: dict) -> str:
    dx = (f"<button class='dx' title='Dismiss: hide this from your desk' aria-label='Dismiss' "
          f"onclick=\"deskDismiss(this,{e(json.dumps(x['key']))})\">×</button>") if x.get("key") else ""
    return (f"<div class='ditem'>{dx}<div class='num'>{i:02d}</div><div><div class='dt'><i class='{x['cls']}'></i>"
            f"{e(x['kind'])}</div><h3>{e(x['title'])}</h3><p class='say'>{e(x['say'])}</p>{x['extra']}"
            f"<div>{x['primary']}{''.join(x['quiet'])}</div></div></div>")


def desk_html(items: list[dict]) -> str:
    if not items:
        return ("<div class='desk'><div class='desk-empty'>Nothing needs you this morning. No big moves in your book, "
                "no new drafts, no alerts.</div></div>")
    top = "".join(_row(i, x) for i, x in enumerate(items[:DESK_MAX], 1))
    rest = items[DESK_MAX:]
    more = (f"<details class='desk-more'><summary>More ({len(rest)})</summary>"
            + "".join(_row(i, x) for i, x in enumerate(rest, DESK_MAX + 1)) + "</details>") if rest else ""
    return f"<div class='desk'>{top}{more}</div>"


def todo_html(pod: Path, g: dict, held: list[str], moves: dict, as_of: dt.date, alerts_html: str = "",
              alerts=None) -> str:
    """Your desk: numbered cards, each with a type tag, one sentence and one dark button for the next step."""
    items = desk_items(pod, g, held, moves, as_of, alerts)
    head = (f"<div class='colhead'><h2>Your desk</h2><span>{len(items)} item{'s' if len(items) != 1 else ''}</span></div>")
    return head + desk_html(items) + (f"<div style='margin-top:14px'>{alerts_html}</div>" if alerts_html else "")


def market_phase(now: dt.datetime | None = None) -> str:
    """Where the US market day is, in New York time: 'before the open', 'today' (market open), 'before tomorrow's
    open' (after the close) or 'before Monday's open' (Friday evening and weekends)."""
    try:
        from zoneinfo import ZoneInfo
        ny = (now.astimezone(ZoneInfo("America/New_York")) if now and now.tzinfo else
              dt.datetime.now(ZoneInfo("America/New_York")) if now is None else
              now.replace(tzinfo=dt.datetime.now().astimezone().tzinfo).astimezone(ZoneInfo("America/New_York")))
    except Exception:  # no time zone data: fall back to this Mac's clock
        ny = now or dt.datetime.now()
    mins = ny.hour * 60 + ny.minute
    wd = ny.weekday()
    if wd >= 5 or (wd == 4 and mins >= 16 * 60):
        return "before Monday's open"
    if mins < 9 * 60 + 30:
        return "before the open"
    if mins < 16 * 60:
        return "today"
    return "before tomorrow's open"


def move_when(stamp: str, as_of: dt.date, now: dt.datetime | None = None) -> tuple[str, dt.date]:
    """('today' or 'on Mon 7 Dec', the trading day) for a price move. 'today' only while the US market is open
    on the same New York day; after midnight the last session is named by its day."""
    day = None
    try:
        from zoneinfo import ZoneInfo
        day = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
    except Exception:
        try:
            day = dt.date.fromisoformat((stamp or "")[:10])
        except ValueError:
            day = None
    try:
        from zoneinfo import ZoneInfo
        ny_now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    except Exception:
        ny_now = now or dt.datetime.now()
    if day is None:
        day = as_of
    if day == ny_now.date() and market_phase(now) == "today":
        return "today", day
    return f"on {day:%a} {day.day} {day:%b}", day


def headline_count(n: int, now: dt.datetime | None = None) -> str:
    words = {0: "Nothing needs you", 1: "One thing deserves", 2: "Two things deserve", 3: "Three things deserve",
             4: "Four things deserve", 5: "Five things deserve"}
    when = market_phase(now) if now is not None else "before the open"
    return words.get(n, f"{n} things deserve") + (" your attention " if n else " ") + when + "."


def asia_html(pod: Path, as_of: dt.date) -> str:
    since = as_of - dt.timedelta(days=2)
    rows = [r for r in read_throughs.load_index(pod) if r["date"] >= since.isoformat()
            and (str(r.get("source", "")).startswith("TW:") or "twrev" in str(r.get("tag", "")))][:5]
    body = ("".join(f"<div class='rowline'><span><b>{e(r['source'])}</b> {e(r['headline'])}</span>"
                    f"<a href='#name-{e(r['target'])}'>{e(r['target'])}</a></div>" for r in rows)
            if rows else "<p class='muted'>Nothing overnight from the Asian companies on your supply-chain map.</p>")
    return (f"<div class='darkcard' id='asia'><div class='row'><span class='kick'>Overnight in Asia</span>"
            f"<span class='kick'>30-second read</span></div><h3>{'What came in overnight' if rows else 'A quiet night'}</h3>"
            f"{body}<p class='small muted' style='margin:14px 0 0'>Facts from Taiwan monthly sales and the Asian companies "
            "you linked on your map. Asian index prices aren't in the free data yet.</p></div>")


def catalysts_week_html(pod: Path, g: dict, as_of: dt.date) -> str:
    """Compact 7-day catalyst list for Morning."""
    import calendar_page
    evs = calendar_page.events(pod, g, as_of, days=7)
    if not evs:
        return ""
    items = "".join(
        f"<li><span class='kick' style='display:inline-block;width:92px'>{x['date']:%a %-d %b}</span>"
        + (f"<a href='#name-{e(x['ticker'])}'><b>{e(x['ticker'])}</b></a> " if x["ticker"] else "")
        + f"{e(_strip(x['event']))}</li>" for x in evs[:6]
    )
    return (f"<div class='plain'><div class='kick'>Next 7 days</div><ul>{items}</ul>"
            f"<a class='small' href='#calendar'>The full quarter →</a></div>")


JS = r"""
function deskGone(el){ var c=el&&el.closest('.ditem,div.idea'); if(!c) return;
  c.style.transition='opacity .15s ease'; c.style.opacity='0'; setTimeout(function(){ c.style.display='none'; },160); }
function deskDismiss(el,k){ deskGone(el); api('/api/desk/dismiss',{key:k}).then(after); }
"""

CSS = """
.ditem{position:relative}
.ditem .dx{position:absolute;top:14px;right:14px;width:28px;height:28px;border-radius:8px;border:0;background:transparent;
  color:var(--muted);font-size:18px;line-height:1;cursor:pointer}
.ditem .dx:hover{background:var(--card2);color:var(--ink)}
.morning{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}.morning>.a{flex:999 1 560px;min-width:0}
.morning>.b{flex:1 1 320px}.morning h3{font:500 18px/1.3 var(--serif);margin:12px 0 6px}
details.move{border-top:1px solid var(--line);padding:8px 0}details.move summary{cursor:pointer;list-style:none}
details.move .why{background:var(--card2);border-radius:8px;padding:10px 12px;margin-top:6px}
"""
