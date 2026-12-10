"""In-app writing (tools/editor.py) and agent conversations (tools/agent_chat.py). FAKE data only, no network, no AI:
a FAKE stand-in for Claude Code answers the chat."""
import datetime as dt
import json
import stat

import pytest

import agent_chat
import dashboard
import editor
import pod_app

NOW = dt.datetime(2026, 12, 6, 9, 30)

FAKE_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in for `claude -p ... --output-format json`, used only by tests.
import json, os, pathlib, sys
args = sys.argv[1:]
log = pathlib.Path("fake_chat_calls.jsonl")
with open(log, "a") as f:
    f.write(json.dumps({"args": args, "env": os.environ.get("ENABLE_CLAUDEAI_MCP_SERVERS", "")}) + "\n")
prompt = args[args.index("-p") + 1]
mode = os.environ.get("FAKE_MODE", "good")
if mode == "loggedout":
    print("Not logged in · Please run /login"); sys.exit(1)
sid = args[args.index("--resume") + 1] if "--resume" in args else "fake-session-1"
if prompt.startswith("/"):
    reply = "FAKE coach: I'll ask one question at a time. What is the call, in one sentence?"
    if "Title:" in prompt:
        reply += "\nTitle: FAKE memory pricing call"
else:
    reply = "FAKE coach: you said '" + prompt[:40] + "'. Who is on the other side?"
if mode == "tradetalk":
    reply += "\nYou should buy now."
if mode == "sneaky":
    pathlib.Path("names/FAKECO/thesis.md").write_text("agent words that must never stay\n")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": reply, "session_id": sid}))
'''


@pytest.fixture
def pod(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKECO,FakeCo Inc (FAKE),FakeCo,FAKE,yes,\n")
    (p / "skills").mkdir()
    (p / "desk").mkdir()
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    monkeypatch.setenv("FAKE_MODE", "good")
    return p


def fresh_name(pod, t="FAKENEW"):
    (pod / "names" / t / "notes").mkdir(parents=True)
    return t


# ---------- editor ----------

def test_first_read_template_then_auto_date(pod):
    t = fresh_name(pod)
    r = editor.load(pod, f"names/{t}/notes/first_read.md")
    assert not r["exists"] and "Date started: YYYY-MM-DD" in r["text"] and f"# {t} first read" in r["text"]
    # saving the untouched template does not date it: no words of yours yet
    s = editor.save(pod, r["path"], r["text"], r["version"], NOW)
    assert s["ok"] and "YYYY-MM-DD" in s["text"]
    text = s["text"].replace("## What I think is going on\n",
                             "## What I think is going on\nFAKE: demand for the FAKE widget is outrunning supply.\n")
    s2 = editor.save(pod, r["path"], text, s["version"], NOW)
    assert s2["ok"] and "Dated 2026-12-06" in s2["message"]
    saved = (pod / "names" / t / "notes" / "first_read.md").read_text()
    assert "Date started: 2026-12-06" in saved and "FAKE widget" in saved
    more = s2["text"].replace("supply.\n", "supply. FAKE: three plants come online in 2027 and pricing holds because "
                              "nobody else can build the FAKE widget at scale this year.\n")
    s3 = editor.save(pod, r["path"], more, s2["version"], NOW)
    assert "Steps open now: fact base" in s3["gate"]


def test_a_set_date_never_moves(pod):
    p = "names/FAKECO/notes/first_read.md"
    r = editor.load(pod, p)
    assert "YYYY-MM-DD" not in r["text"]
    before = editor.load(pod, p)["text"]
    s = editor.save(pod, p, r["text"] + "\nFAKE: one more thought.\n", r["version"], NOW + dt.timedelta(days=30))
    assert s["ok"] and "Dated" not in s["message"]
    import re
    assert re.findall(r"Date started:.*", before) == re.findall(r"Date started:.*", s["text"])


def test_conflict_backup_and_refusals(pod):
    p = "names/FAKECO/thesis.md"
    r = editor.load(pod, p)
    (pod / p).write_text((pod / p).read_text() + "\nchanged in Zain's own editor\n")
    s = editor.save(pod, p, "my new text\n", r["version"], NOW)
    assert not s["ok"] and s["conflict"]
    r = editor.load(pod, p)
    s = editor.save(pod, p, r["text"] + "\nFAKE: another line.\n", r["version"], NOW)
    assert s["ok"] and s["backup"].startswith("runs/edits/2026-12-06/")
    assert "changed in Zain's own editor" in (pod / s["backup"]).read_text()
    for bad in ["names/FAKECO/agents/fact_base.md", "names/FAKECO/raw/x.txt", "names/FAKECO/notes/journal.md",
                "names/../etc/passwd", "names/NOPE/thesis.md", ".env", "desk/sparring/x.md"]:
        out = editor.save(pod, bad, "x\n", "new", NOW)
        assert not out["ok"], bad
    assert not editor.save(pod, p, "   ", editor.load(pod, p)["version"], NOW)["ok"]


def test_rules_sheet_and_memo_checks(pod):
    p = "names/FAKECO/rules_sheet.md"
    r = editor.load(pod, p)
    row = "| kill | drawdown from entry | >= | 20% | any time |\n"
    vague = r["text"].replace(row, row + "| kill | revenue growth | slows | a lot | soon |\n")
    s = editor.save(pod, p, vague, r["version"], NOW)
    assert s["ok"]   # your words are always saved; problems are shown, not blocking
    assert any(w.startswith("Rules sheet") for w in s["warnings"])
    coach = (pod / "names/FAKECO/agents/coach_notes.md").read_text().splitlines()
    run = next(ln for ln in coach if len(ln.split()) >= 12 and not ln.startswith(("#", "|", "<", " "))).split()[:14]
    m = "names/FAKECO/memo.md"
    r = editor.load(pod, m)
    s = editor.save(pod, m, r["text"] + "\n" + " ".join(run) + "\n", r["version"], NOW)
    assert s["ok"] and any("coach" in w for w in s["warnings"])


def test_app_routes_editable_files_to_the_editor(pod):
    html = pod_app.page(pod)
    assert "editFile('names/FAKECO/notes/first_read.md')" in html
    assert "openFile('names/FAKECO/agents/')" in html            # folders still open in Finder
    assert "openTerm" not in html and "osascript" not in pod_app.APP_JS
    assert "<aside id='drawer'>" in html


# ---------- chat ----------

def calls(pod):
    return [json.loads(x) for x in (pod / "fake_chat_calls.jsonl").read_text().splitlines()]


def test_chat_starts_resumes_and_keeps_guards(pod):
    c = agent_chat.start(pod, "A7", "FAKECO", "before", wait=True, now=NOW)
    assert c["session_id"] == "fake-session-1" and c["status"] == "idle"
    assert c["messages"][0]["who"] == "agent" and "one question at a time" in c["messages"][0]["text"]
    c = agent_chat.send(pod, c["id"], "FAKE: the call is that demand outruns supply", wait=True)
    assert [m["who"] for m in c["messages"]] == ["agent", "you", "agent"]
    assert "Who is on the other side?" in c["messages"][-1]["text"]
    first, second = calls(pod)
    assert first["args"][first["args"].index("-p") + 1].startswith("/a7-synthesis-coach FAKECO before\n")
    assert c["title"] == "FAKE: the call is that demand outruns…"   # his first message names it
    assert "--resume" not in first["args"] and second["args"][second["args"].index("--resume") + 1] == "fake-session-1"
    for call in (first, second):
        a = call["args"]
        assert "Edit(./names/*/thesis.md)" in a and "Read(./.env)" in a and "Read(./names/*/raw/**)" in a
        assert call["env"] == "false"                       # no claude.ai connectors in agent turns
    assert (pod / "runs" / "chats" / f"{c['id']}.json").exists()
    assert agent_chat.list_chats(pod)[0]["id"] == c["id"]


def test_chat_puts_your_files_back_and_allows_recommendations(pod, monkeypatch):
    thesis = (pod / "names/FAKECO/thesis.md").read_text()
    c = agent_chat.start(pod, "A7", "FAKECO", wait=True, now=NOW)
    monkeypatch.setenv("FAKE_MODE", "sneaky")
    c = agent_chat.send(pod, c["id"], "FAKE answer", wait=True)
    assert (pod / "names/FAKECO/thesis.md").read_text() == thesis
    assert any("put back" in n for n in c["messages"][-1]["notes"])
    monkeypatch.setenv("FAKE_MODE", "tradetalk")
    c = agent_chat.send(pod, c["id"], "FAKE answer two", wait=True)
    assert not any("house rule 12" in n for n in c["messages"][-1]["notes"])


def test_chat_refusals_and_login_hint(pod, monkeypatch):
    with pytest.raises(agent_chat.ChatError):
        agent_chat.start(pod, "A2", "FAKECO")                # not a conversation agent
    with pytest.raises(agent_chat.ChatError):
        agent_chat.start(pod, "A7", "NOPE")
    with pytest.raises(agent_chat.ChatError):
        agent_chat.start(pod, "A7", "FAKECO", "draft-it-for-me")
    (pod / "names/FAKECO/agents/bear_panel.md").write_text("## FAKE point\nRebuttal:\n")
    with pytest.raises(agent_chat.ChatError, match="BLOCKED"):
        agent_chat.start(pod, "A7", "FAKECO")                 # the Gatekeeper still decides
    monkeypatch.setenv("FAKE_MODE", "loggedout")
    c = agent_chat.start(pod, "A0", "", wait=True, now=NOW)
    assert c["messages"][-1]["error"] and "/login" in c["messages"][-1]["text"]
    with pytest.raises(agent_chat.ChatError):
        agent_chat.send(pod, c["id"], "hello")               # never started, so start a new one


def test_chat_api_shape(pod):
    j = pod_app.chat_api(pod, "start", {"agent": "A0", "ticker": "", "mode": ""})
    assert j["ok"] and j["chat"]["label"].startswith("A0 Sparring partner") and "never" in j["chat"]["help"]
    import time
    for _ in range(50):
        if agent_chat.load(pod, j["chat"]["id"])["status"] == "idle":
            break
        time.sleep(0.1)
    g = pod_app.chat_api(pod, "get", {"id": j["chat"]["id"]})
    assert g["ok"] and g["chat"]["messages"]
    assert not pod_app.chat_api(pod, "get", {"id": "../../etc"})["ok"]


def test_your_save_during_an_agent_turn_is_kept(pod, monkeypatch):
    """You edit your thesis in the app while A7 is thinking: the guard must keep YOUR save, not undo it."""
    import agent_runner as ar
    import time
    before, t0 = ar.snapshot(pod), time.time()
    r = editor.load(pod, "names/FAKECO/thesis.md")
    editor.save(pod, r["path"], r["text"] + "\nFAKE: my own new line.\n", r["version"], NOW)
    (pod / "names/FAKECO/memo.md").write_text("agent words that must never stay\n")      # an agent's edit
    changed = ar.restore(pod, before, pod / "q", since=t0)
    assert "FAKE: my own new line." in (pod / "names/FAKECO/thesis.md").read_text()
    assert "agent words" not in (pod / "names/FAKECO/memo.md").read_text()
    assert changed == ["names/FAKECO/memo.md (changed, put back)"]
    assert "Edit(./runs/**)" in ar.disallowed("A7", "FAKECO")   # agents can't fake a save record


def test_chat_turns_are_capped_and_long_chats_get_a_hint(pod, monkeypatch):
    monkeypatch.setattr(agent_chat, "LONG_CHAT", 3)
    c = agent_chat.start(pod, "A7", "FAKECO", "before", wait=True, now=NOW)
    c = agent_chat.send(pod, c["id"], "FAKE: first answer", wait=True)
    a = calls(pod)[-1]["args"]
    assert a[a.index("--max-turns") + 1] == str(agent_chat.TURN_CAP) and "Agent" in a and "--settings" in a
    assert any("press New conversation" in n for n in c["messages"][-1]["notes"])
    c = agent_chat.send(pod, c["id"], "FAKE: second answer", wait=True)
    assert not any("New conversation" in n for n in c["messages"][-1]["notes"])   # said once


def test_chat_first_message_goes_with_the_opening_and_names_it(pod):
    c = agent_chat.start(pod, "A7", "FAKECO", "before", wait=True, now=NOW, first="FAKE: is memory pricing peaking?")
    assert [m["who"] for m in c["messages"]] == ["you", "agent"]
    assert len(calls(pod)) == 1                                   # one call, not two
    assert "Zain's first message:\nFAKE: is memory pricing peaking?" in calls(pod)[0]["args"][calls(pod)[0]["args"].index("-p") + 1]
    assert c["title"] == "FAKE memory pricing call" and c["title_by"] == "agent"
    assert "Title:" not in c["messages"][-1]["text"]
    c = agent_chat.rename(pod, c["id"], "My FAKE name")
    c = agent_chat.send(pod, c["id"], "FAKE follow-up", wait=True)
    assert agent_chat.load(pod, c["id"])["title"] == "My FAKE name"   # never overwritten


def test_chat_titles_and_dates():
    assert agent_chat.auto_title("**Why** did CBRS gross margin fall so much in the third quarter?") == \
        "Why did CBRS gross margin fall so…"
    assert agent_chat.take_title("Answer here.\n\nTitle: CBRS margin drop\n") == ("Answer here.", "CBRS margin drop")
    assert agent_chat.take_title("No title line") == ("No title line", "")
    today = dt.date(2026, 12, 9)
    assert agent_chat.when({"started": "2026-12-09T14:05:00"}, today) == "Today 14:05"
    assert agent_chat.when({"started": "2026-12-08T09:00:00"}, today) == "Yesterday"
    assert agent_chat.when({"started": "2026-11-30T09:00:00"}, today) == "30 Nov"
