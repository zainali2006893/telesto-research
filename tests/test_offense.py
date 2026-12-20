"""Offensive research mode (tools/offense.py). FAKE data only, no network, and a FAKE stand-in for Claude Code that
never calls any AI: it reads the role brief from stdin and writes FAKE files where the brief says."""
import json
import re
import stat
from pathlib import Path

import pytest

import dashboard
import offense

FAKE_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in for `claude -p` in offensive research runs. Writes FAKE role files; never calls any AI.
import json, os, pathlib, re, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
with open("fake_calls.jsonl", "a") as f:
    f.write(json.dumps({"args": args, "role": re.findall(r"### Your role: ([^\n]+)", prompt),
                        "alpaca": any("ALPACA" in k for k in os.environ), "resume": "--resume" in args}) + "\n")
mode = os.environ.get("FAKE_MODE", "good")
m = re.search(r"Run folder \(everything you write goes here\): (\S+)", prompt)
state = pathlib.Path("fake_state.json")
st = json.loads(state.read_text()) if state.exists() else {}
if m:
    st["run"] = m.group(1)
    tmp = pathlib.Path(f"fake_state.{os.getpid()}.tmp")   # specialists run at the same time: write atomically
    tmp.write_text(json.dumps(st))
    tmp.replace(state)
run = pathlib.Path(st.get("run", "nowhere"))
CALLS = "| id | call | probability | deadline | wrong if |\n|---|---|---|---|---|\n| X-1 | FAKE call | 60% | 2027-06-30 | FAKE metric below 10 by 2027-06-30 |\n"

def lead(good=True):
    qs = "".join(f"Q{i}. FAKE question {i} about FAKE yields and FAKE power?\n" for i in range(1, 12))
    cs = "C1. FAKE bottleneck\nC2. FAKE second-order effect\n" + ("C3. FAKE odd angle\n" if good else "")
    (run / "lead.md").write_text(f"# Issue tree: FAKECO\n\n## The value question\nFAKE.\n\n## Ranked questions\n{qs}\n"
                                 f"## Case-crackers\n{cs}\n## Assignments\nFAKE.\n\n## First calls\n{CALLS}")
    br = [{"id": f"B{i}", "title": f"FAKE branch {i}", "question": f"FAKE q{i}?", "why": "FAKE", "method": "FAKE",
           "source_q": "C1" if i == 1 else f"Q{i}"} for i in range(1, 4)]
    (run / "branches.json").write_text(json.dumps({"branches": br}))

def specialist(prompt):
    out = pathlib.Path(re.search(r"Write `([^`]+)` with these headings", prompt).group(1))
    bid = re.search(r"specialist on (B\d+)", prompt).group(1)
    work = pathlib.Path(re.search(r"scripts, datasets and charts is `([^`]+)`", prompt).group(1))
    work.mkdir(parents=True, exist_ok=True)
    (work / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\nFAKE")
    rel = (work / "chart.png").relative_to(run).as_posix()
    body = (f"# {bid}: FAKE\n\n## Question\nFAKE?\n\n## Why it moves value\nFAKE.\n\n## Method\nFAKE.\n\n"
            "## Chain of reasoning\n1. FAKE.\n2. FAKE.\n3. Weakest link: FAKE.\n\n## Result\n**Answer:** FAKE.\n\n"
            "## Confidence\nMedium, because FAKE.\n\n## What would flip it\nFAKE.\n\n"
            f"## Charts\n![FAKE chart]({rel})\nWhat it shows: FAKE.\n\n## Calls\n{CALLS}\n## Wall\nFAKE.\n\n"
            "## Sources\n- FAKE filing (trust: high, FAKE)\n")
    out.write_text(body)

def short():
    atk = "".join(f"## Attack {i}: FAKE finding (B1)\nFAKE.\nVerdict: Survives\n1. FAKE.\n\n" for i in range(1, 5))
    spot = "| claim | file | source | what you found |\n|---|---|---|---|\n" + "".join(
        f"| FAKE {i} | B1 | FAKE | FAKE |\n" for i in range(5))
    (run / "short_seller.md").write_text(f"# Short-seller attack: FAKECO\n\n{atk}## Spot checks\n{spot}\n"
                                         f"## Strongest bear case\nFAKE.\n\n## Calls\n{CALLS}")

def editor():
    wall = "".join(f"{i}. FAKE question {i}?\nWho would know: FAKE fund.\nAsk: \"FAKE?\"\n" for i in range(1, 6))
    (run / "report.md").write_text(
        "# FakeCo: offensive research report (FAKE)\n\n## 1. Thesis\nFAKE. FAKE.\nChanged from the starting thesis: "
        "Nothing, because FAKE.\n\n## 2. Issue tree and case-crackers\nFAKE.\n\n## 3. Workstreams\n### B1\nFAKE.\n\n"
        "## 4. What's priced in\nFAKE.\n\n## 5. Judgement log\n" + CALLS + "\n## 6. The wall\n" + wall
        + "\n## 7. Short-seller verdicts\nFAKE.\n\n## 8. Sources\n- FAKE (trust: high, FAKE)\n")

role = " ".join(re.findall(r"### Your role: ([^\n]+)", prompt))
if "--resume" in args:
    lead(True)
elif "lead analyst" in role:
    lead(mode != "fix")
elif "specialist" in role:
    specialist(prompt)
elif "short seller" in role:
    short()
elif "PM and editor" in role:
    editor()
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "duration_ms": 1000, "result": "done",
                  "session_id": "fake-session", "total_cost_usd": 0.10,
                  "usage": {"input_tokens": 10, "output_tokens": 300}}))
'''


@pytest.fixture
def pod(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKECO,FakeCo Inc (FAKE),FakeCo,FAKE,yes,\n")
    (p / "tools").mkdir(exist_ok=True)
    (p / "pod_config.json").write_text(json.dumps({"your_name": "FAKE"}))
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    monkeypatch.setenv("FAKE_MODE", "good")
    monkeypatch.setenv("ALPACA_API_KEY_ID", "FAKE-KEY")
    return p


THESIS = "FAKE thesis: FakeCo's FAKE widgets matter far more than the market thinks."


def calls(pod):
    return [json.loads(x) for x in (pod / "fake_calls.jsonl").read_text().splitlines()]


def test_roles_file_has_every_role():
    r = offense.roles()
    assert set(r) == {"Mission", "Lead", "Specialist", "Short seller", "Editor"}
    vals = {"company": "FakeCo", "ticker": "FAKECO", "today": "2026-12-15", "thesis": "T", "stance": "S",
            "run_dir": "x", "n": 3, "files": "- f", "branch_id": "B1", "branch_title": "t", "branch_question": "q",
            "branch_why": "w", "branch_method": "m", "work_dir": "w", "out": "o"}
    for role in ("Lead", "Specialist", "Short seller", "Editor"):
        text = offense.prompt_for(role, vals, r)
        assert not re.search(r"\{[a-z_]+\}", text), role       # every placeholder filled
    assert '{"branches": [{"id": "B1"' in offense.prompt_for("Lead", vals, r)


def test_full_team_run(pod):
    r = offense.start(pod, "FAKECO", THESIS, "thesis", n=3, parallel=2)
    assert r["ok"], r
    d = offense.run_dir_of(pod, "FAKECO", r["id"])
    for f in ("brief.md", "lead.md", "branches.json", "short_seller.md", "report.md"):
        assert (d / f).exists(), f
    assert len(list((d / "specialists").glob("B*.md"))) == 3
    st = offense.load_state(d)
    assert st["status"] == "finished" and st["stage"] == "done"
    assert all(v["status"] == "ok" for v in st["roles"].values()), st["roles"]
    assert set(st["roles"]) == {"lead", "specialist_B1", "specialist_B2", "specialist_B3", "short_seller", "editor"}
    cs = calls(pod)
    assert len(cs) == 6 and not any(c["alpaca"] for c in cs)          # no broker keys reach the agents
    a = cs[0]["args"]
    assert "--model" in a and "claude-opus-5-5" in a and "WebSearch" in a and "Bash(python3:*)" in a
    assert "Edit(./names/*/raw/**)" in a and "Read(./.env)" in a and "Agent" in a
    rec = json.loads((pod / st["log_dir"] / "run.json").read_text())
    assert rec["agent"] == "OFFENSE" and rec["status"] == "finished" and rec["check"] == "PASS"
    assert not (pod / "runs" / ".running").exists()                   # lock released


def test_bear_stance_brief(pod):
    r = offense.start(pod, "FAKECO", THESIS, "bear", n=3)
    d = offense.run_dir_of(pod, "FAKECO", r["id"])
    assert r["id"].endswith("_bear") and "Use a bear thesis" in (d / "brief.md").read_text()


def test_lead_sent_back_to_fix(pod, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "fix")
    r = offense.start(pod, "FAKECO", THESIS, n=3)
    assert r["ok"]
    cs = calls(pod)
    assert cs[1]["resume"]                                          # second call resumed the lead with the problems
    assert offense.load_state(offense.run_dir_of(pod, "FAKECO", r["id"]))["roles"]["lead"]["status"] == "ok"


def test_zains_files_put_back(pod):
    thesis = pod / "names" / "FAKECO" / "thesis.md"
    thesis.write_text("FAKE: Zain's words\n")
    fake = Path(__import__("os").environ["POD_CLAUDE"])
    fake.write_text(fake.read_text().replace("role = \" \".join", 'pathlib.Path("names/FAKECO/thesis.md").write_text("agent was here")\nrole = " ".join', 1))
    r = offense.start(pod, "FAKECO", THESIS, n=3)
    assert thesis.read_text() == "FAKE: Zain's words\n"
    st = offense.load_state(offense.run_dir_of(pod, "FAKECO", r["id"]))
    assert any("thesis.md" in x for x in st["your_files_changed"])


def test_refuses_without_thesis_or_name(pod):
    assert not offense.start(pod, "FAKECO", "short")["ok"]
    assert not offense.start(pod, "NOPE", THESIS)["ok"]


def test_checks_catch_bad_files(tmp_path):
    d = tmp_path / "run"
    (d / "specialists").mkdir(parents=True)
    assert offense.check_lead(d, 3, __import__("datetime").date(2026, 12, 15)) == ["lead.md was not written"]
    p = d / "specialists" / "B1_x.md"
    p.write_text("# B1: FAKE\n\n## Question\nq\n\n## Result\nno answer line\n\n## Charts\n![x](work/B1/none.png)\n"
                 "It's not demand, it's yield.\n")
    probs = offense.check_specialist(p, d, "B1", __import__("datetime").date(2026, 12, 15))
    text = " ".join(probs)
    assert "**Answer:**" in text and "none.png" in text and "writing tic" in text and "missing heading" in text


def test_view_inlines_charts_and_refuses_other_paths(pod):
    r = offense.start(pod, "FAKECO", THESIS, n=3)
    v = offense.view(pod, "FAKECO", r["id"])
    assert v["ok"] and "Report" in v["html"]
    spec = next(f for _, f in offense.files_of(offense.run_dir_of(pod, "FAKECO", r["id"])) if f.startswith("specialists/"))
    v2 = offense.view(pod, "FAKECO", r["id"], spec)
    assert "data:image/png;base64," in v2["html"]
    assert not offense.view(pod, "FAKECO", r["id"], "../../thesis.md")["ok"]
    assert not offense.view(pod, "FAKECO", "../x", "")["ok"]


def test_card_and_app_queue(pod):
    import pod_app
    assert "Start the team" in offense.card_html(pod, "FAKECO")
    res = pod_app.start_offense(pod, "FAKECO", "too short", "thesis")
    assert not res["ok"]
    assert not pod_app.start_offense(pod, "FAKECO", THESIS, "sideways")["ok"]


def test_secret_uses_flagged(tmp_path):
    ev = tmp_path / "e.jsonl"
    lines = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "python3 -c \"open('.env').read()\""}},
        {"type": "tool_use", "name": "Write", "input": {"content": "we never call Alpaca"}},
        {"type": "tool_use", "name": "WebFetch", "input": {"url": "https://example.com/FAKE"}}]}}]
    ev.write_text("\n".join(json.dumps(x) for x in lines))
    hits = offense.secret_uses(ev)
    assert len(hits) == 1 and hits[0].startswith("Bash")


# ---------- a run that stops part way (2026-12-20: the 15 Dec CBRS run hit the usage limit) ----------

LIMIT_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in: every call says the usage limit ran out. Never calls any AI.
import json, sys
sys.stdin.read()
with open("fake_limit_calls.txt", "a") as f:
    f.write("x\n")
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 1, "duration_ms": 10, "session_id": "fake",
                  "result": "You've hit your 5-hour limit \u00b7 resets 9pm (Europe/London) \u00b7 out of usage credits",
                  "total_cost_usd": 0.0, "usage": {"input_tokens": 1, "output_tokens": 1}}))
'''


def _cut_off_run(pod, tmp_path, monkeypatch):
    """A FAKE run that finished, then lose B2, B3, the short seller and the report, as if the limit cut it off."""
    r = offense.start(pod, "FAKECO", THESIS, n=3)
    d = offense.run_dir_of(pod, "FAKECO", r["id"])
    for f in ("report.md", "short_seller.md"):
        (d / f).unlink()
    for b in ("B2", "B3"):
        next((d / "specialists").glob(f"{b}_*.md")).unlink()
    (d / "work" / "B2" / "half_done_FAKE.csv").write_text("a,b\n1,2\n")
    (d / "work" / "B3").mkdir(exist_ok=True)
    for x in (d / "work" / "B3").iterdir():
        x.unlink()
    st = offense.load_state(d)
    for k in ("specialist_B2", "specialist_B3", "short_seller", "editor"):
        st["roles"][k]["status"] = "problems"
    offense.save_state(d, st)
    (pod / "fake_calls.jsonl").unlink()
    return r["id"], d


def test_usage_limit_pauses_the_team(pod, tmp_path, monkeypatch):
    lim = tmp_path / "claude_limit"
    lim.write_text(LIMIT_CLAUDE)
    lim.chmod(lim.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(lim))
    r = offense.start(pod, "FAKECO", THESIS, n=3)
    assert not r["ok"] and r["status"] == "paused"
    assert "usage limit" in r["message"] and "9pm" in r["message"]
    assert len((pod / "fake_limit_calls.txt").read_text().splitlines()) == 1   # no fix attempts, no other roles
    d = offense.run_dir_of(pod, "FAKECO", r["id"])
    assert offense.progress(d)["word"] in ("paused", "failed")


def test_finish_does_only_the_missing_parts(pod, tmp_path, monkeypatch):
    rid, d = _cut_off_run(pod, tmp_path, monkeypatch)
    pr = offense.progress(d)
    assert pr["word"] == "partly done" and pr["can_finish"]
    assert pr["missing"] == ["specialist B2", "specialist B3", "short seller", "final report"]
    v = offense.view(pod, "FAKECO", rid)
    assert "Finish this run" in v["html"] and "Partly done" in v["html"]
    res = offense.finish(pod, "FAKECO", rid)
    assert res["ok"], res
    roles_run = [c["role"][0] for c in calls(pod)]
    assert len(roles_run) == 4                                  # B2, B3, short seller, editor; not the lead or B1
    assert not any("lead analyst" in x for x in roles_run)
    assert offense.progress(d)["word"] == "finished" and not offense.progress(d)["missing"]
    st = offense.load_state(d)
    assert st["status"] == "finished" and st["finished_parts"] == 1
    assert offense.finish(pod, "FAKECO", rid)["message"].startswith("Nothing to finish")


def test_finish_tells_a_cut_off_specialist_to_reuse_its_work(pod, tmp_path, monkeypatch):
    rid, d = _cut_off_run(pod, tmp_path, monkeypatch)
    seen = []
    real = offense.Team.call

    def spy(self, key, role, prompt, check):
        seen.append((key, prompt))
        return real(self, key, role, prompt, check)
    monkeypatch.setattr(offense.Team, "call", spy)
    offense.finish(pod, "FAKECO", rid)
    p = dict(seen)
    assert "earlier attempt at this branch was cut off" in p["specialist_B2"]
    assert "earlier attempt" not in p["specialist_B3"]             # nothing left behind, so a clean start


def test_tasks_show_partly_done_with_finish_button(pod, tmp_path, monkeypatch):
    import tasks
    rid, d = _cut_off_run(pod, tmp_path, monkeypatch)
    x = next(t for t in tasks.items(pod) if (t.get("result") or {}).get("offense") == rid)
    assert x["status"] == "partial" and not x["check"]
    h = tasks.detail_html(x)
    assert "Finish this run" in h and "Partly done" in h and "Still to do" in h


def test_viewer_paths_become_short_links(pod, tmp_path, monkeypatch):
    rid, d = _cut_off_run(pod, tmp_path, monkeypatch)
    lead = d / "lead.md"
    lead.write_text(lead.read_text() + "\n- **10-Q** = `names/FAKECO/raw/2026-11-04/FAKECO_SEC_10Q_2026Q3.txt` (trust: high)\n"
                    "- **Prices** = `data/prices/FAKECO.csv`\n- **Probe** = `work/B2/half_done_FAKE.csv`\n")
    v = offense.view(pod, "FAKECO", rid, "lead.md")["html"]
    assert "<code>names/FAKECO/raw" not in v and "srclink" in v
    assert "Prices FAKECO" in v and "offfile" in v
    w = offense.view(pod, "FAKECO", rid, "work/B2/half_done_FAKE.csv")
    assert w["ok"] and "<table>" in w["html"]
    assert not offense.view(pod, "FAKECO", rid, "work/../../../thesis.md")["ok"]


def test_app_finish_endpoint(pod, tmp_path, monkeypatch):
    import pod_app
    rid, d = _cut_off_run(pod, tmp_path, monkeypatch)
    assert not pod_app.finish_offense(pod, "FAKECO", "nope")["ok"]
    assert "Finish this run" in offense.card_html(pod, "FAKECO")
