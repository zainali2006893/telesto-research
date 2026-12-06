"""Tests for the pod app, the agent runner, the 12-step walker and `pod run`. FAKE data only, no network,
and a fake `claude` program instead of Claude Code (it never calls any AI)."""
import json
import shutil
import os
import re
import stat
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

import agent_runner
import check_agent_output
import dashboard
import pod_app
import pod_cli
import pod_steps

FAKE_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in for Claude Code, used only by tests. Writes a FAKE agent output; can misbehave on purpose.
import json, os, sys, pathlib
args = sys.argv[1:]
pathlib.Path("fake_claude_args.json").write_text(json.dumps(args))
pathlib.Path("fake_claude_env.txt").write_text(os.environ.get("ENABLE_CLAUDEAI_MCP_SERVERS", ""))
prompt = args[args.index("-p") + 1]
skill, *rest = prompt.lstrip("/").split()
t = rest[0] if rest else ""
mode = os.environ.get("FAKE_MODE", "good")
if mode == "loggedout":
    print("Not logged in \u00b7 Please run /login")
    sys.exit(1)
outs = {"a4-credibility-analyst": "agents/credibility_card.md"}
p = pathlib.Path("names") / t / outs.get(skill, "agents/other.md")
p.parent.mkdir(parents=True, exist_ok=True)
text = ("# Credibility card (FAKE)\n\nManagement answered the questions on the call directly [skip].\n\n"
        "Reasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
if mode == "tradetalk":
    text += "\nYou should buy now.\n"
p.write_text(text)
if mode == "sneaky":
    th = pathlib.Path("names") / t / "thesis.md"
    th.write_text("agent words that must never stay\n")
    (pathlib.Path("names") / t / "notes" / "agent_note.md").write_text("agent note\n")
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "FAKE run done"}]}}))
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 4000,
                  "total_cost_usd": 0.42, "usage": {"input_tokens": 1200, "output_tokens": 800,
                                                    "cache_read_input_tokens": 50000, "cache_creation_input_tokens": 3000}}))
'''


@pytest.fixture
def pod(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\n"
                                     "FAKECO,FakeCo Inc (FAKE),FakeCo,FAKE,yes,\nFAKEMART,FakeMart (FAKE),FakeMart,FAKE,yes,\n")
    (p / "skills").mkdir()
    (p / "desk").mkdir()
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    monkeypatch.setenv("FAKE_MODE", "good")
    return p


# ---------- agent runner ----------

def test_blocked_agent_never_starts_claude(pod):
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    rec = agent_runner.start("A4", "FAKEMART", pod)
    assert rec["status"] == "blocked"
    assert "first_read" in rec["message"]
    assert not (pod / "fake_claude_args.json").exists()


def test_good_run_is_checked_and_recorded(pod):
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["status"] == "finished", rec
    assert rec["check"] == "PASS"
    assert "ALLOWED" in rec["gatekeeper"]
    saved = json.loads((pod / "runs" / rec["id"] / "run.json").read_text())
    assert saved["check"] == "PASS"
    assert "FAKE run done" in (pod / "runs" / rec["id"] / "log.txt").read_text()
    assert (pod / "fake_claude_env.txt").read_text() == "false"       # connectors kept out
    assert not (pod / "runs" / ".running").exists()


def test_trade_talk_output_fails_check(pod, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "tradetalk")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["check"] == "FAIL"
    assert any("trade instruction" in p for p in rec["problems"])


def test_agent_cannot_keep_changes_to_your_files(pod, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "sneaky")
    thesis = pod / "names" / "FAKECO" / "thesis.md"
    before = thesis.read_bytes()
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert thesis.read_bytes() == before
    assert not (pod / "names" / "FAKECO" / "notes" / "agent_note.md").exists()
    assert len(rec["your_files_changed"]) == 2
    assert "put back" in rec["message"]
    assert (pod / "runs" / rec["id"] / "quarantine" / "names" / "FAKECO" / "thesis.md").exists()


def test_command_denies_reads_and_edits(pod):
    agent_runner.start("A4", "FAKECO", pod)
    args = json.loads((pod / "fake_claude_args.json").read_text())
    assert args[:2] == ["-p", "/a4-credibility-analyst FAKECO headless"]
    assert args[args.index("--max-turns") + 1] == "25" and "--max-budget-usd" in args
    deny = args[args.index("--disallowedTools") + 1:args.index("--output-format")]
    assert "Edit(./names/*/thesis.md)" in deny and "Edit(./names/*/raw/**)" in deny
    assert "Edit(./desk/bottleneck_map.md)" in deny and "Edit(./desk/worldview.md)" in deny
    assert "Read(./names/*/notes/**)" in deny
    assert "Bash(python3 tools/*)" in args
    a6 = agent_runner.disallowed("A6", "FAKECO")
    for p in ("notes/**", "estimates.csv", "memo.md", "agents/variant_note.md"):
        assert f"Read(./names/*/{p})" in a6   # the bear panel never sees your notes or numbers


def test_interactive_agents_are_not_run_headless(pod):
    rec = agent_runner.start("A7", "FAKECO", pod)
    assert rec["status"] == "interactive"
    assert "claude '/a7-synthesis-coach FAKECO'" in rec["message"]
    assert not (pod / "fake_claude_args.json").exists()


def test_one_run_at_a_time(pod):
    (pod / "runs").mkdir()
    (pod / "runs" / ".running").write_text("123")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["status"] == "busy"


def test_missing_claude_is_explained(pod, monkeypatch):
    monkeypatch.setenv("POD_CLAUDE", "")
    monkeypatch.setattr(agent_runner.shutil, "which", lambda _: None)
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["status"] == "failed" and "not installed" in rec["message"]


def test_signed_out_claude_gets_a_plain_hint(pod, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "loggedout")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["status"] == "failed" and rec.get("not_logged_in")
    assert "/login" in rec["message"] and "not signed in" in rec["message"]


def test_pod_run_on_practice_company_points_to_sandbox(pod):
    shutil.copytree(pod / "names" / "FAKECO", pod / "examples" / "FAKEDEMO")
    out = []
    pod_cli.run_name("FAKEDEMO", pod, out=out.append)
    assert "practice company" in "\n".join(out) and "skill_eval.py prepare" in "\n".join(out)


# ---------- 12 steps and pod run ----------

def test_walk_has_twelve_steps_and_waits_on_you(pod):
    steps = pod_steps.walk(pod / "names" / "FAKEMART", pod)
    assert [s.num for s in steps] == list(range(1, 13))
    s2 = steps[1]
    assert s2.state in ("done", "you")
    fakeco = pod_steps.walk(pod / "names" / "FAKECO", pod)
    assert fakeco[2].state == "ready" and "A4" in fakeco[2].agents


def test_pod_run_runs_facts_before_first_read(pod):
    """A2 is facts only: Run all ready starts it even though step 2 (your first read) is still yours."""
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    out = []
    code = pod_cli.run_name("FAKEMART", pod, yes=True, out=out.append)
    assert code == 2
    assert "/a2-fact-builder FAKEMART" in json.loads((pod / "fake_claude_args.json").read_text())[1]


def test_pod_run_stops_at_first_read(pod):
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    import shutil
    shutil.rmtree(pod / "names" / "FAKEMART" / "raw")
    out = []
    code = pod_cli.run_name("FAKEMART", pod, yes=True, out=out.append)
    assert code == 2
    text = "\n".join(out)
    assert "STOP: this step is yours" in text and "first_read.md" in text
    assert not (pod / "fake_claude_args.json").exists()


def test_pod_run_runs_ready_agents_then_stops(pod):
    out = []
    code = pod_cli.run_name("FAKECO", pod, yes=True, out=out.append, max_agents=1)
    assert code == 2
    assert (pod / "names" / "FAKECO" / "agents" / "credibility_card.md").exists()


def test_pod_run_asks_before_each_agent(pod, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "n")
    out = []
    assert pod_cli.run_name("FAKECO", pod, yes=False, out=out.append) == 2
    assert "Not run" in "\n".join(out)
    assert not (pod / "fake_claude_args.json").exists()


# ---------- the app ----------

ORDER_WORDS = re.compile(r"\b(buy|sell|order|orders|place|execute|submit|position size)\b", re.I)


def test_app_page_has_no_trade_controls(pod):
    html = pod_app.page(pod)
    for btn in re.findall(r"<button[^>]*>(.*?)</button>", html, re.S):
        assert not ORDER_WORDS.search(btn), btn
    assert not re.search(r"/api/(?:order|trade|buy|sell)", html, re.I)
    assert "alpaca.markets" not in html
    assert check_agent_output.trade_talk(re.sub(r"<[^>]+>", " ", html)) == []
    assert "All 12 steps" in html and 'id="workshop"' in html and "Add data" in html


def test_app_tools_never_write_your_files():
    src = (Path(pod_app.__file__)).read_text() + Path(pod_cli.__file__).read_text()
    for f in ("first_read.md", "thesis.md", "bottleneck_map.md", "worldview.md"):
        assert not re.search(rf"{re.escape(f)}['\"]\)?\.write", src)
    assert "orders" not in src and "paper-api" not in src


def test_upload_goes_through_filer_and_lock(pod):
    res = pod_app.do_upload(pod, "FAKECO transcript Q4 2026.txt", b"FakeCo Q4 2026 earnings call transcript. FAKE.\n")
    assert res["ok"], res
    filed = list((pod / "names" / "FAKECO" / "raw").rglob("*transcript Q4 2026.txt"))
    assert len(filed) == 1
    assert (pod / "names" / "FAKECO" / "raw_manifest.json").exists()
    assert not any((pod / "inbox").iterdir())


def test_upload_with_ticker_hint_and_bad_names(pod):
    res = pod_app.do_upload(pod, "Q4 2026 earnings call transcript.txt", b"Earnings call transcript (FAKE)\n", "FAKEMART")
    assert res["ok"], res
    assert "FAKEMART" in res["message"]
    assert not pod_app.do_upload(pod, "../../etc/passwd", b"x", "NOPE")["ok"]
    assert pod_app.safe_name("../../.bashrc") is None
    assert pod_app.safe_name("a/b/c.pdf") == "c.pdf"


def test_unplaceable_upload_stays_in_inbox(pod):
    res = pod_app.do_upload(pod, "random notes.txt", b"nothing to see\n")
    assert not res["ok"] and "inbox" in res["message"]
    assert (pod / "inbox" / "random notes.txt").exists()


def test_stamp_changes_when_a_file_changes(pod):
    a = pod_app.stamp(pod)
    (pod / "names" / "FAKECO" / "notes" / "extra.md").write_text("new\n")
    assert pod_app.stamp(pod) != a


def test_server_local_only_and_csrf_guard(pod):
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    srv = pod_app.make_server(pod, 0)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base = f"http://127.0.0.1:{port}"
        assert b"Workshop" in urllib.request.urlopen(base + "/").read()
        assert "stamp" in json.loads(urllib.request.urlopen(base + "/api/stamp").read())
        req = urllib.request.Request(base + "/api/run", data=b'{"agent":"A4","ticker":"FAKECO"}', method="POST")
        with pytest.raises(urllib.error.HTTPError) as ex:   # no X-Pod header: refused
            urllib.request.urlopen(req)
        assert ex.value.code == 403
        req = urllib.request.Request(base + "/", headers={"Host": "evil.example"})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(req)
        req = urllib.request.Request(base + "/api/run", data=b'{"agent":"A6","ticker":"FAKEMART"}', method="POST",
                                     headers={"X-Pod": "1"})
        res = json.loads(urllib.request.urlopen(req).read())
        assert not res["ok"] and "BLOCKED" in res["message"]
        assert not (pod / "fake_claude_args.json").exists()
    finally:
        srv.shutdown()
        srv.server_close()


def test_static_dashboard_still_read_only(pod):
    html = dashboard.render(dashboard.gather(pod, __import__("datetime").date(2026, 12, 4)))
    assert "<button" not in html and "fetch(" not in html


# ---------- Telesto Research version: Today, queue, open, new name ----------

def test_today_screen_lists_what_needs_you(pod):
    (pod / "names" / "FAKEMART" / "notes" / "first_read.md").write_text("# first read\nDate started: YYYY-MM-DD\n")
    html = pod_app.page(pod)
    assert "Telesto Research" in html and 'id="today"' in html
    tabs = re.findall(r'<nav class="tabs"[^>]*>(.*?)</nav>', html)[0]
    assert re.findall(r'href="#(\w+)"', tabs) == ["today", "names", "book", "desk", "workshop"]   # 5 tabs, Today first
    assert "Step 2: Your first read" in html and "editFile('names/FAKEMART/notes/first_read.md')" in html
    assert "Run all ready" in html


def test_open_only_pod_files(pod, monkeypatch):
    monkeypatch.setattr(pod_app.sys, "platform", "linux")
    assert pod_app.open_path(pod, "names/FAKECO/thesis.md")["ok"]
    assert pod_app.open_path(pod, "names/FAKECO/raw/")["ok"]
    for bad in ("../../etc/passwd", "/etc/passwd", "tools/pod_app.py", "names/../tools/x.md", "names/FAKECO/nope.md", ""):
        assert not pod_app.open_path(pod, bad)["ok"], bad


def test_new_name_from_the_app(pod):
    res = pod_app.create_name(pod, "fakenew", "", "FakeNew Corp")
    assert res["ok"], res
    assert (pod / "names" / "FAKENEW" / "notes" / "first_read.md").exists()
    assert "FAKENEW,FakeNew Corp" in (pod / "watchlist.csv").read_text()
    assert not pod_app.create_name(pod, "FAKENEW")["ok"]
    assert not pod_app.create_name(pod, "bad ticker!")["ok"]
    assert not pod_app.create_name(pod, "OTHER", "no_such_pack")["ok"]


def test_queue_runs_jobs_one_at_a_time(pod):
    q = pod_app.Queue(pod)
    q.add({"kind": "agent", "agent": "A4", "ticker": "FAKECO"})
    q.add({"kind": "agent", "agent": "A4", "ticker": "FAKECO"})   # duplicate ignored (or already running)
    q.thread.join(timeout=30)
    runs = agent_runner.list_runs(pod)
    assert len(runs) == 1 and runs[0]["check"] == "PASS"
    assert q.snapshot() == (None, [])


def test_run_all_walks_steps_and_stops_at_your_step(pod):
    q = pod_app.queue_for(pod)
    res = pod_app.start_all(pod, "FAKECO")
    assert res["ok"], res
    q.thread.join(timeout=60)
    assert (pod / "names" / "FAKECO" / "agents" / "credibility_card.md").exists()
    assert q.history and "FAKECO" in q.history[-1]


def test_plain_pod_command_starts_the_app(pod, monkeypatch):
    called = {}
    monkeypatch.setattr(pod_app, "serve", lambda p, port, open_browser: called.setdefault("ok", (p, port)) and 0)
    assert pod_cli.main(["--pod", str(pod)]) == 0
    assert called["ok"][1] == 8765
