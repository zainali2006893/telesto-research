"""Portfolio page, held-names exception on Today, X accounts. FAKE data only, no network."""
import datetime as dt
import json
import shutil
from pathlib import Path

import pytest

import dashboard
import pod_app
import portfolio
import positions
import xlog

ROOT = Path(__file__).resolve().parent.parent
D = dt.date(2026, 12, 5)


@pytest.fixture
def pod(tmp_path):
    p = tmp_path / "pod"
    for sub in ("templates", "sectors"):
        shutil.copytree(ROOT / sub, p / sub)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKEA,FakeA (FAKE),,FAKE compute,yes,\n"
                                     "FAKEB,FakeB (FAKE),,FAKE compute,yes,\n")
    for t in ("FAKEA", "FAKEB"):
        d = p / "names" / t
        shutil.copytree(ROOT / "templates" / "name_folder", d)
        for f in d.rglob("*.md"):
            f.write_text(f.read_text().replace("TICKER", t))
    (p / "data" / "prices").mkdir(parents=True)
    (p / "desk").mkdir()
    return p


def fake_book(pod):
    d = pod / "data" / "positions"
    d.mkdir(parents=True, exist_ok=True)
    (d / "2026-12-05.csv").write_text("date,ticker,side,qty,avg_entry_price,current_price,market_value,unrealized_pl_pct,pct_of_book,account\n"
                                      "2026-12-05,FAKEA,long,10,100,90,900,-10,9,paper\n"
                                      "2026-12-05,FAKEB,long,5,50,60,300,20,3,paper\n")
    (d / "account.json").write_text(json.dumps({"date": "2026-12-05", "account": "paper", "equity": 10000,
                                                "last_equity": 9900, "cash": 8800}))
    # FAKE history: +100 P/L on day 2, then a 5,000 deposit on day 3 (P/L 0): return must ignore the deposit
    (d / "history.csv").write_text("date,equity,profit_loss\n2026-12-01,5000,0\n2026-12-02,5100,100\n"
                                   "2026-12-03,10100,0\n2026-12-04,9900,-200\n")
    for t, closes in (("SPY", [100, 101, 102, 103]), ("QQQ", [200, 198, 202, 204])):
        (pod / "data" / "prices" / f"{t}.csv").write_text(
            "date,close\n" + "".join(f"2026-12-0{i + 1},{c}\n" for i, c in enumerate(closes)))


def test_return_is_time_weighted(pod):
    fake_book(pod)
    g = portfolio.growth(portfolio.history(pod))
    assert [round(v, 2) for _, v in g] == [0.0, 2.0, 2.0, round((1.02 * (1 - 200 / 10100) - 1) * 100, 2)]


def test_summary_numbers(pod):
    fake_book(pod)
    s = portfolio.summary(pod, D)
    assert s["day_change"] == 100 and round(s["day_pct"], 2) == 1.01
    assert s["unrealised"] == -100 + 50 and s["invested_pct"] == 12
    assert [r["ticker"] for r in s["rows"]] == ["FAKEA", "FAKEB"] and s["rows"][0]["pl_pct"] == -10


def test_portfolio_page_has_chart_table_and_book_shape(pod):
    fake_book(pod)
    html = dashboard.render(dashboard.gather(pod, D))
    page = html.split('id="positions"')[1].split('<section')[0]
    assert "<h1>Portfolio</h1>" in page and "Your book" in page and "SPY" in page and "QQQ" in page
    assert "Book shape" in page and "-$100" in page and "Account value" in page
    assert ">Portfolio</a>" in html


def test_empty_portfolio_says_how(pod):
    assert "setup alpaca" in portfolio.render(pod, D)


def test_import_history_get_only(pod):
    seen = []

    def get(url, headers):
        seen.append(url)
        return json.dumps({"timestamp": [1764910800], "equity": [1000.0], "profit_loss": [0.0]}).encode()
    out = positions.import_history(pod, "paper", get=get, env={"ALPACA_API_KEY_ID": "FAKEKEY", "ALPACA_API_SECRET_KEY": "FAKES"})
    assert seen == ["https://paper-api.alpaca.markets/v2/account/portfolio/history?period=all&timeframe=1D"]
    assert out.read_text().splitlines()[1].startswith("2025-12-05,1000.0")


def test_held_names_skip_needs_you_by_default(pod):
    fake_book(pod)
    html = pod_app.page(pod, main_only=True)
    today = html.split('id="today"')[1].split('<section')[0]
    assert "left out of this list" in today and "Step 2" not in today and "EXIT LINE" not in today
    assert "book today" in today
    (pod / "pod_config.json").write_text('{"held_exception": false}')
    today = pod_app.page(pod, main_only=True).split('id="today"')[1].split('<section')[0]
    assert "Step 2" in today and "left out of this list" not in today


def test_x_accounts_list_and_log(pod):
    assert xlog.follow(pod, "@FakeAnalyst", "FAKE", today=D) and not xlog.follow(pod, "fakeanalyst")
    with pytest.raises(ValueError):
        xlog.follow(pod, "not a handle!")
    row = xlog.add(pod, "https://x.com/FakeAnalyst/status/123", "FAKE: capex up", "fakea fakeb", today=D)
    assert row["followed"] and row["tickers"] == "FAKEA,FAKEB"
    with pytest.raises(ValueError):
        xlog.add(pod, "https://x.com/FakeAnalyst/status/123", "again")
    with pytest.raises(ValueError):
        xlog.add(pod, "https://x.com/FakeAnalyst", "no status id")
    assert xlog.counts(pod)["fakeanalyst"] == (1, "2026-12-05")
    static = dashboard.render(dashboard.gather(pod, D))
    assert "@FakeAnalyst" in static and "https://" not in static          # static page: no outside links
    assert "https://x.com/FakeAnalyst" in pod_app.page(pod, main_only=True)  # the app links out


def test_repo_ships_the_x_list():
    handles = [a["handle"] for a in xlog.accounts(ROOT)]
    assert len(handles) == 31 and "SemiAnalysis_" in handles and len(set(h.lower() for h in handles)) == 31
