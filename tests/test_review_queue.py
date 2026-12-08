"""One review queue across every company. FAKE data only."""
import os
import time

import review_queue
import pod_app
from test_pod_app import pod  # noqa: F401


def fake_draft(pod, t, name, text, age=0):
    d = pod / "names" / t / "agents"
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(text)
    when = time.time() - age
    os.utime(p, (when, when))
    return p


def test_queue_spans_companies_newest_first(pod):
    fake_draft(pod, "FAKECO", "fact_base.md", "# FAKE facts\nVerdict: FAKE answer one.\n", age=500)
    fake_draft(pod, "FAKEMART", "fact_base.md", "# FAKE facts\nFAKE plain first line here.\n", age=10)
    xs = review_queue.items(pod)
    got = [(x["ticker"], x["file"]) for x in xs if x["file"] == "fact_base.md"]
    assert got[:2] == [("FAKEMART", "fact_base.md"), ("FAKECO", "fact_base.md")]
    one = [x for x in xs if x["ticker"] == "FAKECO" and x["file"] == "fact_base.md"][0]
    assert one["verdict"].startswith("FAKE answer one")


def test_approved_drafts_leave_the_queue(pod):
    fake_draft(pod, "FAKECO", "fact_base.md", "# FAKE facts\nVerdict: FAKE.\n")
    before = review_queue.count(pod)
    r = pod_app.draft_action(pod, "dismiss", "FAKECO", "fact_base.md")
    assert r.get("ok"), r
    assert review_queue.count(pod) == before - 1


def test_api_and_page_wiring(pod):
    j = review_queue.api_list(pod)
    assert j["ok"] and "to review" in j["message"]
    html = pod_app.page(pod)
    assert "function openReview" in html and ".rqdot" in html
