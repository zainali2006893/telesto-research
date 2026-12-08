"""Leading-indicator panel on theme pages and the two new free trackers (Korea chip exports, DRAM spot). FAKE data only."""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import themes  # noqa: E402
import trackers  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "trackers"
TODAY = dt.date(2026, 12, 8)


def test_korea_trade_sums_countries_and_dates_on_the_15th():
    calls = []

    def fetch(url, headers, body=None):
        calls.append(url)
        return (FIX / "kr_trade.xml").read_bytes()
    rows, raw = trackers.t_korea_trade({"items": [{"hs": "8542", "name": "chips", "countries": ["CN", "TW"], "tickers": ["FAKECO"]}]},
                                       fetch, TODAY, {"DATA_GO_KR_KEY": "FAKE"})
    assert len(calls) == 4                                  # 2 countries x 2 one-year windows
    assert "hsSgn=8542" in calls[0] and "cntyCd=CN" in calls[0]
    by = {r["series"] + "@" + r["date"]: r for r in rows}
    # each country call returns the same FAKE file twice -> 1500 x 2 countries x 2 windows
    assert float(by["kr_exports:chips@2026-11-15"]["value"]) == 6000
    assert float(by["kr_exports:chips:yoy_pct@2026-11-15"]["value"]) == 50.0
    assert not any("99999" in r["value"] for r in rows)    # the totals row has no month and is skipped


def test_korea_trade_needs_a_key():
    with pytest.raises(ValueError):
        trackers.t_korea_trade({"items": [{"hs": "8542"}]}, lambda *a: b"", TODAY, {})


def test_dram_spot_reads_session_average():
    rows, raw = trackers.t_dram_spot({"items": [{"match": "DDR5 16Gb", "key": "ddr5_16gb"}, {"match": "DDR4 16Gb", "key": "ddr4"}]},
                                     lambda *a: (FIX / "dram_spot.html").read_bytes(), TODAY, {})
    by = {r["series"]: r for r in rows}
    assert float(by["dram:ddr5_16gb"]["value"]) == 25.5 and by["dram:ddr5_16gb"]["date"] == "2026-12-08"
    assert float(by["dram:ddr4"]["value"]) == 8.1


def test_dram_spot_fails_loudly_when_nothing_matches():
    with pytest.raises(ValueError):
        trackers.t_dram_spot({"items": [{"match": "HBM9"}]}, lambda *a: (FIX / "dram_spot.html").read_bytes(), TODAY, {})


THEME = """# Fast inference is underpriced (FAKE)
Question: ?
Tickers: FAKECO

## Indicators
- kr_exports:chips:yoy_pct | up | memory demand shows here first
- dram:ddr5_16gb | down | FAKE: a short leg wants falling prices
- macro:FAKESERIES | up | rates
- not a line
- gpu:h100 | sideways | bad direction is ignored

## Notes
mine
"""


def test_parse_indicators():
    inds = themes.parse(THEME)["indicators"]
    assert [i["series"] for i in inds] == ["kr_exports:chips:yoy_pct", "dram:ddr5_16gb", "macro:fakeseries"]
    assert inds[1]["needs"] == "down" and "short leg" in inds[1]["why"]


def test_reading_direction_and_lateness():
    ind = {"series": "kr_exports:chips:yoy_pct", "needs": "up", "why": ""}
    pts = [(dt.date(2026, 9, 15), 10.0, "pct", "", "FAKE"), (dt.date(2026, 10, 15), 14.0, "pct", "", "FAKE")]
    r = themes.reading(ind, pts, TODAY)
    assert r["status"] == "your way" and r["change"] == 4.0 and r["unit_pts"]
    assert r["late"]                                       # 54 days since the last print, monthly series
    assert r["next"] == dt.date(2026, 12, 15)
    r = themes.reading({**ind, "needs": "down"}, pts, dt.date(2026, 10, 20))
    assert r["status"] == "against you" and not r["late"]
    assert themes.reading(ind, [], TODAY)["status"] == "no data"


def test_next_due_rolls_to_next_month_and_skips_weekends():
    assert themes.next_due("twrev:2330:yoy_pct", dt.date(2026, 12, 11)) == dt.date(2027, 1, 10)
    assert themes.next_due("dram:x", dt.date(2026, 12, 11)) == dt.date(2026, 12, 14)   # Friday -> Monday


def test_panel_on_theme_page(tmp_path):
    pod = tmp_path / "pod"
    (pod / "desk" / "themes").mkdir(parents=True)
    (pod / "desk" / "themes" / "fake.md").write_text(THEME)
    (pod / "data" / "trackers").mkdir(parents=True)
    (pod / "data" / "trackers" / "dram_spot.csv").write_text(
        "date,series,value,unit,tickers,source\n2026-12-05,dram:ddr5_16gb,30,usd,,FAKE page\n"
        "2026-12-08,dram:ddr5_16gb,27,usd,,FAKE page\n")
    (pod / "data" / "macro").mkdir(parents=True)
    (pod / "data" / "macro" / "FAKESERIES.csv").write_text("date,value\n2026-11-01,1.0\n2026-12-01,0.5\n")
    page = themes.render(pod, TODAY)
    assert "Leading indicators" in page
    assert "1 of 3 moving your way, 1 against you" in page      # DRAM fell (short wants down), FRED fell (wants up)
    assert "DRAM spot price, ddr5 16gb" in page and "Korea exports, chips, vs a year ago" in page
    assert "title='FAKE page'" in page


def test_starter_has_indicator_section(tmp_path):
    themes.add_starter(tmp_path)
    assert "## Indicators" in (tmp_path / "desk" / "themes" / "theme_1.md").read_text()
