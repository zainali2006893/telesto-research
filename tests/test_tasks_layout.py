"""Tasks inbox, standing requests, questions across names and the chat dock. FAKE data only."""
import datetime as dt
import json
from pathlib import Path

import across
import dock
import standing_requests as sr
import tasks

TODAY = dt.date(2026, 12, 9)


def _pod(tmp_path: Path) -> Path:
    for t, status in (("FAKECO", "Long"), ("FAKEMART", "Watch")):
        d = tmp_path / "names" / t
        (d / "raw" / "2026-11-04").mkdir(parents=True)
        (d / "agents").mkdir()
        (d / "rules_sheet.md").write_text(f"| Field | Value |\n|---|---|\n| Status | {status} |\n")
        (d / "raw" / "2026-11-04" / f"{t}_SEC_10Q_2026Q3.txt").write_text("FAKE 10-Q")
    prices = tmp_path / "data" / "prices"
    prices.mkdir(parents=True)
    (prices / "FAKECO.csv").write_text("date,close\n2026-12-01,100\n2026-12-07,100\n2026-12-08,92\n")
    (prices / "FAKEMART.csv").write_text("date,close\n2026-12-01,50\n2026-12-07,50\n2026-12-08,51\n")
    return tmp_path


def _run(pod, rid, **kw):
    d = pod / "runs" / rid
    d.mkdir(parents=True)
    rec = {"id": rid, "agent": "A2", "agent_name": "Fact builder", "ticker": "FAKECO", "started": "2026-12-09T09:00:00",
           "status": "finished", "check": "PASS", "message": "FAKE", "output": "", "request": ""}
    rec.update(kw)
    (d / "run.json").write_text(json.dumps(rec))


def test_inbox_statuses_mark_done_and_delete(tmp_path):
    pod = _pod(tmp_path)
    _run(pod, "20261209-090000_A2_FAKECO", request="FAKE: what changed?")
    _run(pod, "20261209-100000_A6_FAKECO", agent="A6", status="failed", check="FAIL", started="2026-12-09T10:00:00")
    _run(pod, "20261209-110000_A9_FAKECO", agent="A9", status="running", started="2026-12-09T11:00:00")
    (pod / "runs" / "chats").mkdir()
    (pod / "runs" / "chats" / "c-FAKE-1.json").write_text(json.dumps(
        {"id": "c-FAKE-1", "agent": "A14", "ticker": "FAKECO", "started": "2026-12-09T12:00:00",
         "messages": [{"who": "you", "text": "FAKE"}, {"who": "agent", "text": "FAKE question?"}]}))
    ts = tasks.items(pod, None, [{"kind": "agent", "agent": "A4", "ticker": "FAKEMART", "request": "FAKE guidance"}])
    st = {x["id"]: x["status"] for x in ts}
    assert st["run:20261209-100000_A6_FAKECO"] == "error" and st["run:20261209-110000_A9_FAKECO"] == "working"
    assert st["chat:c-FAKE-1"] == "needs_you" and ts[0]["status"] == "queued"
    c = tasks.counts(ts)
    assert c["all"] == 5 and c["error"] == 1 and c["queued"] == 1
    assert tasks.act(pod, "run:20261209-100000_A6_FAKECO", "done")["ok"]
    assert tasks.act(pod, "chat:c-FAKE-1", "delete")["ok"]
    ts = tasks.items(pod)
    assert "chat:c-FAKE-1" not in {x["id"] for x in ts}
    assert next(x for x in ts if x["id"] == "run:20261209-100000_A6_FAKECO")["status"] == "done"
    assert (pod / "runs" / "chats" / "c-FAKE-1.json").exists()          # files are never deleted
    assert not tasks.act(pod, "../../etc", "delete")["ok"]
    html = tasks.api_list(pod, None, [], TODAY)["items"][0]["detail_html"]
    assert "Delete" in html


def test_standing_request_fires_on_new_report_and_moves_only_once(tmp_path):
    pod = _pod(tmp_path)
    assert sr.save_request(pod, {"when": "reports", "names": "all", "do": "A4", "request": "FAKE: guidance vs consensus"})["ok"]
    assert sr.save_request(pod, {"when": "moves", "value": "5", "names": "book", "do": "A9"})["ok"]
    assert not sr.save_request(pod, {"when": "moves", "value": "5", "names": "all", "do": "A9", "request": "then sell it"})["ok"]
    jobs = []
    enq = lambda j: (jobs.append(j), 0)[1]  # noqa: E731
    first = sr.check(pod, TODAY, enq)            # the first check only takes note of the files already there
    assert [j["agent"] for j in jobs] == ["A9"] and jobs[0]["ticker"] == "FAKECO" and "fired_by" in jobs[0]
    assert first and first[0]["status"] == "fired"
    (pod / "names" / "FAKEMART" / "raw" / "2026-12-09").mkdir()
    (pod / "names" / "FAKEMART" / "raw" / "2026-12-09" / "FAKEMART_SEC_10Q_2026Q4.txt").write_text("FAKE")
    (pod / "names" / "FAKEMART" / "raw" / "2026-12-09" / "FAKEMART_SEC_FORM4_x.txt").write_text("FAKE")
    sr.check(pod, TODAY, enq)
    assert [j["agent"] for j in jobs] == ["A9", "A4"] and jobs[1]["ticker"] == "FAKEMART"
    sr.check(pod, TODAY, enq)
    assert len(jobs) == 2                           # nothing fires twice
    assert "Standing requests" in sr.panel_html(pod) and "moves 5% or more" in sr.panel_html(pod)


def test_daily_cap_holds_the_rest(tmp_path):
    pod = _pod(tmp_path)
    sr.save_request(pod, {"when": "weekly", "value": "Wed", "names": "all", "do": "A6"})
    d = sr.load(pod)
    d["per_day"] = 1
    sr._write(sr.path(pod), d)
    jobs = []
    out = sr.check(pod, TODAY, lambda j: (jobs.append(j), 0)[1])
    assert len(jobs) == 1 and any(x["status"] == "over the daily cap" for x in out)


def test_question_across_names_is_one_table(tmp_path):
    pod = _pod(tmp_path)
    r = across.ask(pod, "How did my names move this week?", "all", TODAY)
    assert r["ok"] and [x["ticker"] for x in r["answer"]["rows"]] == ["FAKEMART", "FAKECO"]   # best first
    assert "-8.0%" in r["answer"]["rows"][1]["answer"] and "<table" in r["table_html"]
    assert across.ask(pod, "FAKE question", "watch", TODAY)["answer"]["tickers"] == ["FAKEMART"]
    assert across.pick("Which names changed guidance?")[0] == "guidance"
    assert across.pick("something odd about FAKE widgets")[0] == "ledger"
    assert len(across.list_questions(pod)) == 2
    assert "across:" in {x["id"].split(":")[0] + ":" for x in tasks.items(pod)}


def test_dock_feed_shows_your_questions_with_cards(tmp_path):
    pod = _pod(tmp_path)
    (pod / "names" / "FAKECO" / "agents" / "fact_base.md").write_text("# FAKE fact base\n")
    _run(pod, "20261209-090000_A2_FAKECO", request="FAKE: what changed?", output="names/FAKECO/agents/fact_base.md")
    h, busy = dock.feed_html(pod, "FAKECO", None, [])
    assert "FAKE: what changed?" in h and "Draft ready" in h and "Open the draft" in h and not busy
    h, busy = dock.feed_html(pod, "FAKECO", None, [{"kind": "agent", "agent": "A9", "ticker": "FAKECO", "request": "FAKE why?"}])
    assert "Queued" in h and busy


def test_dock_never_covers_a_drawer():
    """FAKE-free check of the page code: drawers open left of the chat, and a wide review folds the chat away
    while it is open (then puts it back). Zain, 2026-12-11: the chat hid the draft review."""
    import dock
    import theme
    assert "body.dock-on #drawer{right:var(--dock-w" in dock.CSS
    assert "body.dock-on.drawer-wide #drawer{width:min(1180px,calc(100vw - var(--dock-w" in dock.CSS
    assert "dockWatchWide" in dock.JS and "MutationObserver" in dock.JS
    assert "if(w===true) b.add('dock-on')" in dock.JS
    assert ".sbs:has(>div:first-child>.empty){grid-template-columns:1fr}" in theme.CSS
