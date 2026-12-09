"""Product pass 1 (2026-12-08): the company page is the report only, one research button, a calmer desk,
your own name in the greeting, filings fetched when a company is added. FAKE data only."""
import datetime as dt
import json
import re
import time

import collector
import morning
import pod_app
from test_pod_app import pod  # noqa: F401  (the FAKE pod fixture)

AS_OF = dt.date(2026, 12, 8)


def _wait(q):
    for _ in range(200):
        cur, pend = q.snapshot()
        if not cur and not pend and not (q.thread and q.thread.is_alive()):
            return
        time.sleep(0.05)


def _page(pod):  # noqa: F811
    html = pod_app.page(pod, main_only=True)
    return html.split('id="names"')[1].split("<section")[0]


def test_report_has_no_per_section_ask_buttons(pod):  # noqa: F811
    full = _page(pod)   # the Drafts tray (folded under the header) keeps its one "Then" step per draft
    page = full.split("<details class='rail tray'")[0] + full.split("<div class='rpane' data-k='activity'>")[1]
    for gone in ("Ask for the street&#x27;s view", "Find the limits to growth", "Check management&#x27;s track record",
                 "Ask for a valuation draft", "Find outside signals", "Compare ways to express it", "Pick for me"):
        assert gone not in page, gone
    assert "Update the research" in page and "-todo'" in _page(pod)


def test_rules_and_risk_live_in_their_own_panel(pod):  # noqa: F811
    page = _page(pod)
    tpl = re.search(r"<template id='pos-FAKECO'>(.*?)</template>", page, re.S)
    assert tpl and "Signposts and exit rules" in tpl.group(1)
    report = page.replace(tpl.group(0), "")
    assert "id='sec-FAKECO-rules'" not in report and "id='sec-FAKECO-expression'" not in report
    assert "openPosition(&#x27;FAKECO&#x27;)" in page or "openPosition('FAKECO')" in page
    assert "Rules and risk" in page


def test_update_research_queues_helpers_in_order(pod):  # noqa: F811
    r = pod_app.update_research(pod, "FAKECO")
    assert r["ok"] and "Drafts tray" in r["message"] and "fact builder" in r["message"]
    _wait(pod_app.queue_for(pod))
    assert not pod_app.update_research(pod, "NOPE")["ok"]


def test_greeting_uses_your_name_not_a_fixed_one(pod):  # noqa: F811
    assert pod_app.first_name(pod) == ""
    cfg = pod / "pod_config.json"
    cfg.write_text(json.dumps({"sec_user_agent": "Ada Lovelace ada@example.com"}))
    assert pod_app.first_name(pod) == "Ada"
    cfg.write_text(json.dumps({"your_name": "Grace Hopper", "sec_user_agent": "Ada Lovelace ada@example.com"}))
    assert pod_app.first_name(pod) == "Grace"
    cfg.write_text(json.dumps({"sec_user_agent": "ada@example.com"}))
    assert pod_app.first_name(pod) == ""


def test_desk_shows_three_and_hides_the_rest(pod):  # noqa: F811
    items = [{"kind": "K", "cls": "ai", "title": f"Item {i}", "say": "s", "extra": "", "primary": "", "quiet": []}
             for i in range(5)]
    html = morning.desk_html(items)
    top = html.split("desk-more")[0]
    assert "Item 2" in top and "Item 3" not in top and "More (2)" in html


def test_standing_flags_show_once(pod):  # noqa: F811
    f = [{"ticker": "FAKECO", "kind": "Crowding", "title": "FAKECO moves with semis", "steps": ["s"]}]
    assert morning.new_flags(pod, f, AS_OF) == f
    assert morning.new_flags(pod, f, AS_OF + dt.timedelta(days=1)) == []
    g = [{"ticker": "FAKEMART", "kind": "Crowding", "title": "FAKEMART moves with semis", "steps": ["s"]}]
    assert morning.new_flags(pod, f + g, AS_OF + dt.timedelta(days=2)) == g


def test_sec_fetch_can_be_limited_to_one_company(tmp_path):
    pod = tmp_path
    (pod / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKEA,A,A,,,\nFAKEB,B,B,,,\n")
    asked = []

    def get(url, headers):
        asked.append(url)
        if "company_tickers" in url:
            return json.dumps({"0": {"ticker": "FAKEA", "cik_str": 1}, "1": {"ticker": "FAKEB", "cik_str": 2}}).encode()
        return json.dumps({"filings": {"recent": {"accessionNumber": [], "form": [], "filingDate": [],
                                                  "primaryDocument": []}}}).encode()
    collector.sec_filings(pod, {"sec_user_agent": "FAKE fake@fakeco.test"}, get=get, pause=0, tickers={"FAKEB"})
    subs = [u for u in asked if "submissions" in u]
    assert len(subs) == 1 and "0000000002" in subs[0]
