"""Fixes from the 2026-12-07/08 test drive. FAKE data only."""
import datetime as dt
from pathlib import Path

import calendar_page  # noqa: F401
import earnings_dates
import morning
import rules_sheet as rs
import thesis_lights


def test_backfilled_filings_are_background_not_news(tmp_path):
    d = tmp_path / "names" / "FAKECO" / "raw" / "2026-12-06"
    d.mkdir(parents=True)
    (d / "FAKECO_SEC_8K_2026-12-05__FAKE.htm").write_text("FAKE")
    (d / "FAKECO_SEC_10Q_2026-05-01__FAKE.htm").write_text("FAKE")
    (d / "FAKECO_SEC_10Q_2026-08-01__FAKE.htm").write_text("FAKE")
    files = morning.new_files(tmp_path, "FAKECO", dt.date(2026, 12, 7))
    news, old = morning.split_news(files)
    assert len(news) == 1 and len(old) == 2
    s = morning.files_sentence(files)
    assert s.startswith("1 new file") and "Two older filings" in s and "not news" in s
    only_old = morning.files_sentence(old)
    assert only_old.startswith("No new filings.")


def test_moves_after_midnight_are_named_by_their_day():
    utc = dt.timezone.utc
    # Tuesday 01:00 in London = Monday 20:00 New York: Monday's move, not "today"
    word, day = morning.move_when("2026-12-07T20:59:00Z", dt.date(2026, 12, 8), dt.datetime(2026, 12, 8, 1, 0, tzinfo=utc))
    assert word == "on Mon 7 Dec" and day == dt.date(2026, 12, 7)
    word, _ = morning.move_when("2026-12-07T17:00:00Z", dt.date(2026, 12, 7), dt.datetime(2026, 12, 7, 17, 30, tzinfo=utc))
    assert word == "today"


def test_rule_metric_names_match_metrics_with_units():
    vals = {"q3-26 revenue $bn": 1, "run-rate revenue annualised $bn": 2, "cash (30-sep-26) $bn": 3}
    assert rs.lookup(vals, "Q3-26 revenue") == 1
    assert rs.lookup(vals, "run-rate revenue") == 2
    assert rs.lookup(vals, "cash") == 3
    assert rs.lookup({"revenue a": 1, "revenue b": 2}, "revenue") is None   # two fits: no guess


def test_scorecard_includes_review_rules(tmp_path):
    n = tmp_path / "FAKECO"
    n.mkdir()
    (n / "rules_sheet.md").write_text(
        "## Rules\n\n| Type | Metric | Comparison | Value | Deadline |\n|---|---|---|---|---|\n"
        "| review | Q4 revenue | > | 21.8 | any time |\n| kill | GAAP operating income | > | 0 | any time |\n"
        "| kill | drawdown from entry | >= | 20% | any time |\n")
    (n / "metrics.csv").write_text("date,metric,value,source\n2026-11-01,Q4 revenue $bn,22,FAKE\n")
    lights = thesis_lights.score(n, tmp_path, dt.date(2026, 12, 1))
    assert [x["light"] for x in lights] == ["Review due", "No data"]


def test_earnings_dates_are_estimated_from_sec_history_and_labelled():
    recent = {"form": ["8-K", "8-K", "10-Q"], "filingDate": ["2025-12-10", "2026-03-10", "2026-03-11"],
              "items": ["2.02,9.01", "5.02", ""]}
    past = earnings_dates.from_submissions(recent)
    assert past == [dt.date(2025, 12, 10)]
    day, how = earnings_dates.estimate(past, dt.date(2026, 12, 1))
    assert day == dt.date(2026, 12, 9) and "not confirmed" in how
    day, how = earnings_dates.estimate([dt.date(2026, 11, 2)], dt.date(2026, 12, 1))
    assert day == dt.date(2027, 2, 1) and "13 weeks" in how


def test_alert_wording_is_information_not_an_order():
    src = (Path(__file__).resolve().parent.parent / "tools" / "monitor.py").read_text()
    assert "no exceptions" not in src and "You place the trade" not in src


def test_many_backfilled_filings_do_not_break_morning(tmp_path):
    d = tmp_path / "names" / "FAKECO" / "raw" / "2026-12-06"
    d.mkdir(parents=True)
    for i in range(14):
        (d / f"FAKECO_SEC_10Q_2025-0{1 + i % 9}-01__FAKE{i}.htm").write_text("FAKE")
    s = morning.files_sentence(morning.new_files(tmp_path, "FAKECO", dt.date(2026, 12, 7)))
    assert s.startswith("No new filings.") and "14 older filings" in s
