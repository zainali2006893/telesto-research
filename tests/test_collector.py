"""Collector tests. No network: every reply is FAKE and served by a stand-in function."""
import datetime as dt
import json
import shutil

import pytest

import collector
import filer
from conftest import POD

TODAY = dt.date(2026, 12, 5)


@pytest.fixture
def pod(tmp_path):
    shutil.copy(POD / "examples" / "watchlist_FAKE.csv", tmp_path / "watchlist.csv")
    (tmp_path / "names" / "FAKECO" / "raw").mkdir(parents=True)
    return tmp_path


def fake_sec(calls):
    def get(url, headers):
        calls.append((url, headers))
        assert "@" in headers["User-Agent"]
        if url.endswith("company_tickers.json"):
            return json.dumps({"0": {"cik_str": 9999999, "ticker": "FAKECO", "title": "FakeCo Inc."}}).encode()
        if "submissions" in url:
            assert "CIK0009999999.json" in url
            return json.dumps({"filings": {"recent": {
                "accessionNumber": ["0009999999-26-000003", "0009999999-26-000002", "0009999999-25-000001"],
                "form": ["10-Q", "DEFA14A", "10-K"],
                "filingDate": ["2026-11-04", "2026-11-01", "2025-03-01"],
                "reportDate": ["2026-09-30", "", "2024-12-31"],
                "primaryDocument": ["fakeco-10q.htm", "proxy.htm", "fakeco-10k.htm"]}}}).encode()
        assert "/Archives/edgar/data/9999999/000999999926000003/fakeco-10q.htm" in url
        return b"<html>FAKE FORM 10-Q FakeCo Inc.</html>"
    return get


def test_sec_saves_new_wanted_filings_once(pod):
    cfg = {**collector.DEFAULTS, "sec_user_agent": "Fake Tester fake.tester@fakemail.test"}
    calls = []
    saved = collector.sec_filings(pod, cfg, get=fake_sec(calls), days=120, today=TODAY, pause=0)
    assert len(saved) == 1  # proxy form not wanted; 10-K too old
    assert saved[0].startswith("FAKECO SEC 10-Q period 2026-09-30")
    # second run: already seen, nothing new
    assert collector.sec_filings(pod, cfg, get=fake_sec([]), days=120, today=TODAY, pause=0) == []
    # and the Filer understands the name
    filed, rejected = filer.file_inbox(pod, TODAY)
    assert not rejected
    assert filed[0][2].source == "SEC" and filed[0][2].type == "10Q" and filed[0][2].period == "2026-09-30"


def test_sec_needs_contact(pod):
    with pytest.raises(SystemExit):
        collector.sec_filings(pod, dict(collector.DEFAULTS), get=fake_sec([]), pause=0)


def test_fred(pod):
    def get(url, headers):
        return b"observation_date,DGS10\n2026-12-01,4.10\n2026-12-02,.\n2026-12-03,4.05\n"
    counts = collector.fred_series(pod, {**collector.DEFAULTS, "fred_series": ["DGS10"]}, get=get, key="")
    assert counts == {"DGS10": 2}
    assert (pod / "data" / "macro" / "DGS10.csv").read_text().splitlines()[1] == "2026-12-01,4.10"


def test_alpaca_prices_paging_and_merge(pod):
    pages = [
        {"bars": {"FAKEB": [{"t": "2026-12-01T05:00:00Z", "c": 10.5}]}, "next_page_token": "p2"},
        {"bars": {"FAKECO": [{"t": "2026-12-01T05:00:00Z", "c": 40.0}, {"t": "2026-12-02T05:00:00Z", "c": 41.0}]},
         "next_page_token": None},
    ]
    seen = []

    def get(url, headers):
        assert url.startswith("https://data.alpaca.markets/v2/stocks/bars?")  # data service only
        assert headers["APCA-API-KEY-ID"] == "FAKEKEY"
        seen.append(url)
        return json.dumps(pages[len(seen) - 1]).encode()

    (pod / "data" / "prices").mkdir(parents=True)
    (pod / "data" / "prices" / "FAKECO.csv").write_text("date,close\n2026-11-30,39.0\n")
    cfg = {**collector.DEFAULTS, "benchmarks": []}
    counts = collector.alpaca_prices(pod, cfg, get=get, env={"ALPACA_API_KEY_ID": "FAKEKEY",
                                                             "ALPACA_API_SECRET_KEY": "FAKESECRET"})
    assert counts["FAKECO"] == 2 and "page_token=p2" in seen[1]
    lines = (pod / "data" / "prices" / "FAKECO.csv").read_text().splitlines()
    assert lines == ["date,close", "2026-11-30,39.0", "2026-12-01,40.0", "2026-12-02,41.0"]


def test_no_trading_code_anywhere():
    """House rule: nothing in tools/ may touch order or trading endpoints."""
    for p in (POD / "tools").glob("*.py"):
        text = p.read_text().lower()
        for bad in ("/v2/orders", "paper-api.alpaca", "api.alpaca.markets/v2/orders", "submit_order", "place_order"):
            if p.name == "positions.py" and bad == "paper-api.alpaca":
                continue  # the read-only positions import needs the account host; tests/test_positions.py holds it to GET-only
            assert bad not in text, f"{p.name} contains {bad}"
