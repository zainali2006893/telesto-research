"""One-pass agent runs (tools/agent_runner.py, 2026-12-11 token pass). FAKE data only, no network, and a FAKE
stand-in for Claude Code that never calls any AI. New file: no earlier test was changed."""
import json
import stat
from pathlib import Path

import pytest

import agent_runner
import dashboard

ROOT = Path(__file__).resolve().parent.parent

FAKE_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in for `claude -p` in one-pass mode: reads the prompt from stdin, replies with a FAKE file.
import json, os, pathlib, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
calls = pathlib.Path("fake_calls.jsonl")
with open(calls, "a") as f:
    f.write(json.dumps({"args": args, "prompt": prompt,
                        "max_out": os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "")}) + "\n")
n = sum(1 for _ in open(calls))
mode = os.environ.get("FAKE_MODE", "good")
good = ("# Credibility card (FAKE)\n\nManagement answered the questions on the call directly [skip].\n\n"
        "Reasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
bad = good.replace("Reasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n", "")
if mode == "fix" and n == 1:
    reply = bad
elif mode == "never":
    reply = bad
else:
    reply = "```markdown\n" + good + "```" if mode == "fenced" else good
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}}))
print(json.dumps({"type": "result", "subtype": "success", "num_turns": 1, "duration_ms": 2000, "result": reply,
                  "session_id": "fake-one-pass", "total_cost_usd": 0.10,
                  "usage": {"input_tokens": 10, "output_tokens": 300, "cache_read_input_tokens": 0,
                            "cache_creation_input_tokens": 9000}}))
'''


@pytest.fixture
def pod(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\n"
                                     "FAKECO,FakeCo Inc (FAKE),FakeCo,FAKE,yes,\n")
    (p / "desk").mkdir(exist_ok=True)
    (p / "skills").mkdir()
    sk = p / "skills" / "a4-credibility-analyst"
    sk.mkdir()
    (sk / "SKILL.md").write_text("---\nname: a4-credibility-analyst\ndescription: FAKE\n---\n\n"
                                 "# FAKE skill\n\nZain typed: `$ARGUMENTS`. Run `python3 tools/agent_inputs.py`.\n")
    (p / "pod_config.json").write_text(json.dumps({"your_name": "FAKE"}))
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    monkeypatch.setenv("FAKE_MODE", "good")
    return p


def calls(pod):
    f = pod / "fake_calls.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def test_mode_switch_keeps_other_settings(pod):
    assert agent_runner.agent_mode(pod) == "tools"
    assert agent_runner.main(["--pod", str(pod), "--mode", "one-pass"]) == 0
    cfg = json.loads((pod / "pod_config.json").read_text())
    assert cfg == {"your_name": "FAKE", "agent_mode": "one_pass"}
    assert agent_runner.agent_mode(pod) == "one_pass"
    agent_runner.set_mode(pod, "tools")
    assert agent_runner.agent_mode(pod) == "tools"


def test_one_pass_run_hands_over_skill_and_bundle_in_one_message(pod):
    agent_runner.set_mode(pod, "one_pass")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["status"] == "finished" and rec["check"] == "PASS", rec
    assert rec["mode"] == "one_pass" and rec["passes"] == 1
    c = calls(pod)
    assert len(c) == 1
    a, prompt = c[0]["args"], c[0]["prompt"]
    assert a[a.index("--model") + 1] == "claude-opus-5-5"             # Opus 5.5 pinned
    assert a[a.index("--tools") + 1] == ""                             # no file or shell tools
    assert "--strict-mcp-config" in a and "--disable-slash-commands" in a and "--system-prompt-file" in a
    assert "Zain typed: `FAKECO headless`" in prompt and "name: a4-credibility-analyst" not in prompt
    assert "# Inputs for A4" in prompt                                 # the whole bundle is in the message
    assert "names/FAKECO/agents/credibility_card.md" in prompt
    assert c[0]["max_out"] == agent_runner.ONE_PASS_OUTPUT_TOKENS
    out = (pod / "names" / "FAKECO" / "agents" / "credibility_card.md").read_text()
    assert out.startswith("# Credibility card (FAKE)")
    row = json.loads((pod / "runs" / "usage.jsonl").read_text().splitlines()[-1])
    assert row["mode"] == "one_pass" and row["output"] == 300


def test_one_pass_asks_for_a_fix_when_the_check_fails(pod, monkeypatch):
    agent_runner.set_mode(pod, "one_pass")
    monkeypatch.setenv("FAKE_MODE", "fix")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["check"] == "PASS" and rec["passes"] == 2
    c = calls(pod)
    assert len(c) == 2
    assert c[1]["args"][c[1]["args"].index("--resume") + 1] == "fake-one-pass"
    assert "The checker found these problems" in c[1]["prompt"] and "Inputs for A4" not in c[1]["prompt"]
    row = json.loads((pod / "runs" / "usage.jsonl").read_text().splitlines()[-1])
    assert row["output"] == 600 and row["cache_write"] == 18000        # both calls counted


def test_one_pass_fixes_are_capped(pod, monkeypatch):
    agent_runner.set_mode(pod, "one_pass")
    monkeypatch.setenv("FAKE_MODE", "never")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["check"] == "FAIL" and len(calls(pod)) == 1 + agent_runner.ONE_PASS_FIXES


def test_code_fence_round_the_reply_is_dropped(pod, monkeypatch):
    agent_runner.set_mode(pod, "one_pass")
    monkeypatch.setenv("FAKE_MODE", "fenced")
    rec = agent_runner.start("A4", "FAKECO", pod)
    assert rec["check"] == "PASS"
    assert "```" not in (pod / "names" / "FAKECO" / "agents" / "credibility_card.md").read_text()


def test_web_agents_keep_only_the_web_tools():
    a = agent_runner.one_pass_command("A9")
    assert a[a.index("--tools") + 1] == "WebSearch,WebFetch"
    assert "WebSearch" in a[a.index("--allowedTools") + 1:]
    assert int(a[a.index("--max-turns") + 1]) > 2
    b = agent_runner.one_pass_command("A6")
    assert b[b.index("--tools") + 1] == "" and b[b.index("--max-turns") + 1] == "2"


def test_tool_loop_runs_drop_plugin_overhead_and_pin_the_model():
    a = agent_runner.command("A2", "FAKECO")
    assert a[a.index("--model") + 1] == "claude-opus-5-5"
    assert "--strict-mcp-config" in a and a[a.index("--setting-sources") + 1] == "project,local"


def test_every_skill_reads_cleanly_for_one_pass():
    for agent, d in agent_runner.SKILLS.items():
        text = agent_runner.skill_text(agent, "FAKECO headless", ROOT)
        assert text and not text.startswith("---") and "$ARGUMENTS" not in text, agent


def test_helpers_the_skill_names_are_run_by_the_app_and_pasted_in(pod):
    agent_runner.set_mode(pod, "one_pass")
    agent_runner.start("A4", "FAKECO", pod)
    prompt = calls(pod)[0]["prompt"]
    assert "# Helper output the app ran for you" in prompt and "python3 tools/guidance.py names/FAKECO" in prompt
    assert prompt.index("Helper output") < prompt.index("# Your input bundle")


# ---------- speed pass: page cache and saved checker results (new tests; no earlier test changed) ----------

def test_page_cache_serves_the_same_page_until_something_changes(tmp_path):
    import pod_app
    p = dashboard.demo_pod(tmp_path)
    pod_app.cached_page(p)                                               # the first draw fills the pod's own caches
    first = pod_app.cached_page(p)
    assert pod_app.cached_page(p) is first                               # nothing changed: the same page
    pod_app._PAGES.clear()
    assert pod_app.cached_page(p) == first                               # after a restart: read from runs/cache
    (p / "desk").mkdir(exist_ok=True)
    (p / "desk" / "worldview.md").write_text("FAKE: a new line in my worldview\n")
    assert pod_app.cached_page(p) is not first                           # a change: drawn again
    assert pod_app.stamp(p) == pod_app.stamp(p)
    before = pod_app.stamp(p)
    (p / "runs" / "cache" / "x.tmp2").write_text("cache files are not changes")
    assert pod_app.stamp(p) == before


def test_checker_results_survive_a_restart_but_not_a_change(tmp_path, monkeypatch):
    import memo_cache
    import pod_steps
    p = dashboard.demo_pod(tmp_path)
    nd = p / "names" / "FAKECO"
    n = {"calls": 0}
    real = pod_steps.check_agent_output.check

    def counting(*a, **k):
        n["calls"] += 1
        return real(*a, **k)
    monkeypatch.setattr(pod_steps.check_agent_output, "check", counting)
    a = pod_steps.agent_done("A6", nd, p)
    memo_cache.clear()                                                   # as if the app restarted
    assert pod_steps.agent_done("A6", nd, p) == a and n["calls"] == 1
    out = nd / "agents" / "bear_panel.md"
    out.write_text(out.read_text() + "\nFAKE extra line.\n")
    pod_steps.agent_done("A6", nd, p)
    assert n["calls"] == 2
