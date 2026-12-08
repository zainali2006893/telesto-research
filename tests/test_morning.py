"""The Morning tab (tools/morning.py). FAKE data only."""
import datetime as dt
import json

import morning
import pod_app
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def write_latest(pod, prices):  # noqa: F811
    p = pod / "data" / "prices" / "latest.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"fetched": "2026-12-07T08:00:00", "prices": {
        t: {"price": px, "prev_close": pc, "time": "2026-12-07T08:00:00Z"} for t, (px, pc) in prices.items()}}))


def test_moves_and_big_moves(pod):  # noqa: F811
    write_latest(pod, {"SPY": (101, 100), "QQQ": (99, 100), "FAKECO": (92, 100), "FAKEMART": (101, 100)})
    m = morning.day_moves(pod)
    assert round(m["SPY"][0], 6) == 1.0 and round(m["FAKECO"][0], 6) == -8.0
    assert morning.big_moves(pod, ["FAKECO", "FAKEMART", "NOPE"], m) == [("FAKECO", m["FAKECO"][0])]
    tiles = morning.index_tiles(m)
    assert "S&amp;P 500 (SPY" in tiles and "+1.0%" in tiles and "Nasdaq 100 (QQQ" in tiles


def test_todo_lists_moves_drafts_and_never_trade_words(pod):  # noqa: F811
    write_latest(pod, {"FAKECO": (92, 100)})
    (pod / "names" / "FAKECO" / "raw" / "2026-12-06").mkdir(parents=True, exist_ok=True)
    (pod / "names" / "FAKECO" / "raw" / "2026-12-06" / "FAKECO_8K.txt").write_text("FAKE 8-K")
    g = pod_app.dashboard.gather(pod, AS_OF)
    html = morning.todo_html(pod, g, ["FAKECO"], morning.day_moves(pod), AS_OF)
    assert "Move in a held name" in html and "-8.0%" in html and "an 8-K company announcement" in html and "FAKECO_8K.txt" not in html
    assert "Find out why" in html and "askAgent(&#x27;FAKECO&#x27;,&#x27;A9&#x27;" not in html  # quotes stay JS-safe
    assert "AI work ready" in html and "2 drafts to review: FAKECO (2)" in html
    for bad in ("buy", "sell", "order"):
        assert f">{bad}" not in html.lower()


def test_quiet_morning(pod):  # noqa: F811
    g = pod_app.dashboard.gather(pod, AS_OF)
    g["names"] = []
    assert "Nothing needs you this morning" in morning.todo_html(pod, g, [], {}, AS_OF)
