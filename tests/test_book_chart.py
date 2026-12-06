"""The Book tab's 'am I beating the market?' chart (portfolio.vs_*). FAKE numbers only."""
import datetime as dt
import json

import portfolio

D0 = dt.date(2026, 6, 1)


def days(n):
    return [D0 + dt.timedelta(days=i) for i in range(n)]


def test_window_restarts_both_lines_at_zero():
    ds = days(100)
    book = [(d, i * 0.1) for i, d in enumerate(ds)]          # FAKE: +0.1% a day, simple
    spy = [(d, i * 0.2) for i, d in enumerate(ds)]
    pts = portfolio.vs_series(book, spy, 31)
    assert pts[0][1] == 0 and pts[0][2] == 0 and (pts[-1][0] - pts[0][0]).days <= 31
    full = portfolio.vs_series(book, spy, None)
    assert full[0][0] == D0 and round(full[-1][1], 6) == 9.9
    words, tone = portfolio.headline(full, "SPY", "all")
    assert words == "You're 9.9% behind SPY since start" and tone == "crit"


def test_benchmark_gaps_carry_the_last_close():
    ds = days(10)
    book = [(d, 0.0) for d in ds]
    spy = [(d, 1.0) for d in ds[::3]]                         # FAKE: only every third day
    assert len(portfolio.vs_series(book, spy, None)) == 10


def test_chart_has_toggles_shading_and_hover_data(tmp_path):
    ds = days(120)
    (tmp_path / "data" / "prices").mkdir(parents=True)
    for t, k in (("SPY", 1.0), ("QQQ", 1.3), ("SMH", 1.8)):
        (tmp_path / "data" / "prices" / f"{t}.csv").write_text(
            "date,close\n" + "".join(f"{d},{100 + k * i * 0.1:.2f}\n" for i, d in enumerate(ds)))
    book = [(d, i * 0.12 - (3 if 40 < i < 70 else 0)) for i, d in enumerate(ds)]
    html = portfolio.vs_chart_html(tmp_path, book)
    for want in ("vsPick('bench','QQQ')", "vsPick('rng','m1')", "Since start", "class=\"ahead\"", "class=\"behind\"",
                 "You&#x27;re", "Green: you're ahead"):
        assert want in html, want
    assert html.count("class='vspane'") == 9
    pts = json.loads(html.split("data-id='SPY_all' data-bn='SPY' data-pts='")[1].split("'")[0].replace("&quot;", '"'))
    assert pts[0][0] == "1 Jun 2026" and len(pts[0]) == 3
    assert "<text" in html and "Your book +" not in html          # no labels on the lines: the legend sits below
