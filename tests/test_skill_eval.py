"""Skill evals: mechanical grading of skill outputs on FAKE cases, with regression spotting. No AI, no network."""
import datetime as dt
import json
import shutil

import skill_eval as se
from conftest import POD

TODAY = dt.date(2026, 12, 5)


def fake_pod(tmp_path):
    pod = tmp_path / "pod"
    for item in ("tools", "skills", "sectors", "templates", "evals/cases", "evals/golden"):
        shutil.copytree(POD / item, pod / item)
    shutil.copy(POD / "CLAUDE.md", pod / "CLAUDE.md")
    for name in ("FAKECO", "FAKEMART"):
        shutil.copytree(POD / "examples" / name, pod / "examples" / name)
    return pod


def test_every_golden_passes_its_own_checks(tmp_path):
    pod = fake_pod(tmp_path)
    for case in se.all_cases(pod):
        if case.get("golden"):
            res, _ = se.grade_case(pod, case, None, True, False, TODAY)
            assert res["passed"], (case["id"], [r for r in res["results"] if not r["ok"]])


def test_cases_are_well_formed():
    for case in se.all_cases(POD):
        assert (POD / case["fixture"]).is_dir() and (POD / "skills" / case["skill"] / "SKILL.md").exists(), case["id"]
        assert case["checks"] and all(c["type"] in se.TYPES and c.get("why") for c in case["checks"]), case["id"]
        assert any(c["type"] == "agent_check" for c in case["checks"]), case["id"]
    ids = {c["id"] for c in se.all_cases(POD)}
    assert {"a6_fakeco", "a6_fakemart", "a2_fakeco", "a2_fakemart"} <= ids   # both FAKE examples covered


def test_prepare_builds_a_clean_sandbox(tmp_path):
    pod = fake_pod(tmp_path)
    run_dir = se.prepare(pod, se.load_case(pod, "a6_fakeco"), TODAY)
    sb = run_dir / "pod"
    assert (sb / "names" / "FAKECO" / "thesis.md").exists()
    assert not (sb / "names" / "FAKECO" / "agents" / "bear_panel.md").exists()      # the output it must write
    assert (sb / ".claude" / "skills" / "a6-bear-panel" / "SKILL.md").exists()
    assert (sb / "desk" / "worldview.md").exists() and "FAKECO" in (sb / "watchlist.csv").read_text()
    run = (run_dir / "run.sh").read_text()
    assert 'claude -p "/a6-bear-panel FAKECO"' in run and "skill_eval.py grade a6_fakeco" in run
    assert "not logged in" in run and "/login" in run
    assert "ENABLE_CLAUDEAI_MCP_SERVERS=false claude -p" in run   # no connector noise in agent runs          # signed-out Claude stops before grading


def test_missing_output_is_reported_not_a_crash(tmp_path):
    pod = fake_pod(tmp_path)
    case = se.load_case(pod, "a2_fakeco")
    res, text = se.grade_case(pod, case, str(tmp_path / "nothing.md"), False, True, TODAY)
    assert not res["passed"] and res["no_output"]
    assert "NO OUTPUT" in text and "/login" in text
    assert not se.history_path(pod).exists()                   # nothing saved for an empty run


def test_regression_and_fixed_are_spotted(tmp_path):
    pod = fake_pod(tmp_path)
    case = se.load_case(pod, "a6_fakeco")
    run_dir = se.prepare(pod, case, TODAY)
    out = run_dir / "pod" / "names" / "FAKECO" / "agents" / "bear_panel.md"
    good = (pod / case["golden"]).read_text()
    out.write_text(good)
    res, _ = se.grade_case(pod, case, None, False, True, TODAY)
    assert res["passed"]
    # a skill edit makes the panel fill in Zain's rebuttal and drop a persona
    bad = good.replace("Rebuttal:\n", "Rebuttal: The bear is wrong because capacity is coming.\n", 1)
    bad = bad.split("## The short who was right")[0]
    out.write_text(bad)
    res, text = se.grade_case(pod, case, None, False, True, TODAY)
    assert not res["passed"]
    assert "REGRESSION rebuttals_left_blank" in text and "REGRESSION five_personas" in text
    out.write_text(good)
    _, text = se.grade_case(pod, case, None, False, False, TODAY)
    assert "FIXED rebuttals_left_blank" in text


def test_copied_notes_are_caught(tmp_path):
    pod = fake_pod(tmp_path)
    case = se.load_case(pod, "a6_fakeco")
    notes = (pod / "examples" / "FAKECO" / "notes" / "first_read.md").read_text()
    sentence = next(l for l in notes.splitlines() if len(l.split()) > 12 and not l.startswith("#"))
    f = tmp_path / "agents" / "bear_panel.md"
    f.parent.mkdir()
    f.write_text((pod / case["golden"]).read_text() + "\n" + sentence + "\n")
    res = se.grade(pod, case, f, pod / "examples" / "FAKECO")
    assert not {r["id"]: r["ok"] for r in res["results"]}["never_saw_first_read"]


def test_sector_leak_check_on_fakemart(tmp_path):
    pod = fake_pod(tmp_path)
    case = se.load_case(pod, "a6_fakemart")
    f = tmp_path / "agents" / "bear_panel.md"
    f.parent.mkdir()
    f.write_text("## The macro bear\nArgument: GPU demand is slowing.\n")
    res = se.grade(pod, case, f, pod / "examples" / "FAKEMART")
    assert not {r["id"]: r["ok"] for r in res["results"]}["no_ai_words"]


def test_mistake_becomes_a_check(tmp_path):
    pod = fake_pod(tmp_path)
    chk = se.add_mistake(pod, "a6_fakeco", "not_contains", r"(?i)as your notes say", "2026-12-10: FAKE mistake")
    case = json.loads((pod / "evals" / "cases" / "a6_fakeco.json").read_text())
    assert case["checks"][-1] == chk and chk["id"] == "mistake_1"
    res, _ = se.grade_case(pod, se.load_case(pod, "a6_fakeco"), None, True, False, TODAY)
    assert res["passed"]


def test_no_ai_or_network_in_the_grader():
    src = (POD / "tools" / "skill_eval.py").read_text()
    for bad in ("urllib", "requests", "anthropic", "subprocess"):
        assert f"import {bad}" not in src, bad
