"""Alpaca as the market data source: keys file, read-only requests, prices, latest quotes, implied moves.
FAKE responses only: no test touches the network."""
import csv
import datetime as dt
import io
import json
import os
import stat
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

import agent_runner
import alpaca_keys
import earnings
import market
import pod_app

ROOT = Path(__file__).resolve().parent.parent
KEYS = {"ALPACA_API_KEY_ID": "FAKEKEY", "ALPACA_API_SECRET_KEY": "FAKESECRET", "ALPACA_ACCOUNT": "paper"}
NOW = dt.datetime(2026, 12, 7, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def pod(tmp_path):
    p = tmp_path / "pod"
    (p / "names" / "FAKEA" / "earnings_cards").mkdir(parents=True)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKEA,FakeA (FAKE),,,yes,\n")
    (p / ".gitignore").write_text("/names/*\n.env\n")
    return p


def url_parts(url):
    u = urllib.parse.urlparse(url)
    return u.netloc, u.path, dict(urllib.parse.parse_qsl(u.query))


# ---------- keys ----------

def test_keys_saved_private_and_env_wins(pod):
    p = alpaca_keys.save(pod, "FAKEKEY", "FAKESECRET", "live")
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    k = alpaca_keys.load(pod, env={})
    assert k["ALPACA_API_KEY_ID"] == "FAKEKEY" and k["ALPACA_ACCOUNT"] == "live" and alpaca_keys.have(k)
    k2 = alpaca_keys.load(pod, env={"ALPACA_API_KEY_ID": "FAKEOTHER"})
    assert k2["ALPACA_API_KEY_ID"] == "FAKEOTHER"
    alpaca_keys.save(pod, "FAKEKEY2", "FAKESECRET2")
    assert p.read_text().count("ALPACA_API_KEY_ID=") == 1


def test_bad_keys_and_unsafe_folder_refused(pod):
    with pytest.raises(ValueError):
        alpaca_keys.save(pod, "FAKE KEY", "x")
    with pytest.raises(ValueError):
        alpaca_keys.save(pod, "FAKEKEY", "FAKESECRET", "margin")
    (pod / ".gitignore").write_text("/names/*\n")
    said = []
    assert alpaca_keys.setup(pod, ask=lambda q: "FAKEKEY", ask_secret=lambda q: "FAKESECRET", out=said.append) == 1
    assert not (pod / ".env").exists() and "gitignore" in said[-1]


def test_setup_asks_and_saves(pod):
    answers = iter(["FAKEKEY", ""])
    assert alpaca_keys.setup(pod, ask=lambda q: next(answers), ask_secret=lambda q: "FAKESECRET", out=lambda m: None) == 0
    assert alpaca_keys.load(pod, env={})["ALPACA_ACCOUNT"] == "paper"


def test_repo_ignores_key_file_and_agents_cant_read_it():
    assert alpaca_keys.gitignored(ROOT)
    rules = agent_runner.disallowed("A2", "FAKEA")
    assert "Read(./.env)" in rules and "Edit(./.env)" in rules and "Read(./data/positions/**)" in rules


# ---------- read-only door ----------

def test_only_read_paths_allowed():
    calls = []
    for bad in ("/v2/orders", "/v2/account", "/v2/positions/FAKEA", "/v2/stocks/bars/../../orders"):
        with pytest.raises(ValueError):
            market.get_json(bad, {}, KEYS, get=lambda u, h: calls.append(u) or b"{}")
    assert calls == []


# ---------- prices ----------

def bars_reply(rows, token=None):
    return json.dumps({"bars": rows, "next_page_token": token}).encode()


def test_first_fetch_uses_sip_history_then_merges(pod):
    seen = []

    def get(url, headers):
        host, path, q = url_parts(url)
        seen.append((host, path, q))
        assert headers["APCA-API-KEY-ID"] == "FAKEKEY"
        return bars_reply({"FAKEA": [{"t": "2026-12-03T05:00:00Z", "c": 10.5}, {"t": "2026-12-04T05:00:00Z", "c": 11}]})
    counts = market.fetch_bars(pod, ["FAKEA", "SPY"], KEYS, get, NOW)
    host, path, q = seen[0]
    assert host == "data.alpaca.markets" and path == "/v2/stocks/bars" and q["feed"] == "sip"
    assert q["start"] == (NOW.date() - dt.timedelta(days=market.HISTORY_DAYS)).isoformat() and q["end"].endswith("Z")
    assert counts["FAKEA"] == 2 and not (pod / "data" / "prices" / "SPY.csv").exists()
    assert (pod / "data" / "prices" / "FAKEA.csv").read_text().splitlines()[-1] == "2026-12-04,11"


def test_falls_back_to_iex_and_fetches_only_missing_days(pod):
    p = pod / "data" / "prices"
    p.mkdir(parents=True)
    (p / "FAKEA.csv").write_text("date,close\n2026-11-30,9\n2026-12-01,10\n")
    feeds = []

    def get(url, headers):
        _, _, q = url_parts(url)
        feeds.append(q["feed"])
        if q["feed"] == "sip":
            raise urllib.error.HTTPError(url, 403, "FAKE: subscription does not permit", {}, io.BytesIO(b""))
        assert q["start"] == "2026-11-24"   # last date minus the overlap
        return bars_reply({"FAKEA": [{"t": "2026-12-02T05:00:00Z", "c": 12}]})
    market.fetch_bars(pod, ["FAKEA"], KEYS, get, NOW)
    assert feeds == ["sip", "iex"]
    assert (p / "FAKEA.csv").read_text().splitlines() == ["date,close", "2026-11-30,9", "2026-12-01,10", "2026-12-02,12"]


def test_latest_prices_saved_and_today_row_written(pod):
    p = pod / "data" / "prices"
    p.mkdir(parents=True)
    (p / "FAKEA.csv").write_text("date,close\n2026-12-04,11\n")

    def get(url, headers):
        _, path, q = url_parts(url)
        assert path == "/v2/stocks/snapshots" and q["feed"] == "iex"
        return json.dumps({"FAKEA": {"latestTrade": {"p": 12.25, "t": "2026-12-07T14:59:00Z"},
                                     "dailyBar": {"c": 12.2, "t": "2026-12-07T05:00:00Z"},
                                     "prevDailyBar": {"c": 11, "t": "2026-12-04T05:00:00Z"}}}).encode()
    out = market.fetch_latest(pod, ["FAKEA"], KEYS, get, NOW)
    assert out["FAKEA"]["price"] == 12.25 and market.latest(pod)["prices"]["FAKEA"]["prev_close"] == 11
    assert (p / "FAKEA.csv").read_text().splitlines()[-1] == "2026-12-07,12.25"


# ---------- implied move ----------

def occ(t, d, cp, k):
    return f"{t}{d:%y%m%d}{cp}{int(k * 1000):08d}"


def test_implied_move_uses_first_expiry_after_print_and_atm_straddle():
    pd_ = dt.date(2026, 12, 10)
    e1, e2 = dt.date(2026, 12, 11), dt.date(2026, 12, 18)
    snaps = {occ("FAKEA", e1, "C", 100): {"latestQuote": {"bp": 4.8, "ap": 5.2}},
             occ("FAKEA", e1, "P", 100): {"latestQuote": {"bp": 4.9, "ap": 5.1}},
             occ("FAKEA", e1, "C", 110): {"latestQuote": {"bp": 1.0, "ap": 1.2}},
             occ("FAKEA", e1, "P", 110): {"latestQuote": {"bp": 9.0, "ap": 9.4}},
             occ("FAKEA", e2, "C", 100): {"latestQuote": {"bp": 7.0, "ap": 7.4}},
             occ("FAKEA", e2, "P", 100): {"latestQuote": {"bp": 7.0, "ap": 7.4}}}

    def get(url, headers):
        _, path, q = url_parts(url)
        assert path == "/v1beta1/options/snapshots/FAKEA" and q["feed"] == "indicative"
        assert q["expiration_date_gte"] == "2026-12-11"
        return json.dumps({"snapshots": snaps}).encode()
    r = market.implied_move("FAKEA", pd_, 101.0, KEYS, get)
    assert r["expiry"] == "2026-12-11" and r["strike"] == 100 and r["implied_move_pct"] == pytest.approx(9.9, abs=0.01)


def test_implied_move_none_without_quotes():
    assert market.implied_move("FAKEA", dt.date(2026, 12, 10), 100, KEYS, lambda u, h: b'{"snapshots": {}}') is None


def card(pod, print_date, implied=""):
    p = pod / "names" / "FAKEA" / "earnings_cards" / "2026Q4.md"
    p.write_text("| Field | Value |\n|---|---|\n| Ticker | FAKEA |\n| Quarter | 2026Q4 |\n"
                 f"| Print date | {print_date} |\n| Implied move | {implied} |\n")
    return p


def test_playbook_uses_saved_implied_move_but_yours_wins(pod):
    c = card(pod, "2026-12-10")
    assert market.upcoming_prints(pod, dt.date(2026, 12, 7)) == [("FAKEA", dt.date(2026, 12, 10))]
    market.save_move(pod, {"ticker": "FAKEA", "print_date": "2026-12-10", "expiry": "2026-12-11", "strike": 100,
                           "spot": 101, "straddle": 10, "implied_move_pct": 9.9, "feed": "indicative"}, NOW)
    pb = earnings.playbook(c, as_of=dt.date(2026, 12, 8))
    assert pb["implied"] == 9.9 and "indicative" in pb["implied_source"]
    assert earnings.playbook(c, as_of=dt.date(2026, 12, 6))["implied"] is None   # point in time
    c = card(pod, "2026-12-10", "±7%")
    pb = earnings.playbook(c, as_of=dt.date(2026, 12, 8))
    assert pb["implied"] == 7 and pb["implied_source"] == "your card"


# ---------- refresh ----------

def test_refresh_not_linked_says_how(pod, monkeypatch):
    for k in alpaca_keys.NAMES:
        monkeypatch.delenv(k, raising=False)
    r = market.refresh(pod, keys={"ALPACA_ACCOUNT": "paper"}, now=NOW)
    assert not r["linked"] and "setup alpaca" in r["problems"][0]
    assert "isn't linked" in pod_app.data_line(pod)


def test_full_refresh_with_fake_alpaca(pod):
    card(pod, "2026-12-10")
    e1 = dt.date(2026, 12, 11)

    def data_get(url, headers):
        host, path, q = url_parts(url)
        assert host == "data.alpaca.markets"
        if path == "/v2/stocks/bars":
            return bars_reply({s: [{"t": "2026-12-04T05:00:00Z", "c": 100}] for s in q["symbols"].split(",")})
        if path == "/v2/stocks/snapshots":
            return json.dumps({s: {"latestTrade": {"p": 100.0, "t": "2026-12-07T14:59:00Z"},
                                   "dailyBar": {"c": 100.0, "t": "2026-12-07T05:00:00Z"}}
                               for s in q["symbols"].split(",")}).encode()
        return json.dumps({"snapshots": {occ("FAKEA", e1, "C", 100): {"latestQuote": {"bp": 3.9, "ap": 4.1}},
                                         occ("FAKEA", e1, "P", 100): {"latestQuote": {"bp": 3.9, "ap": 4.1}}}}).encode()

    account_urls = []

    def account_get(url, headers):
        account_urls.append(url)
        if url.endswith("/v2/account"):
            return b'{"equity": "1000"}'
        if "/v2/account/portfolio/history" in url:
            return json.dumps({"timestamp": [1764910800, 1764997200], "equity": [990, 1000],
                               "profit_loss": [0, 10]}).encode()
        return json.dumps([{"symbol": "FAKEB", "side": "long", "qty": "1", "avg_entry_price": "50",
                            "current_price": "55", "market_value": "55", "unrealized_plpc": "0.1"}]).encode()
    r = market.refresh(pod, keys=KEYS, get=data_get, now=NOW, account_get=account_get)
    assert r["problems"] == [], r
    assert [u.split("/v2/")[1].split("?")[0] for u in account_urls] == ["account", "positions", "account/portfolio/history"]
    assert (pod / "data" / "positions" / "history.csv").read_text().count("\n") == 3
    syms = market.symbols(pod, NOW.date())
    assert {"FAKEA", "FAKEB", "SPY", "QQQ"} <= set(syms)      # holdings are priced too
    rows = list(csv.DictReader(open(pod / "data" / "options" / "implied_moves.csv")))
    assert rows[-1]["implied_move_pct"] == "8.0"
    alpaca_keys.save(pod, "FAKEKEY", "FAKESECRET")
    assert "Prices from Alpaca (IEX feed), updated" in pod_app.data_line(pod)


def test_refresh_button_needs_keys(pod, monkeypatch):
    import threading
    import urllib.request
    for k in alpaca_keys.NAMES:
        monkeypatch.delenv(k, raising=False)
    srv = pod_app.make_server(pod, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/refresh", data=b"{}", method="POST",
                                     headers={"X-Pod": "1", "Content-Type": "application/json"})
        r = json.loads(urllib.request.urlopen(req).read())
        assert not r["ok"] and "setup alpaca" in r["message"]
    finally:
        srv.shutdown()
