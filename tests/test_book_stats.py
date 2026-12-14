"""Book stats (beta, exposure, Sharpe, worst fall, alpha vs SMH). FAKE data only, no network."""
import datetime as dt
import json
import math

import book_stats
import portfolio

D = dt.date(2026, 12, 14)


def _days(n, start=dt.date(2026, 9, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _write_prices(pod, t, days, closes):
    p = pod / "data" / "prices"
    p.mkdir(parents=True, exist_ok=True)
    (p / f"{t}.csv").write_text("date,close\n" + "".join(f"{d},{c}\n" for d, c in zip(days, closes)))


def fake_pod(tmp_path):
    """FAKE: SMH zig-zags, SPY moves half as much, FAKEL moves 2x SMH, FAKES moves 1x SMH (held short)."""
    pod = tmp_path / "pod"
    days = _days(70)
    moves = [0.02 if i % 2 else -0.015 for i in range(69)]
    def path(k):
        lv, out = 100.0, [100.0]
        for m in moves:
            lv *= 1 + k * m
            out.append(lv)
        return out
    _write_prices(pod, "SMH", days, path(1.0))
    _write_prices(pod, "SPY", days, path(0.5))
    _write_prices(pod, "FAKEL", days, path(2.0))
    _write_prices(pod, "FAKES", days, path(1.0))
    d = pod / "data" / "positions"
    d.mkdir(parents=True)
    (d / "2026-12-14.csv").write_text("date,ticker,side,qty,avg_entry_price,current_price,market_value,unrealized_pl_pct,pct_of_book,account\n"
                                      "2026-12-14,FAKEL,long,100,100,100,10000,0,10,paper\n"
                                      "2026-12-14,FAKES,short,-50,100,100,-5000,0,5,paper\n")
    (d / "account.json").write_text(json.dumps({"date": "2026-12-14", "equity": 100000, "last_equity": 100000}))
    # FAKE history: book = 0.3 x SMH + 0.001 a day, stamped ONE DAY LATE like Alpaca sometimes does
    smh = path(1.0)
    eq, rows = 100000.0, [(days[0] + dt.timedelta(days=1), 100000.0, 0.0)]
    for i in range(1, 70):
        r = 0.3 * (smh[i] / smh[i - 1] - 1) + 0.001
        pl = eq * r
        eq += pl
        rows.append((days[i] + dt.timedelta(days=1), eq, pl))
    (d / "history.csv").write_text("date,equity,profit_loss\n" + "".join(f"{a},{b},{c}\n" for a, b, c in rows))
    return pod


def test_exposure_dollars_and_betas(tmp_path):
    ex = book_stats.exposure(fake_pod(tmp_path), D)
    assert ex["long"] == 10000 and ex["short"] == 5000 and ex["gross"] == 15000 and ex["net"] == 5000
    rows = {r["ticker"]: r for r in ex["rows"]}
    assert abs(rows["FAKEL"]["SMH"] - 2.0) < 0.05 and abs(rows["FAKES"]["SMH"] - 1.0) < 0.02
    # beta-weighted: 10,000 x 2 - 5,000 x 1 = +15,000 of SMH -> +0.15 on a 100,000 account
    assert abs(ex["net_SMH"] - 15000) < 400 and abs(ex["beta_SMH"] - 0.15) < 0.005
    assert abs(ex["gross_SMH"] - 25000) < 600


def test_history_dates_shifted_back_onto_trading_days(tmp_path):
    pod = fake_pod(tmp_path)
    hist = portfolio.history(pod)
    assert all(d.weekday() < 5 for d, _, _ in hist)


def test_alpha_and_beta_recovered(tmp_path):
    pf = book_stats.performance(fake_pod(tmp_path), D)
    assert pf["days"] == 69 and pf["smh_days"] == 69
    assert abs(pf["beta_smh_hist"] - 0.3) < 1e-6
    assert abs(pf["alpha_pts"] - 0.001 * 252 * 100) < 1e-6
    assert pf["sharpe"] is not None and pf["running"]


def test_maths_on_tiny_series():
    assert book_stats.max_drawdown([0.1, -0.5, 0.2]) == -50.0
    assert book_stats.sharpe([0.01] * 5, 4.0) is None          # too few days
    assert book_stats.fit([1.0, 2.0], [1.0, 2.0]) is None
    rows = [(dt.date(2026, 12, 12), 1, 0), (dt.date(2026, 12, 9), 1, 0)]   # Saturday + Wednesday, no calendar: a Saturday means stamped late
    assert [d for d, _, _ in book_stats.align_dates(rows, set())] == [dt.date(2026, 12, 11), dt.date(2026, 12, 8)]
    assert math.isclose(book_stats.compound([0.1, 0.1]), 21.0)


def test_section_shows_goals_and_reasoning(tmp_path):
    pod = fake_pod(tmp_path)
    (pod / "pod_config.json").write_text(json.dumps({"book_goals": {"sharpe": 2}}))
    page = book_stats.html_section(pod, D)
    assert "Risk and goals" in page and "Alpha vs SMH" in page and "Goal above 2.0" in page
    assert "Weakest link" in page and "<form" not in page and "<button" not in page
    assert "SMH-equivalent" in page


def test_empty_pod_is_quiet(tmp_path):
    assert book_stats.html_section(tmp_path, D) == ""
