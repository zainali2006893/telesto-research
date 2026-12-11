"""Tests for the judgement tools: Street vs you, base rates, earnings playbook, decision journal, calibration
drills, book risk, weekly review / drift / what-changed, and their app endpoints. FAKE data only, no network."""
import csv
import datetime as dt
import json
import os
import shutil
import threading
import time
import urllib.request
from pathlib import Path

import pytest

import base_rates
import book_risk
import dashboard
import drills
import earnings
import journal
import pod_app
import pod_steps
import portfolio
import review
import variant_table

D = dt.date


@pytest.fixture
def pod(tmp_path):
    p = dashboard.demo_pod(tmp_path)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\n"
                                     "FAKECO,FakeCo Inc (FAKE),FakeCo,FAKE compute,yes,\n"
                                     "FAKEMART,FakeMart (FAKE),FakeMart,FAKE retail,yes,\n")
    (p / "desk").mkdir(exist_ok=True)
    return p


def write_prices(pod, t, start, closes):
    p = pod / "data" / "prices" / f"{t}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close"])
        for i, c in enumerate(closes):
            w.writerow([(start + dt.timedelta(days=i)).isoformat(), f"{c:.2f}"])


# ---------- Street vs you ----------

def test_variant_table_gap_widest_and_scoring(pod):
    d = pod / "names" / "FAKECO"
    (d / "estimates.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2027,4900,FAKE\n"
                                     "gross margin,FY2027,36%,FAKE\nrevenue $m,Q3 2026,1000,FAKE\n")
    (d / "consensus.csv").write_text("metric,period,value\nrevenue $m,FY2027,4000\ngross margin,FY2027,37%\n"
                                     "revenue $m,2026Q3,1100\n")
    with open(d / "metrics.csv", "a") as f:
        f.write("2026-11-04,revenue $m Q3 2026,1020,FAKE\n")
    t = variant_table.table(d, D(2026, 12, 1))
    rows = {(r["metric"], r["period"]): r for r in t["rows"]}
    rev = rows[("revenue $m", "FY2027")]
    assert round(rev["gap_pct"], 1) == 22.5 and rev["widest"]
    q3 = rows[("revenue $m", "2026Q3")]
    assert q3["actual"] == 1020 and q3["closer"] == "you" and not q3["widest"]  # scored rows can't be "widest"
    assert t["scored"] == 1 and t["you_closer"] == 1
    assert "widest gap" in variant_table.render(t)


def test_variant_table_reads_wide_bbg_export(pod):
    d = pod / "names" / "FAKECO"
    (d / "raw" / "2026-12-01").mkdir(parents=True, exist_ok=True)
    (d / "raw" / "2026-12-01" / "FAKECO_BBG_EE.csv").write_text("Metric,FY2027,FY2028\nRevenue $m,4000,5000\n")
    street, src = variant_table.load_consensus(d)
    assert street[("revenue", "FY2027")] == 4000 and src.endswith("FAKECO_BBG_EE.csv")


# ---------- base rates ----------

def test_base_rates_flags_rare_growth(pod):
    d = pod / "names" / "FAKECO"
    (d / "estimates.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2026,1000,FAKE\n"
                                     "revenue $m,FY2029,4000,FAKE\n")
    r = base_rates.check(d, pod)
    row = r["rows"][0]
    assert round(row["growth_pct"]) == 59 and row["verdict"] == "rare" and row["share_pct"] < 5
    assert "Base Rate Book" in r["source"]
    (d / "estimates.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2026,1000,FAKE\n"
                                     "revenue $m,FY2029,1100,FAKE\n")
    assert base_rates.check(d, pod)["rows"][0]["verdict"] == "common"


def test_base_rates_explains_what_is_missing(pod):
    d = pod / "names" / "FAKECO"
    (d / "estimates.csv").write_text("metric,period,value,reasoning\ngross margin,FY2027,36%,FAKE\n")
    assert base_rates.check(d, pod)["problems"]


# ---------- earnings playbook ----------

def test_playbook_scores_move_and_kill_trigger(pod):
    d = pod / "names" / "FAKECO"
    card = d / "earnings_cards" / "2026Q3.md"
    card.write_text("| Field | Value |\n|---|---|\n| Ticker | FAKECO |\n| Quarter | 2026Q3 |\n| Print date | 2026-11-04 |\n"
                    "| Implied move | ±8% |\n| Kill trigger | gross margin < 40% |\n| If it beats | FAKE plan |\n"
                    "| If it misses | FAKE plan |\n")
    prices = pod / "data" / "prices" / "FAKECO.csv"
    prices.write_text("date,close\n2026-11-03,50\n2026-11-05,44\n")
    pb = earnings.playbook(card, as_of=D(2026, 11, 10))
    assert pb["implied"] == 8 and round(pb["move"]) == -12 and pb["vs_implied"].startswith("bigger")
    assert pb["trigger_fired"] is True and pb["trigger_actual"] == 38.4
    assert "Kill trigger" in earnings.render_playbook(pb)
    before = earnings.playbook(card, as_of=D(2026, 11, 1))
    assert before["move"] is None and before["trigger_fired"] is None


def test_parse_trigger():
    assert earnings.parse_trigger("gross margin < 35%") == ("gross margin", "<", 35.0)
    assert earnings.parse_trigger("margin goes down") is None


# ---------- decision journal ----------

def test_journal_needs_three_reasons_and_appends(pod):
    d = pod / "names" / "FAKECO"
    with pytest.raises(ValueError):
        journal.add(d, "FAKE long", 60, "why", "calm", ["a", "b"])
    with pytest.raises(ValueError):
        journal.add(d, "FAKE long", 160, "why", "calm", ["a", "b", "c"])
    journal.add(d, "FAKE long", 60, "FAKE why\n# not a heading", "calm", ["r1", "r2", "r3"], call_id="F09",
                when=dt.datetime(2026, 12, 1, 9, 0))
    journal.add(d, "FAKE add", 65, "FAKE", "excited", ["s1", "s2", "s3"], when=dt.datetime(2026, 12, 2, 9, 0))
    es = journal.entries(d)
    assert len(es) == 2 and es[0]["premortem"] == ["r1", "r2", "r3"] and journal.has_premortem(d)
    text = journal.path(d).read_text()
    assert text.count("\n## ") == 2  # the user's "#" can't start a new entry


def test_step8_waits_for_journal(pod):
    t = "FAKECO"
    with open(pod / "calls" / "call_log.csv", "a") as f:
        f.write("F09,FAKECO,Open,long,directional,2026-12-01,60,3,2027-02-25,FAKE,,,,FAKE\n")
    s8 = next(s for s in pod_steps.walk(pod / "names" / t, pod, D(2026, 12, 5)) if s.num == 8)
    assert s8.state == "you" and "pre-mortem" in s8.todo
    journal.add(pod / "names" / t, "FAKE long", 60, "FAKE", "calm", ["r1", "r2", "r3"], call_id="F09")
    s8 = next(s for s in pod_steps.walk(pod / "names" / t, pod, D(2026, 12, 5)) if s.num == 8)
    assert s8.state == "done"


def test_a8_reads_the_journal():
    import agent_inputs
    assert "notes/journal.md" in str(agent_inputs.SPECS["A8"].reads)


# ---------- calibration drills ----------

def test_drills_price_questions_answer_and_score(pod):
    write_prices(pod, "FAKECO", D(2026, 6, 1), [100 + i for i in range(120)])
    today = D(2026, 12, 5)
    qs = drills.price_questions(pod, today)
    assert qs and all(q["outcome"] in (0, 1) for q in qs)
    q = next(x for x in qs if x["id"].startswith("px-up-"))
    assert q["outcome"] == 1  # prices only go up in this FAKE series
    r = drills.answer(pod, q["id"], 90, today)
    assert round(r["brier"], 2) == 0.01
    with pytest.raises(ValueError):
        drills.answer(pod, q["id"], 50, today)
    assert drills.score(pod)["n"] == 1


def test_drills_stop_after_daily_limit(pod):
    write_prices(pod, "FAKECO", D(2026, 6, 1), [100 + (i % 7) for i in range(120)])
    today = D(2026, 12, 5)
    for _ in range(drills.PER_DAY):
        q = drills.next_question(pod, today)
        drills.answer(pod, q["id"], 50, today)
    assert drills.next_question(pod, today) is None
    assert drills.next_question(pod, today + dt.timedelta(days=1)) is not None


def test_polymarket_parser_keeps_only_clean_yes_no():
    data = [{"slug": "fake-yes", "question": "FAKE will it happen?", "outcomes": '["Yes","No"]',
             "outcomePrices": '["1","0"]', "endDate": "2026-11-30T00:00:00Z"},
            {"slug": "fake-open", "question": "FAKE undecided?", "outcomes": '["Yes","No"]', "outcomePrices": '["0.5","0.5"]'},
            {"slug": "fake-multi", "question": "FAKE who?", "outcomes": '["A","B","C"]', "outcomePrices": '["1","0","0"]'}]
    qs = drills.polymarket_resolved(fetch=lambda url: json.dumps(data))
    assert [q["id"] for q in qs] == ["pm-fake-yes"] and qs[0]["outcome"] == 1


# ---------- book risk ----------

def test_book_risk_themes_correlation_beta(pod):
    pos = pod / "data" / "positions"
    pos.mkdir(parents=True)
    pos.joinpath("2026-12-01.csv").write_text("ticker,side,pct_of_book\nFAKECO,long,20\nFAKEMART,long,15\nFAKEX,short,5\n")
    with open(pod / "watchlist.csv", "a") as f:
        f.write("FAKEX,FakeX (FAKE),FakeX,FAKE compute,yes,\n")
    start = D(2026, 9, 1)
    mkt = [100 * (1.01 if i % 2 else 0.99) ** (i % 5) for i in range(80)]
    write_prices(pod, "SPY", start, mkt)
    write_prices(pod, "FAKECO", start, [m * 2 for m in mkt])
    write_prices(pod, "FAKEMART", start, [m * 3 for m in mkt])
    r = book_risk.analyse(pod, D(2026, 12, 5))
    assert r["gross"] == 40 and r["net"] == 30 and r["source"].startswith("Alpaca copy")
    assert {t["theme"] for t in r["themes"]} == {"FAKE compute", "FAKE retail"}
    assert r["missing_prices"] == ["FAKEX"]
    assert round(r["book_beta"], 2) == 0.35  # 0.20*1 + 0.15*1
    assert any("move together" in f for f in r["flags"])
    html = portfolio.risk_html(pod, D(2026, 12, 5))
    assert "Book shape" in html and "move together" in html


def test_book_risk_theme_flag_and_no_holdings(pod):
    assert book_risk.analyse(pod, D(2026, 12, 5))["holdings"] == []
    assert portfolio.risk_html(pod, D(2026, 12, 5)) == ""
    pos = pod / "data" / "positions"
    pos.mkdir(parents=True)
    pos.joinpath("2026-12-01.csv").write_text("ticker,side,pct_of_book\nFAKECO,long,35\n")
    r = book_risk.analyse(pod, D(2026, 12, 5))
    assert any("one theme" in f for f in r["flags"])


# ---------- review: drift, what changed, weekly ----------

def test_drift_when_thesis_older_than_print(pod):
    d = pod / "names" / "FAKECO"
    th = d / "thesis.md"
    old = th.read_text()
    th.write_text(old + "\nLast reviewed: 2026-10-01\n")
    assert "before the latest print" in review.drift(d, D(2026, 12, 5))
    th.write_text(old + "\nLast reviewed: 2026-11-20\n")
    assert review.drift(d, D(2026, 12, 5)) is None


def test_changes_since_and_mark_seen(pod):
    d = pod / "names" / "FAKECO"
    t0 = dt.datetime(2026, 12, 5, 9, 0)
    review.mark_seen(pod, "FAKECO", now=t0)
    review.mark_seen(pod, "FAKECO", now=t0 + dt.timedelta(minutes=10))  # same visit
    assert review.last_seen(pod, "FAKECO") is None
    review.mark_seen(pod, "FAKECO", now=t0 + dt.timedelta(hours=2))  # a new visit
    assert review.last_seen(pod, "FAKECO") == t0 + dt.timedelta(minutes=10)
    since = dt.datetime.now() - dt.timedelta(seconds=5)
    old = time.time() - 3600
    for p in d.rglob("*"):
        os.utime(p, (old, old))
    (d / "agents" / "credibility_card.md").write_text("FAKE\n")
    ch = review.changes_since(d, pod, since)
    assert ch == ["1 new or updated draft from the research helpers"]
    (d / "report").mkdir(exist_ok=True)
    (d / "report" / "log.jsonl").write_text("{}\n")       # app bookkeeping: never listed
    (d / "report" / "state.json").write_text("{}")
    ch = review.changes_since(d, pod, since)
    assert not any("log.jsonl" in x or "state.json" in x or "/" in x for x in ch), ch


def test_weekly_review_builds_and_saves(pod):
    p = review.save_weekly(pod, D(2026, 12, 6))
    text = p.read_text()
    assert p.name == "2026-12-06.md" and text.startswith("# Weekly review")
    assert "buy" not in text.lower().replace("buyback", "")
    g = dashboard.gather(pod, D(2026, 12, 6))
    assert "Weekly review" in pod_app.weekly_card(g)


# ---------- app endpoints ----------

@pytest.fixture
def server(pod):
    srv = pod_app.make_server(pod, 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield pod, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"X-Pod": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_app_journal_drill_seen_weekly(server):
    pod, base = server
    bad = post(base, "/api/journal", {"ticker": "FAKECO", "decision": "FAKE", "confidence": "60", "premortem": ["a", ""]})
    assert not bad["ok"] and "three reasons" in bad["message"]
    assert not post(base, "/api/journal", {"ticker": "../x", "decision": "FAKE"})["ok"]
    ok = post(base, "/api/journal", {"ticker": "FAKECO", "decision": "FAKE long", "confidence": "60%", "why": "FAKE",
                                     "mood": "calm", "premortem": ["r1", "r2", "r3"]})
    assert ok["ok"] and journal.has_premortem(pod / "names" / "FAKECO")

    write_prices(pod, "FAKECO", dt.date.today() - dt.timedelta(days=150), [100 + i for i in range(120)])
    q = drills.next_question(pod)
    r = post(base, "/api/drill", {"id": q["id"], "pct": "70"})
    assert r["ok"] and r["message"].startswith("Answer:") and "Brier" in r["message"]
    assert not post(base, "/api/drill", {"id": q["id"], "pct": "70"})["ok"]
    assert not post(base, "/api/drill", {"id": "nope", "pct": "abc"})["ok"]

    assert post(base, "/api/seen", {"ticker": "FAKECO"})["ok"]
    assert not post(base, "/api/seen", {"ticker": "NOPE"})["ok"]
    assert "FAKECO" in review.load_state(pod)["seen"]
    w = post(base, "/api/weekly", {})
    assert w["ok"] and list((pod / "desk" / "weekly").glob("*.md"))


def test_today_page_shows_new_cards_and_no_trade_words(server):
    pod, base = server
    write_prices(pod, "FAKECO", dt.date.today() - dt.timedelta(days=150), [100 + i for i in range(120)])
    html = urllib.request.urlopen(base + "/api/main").read().decode()
    assert "calibration drill" in html and "Weekly review" in html and "journal-FAKECO" in html
    low = html.lower()
    for bad in ("place order", "buy now", "sell now", "submit order"):
        assert bad not in low


def test_needs_you_groups_names_on_the_same_step():
    S = pod_steps.Step
    yours = [(t, S(2, "you", "no first read", todo=f"Write and date names/{t}/notes/first_read.md")) for t in ("FAKEA", "FAKEB")]
    yours.append(("FAKEC", S(7, "you", "memo fails", todo="Fix the memo")))
    groups = pod_app.group_steps(yours)
    assert [len(g) for g in groups] == [2, 1]
