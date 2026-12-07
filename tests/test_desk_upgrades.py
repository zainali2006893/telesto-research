"""Desk upgrades (2026-12-07): why it moved, vs semis, pairs, theme groups, risk flags, Sunday review. FAKE data only."""
import datetime as dt
import math
import re

import baskets
import monitor
import morning
import moves
import pairs
import pod_app
import review
import risk_flags
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def bdays(n, end=AS_OF):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return sorted(out)


def write_px(pod, t, closes, end=AS_OF):  # noqa: F811
    days = bdays(len(closes), end)
    p = pod / "data" / "prices" / f"{t}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("date,close\n" + "".join(f"{d.isoformat()},{c:.4f}\n" for d, c in zip(days, closes)))


def wiggle(n, amp=0.02, scale=1.0, base=100.0, last=None):
    """FAKE prices whose daily returns are scale x a fixed wiggle, so beta to the wiggle is `scale`."""
    out, px = [], base
    for i in range(n):
        out.append(px)
        px *= 1 + scale * amp * math.sin(i * 1.3)
    if last is not None:
        out[-1] = out[-2] * (1 + last / 100)
    return out


def sheet(pod, t, status, direction, entry, other="", catalyst="", size="5", entry_date="2026-09-01"):  # noqa: F811
    d = pod / "names" / t
    d.mkdir(parents=True, exist_ok=True)
    (d / "rules_sheet.md").write_text(
        f"# {t} rules sheet (FAKE)\n\n## Status\n\n| Field | Value |\n|---|---|\n| Ticker | {t} |\n| Status | {status} |\n"
        f"| Direction | {direction} |\n| Style | {'pair' if other else 'directional'} |\n| Pair other leg | {other} |\n"
        f"| Entry date | {entry_date} |\n| Entry price | {entry} |\n| Position size (% of book) | {size} |\n"
        f"| Main catalyst date | {catalyst} |\n\n## Rules\n\n| Type | Metric | Comparison | Value | Deadline |\n"
        "|---|---|---|---|---|\n| kill | gross margin | < | 1 | any time |\n")


# ---------- why it moved / vs semis ----------

def test_move_split_into_semis_and_own(pod):  # noqa: F811
    write_px(pod, "SMH", wiggle(80, last=-2.0))
    write_px(pod, "FAKECO", wiggle(80, scale=1.5, last=-8.0))
    r = moves.explain(pod, "FAKECO", AS_OF)
    assert "moved on its own" in r["say"] and r["own"] is not None and r["own"] < -3
    assert r["steps"][-1].startswith("Weakest link") and len(r["steps"]) >= 4
    vs = moves.vs_semis(pod, "FAKECO", AS_OF)
    assert vs[0]["label"] == "today" and round(vs[0]["gap"], 1) == -6.0


def test_material_filing_named_first(pod):  # noqa: F811
    write_px(pod, "SMH", wiggle(80, last=-2.0))
    write_px(pod, "FAKECO", wiggle(80, last=-2.1))
    files = [(AS_OF, "FAKECO_SEC_8K_2026-12-06__FAKE.htm"), (AS_OF, "FAKECO_SEC_FORM4_2026-12-05__FAKE.xml")]
    r = moves.explain(pod, "FAKECO", AS_OF, files)
    assert "mostly moved with semis" in r["say"] and "8-K" in r["say"]


def test_morning_card_has_reading_and_why(pod):  # noqa: F811
    write_px(pod, "SMH", wiggle(80, last=-1.0))
    write_px(pod, "FAKECO", wiggle(80, last=-8.0))
    (pod / "data" / "prices" / "latest.json").write_text(
        '{"prices":{"FAKECO":{"price":92,"prev_close":100},"SMH":{"price":99,"prev_close":100}}}')
    g = pod_app.dashboard.gather(pod, AS_OF)
    html = morning.todo_html(pod, g, ["FAKECO"], morning.day_moves(pod), AS_OF)
    assert "Why this reading?" in html and "moved on its own" in html


# ---------- pairs ----------

def test_pair_is_one_position_and_replaces_leg_lines(pod):  # noqa: F811
    sheet(pod, "FAKEL", "Long", "long", "100", other="FAKES")
    sheet(pod, "FAKES", "Short", "short", "100", other="FAKEL")
    write_px(pod, "FAKEL", [100] * 30 + [130])          # long leg +30%
    write_px(pod, "FAKES", [100] * 30 + [125])          # short leg -25% (rally)
    r = pairs.analyse(pod, AS_OF)[0]
    assert r["long"]["ticker"] == "FAKEL" and round(r["combined"], 1) == 2.5 and r["state"] == "ok"
    alerts, _, _ = monitor.run(pod, AS_OF)
    assert not any(a.ticker == "FAKES" and a.kind in ("EXIT LINE", "REVIEW") for a in alerts)
    write_px(pod, "FAKEL", [100] * 30 + [80])
    write_px(pod, "FAKES", [100] * 30 + [125])
    alerts, _, _ = monitor.run(pod, AS_OF)
    assert any(a.kind == "EXIT LINE" and "pair" in a.message for a in alerts)
    assert "Long FAKEL / short FAKES" in pairs.render(pod, AS_OF)


# ---------- theme groups and side by side ----------

def test_groups_rotation_and_compare(pod):  # noqa: F811
    assert baskets.set_basket(pod, "FAKECO", "Chips")["ok"]
    assert baskets.set_basket(pod, "FAKEMART", "Chips")["ok"]
    assert baskets.groups(pod) == {"Chips": ["FAKECO", "FAKEMART"]}
    write_px(pod, "SMH", [100] * 30 + [102])
    write_px(pod, "FAKECO", [100] * 30 + [110])
    write_px(pod, "FAKEMART", [100] * 30 + [100])
    rot = baskets.rotation(pod, AS_OF)
    assert round(rot[0]["vs"]["1 week"], 1) == 3.0 and rot[0]["top"][0] == "FAKECO"
    (pod / "names" / "FAKEMART" / "metrics.csv").write_text(
        "date,metric,value,source\n2026-11-20,gross margin,30%,FAKE\n")
    rows, cells = baskets.compare(pod, ["FAKECO", "FAKEMART"], AS_OF)
    assert "gross margin" in rows and cells[rows.index("gross margin")][1][0] == 30
    assert "Side by side" in baskets.render(pod, AS_OF)


# ---------- risk flags ----------

def test_dead_money_and_crowding(pod):  # noqa: F811
    sheet(pod, "FAKEL", "Long", "long", "100", catalyst="2026-09-15")
    write_px(pod, "SMH", wiggle(80))
    write_px(pod, "FAKEL", [x * 1.0 for x in wiggle(80, scale=1.6)])
    flags = risk_flags.all_flags(pod, AS_OF)
    kinds = {f["kind"] for f in flags}
    assert "Crowding" in kinds
    write_px(pod, "FAKEL", [100.0] * 80)
    flags = risk_flags.dead_money(pod, AS_OF)
    assert flags and "gone nowhere" in flags[0]["title"] and flags[0]["steps"][-1].startswith("Weakest link")


def test_estimates_rise_while_price_falls(pod):  # noqa: F811
    d = pod / "names" / "FAKECO" / "raw"
    for day, v in (("2026-10-01", "100"), ("2026-11-30", "106")):
        (d / day).mkdir(parents=True, exist_ok=True)
        (d / day / "FAKECO_BBG_EE_consensus.csv").write_text(f"metric,period,value\nrevenue,FY2027,{v}\n")
    write_px(pod, "FAKECO", [50.0] * 60 + [40.0] * 10)
    f = risk_flags.estimate_trend(pod, AS_OF)
    assert f and "fell while the Street's estimates rose" in f[0]["title"]


def test_options_gap_shows_both_views_and_no_advice(pod):  # noqa: F811
    c = pod / "names" / "FAKECO" / "earnings_cards"
    c.mkdir(parents=True, exist_ok=True)
    (c / "2026Q4.md").write_text("| Field | Value |\n|---|---|\n| Ticker | FAKECO |\n| Print date | 2026-12-15 |\n"
                                 "| Implied move | ±8% |\n| My expected move | ±14% |\n")
    rows = risk_flags.options_gap(pod, AS_OF)
    assert rows[0]["implied"] == 8 and rows[0]["mine"] == 14 and rows[0]["gap"] == 6
    html = risk_flags.options_gap_html(rows)
    for bad in ("straddle", "put spread", "buy ", "sell "):
        assert bad not in html.lower()


def test_sunday_review_and_book_page(pod):  # noqa: F811
    sheet(pod, "FAKEL", "Long", "long", "100", entry_date="2026-10-01")
    write_px(pod, "SMH", wiggle(80))
    write_px(pod, "FAKEL", [100.0] * 80)
    text = review.weekly(pod, AS_OF)
    assert "## What drove each position this week" in text and "FAKEL (long)" in text
    assert "## Held 30+ days with little progress" in text and "FAKEL: held" in text
    g = pod_app.dashboard.gather(pod, AS_OF)
    html = pod_app.book_page(g, pod)
    assert "Theme groups" in html and "couldn't be drawn" not in html
    assert not re.search(r"\b(buy|sell) now\b", html.lower())
