"""Evidence ledger: one store of checked facts. FAKE data only (FakeCo is made up)."""
import datetime as dt
import shutil

import agent_inputs
import ledger
from conftest import EXAMPLE
from test_pod_app import pod  # noqa: F401


def fake_pod(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    return tmp_path


def test_build_checks_quotes_against_raw(tmp_path):
    p = fake_pod(tmp_path)
    s = ledger.build(p)
    assert s["checked"] >= 10
    rows = ledger.facts(p, ticker="FAKECO")
    rev = [r for r in rows if r["topic"] == "revenue"][0]
    assert rev["status"] == "checked" and rev["date_public"] == "2026-11-04"
    assert rev["source"] == "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt"


def test_unchecked_facts_never_reach_helpers(tmp_path):
    p = fake_pod(tmp_path)
    fb = p / "names" / "FAKECO" / "agents" / "fact_base.md"
    fb.write_text(fb.read_text() + "\n## More\n\n| # | Topic | Claim | Value | Unit | Period | Exact quote | Source | Location |\n"
                  "|---|---|---|---|---|---|---|---|---|\n"
                  "| F99 | fake | A made-up claim | 999 [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | $m | Q3 2026 | "
                  "\"Revenue was $999 million.\" | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | MD&A |\n")
    ledger.build(p)
    allrows = ledger.facts(p, status=("checked", "calculated", "conflict", "unchecked"))
    bad = [r for r in allrows if r["value"] == "999"][0]
    assert bad["status"] == "unchecked" and "not in the source" in bad["why"]
    assert all(r["value"] != "999" for r in ledger.facts(p, ticker="FAKECO"))


def test_value_must_be_in_the_quote(tmp_path):
    p = fake_pod(tmp_path)
    f = {"ticker": "FAKECO", "source": "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt", "quote": "Gross margin was 38.4%.",
         "value": "39.0%", "calc": False}
    status, why, day = ledger.check(f, p / "names" / "FAKECO", ledger._Texts())
    assert status == "unchecked" and "39.0" in why and day == "2026-11-04"


def test_point_in_time(tmp_path):
    p = fake_pod(tmp_path)
    ledger.build(p)
    early = ledger.facts(p, ticker="FAKECO", as_of=dt.date(2026, 9, 1))
    assert early and all(r["date_public"] <= "2026-09-01" for r in early)


def test_conflicting_checked_numbers_are_flagged():
    a = {"ticker": "FAKECO", "topic": "margins", "unit": "%", "period": "Q3 2026", "value": "38.4%", "status": "checked",
         "source": "a", "why": "", "claim": "FAKE gross margin in the quarter"}
    b = dict(a, value="41.0%", source="b")
    ledger._mark_conflicts([a, b])
    assert a["status"] == b["status"] == "conflict" and "41.0%" in a["why"]


def test_different_measures_or_one_file_are_not_conflicts():
    base = {"ticker": "FAKECO", "topic": "capital spending", "unit": "$ billion", "period": "Q3 2026",
            "status": "checked", "why": ""}
    capex = dict(base, value="51.4", source="a", claim="FAKE capital spending in the third quarter")
    ocf = dict(base, value="42.3", source="b", claim="FAKE operating cash flow in the third quarter")
    ledger._mark_conflicts([capex, ocf])                  # different measures, same topic
    assert capex["status"] == ocf["status"] == "checked"
    one = dict(capex, value="60.0", source="a")           # same measure but the same file: two numbers it states
    ledger._mark_conflicts([capex, one])
    assert capex["status"] == "checked"


def test_licensed_rows_left_out_of_public_markdown():
    rows = [{"status": "checked", "topic": "eps", "claim": "FAKE consensus", "value": "1", "unit": "", "period": "",
             "quote": "", "source": "2026-11-04/FAKECO_BBG_EE_consensus.csv", "date_public": "2026-11-04", "licensed": 1}]
    assert "FAKE consensus" in ledger.markdown(rows, "t")
    assert "FAKE consensus" not in ledger.markdown(rows, "t", public=True)


def test_bundle_carries_checked_facts(pod):  # noqa: F811
    ledger.build(pod)
    ok, _, out = agent_inputs.build("A9", pod / "names" / "FAKECO", pod)
    text = out.read_text()
    if ledger.facts(pod, ticker="FAKECO"):
        assert "FAKECO/checked facts" in text and "Checked facts: FAKECO" in text
