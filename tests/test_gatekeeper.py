"""Gatekeeper tests: walk a FAKE name through every step."""
import shutil

import gatekeeper as gk
import new_name
from conftest import EXAMPLE

WORDS = " ".join(["FAKE"] * 25)


def allowed(d):
    return {k: v[0] for k, v in gk.evaluate(d).items()}


def test_walk_through_the_steps(tmp_path):
    d = new_name.create("FAKECO", names_dir=tmp_path)
    a = allowed(d)
    assert a["first_read"] and not any(a[s] for s in gk.STEPS[1:])

    # 1. first read without a date is not enough
    fr = d / "notes" / "first_read.md"
    fr.write_text(fr.read_text() + "\n" + WORDS)
    assert not allowed(d)["fact_base"]
    fr.write_text(fr.read_text().replace("Date started: YYYY-MM-DD", "Date started: 2026-12-01"))
    assert allowed(d)["fact_base"]

    # 2. variant needs the fact base AND your own estimates
    (d / "agents" / "fact_base.md").write_text("FAKE fact")
    assert not allowed(d)["variant"]
    (d / "estimates.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2027,4900,FAKE\n")
    assert allowed(d)["variant"]

    # 3. bear panel needs a thesis
    assert not allowed(d)["bear_panel"]
    (d / "thesis.md").write_text((d / "thesis.md").read_text() + "\n" + WORDS)
    assert allowed(d)["bear_panel"]

    # 4. memo coaching needs every bear point rebutted
    panel = d / "agents" / "bear_panel.md"
    panel.write_text("## The macro bear\nArgument: FAKE\nRebuttal: FAKE rates are already priced in here\n"
                     "## The customer\nArgument: FAKE\nRebuttal:\n")
    res = gk.evaluate(d)
    assert not res["memo"][0] and "1 of 2" in res["memo"][1]
    panel.write_text(panel.read_text() + "")
    panel.write_text(panel.read_text().replace("Rebuttal:\n", "Rebuttal: FAKE they signed a three year deal\n"))
    assert allowed(d)["memo"]

    # 5. check needs a written memo; 6. log_call needs a PASSING memo and full rules sheet
    assert not allowed(d)["check"]
    shutil.rmtree(d / "raw")
    shutil.copytree(EXAMPLE / "raw", d / "raw")
    (d / "memo.md").write_text((EXAMPLE / "memo.md").read_text())
    assert allowed(d)["check"]
    res = gk.evaluate(d)
    assert not res["log_call"][0] and "upgrade trigger" in res["log_call"][1]
    shutil.copy(EXAMPLE / "rules_sheet.md", d / "rules_sheet.md")
    assert allowed(d)["log_call"]

    # a memo with an unsourced number blocks logging the call
    (d / "memo.md").write_text((d / "memo.md").read_text() + "\nRevenue will be $9,999m next year.\n")
    res = gk.evaluate(d)
    assert not res["log_call"][0] and "FAILS the Checker" in res["log_call"][1]


def test_agent_work_before_first_read_is_flagged(tmp_path):
    d = new_name.create("FAKECO", names_dir=tmp_path)
    (d / "agents" / "fact_base.md").write_text("FAKE")
    assert "WARNING" not in gk.evaluate(d)["first_read"][1]   # facts only may come first
    (d / "agents" / "variant_note.md").write_text("FAKE")
    assert "WARNING" in gk.evaluate(d)["first_read"][1]


def test_cli_exit_codes(tmp_path):
    d = new_name.create("FAKECO", names_dir=tmp_path)
    assert gk.main(["can", "first_read", str(d)]) == 0
    assert gk.main(["can", "variant", str(d)]) == 1
