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
    assert items[0] == "new filings and calls: 4× SEC 8K"
    assert not any("0001234560" in x for x in items)


def test_app_has_five_tabs_and_no_agent_grid(pod):
    html = pod_app.page(pod)
    tabs = re.findall(r'<nav class="tabs"[^>]*>(.*?)</nav>', html)[0]
    assert re.findall(r'href="#(\w+)"', tabs) == ["today", "tasks", "views", "names", "book", "calendar", "ideas", "desk", "workshop"]
    assert "<table><thead><tr><th>Name</th>" not in html      # the old 5x8 grid is gone
    assert ">Companies<" in tabs and "class='badge" not in html     # the badge board is replaced by company pages
    assert "Drafts" in html and "class='drop' data-ticker='FAKECO'" in html


def test_badges_say_locked_ready_done(pod):
    # FAKEMART: raw files but no first read -> A2 ready (facts only), A4/A9 locked
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    n = {"ticker": "FAKEMART", "call": None}
    row, ready = app_board.badges(n, pod, set(), set(), have=True)
    assert "A2 Fact builder · Ready" in row and "A4 Credibility analyst · Ready" in row   # no first-read gate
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
    assert "alertAct('ack','FAKECO','EXIT LINE')" in today and "Snooze 7 days" in today
    pod_app.alert_action(pod, "ack", "FAKECO", "EXIT LINE")
    today = pod_app.page(pod, main_only=True).split('id="today"')[1].split("<section")[0]
    assert "alertAct('ack','FAKECO','EXIT LINE')" not in today and "1 alert(s) you've acknowledged or snoozed" in today


# ---------- patch 2: Alpaca entry, pre-system tag, SMH, public scorecard ----------

def _fake_book(pod):
    import json
    d = pod / "data" / "positions"
    d.mkdir(parents=True, exist_ok=True)
    (d / "2026-12-05.csv").write_text("date,ticker,side,qty,avg_entry_price,current_price,market_value,unrealized_pl_pct,pct_of_book,account\n"
                                      "2026-12-05,FAKECO,long,123,40,44,5412,10,7.5,paper\n")
    (d / "account.json").write_text(json.dumps({"date": "2026-12-05", "account": "paper", "equity": 72160.55,
                                                "last_equity": 71000, "cash": 66748.55}))
    (d / "history.csv").write_text("date,equity,profit_loss\n2026-12-01,70000,0\n2026-12-02,70700,700\n"
                                   "2026-12-03,71000,300\n2026-12-04,72160.55,1160.55\n")
    for t, closes in (("SPY", [100, 101, 102, 103]), ("QQQ", [200, 198, 202, 204]), ("SMH", [50, 51, 49, 52])):
        (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
        (pod / "data" / "prices" / f"{t}.csv").write_text(
            "date,close\n" + "".join(f"2026-12-0{i + 1},{c}\n" for i, c in enumerate(closes)))


def test_scorecard_has_no_dollar_amounts(pod):
    import scorecard
    _fake_book(pod)
    page, _ = scorecard.save(pod, D)
    text = page.read_text()
    assert "SMH" in text and "FAKECO" in text and "7.5%" in text
    for secret in ("72,160", "72160", "66,748", "5,412", "5412", "$", ">123<", "40.00", "44.00"):
        assert secret not in re.sub(r"<style>.*?</style>", "", text, flags=re.S), secret


def test_return_chart_includes_smh(pod):
    import portfolio
    _fake_book(pod)
    html = portfolio.render(pod, D)
    assert "SMH" in html and "series bench3" in html
    assert "setLegacy" not in html          # the static page never gets buttons
    assert "setLegacy('FAKECO',true)" in portfolio.render(pod, D, app=True)


def test_pre_system_tag_and_retro_first_read(pod):
    import positions
    import pod_steps
    _fake_book(pod)
    positions.set_legacy(pod, "FAKEMART", True)
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    steps = pod_steps.walk(pod / "names" / "FAKEMART", pod)
    assert steps[1].state == "done"          # no first-read gate any more
    html = pod_app.page(pod, main_only=True)
    assert "pre-system" in html


# ---------- patch 3: X thread kit, Taiwan monthly revenue (tracker tests live in test_trackers.py) ----------

def test_xthread_waits_for_variant_step(pod):
    import xthread
    with pytest.raises(xthread.NotReady):
        xthread.build(pod / "names" / "FAKECO", pod, D)
    assert "disabled title='the X kit opens after the variant step" in pod_app.page(pod)


def test_xthread_has_empty_slots_and_tagged_numbers(pod):
    import xthread
    nd = pod / "names" / "FAKECO"
    (nd / "agents" / "variant_note.md").write_text("# FAKE variant note\n")
    out = xthread.build(nd, pod, D)
    text = (out / "thread.md").read_text()
    assert text.count("[your words]") == xthread.POSTS
    assert "[Est: your estimate FY2027]" in text and "[SEC: " in text
    assert "Bloomberg" not in text and "buy" not in text.lower()
    assert (out / "publish_check.md").exists()
    assert out == nd / "substack" / "x" / D.isoformat()


def test_xthread_app_route(pod, monkeypatch):
    import json
    import threading
    import urllib.request
    monkeypatch.setattr(pod_app, "open_path", lambda p, rel: {"ok": True})
    (pod / "names" / "FAKECO" / "agents" / "variant_note.md").write_text("# FAKE variant note\n")
    srv = pod_app.make_server(pod, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        def call(t):
            req = urllib.request.Request(base + "/api/xthread", data=json.dumps({"ticker": t}).encode(),
                                         method="POST", headers={"X-Pod": "1"})
            return json.loads(urllib.request.urlopen(req).read())
        assert call("FAKECO")["ok"]
        res = call("FAKEMART")
        assert not res["ok"] and "variant step" in res["message"]
        assert not call("../etc")["ok"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---------- patch 4: token cuts ----------

def test_unchanged_inputs_skip_the_run_until_something_changes(pod):
    import agent_runner
    import usage
    first = agent_runner.start("A4", "FAKECO", pod)
    assert first["status"] == "finished" and first["check"] == "PASS" and first["input_hash"]
    assert first["usage"]["cache_read"] == 50000 and first["usage"]["cost_usd"] == 0.42
    (pod / "fake_claude_args.json").unlink()
    again = agent_runner.start("A4", "FAKECO", pod)
    assert again["status"] == "skipped" and "nothing new since" in again["message"]
    assert not (pod / "fake_claude_args.json").exists()          # Claude never started
    # a new filing arrives -> the inputs changed -> it runs again
    d = pod / "names" / "FAKECO" / "raw" / "2026-12-06"
    d.mkdir(parents=True, exist_ok=True)
    (d / "FAKECO_TRANSCRIPT_2026Q4.txt").write_text("FAKE call transcript\n")
    assert agent_runner.start("A4", "FAKECO", pod)["status"] == "finished"
    assert agent_runner.start("A4", "FAKECO", pod, force=True)["status"] == "finished"   # force always runs
    s = {r["agent"]: r for r in usage.summary(pod)}["A4"]
    assert s["runs"] == 3 and s["skipped"] == 1 and s["cache_read"] == 150000
    html = pod_app.workshop_page(dashboard_g(pod), pod, True)
    assert "API-price $" in html and "skipped because their inputs hadn't changed" in html


def test_app_asks_before_rerunning_unchanged(pod):
    import agent_runner
    agent_runner.start("A4", "FAKECO", pod)
    res = pod_app.start_run(pod, "A4", "FAKECO")
    assert not res["ok"] and res["skipped"] and "Nothing new" in res["message"]


def test_skill_edit_counts_as_new_input(pod):
    import agent_runner
    agent_runner.start("A4", "FAKECO", pod)
    sk = pod / "skills" / "a4-credibility-analyst"
    sk.mkdir(parents=True, exist_ok=True)
    (sk / "SKILL.md").write_text("FAKE skill v2\n")
    assert agent_runner.unchanged("A4", "FAKECO", pod) is None


def dashboard_g(pod):
    import dashboard
    return dashboard.gather(pod, D)


def test_bundle_is_slimmer_but_keeps_every_number(pod):
    import agent_inputs
    d = pod / "names" / "FAKECO" / "raw" / "2026-12-06"
    d.mkdir(parents=True, exist_ok=True)
    body = ("<html><ix:header><ix:hidden>FAKE hidden tags " + "x" * 5000 + "</ix:hidden></ix:header>"
            "<p>Revenue    was   $1,234   million (FAKE).</p>" + "<p>&nbsp;</p>" * 40 +
            "<p>Table of Contents</p><p>Page 3 of 9</p><table><tr><td>Gross margin</td><td>41.3%</td></tr></table>"
            "<p>12</p></html>")
    (d / "FAKECO_SEC_10Q_2026Q4.htm").write_text(body)
    (d / "FAKECO_CIQ_filing_copy.htm").write_text(body)
    ok, _, out = agent_inputs.build("A2", pod / "names" / "FAKECO", pod, full=True)
    text = out.read_text()
    assert ok and "Revenue was $1,234 million (FAKE)." in text and "Gross margin | 41.3%" in text
    assert "FAKE hidden tags" not in text and "Page 3 of 9" not in text and "\n12\n" in text
    assert "\n\n\n" not in text.split("FAKECO_SEC_10Q_2026Q4.htm =====")[1][:400]
    assert "(same text as FAKECO/raw/2026-12-06/FAKECO_SEC_10Q_2026Q4.htm: not repeated)" in text


# ---------- token cuts 2: lean A2, caps, headless, A4 "not enough history" ----------

def _real_first_read(pod, t):
    src = pod / "names" / "FAKECO" / "notes" / "first_read.md"
    (pod / "names" / t / "notes" / "first_read.md").write_text(src.read_text())


def test_a4_with_too_few_calls_writes_a_short_note_without_claude(pod):
    import agent_runner
    import pod_steps
    _real_first_read(pod, "FAKEMART")
    rec = agent_runner.start("A4", "FAKEMART", pod)
    assert rec["status"] == "finished" and rec["check"] == "PASS" and "Not enough history" in rec["message"]
    assert not (pod / "fake_claude_args.json").exists()                  # no agent ran, no tokens
    card = (pod / "names" / "FAKEMART" / "agents" / "credibility_card.md").read_text()
    assert agent_runner.THIN_MARK in card and "Reasoning:" in card
    done, why = pod_steps.agent_done("A4", pod / "names" / "FAKEMART", pod)
    assert done and "not enough call history" in why
    d = pod / "names" / "FAKEMART" / "raw" / "2026-12-06"
    d.mkdir(parents=True, exist_ok=True)
    for q in ("2026Q2", "2026Q3"):
        (d / f"FAKEMART_TRANSCRIPT_{q}.txt").write_text(f"FAKE call {q}\n")
    done, why = pod_steps.agent_done("A4", pod / "names" / "FAKEMART", pod)
    assert not done and "can run properly" in why


def test_runs_are_capped_and_headless(pod):
    import agent_runner
    cmd = agent_runner.command("A2", "FAKECO")
    assert cmd[2] == "/a2-fact-builder FAKECO headless"
    assert cmd[cmd.index("--max-turns") + 1] == "30" and cmd[cmd.index("--max-budget-usd") + 1] == "2.50"
    for d in ("a2-fact-builder", "a4-credibility-analyst", "a6-bear-panel"):
        assert "## When the app runs you" in (ROOT / "skills" / d / "SKILL.md").read_text()


def test_no_output_says_why_in_plain_words(pod, monkeypatch):
    import agent_runner
    fake = pod.parent / "claude_quiet"
    fake.write_text("#!/usr/bin/env python3\nimport json\n"
                    "print(json.dumps({'type':'assistant','message':{'content':[{'type':'text','text':'Shall I go ahead?'}]}}))\n"
                    "print(json.dumps({'type':'result','subtype':'error_max_turns','usage':{}}))\n")
    fake.chmod(0o755)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    rec = agent_runner.start("A9", "FAKECO", pod)
    assert rec["check"] == "NO OUTPUT" and "hit the turn limit" in rec["message"] and "Shall I go ahead?" in rec["message"]


def test_a2_bundle_skips_insider_forms_and_only_reads_new_files(pod):
    import agent_inputs
    nd = pod / "names" / "FAKECO"
    d = nd / "raw" / "2026-12-05"
    d.mkdir(parents=True, exist_ok=True)
    (d / "FAKECO_SEC_8K_2026-12-05.txt").write_text("FAKE 8-K: new contract.\n")
    for i in range(3):
        (d / f"FAKECO_SEC_4_2026-12-0{i}.txt").write_text(f"FAKE Form 4 number {i}\n")
    ok, msg, out = agent_inputs.build("A2", nd, pod)
    text = out.read_text()
    assert "UPDATE (" in text and "===== FILE: FAKECO/raw/2026-12-05/FAKECO_SEC_8K_2026-12-05.txt" in text
    assert "===== FILE: FAKECO/raw/2026-08-05/" not in text           # already in the earlier fact base
    assert "Form 4: insider" in text and "already read for the earlier fact base" in text
    ok, msg, out = agent_inputs.build("A2", nd, pod, full=True)
    assert "FIRST RUN" in out.read_text() and "===== FILE: FAKECO/raw/2026-08-05/" in out.read_text()


def test_a2_skips_when_only_insider_forms_arrived(pod):
    import agent_runner
    d = pod / "names" / "FAKECO" / "raw" / "2026-12-05"
    d.mkdir(parents=True, exist_ok=True)
    (pod / "names" / "FAKECO" / "agents" / "inputs").mkdir(parents=True, exist_ok=True)
    (pod / "names" / "FAKECO" / "agents" / "inputs" / "A2_read.txt").write_text("FAKECO_BBG_EE_consensus.csv\n")
    (d / "FAKECO_SEC_4_2026-12-05.txt").write_text("FAKE Form 4\n")
    rec = agent_runner.start("A2", "FAKECO", pod)
    assert rec["status"] == "skipped" and "nothing new for the fact base" in rec["message"]


# ---------- token review, round 2 (A4 bundle, dated tables, tools, rules file) ----------

def test_a4_bundle_puts_calls_first_and_drops_duplicates(pod):
    import agent_inputs
    nd = pod / "names" / "FAKECO"
    (nd / "packet" / "transcripts").mkdir(parents=True, exist_ok=True)
    for i in range(10):
        d = nd / "raw" / f"2025-{i + 1:02d}-10"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"FAKECO_TRANSCRIPT_2025Q{i}.txt").write_text(f"FAKE call {i}: we guide to growth.\n" * 50)
        (nd / "packet" / "transcripts" / f"FAKECO_TRANSCRIPT_2025Q{i}.csv").write_text(f"speaker,text\nCEO,FAKE {i}\n")
        (d / f"FAKECO_SEC_10Q_2025Q{i}.txt").write_text(f"FAKE 10-Q {i}\n" * 50)
    ok, msg, out = agent_inputs.build("A4", nd, pod)
    text = out.read_text()
    files = re.findall(r"===== FILE: (.+?) =====", text)
    assert sum("TRANSCRIPT" in f and "/raw/" in f for f in files) == 8          # the newest 8 calls
    assert "FAKECO_TRANSCRIPT_2025Q9.txt" in text and "===== FILE: FAKECO/raw/2025-01-10/" not in text
    assert sum("_SEC_10Q_" in f for f in files) == 1                           # actuals come from the XBRL table
    assert not any("packet/transcripts/" in f for f in files)                  # same call twice: no
    assert "same call as the raw transcript" in text and "older 10Q" in text


def test_a4_bundle_has_a_size_cap(pod, monkeypatch):
    import agent_inputs
    monkeypatch.setattr(agent_inputs, "A4_MAX_CHARS", 3000)
    nd = pod / "names" / "FAKECO"
    for i in range(5):
        d = nd / "raw" / f"2025-0{i + 1}-10"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"FAKECO_TRANSCRIPT_2025Q{i}.txt").write_text((f"FAKE call {i} line.\n") * 100)
    ok, msg, out = agent_inputs.build("A4", nd, pod)
    assert "over the bundle size cap" in out.read_text() and "left out" in msg


def test_macro_tables_keep_recent_rows_for_a6_but_not_a2(pod):
    import agent_inputs
    rows = "".join(f"{y}-01-0{d},{y % 7}.{d}\n" for y in range(1962, 2027) for d in range(1, 6))
    (pod / "data" / "macro").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "macro" / "FAKE10Y.csv").write_text("date,value\n" + rows)
    text = agent_inputs._read(pod / "data" / "macro" / "FAKE10Y.csv", None, agent_inputs.CSV_WINDOW_DAYS["A6"])
    assert "1962-01-01" not in text and "2026-01-05" in text and "older rows left out" in text
    assert "1962-01-01" in agent_inputs._read(pod / "data" / "macro" / "FAKE10Y.csv", None)   # no window: whole file
    assert "A2" not in agent_inputs.CSV_WINDOW_DAYS and "A4" not in agent_inputs.CSV_WINDOW_DAYS


def test_cut_files_say_do_not_open_the_rest(pod):
    import agent_inputs
    p = pod / "FAKE_long.txt"
    p.write_text("FAKE words here.\n" * 10_000)
    text = agent_inputs._read(p, None)
    assert "Do not open the file" in text and "read the rest" not in text


def test_one_shot_runs_get_no_subagents_or_web_and_lean_rules(pod):
    import agent_runner
    a2 = agent_runner.command("A2", "FAKECO")
    for tool in ("Agent", "Task", "WebSearch", "WebFetch"):
        assert tool in a2
    a9 = agent_runner.command("A9", "FAKECO")
    assert "Agent" in a9                                              # A9 looks for free sources on the web:
    allowed = a9[a9.index("--allowedTools") + 1:a9.index("--disallowedTools")]
    deny = a9[a9.index("--disallowedTools") + 1:a9.index("--max-turns")]
    assert "WebSearch" in allowed and "WebFetch" in allowed and "WebSearch" not in deny   # allowed, not only undenied
    settings = a2[a2.index("--settings") + 1]
    assert "claudeMdExcludes" in settings and settings.endswith('CLAUDE.md"]}')
    rules = Path(a2[a2.index("--append-system-prompt-file") + 1])
    assert rules.name in ("agent_rules.md", "agent_system.md")
    text = (ROOT / "tools" / "agent_rules.md").read_text()
    assert len(text) < 5000 and "Reasoning:" in text and "never place orders" in text and "Cite or drop" in text


def test_agent_rules_change_counts_as_new_input(pod):
    import agent_runner
    (pod / "tools").mkdir(exist_ok=True)
    (pod / "tools" / "agent_rules.md").write_text("FAKE rules v1\n")
    before = agent_runner.fingerprint("A6", "FAKECO", pod)
    (pod / "tools" / "agent_rules.md").write_text("FAKE rules v2\n")
    assert agent_runner.fingerprint("A6", "FAKECO", pod) != before


def test_playbook_joins_agent_rules_and_counts_as_new_input(pod):
    import agent_runner
    (pod / "tools").mkdir(exist_ok=True)
    (pod / "tools" / "agent_rules.md").write_text("FAKE rules\n")
    assert agent_runner.system_prompt_file(pod).name == "agent_rules.md"      # no playbook: rules alone
    before = agent_runner.fingerprint("A6", "FAKECO", pod)
    (pod / "tools" / "playbook.md").write_text("FAKE playbook: mechanism first\n")
    out = agent_runner.system_prompt_file(pod)
    assert out.name == "agent_system.md"
    text = out.read_text()
    assert text.startswith("FAKE rules") and "FAKE playbook: mechanism first" in text
    assert agent_runner.fingerprint("A6", "FAKECO", pod) != before


def test_real_playbook_is_plain_and_short():
    import check_agent_output
    text = (ROOT / "tools" / "playbook.md").read_text()
    assert len(text) < 12000
    for h in ("The thesis", "Consensus view", "Catalysts", "By kind of research", "What bad research looks like"):
        assert h in text
    import re
    assert not [label for rx, label in check_agent_output.AI_TICS if re.search(rx, text, re.I)]


def test_worked_examples_reach_judgement_agents_only():
    import agent_inputs
    assert "tools/playbook_examples.md" in agent_inputs.SPECS["A6"].pod_reads
    assert "tools/playbook_examples.md" not in agent_inputs.SPECS["A2"].pod_reads   # facts only
    text = (ROOT / "tools" / "playbook.md").read_text()
    assert "Cerebras" not in text and "look for the evidence against first" in text.lower()
