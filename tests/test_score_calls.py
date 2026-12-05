"""Scorer tests, on FAKE call logs only."""
import datetime as dt
import shutil

import pytest

import score_calls as sc
from conftest import EXAMPLE


def test_brier_values():
    assert sc.brier(70, 1) == pytest.approx(0.09)
    assert sc.brier(70, 0) == pytest.approx(0.49)
    assert sc.brier(50, 1) == pytest.approx(0.25)


def test_fake_log_summary():
    res = sc.score(sc.load(EXAMPLE / "call_log_FAKE.csv"), today=dt.date(2026, 12, 5))
    o = res["overall"]
    assert o["n"] == 5
    assert o["brier"] == pytest.approx((0.09 + 0.36 + 0.04 + 0.81 + 0.2025) / 5)
    assert o["hit_rate"] == pytest.approx(60)
    assert len(res["open"]) == 1 and not res["problems"]
    assert res["by"]["direction"]["short"]["hit_rate"] == 0


def test_overdue_and_bad_rows():
    rows = [
        {"call_id": "X1", "ticker": "FAKE", "open_date": "2026-01-01", "confidence_pct": "60", "horizon_months": "3", "outcome": ""},
        {"call_id": "X2", "ticker": "FAKE", "open_date": "2026-01-01", "confidence_pct": "abc", "outcome": "right"},
        {"call_id": "X3", "ticker": "FAKE", "open_date": "2026-01-01", "confidence_pct": "60", "outcome": "maybe"},
    ]
    res = sc.score(rows, today=dt.date(2026, 12, 5))
    assert len(res["overdue"]) == 1 and len(res["problems"]) == 2


def test_write_back_only_fills_brier(tmp_path):
    log = tmp_path / "log.csv"
    shutil.copy(EXAMPLE / "call_log_FAKE.csv", log)
    before = sc.load(log)
    assert sc.main([str(log), "--write"]) == 0
    after = sc.load(log)
    assert (tmp_path / "log.csv.bak").exists()
    for b, a in zip(before, after):
        assert {k: v for k, v in b.items() if k != "brier"} == {k: v for k, v in a.items() if k != "brier"}
    assert after[0]["brier"] == "0.0900" and after[5]["brier"] == ""


def test_empty_log(tmp_path):
    log = tmp_path / "log.csv"
    shutil.copy(EXAMPLE.parent.parent / "templates" / "call_log.csv", log)
    assert "No closed calls yet" in sc.render(sc.score(sc.load(log)))
