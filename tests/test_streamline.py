"""Streamline patch 1 (FAKE data only): 5 tabs, agent badges, split gate, alert acknowledge/snooze, filing summary."""
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import alert_acks  # noqa: E402
import app_board  # noqa: E402
import monitor  # noqa: E402
import pod_app  # noqa: E402
import review  # noqa: E402
from test_pod_app import pod  # noqa: E402,F401  (FAKE pod fixture)

D = dt.date(2026, 12, 6)


def fake_alert(t="FAKECO", kind="EXIT LINE", msg="FAKE down 21% from entry"):
    return monitor.Alert(ticker=t, kind=kind, message=msg)


def test_ack_hides_until_it_stops_firing(tmp_path):
    a = fake_alert()
    alert_acks.ack(tmp_path, "FAKECO", "EXIT LINE", D)
    shown, quiet = alert_acks.split(tmp_path, [a], D)
    assert shown == [] and quiet == [a]
    # The alert stops firing for a day: the acknowledgement is dropped, so a fresh breach shows again
    alert_acks.split(tmp_path, [], D)
    shown, quiet = alert_acks.split(tmp_path, [a], D)
    assert shown == [a] and quiet == []


def test_snooze_lasts_seven_days_then_comes_back(tmp_path):
    a = fake_alert()
    alert_acks.snooze(tmp_path, "FAKECO", "EXIT LINE", today=D)
    assert alert_acks.split(tmp_path, [a], D + dt.timedelta(days=6))[1] == [a]
    assert alert_acks.split(tmp_path, [a], D + dt.timedelta(days=7))[0] == [a]
    assert alert_acks.load(tmp_path) == {}


def test_undo_and_unknown_inputs(tmp_path):
    alert_acks.ack(tmp_path, "fakeco", "exit line", D)
    assert alert_acks.undo(tmp_path, "FAKECO", "EXIT LINE")
    assert not alert_acks.undo(tmp_path, "FAKECO", "EXIT LINE")
    assert not pod_app.alert_action(tmp_path, "ack", "../x", "EXIT LINE")["ok"]
    assert not pod_app.alert_action(tmp_path, "ack", "FAKECO", "<script>")["ok"]
    assert not pod_app.alert_action(tmp_path, "sell", "FAKECO", "EXIT LINE")["ok"]


def test_raw_summary_is_one_short_line():
    names = ["FAKE_SEC_8K_2026-09-30__a.htm", "FAKE_SEC_8K_2026-10-30__b.htm", "FAKE_SEC_4_2026-10-30__c.xml",
             "FAKE_SEC_S1A_2026-10-01__d.htm", "FAKE_TRANSCRIPT_2026Q3__e.pdf"]
    assert review.raw_summary(names) == "2× SEC 8K, 1× Form 4, 1× SEC S1A, 1× TRANSCRIPT"


def test_since_shows_summary_not_file_names(pod):
    d = pod / "names" / "FAKECO"
    import os
    import time
    since = dt.datetime.now() - dt.timedelta(minutes=5)
    for f in d.rglob("*"):
        if f.is_file():
            os.utime(f, (time.time() - 3600, time.time() - 3600))
    new = d / "raw" / "2026-12-06"
    new.mkdir(parents=True, exist_ok=True)
    for i in range(4):
        (new / f"FAKECO_SEC_8K_2026-12-0{i + 1}__000123456{i}.htm").write_text("FAKE")
    items = review.changes_since(d, pod, since)
    assert items[0] == "new raw files: 4× SEC 8K"
    assert not any("0001234560" in x for x in items)


def test_app_has_five_tabs_and_no_agent_grid(pod):
    html = pod_app.page(pod)
    tabs = re.findall(r'<nav class="tabs"[^>]*>(.*?)</nav>', html)[0]
    assert re.findall(r'href="#(\w+)"', tabs) == ["today", "names", "book", "desk", "workshop"]
    assert "<table><thead><tr><th>Name</th>" not in html      # the old 5x8 grid is gone
    assert "Run all ready across the desk" in html
    assert "class='badge" in html and "class='drop' data-ticker='FAKECO'" in html


def test_badges_say_locked_ready_done(pod):
    # FAKEMART: raw files but no first read -> A2 ready (facts only), A4/A9 locked
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    n = {"ticker": "FAKEMART", "call": None}
    row, ready = app_board.badges(n, pod, set(), set(), have=True)
    assert "A2 Fact builder · Ready" in row and "A4 Credibility analyst · Locked" in row
    assert ready == 1
    row, _ = app_board.badges(n, pod, set(), {("A2", "FAKEMART")}, have=True)
    assert "A2 Fact builder · Queued" in row


def test_today_alerts_have_acknowledge_and_snooze(pod, monkeypatch):
    a = fake_alert("FAKECO", "EXIT LINE")
    monkeypatch.setattr(pod_app, "held_exempt", lambda p, d: set())
    orig = pod_app.dashboard.gather

    def gather(p, d):
        g = orig(p, d)
        g["alerts"] = [a]
        return g
    monkeypatch.setattr(pod_app.dashboard, "gather", gather)
    html = pod_app.page(pod, main_only=True)
    today = html.split('id="today"')[1].split("<section")[0]
    assert "alertAct('ack','FAKECO','EXIT LINE')" in today and "Snooze 7d" in today
    pod_app.alert_action(pod, "ack", "FAKECO", "EXIT LINE")
    today = pod_app.page(pod, main_only=True).split('id="today"')[1].split("<section")[0]
    assert "alertAct('ack','FAKECO','EXIT LINE')" not in today and "1 acknowledged or snoozed" in today
