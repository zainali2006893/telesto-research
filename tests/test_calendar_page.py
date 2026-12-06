"""The Calendar tab (tools/calendar_page.py). FAKE events only."""
import datetime as dt

import calendar_page
import pod_app
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)   # a Monday


def test_events_are_typed_and_quarter_long(pod):  # noqa: F811
    (pod / "desk" / "calendar.csv").write_text(
        "date,ticker,event,what_it_tests,source\n"
        "2026-12-08,FAKECO,FAKE investor day,,FAKE\n"
        "2026-12-09,MACRO,FAKE rate decision,Rates move growth stocks,FAKE\n"
        "2027-02-20,FAKEMART,FAKE earnings,,FAKE\n"
        "2027-06-01,FAKECO,FAKE too far out,,FAKE\n"
        "2026-12-01,FAKECO,FAKE already past,,FAKE\n")
    g = pod_app.dashboard.gather(pod, AS_OF)
    g["pos"] = (None, [], [{"ticker": "FAKECO"}])
    evs = calendar_page.events(pod, g, AS_OF)
    kinds = {x["event"]: x["kind"] for x in evs}
    assert kinds["FAKE investor day"] == "held" and kinds["FAKE rate decision"] == "macro"
    assert kinds["FAKE earnings"] == "ours"
    assert "FAKE too far out" not in kinds and "FAKE already past" not in kinds
    html = calendar_page.render(pod, g, AS_OF)
    assert "This week" in html and "Mon 7 Dec" in html and "Rest of the quarter" in html
    assert html.index("FAKE investor day") < html.index("FAKE earnings")      # this week first, the rest below


def test_app_has_a_calendar_tab(pod):  # noqa: F811
    html = pod_app.page(pod)
    assert 'href="#calendar"' in html and 'id="calendar"' in html
