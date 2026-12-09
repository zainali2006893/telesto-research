"""Token cuts: sources cited once, one-edit check summary, bundle index, tool counts. FAKE data only."""
import shutil
from pathlib import Path

import agent_inputs
import check_agent_output as cao
import dashboard
import fact_table
import ledger
import usage
from conftest import EXAMPLE

ROW_OLD = ('| F2 | margins | Gross margin fell | 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | % | Q3 2026 | '
           '"Gross margin was 38.4%." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Item 2 |')
HEAD = "| # | Topic | Claim | Value | Unit | Period | Exact quote | Source | Location |\n|---|---|---|---|---|---|---|---|---|\n"


def test_compact_and_expand_round_trip():
    old = HEAD + ROW_OLD + "\n"
    lean = fact_table.compact(old)
    assert lean.count("[src:") == 0 and len(lean) < len(old)
    assert fact_table.expand(lean) == old
    assert "n/a [skip]" in fact_table.expand(HEAD + '| F1 | x | y | n/a [skip] | n/a | Q3 | "Q." | a.txt | z |')


def test_fact_base_without_tags_passes_the_check_and_reaches_the_ledger(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    fb = tmp_path / "names" / "FAKECO" / "agents" / "fact_base.md"
    fb.write_text(fact_table.compact(fb.read_text()))
    assert "[src:" not in fb.read_text().split("## Worked")[0].split("| # |")[1]
    assert cao.check("A2", fb, pod=tmp_path) == []
    ledger.build(tmp_path)
    assert any(r["topic"] == "revenue" for r in ledger.facts(tmp_path, ticker="FAKECO"))
    page = dashboard.md(fb.read_text())
    assert "[src:" in page or "srclink" in page or "2026-11-04" in page


def test_wrong_number_still_fails_without_tags(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    fb = tmp_path / "names" / "FAKECO" / "agents" / "fact_base.md"
    fb.write_text(fact_table.compact(fb.read_text()).replace("38.4%", "39.9%"))
    probs = cao.check("A2", fb, pod=tmp_path)
    assert probs and any("39.9" in p for p in probs)
    s = cao.summary(probs)
    assert s.startswith("Fix all") and "one edit" in s


def test_bundle_index_points_at_the_right_lines(tmp_path):
    lines = ["# Inputs", "", "## Deliberately left out", "", "- x", "",
             "===== FILE: FAKE/raw/a.txt =====", "PART I. FINANCIAL INFORMATION\nItem 2. Management's Discussion\ntext",
             "===== END: FAKE/raw/a.txt ====="]
    out = agent_inputs.with_index(lines)
    idx = [ln for ln in out if ln.lstrip("- ").startswith("line ")]
    assert len(idx) == 3
    for ln in idx:
        n = int(ln.split("line ")[1].split(":")[0])
        assert ln.split(": ", 1)[1].split(" ")[0] in out[n - 1]


def test_tool_counts():
    c = {}
    ev = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "grep -n revenue x.md"}},
        {"type": "tool_use", "name": "Bash", "input": {"command": "python3 tools/check_agent_output.py A2 f.md"}},
        {"type": "tool_use", "name": "Read", "input": {"file_path": "x.md"}}]}}
    usage.count_tools(ev, c)
    assert c == {"Bash": 2, "searches": 1, "checks": 1, "Read": 1}


def test_usage_table_shows_steps_and_checks(tmp_path):
    usage.record(tmp_path, "run", "A2", "FAKECO", {"turns": 40, "cost_usd": 1.0, "tools": {"checks": 4}, "cap_hit": True})
    h = usage.html_table(tmp_path)
    assert "Steps a run" in h and ">40<" in h and ">4<" in h
