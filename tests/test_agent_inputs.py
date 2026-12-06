"""Agent input bundles: gate first, only allowed files, nothing private leaks. FAKE data only."""
import shutil

import agent_inputs as ai
import new_name
from conftest import EXAMPLE

WORDS = " ".join(["FAKE"] * 25)


def fake_pod(tmp_path):
    pod = tmp_path / "pod"
    d = pod / "names" / "FAKECO"
    shutil.copytree(EXAMPLE, d)
    (pod / "data" / "macro").mkdir(parents=True)
    (pod / "data" / "macro" / "DGS10.csv").write_text("date,value\n2026-11-01,4.10\n2026-12-01,4.25\n")
    (pod / "calls").mkdir()
    (pod / "calls" / "call_log.csv").write_text(
        "call_id,ticker,status,direction,style,open_date,confidence_pct,horizon_months,catalyst_date,thesis,"
        "close_date,outcome,brier,notes\nF06,FAKECO,Watch,long,directional,2026-11-12,60,3,2027-02-25,FAKE,,,,\n")
    return pod, d


def test_bear_panel_never_sees_notes_or_estimates(tmp_path):
    pod, d = fake_pod(tmp_path)
    ok, msg, out = ai.build("A6", d, pod)
    assert ok, msg
    text = out.read_text()
    assert "===== FILE: FAKECO/thesis.md" in text and "===== FILE: FAKECO/agents/fact_base.md" in text
    assert "===== FILE: data/macro/DGS10.csv" in text
    assert "What I think is going on" not in text          # first read content
    assert "FAKE: 300 MW live" not in text                 # estimates content
    assert "FILE: FAKECO/memo.md" not in text and "FILE: FAKECO/notes" not in text
    assert out == d / "agents" / "inputs" / "A6.md"


def test_no_first_read_gate(tmp_path):
    """2026-12-06: the first-read gate is gone. Agents may start; their work comes back as drafts."""
    d = new_name.create("FAKE", names_dir=tmp_path / "names")
    ok, msg, _ = ai.build("A4", d, tmp_path)
    assert ok, msg


def test_fact_builder_runs_before_first_read_but_needs_raw(tmp_path):
    """Facts only (A2) may run before your first read; it still needs raw files, and never sees notes/."""
    d = new_name.create("FAKE", names_dir=tmp_path / "names")
    ok, msg, _ = ai.build("A2", d, tmp_path)
    assert not ok and "raw" in msg
    (d / "raw" / "2026-12-01").mkdir(parents=True)
    (d / "raw" / "2026-12-01" / "FAKE_SEC_10Q_2026Q3__q.txt").write_text("FAKE revenue was $10 million.\n")
    ok, msg, out = ai.build("A2", d, tmp_path)
    assert ok, msg
    for a in ("A4", "A9"):
        assert ai.allowed(a, d, tmp_path)[0], a
    assert "fact_base" in ai.allowed("A3", d, tmp_path)[1]       # A3 still needs the fact base and your numbers
    assert "thesis" in ai.allowed("A6", d, tmp_path)[1]          # the bear panel still needs a thesis to attack


def test_bear_panel_blocked_without_thesis(tmp_path):
    d = new_name.create("FAKE", names_dir=tmp_path / "names")
    (d / "notes" / "first_read.md").write_text("Date started: 2026-12-01\n" + WORDS)
    ok, msg, _ = ai.build("A6", d, tmp_path)
    assert not ok and "thesis" in msg


def test_point_in_time(tmp_path):
    pod, d = fake_pod(tmp_path)
    ok, _, out = ai.build("A2", d, pod, as_of=ai.dt.date(2026, 9, 1))
    text = out.read_text()
    assert "FAKECO_SEC_10Q_2026Q2" in text and "FAKECO_SEC_10Q_2026Q3" not in text
    ok, _, out = ai.build("A6", d, pod, as_of=ai.dt.date(2026, 11, 15))
    assert "2026-12-01" not in out.read_text()             # macro row after as-of dropped


def test_post_mortem_needs_closed_call(tmp_path):
    pod, d = fake_pod(tmp_path)
    ok, msg, _ = ai.build("A8", d, pod)
    assert not ok and "closed" in msg
    log = pod / "calls" / "call_log.csv"
    log.write_text(log.read_text().replace("2027-02-25,FAKE,,,,", "2027-02-25,FAKE,2027-03-01,wrong,,"))
    ok, msg, _ = ai.build("A8", d, pod)
    assert ok, msg


def test_expression_needs_variant_note(tmp_path):
    pod, d = fake_pod(tmp_path)
    ok, msg, _ = ai.build("A5", d, pod)
    assert not ok and "variant_note" in msg
    (d / "agents" / "variant_note.md").write_text("FAKE")
    assert ai.build("A5", d, pod)[0]


def test_coach_needs_rebuttals(tmp_path):
    pod, d = fake_pod(tmp_path)
    assert ai.build("A7", d, pod)[0]                        # example panel has stand-in rebuttals
    panel = d / "agents" / "bear_panel.md"
    panel.write_text(panel.read_text() + "\n## Extra bear\nArgument: FAKE\nRebuttal:\n")
    ok, msg, _ = ai.build("A7", d, pod)
    assert not ok and "rebuttal" in msg


def test_desk_agents_and_unknown(tmp_path):
    pod, d = fake_pod(tmp_path)
    (pod / "desk").mkdir()
    (pod / "desk" / "worldview.md").write_text("FAKE worldview")
    ok, _, out = ai.build("A1", None, pod)
    assert ok and out == pod / "desk" / "inputs" / "A1.md"
    text = out.read_text()
    assert "FAKE worldview" in text and "names/FAKECO/rules_sheet.md" in text
    assert "What I think is going on" not in text
    assert not ai.build("A99", d, pod)[0]
    assert "A6 Bear panel" in ai.render_list()
