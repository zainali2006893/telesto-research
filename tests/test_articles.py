"""Article drop -> pre-mortem -> make this a call. No AI. FAKE data only."""
import datetime as dt

import agent_chat
import agent_runner
import articles
import pod_app
from test_pod_app import pod  # noqa: F401

DAY = dt.date(2026, 12, 8)
TEXT = "FAKE article. " + "Inference speed is mispriced by FAKE investors. " * 10


def test_save_word_for_word_and_never_overwrite(tmp_path):
    r = articles.save(tmp_path, TEXT, "FAKE: Speed matters", "https://example.com/a", today=DAY)
    assert r["ok"] and r["path"] == "desk/articles/2026-12-08_fake-speed-matters.md"
    body = (tmp_path / r["path"]).read_text()
    assert TEXT.strip() in body and "Link: https://example.com/a" in body and "Added: 2026-12-08" in body
    r2 = articles.save(tmp_path, TEXT, "FAKE: Speed matters", today=DAY)
    assert r2["path"].endswith("-2.md")
    assert articles.listing(tmp_path)[0]["title"] == "FAKE: Speed matters"


def test_refuses_short_text_bad_link_and_bad_paths(tmp_path):
    assert not articles.save(tmp_path, "too short", today=DAY)["ok"]
    assert not articles.save(tmp_path, TEXT, url="javascript:alert(1)", today=DAY)["ok"]
    assert articles.resolve(tmp_path, "desk/articles/../worldview.md") is None
    assert not articles.api(tmp_path, "premortem", path="desk/worldview.md")["ok"]


def test_premortem_message_cut_to_fit(tmp_path):
    r = articles.save(tmp_path, TEXT * 100, "FAKE long", today=DAY)
    m = articles.premortem_message(tmp_path, r["path"])
    assert m.startswith("Pre-mortem on an article") and len(m) < agent_chat.MAX_MESSAGE
    assert "turned out wrong" in m and "The article goes on" in m


def test_make_call_is_an_empty_starter_with_source(tmp_path):
    r = articles.save(tmp_path, TEXT, "FAKE speed", today=DAY)
    c = articles.make_call(tmp_path, r["path"])
    text = (tmp_path / c["path"]).read_text()
    assert "Call: your view in one or two sentences" in text      # his words stay his to write
    assert f"Source: {r['path']} (FAKE speed, 2026-12-08)" in text


def test_wiring(pod):  # noqa: F811
    assert "premortem" in agent_chat.MODES["A0"]
    assert "desk/articles/**" in agent_runner.YOURS_DESK
    html = pod_app.page(pod)
    assert "function openArticle" in html and "Drop an article" in html
