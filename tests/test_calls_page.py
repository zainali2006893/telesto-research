"""Calls page: structure only, every word Zain's. FAKE data only."""
import datetime as dt

import calls_page
import pod_app
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 8)


def theme(pod, name, body):
    d = pod / "desk" / "themes"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(body)


def prices(pod, t, vals):
    d = pod / "data" / "prices"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{t}.csv").write_text("date,close\n" + "".join(
        f"{AS_OF - dt.timedelta(days=len(vals) - 1 - i)},{v}\n" for i, v in enumerate(vals)))


def test_call_fields_and_wrong_if_check(tmp_path):
    p = tmp_path
    theme(p, "a.md", "# FAKE memory call\nCall: FAKE HBM stays tight\nProbability: 70%\nBy: 2027-06-30\n"
                     "Wrong if: price:FAKEX < 50 by 2027-03-31\nTickers: FAKEX\n")
    prices(p, "FAKEX", [60, 55, 45])
    cs = calls_page.calls(p, AS_OF)
    assert len(cs) == 1 and cs[0]["p"] == 0.7 and cs[0]["days"] == (dt.date(2027, 6, 30) - AS_OF).days
    assert cs[0]["wrong"]["state"] == "fired" and "45" in cs[0]["wrong"]["say"]
    prices(p, "FAKEX", [60, 55, 58])
    assert calls_page.calls(p, AS_OF)[0]["wrong"]["state"] == "holding"


def test_vague_wrong_if_says_how_to_write_it(tmp_path):
    assert calls_page.wrong_if(tmp_path, "if things get worse", AS_OF)["state"] == "unclear"
    assert calls_page.wrong_if(tmp_path, "", AS_OF)["state"] == "none"


def test_themes_without_a_call_are_left_out_and_brier_scores_settled(tmp_path):
    theme(tmp_path, "plain.md", "# FAKE plain theme\nQuestion: ?\nTickers: FAKEX\n")
    theme(tmp_path, "done.md", "# FAKE done\nCall: FAKE view\nProbability: 80%\nBy: 2026-11-01\nOutcome: right\n")
    cs = calls_page.calls(tmp_path, AS_OF)
    assert [c["title"] for c in cs] == ["FAKE done"]
    b, n = calls_page.brier(cs)
    assert n == 1 and abs(b - 0.04) < 1e-9


def test_new_call_writes_only_an_empty_template(tmp_path):
    r = calls_page.new_call(tmp_path)
    text = (tmp_path / r["path"]).read_text()
    assert r["ok"] and "Call: your view" in text and "Wrong if:" in text


def test_tab_in_app(pod):  # noqa: F811
    html = pod_app.page(pod)
    assert 'href="#views"' in html and "No calls yet" in html


def test_moved_shows_only_calls_with_news(tmp_path):
    theme(tmp_path, "a.md", "# FAKE moved call\nCall: FAKE view\nProbability: 60%\nBy: 2027-06-30\n"
                            "Wrong if: price:FAKEX < 10 by 2027-03-31\nTickers: FAKEX\n")
    theme(tmp_path, "b.md", "# FAKE quiet call\nCall: FAKE other\nProbability: 60%\nBy: 2027-06-30\nTickers: FAKEQ\n")
    prices(tmp_path, "FAKEX", [100] * 10 + [110])          # a 10% day yesterday-ish
    ms = calls_page.moved(tmp_path, AS_OF)
    assert [m["call"]["title"] for m in ms] == ["FAKE moved call"]
    h = calls_page.moved_html(tmp_path, AS_OF)
    assert "What moved your calls" in h and "goTheme" in h and "FAKE quiet call" not in h
    assert calls_page.moved_html(tmp_path / "empty", AS_OF) == ""
