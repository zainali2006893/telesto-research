"""One Ask box: routing only, no AI. FAKE data only."""
import ask
import pod_app
from test_pod_app import pod  # noqa: F401


def test_company_modes_route_to_the_right_helper():
    assert ask.route("answer", "fakeco") == {"kind": "draft", "agent": "", "chat_mode": "",
                                             "label": "Research answer on FAKECO"}
    assert ask.route("debate", "FAKECO")["agent"] == "A14"
    assert ask.route("coach", "FAKECO")["agent"] == "A0"


def test_desk_modes_and_unknown_mode():
    assert ask.route("answer", "")["agent"] == "A0"
    assert ask.route("debate", "")["chat_mode"] == "review"
    assert ask.route("coach", "")["agent"] == "A10"
    assert ask.route("nonsense", "")["agent"] == "A0"


def test_api_route_and_js():
    r = ask.api_route("debate", " fakeco ")
    assert r["ok"] and r["ticker"] == "FAKECO" and r["agent"] == "A14"
    js = ask.js()
    assert "function openAsk" in js and "__ASK_HELP__" not in js
    for m in ask.MODES:
        assert m in js


def test_page_has_one_ask_door(pod):  # noqa: F811
    html = pod_app.page(pod)
    assert "function openAsk" in html and "askmode" in html
