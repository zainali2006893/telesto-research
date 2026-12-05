"""Screener tests, on a FAKE export only."""
import datetime as dt
import json

import pytest

import screener
from conftest import POD

EX = POD / "examples" / "screen"


def rows():
    mapping = json.loads((EX / "pod_config_FAKE.json").read_text())["screen_columns"]
    return screener.screen(screener.load(EX / "screen_export_FAKE.csv", mapping), as_of=dt.date(2026, 12, 6))


def test_pct_rank():
    r = screener.pct_rank({"a": 1, "b": 2, "c": 3, "d": None})
    assert r == {"a": 0, "b": 50, "c": 100, "d": None}
    assert screener.pct_rank({"a": 1, "b": 2}, higher_is_better=False) == {"a": 100, "b": 0}


def test_ranking_and_tickers_cleaned():
    rs = rows()
    assert [r["ticker"] for r in rs][0] == "FAKEA" and rs[-1]["ticker"] == "FAKEB"
    a = rs[0]
    assert a["rank_valuation"] == 100 and a["val_z"] == pytest.approx(-2.0)
    assert a["momentum_12_1"] == pytest.approx((1.60 / 1.05 - 1) * 100)


def test_missing_values_are_skipped_not_zeroed():
    e = next(r for r in rows() if r["ticker"] == "FAKEE")
    assert e["n_signals"] == 2 and e["rank_valuation"] is None


def test_extremes_and_wording():
    text = screener.render(rows(), "fake.csv", dt.date(2026, 12, 6))
    assert "FAKEB: short interest 22% of float, 8.5 days to cover (crowded)" in text
    assert "FAKEB: consensus EPS moved -18% in 3 months" in text
    assert "FAKEA: net insider BUYING" in text
    assert "not a buy or sell list" in text


def test_momentum_from_prices_when_columns_missing(tmp_path):
    (tmp_path / "data" / "prices").mkdir(parents=True)
    (tmp_path / "data" / "prices" / "FAKEZ.csv").write_text(
        "date,close\n2025-11-01,10\n2026-11-01,15\n2026-12-05,30\n")
    m = screener.momentum_from_prices("FAKEZ", tmp_path, dt.date(2026, 12, 6))
    assert m == pytest.approx(50.0)  # 12 months to 1 month ago: 10 -> 15
