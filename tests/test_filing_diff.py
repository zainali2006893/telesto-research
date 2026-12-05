"""Filing diff tests, on FAKE data only."""
import filing_diff
from conftest import EXAMPLE
from rawtext import read_text

Q2 = EXAMPLE / "raw" / "2026-08-05" / "FAKECO_SEC_10Q_2026Q2.txt"
Q3 = EXAMPLE / "raw" / "2026-11-04" / "FAKECO_SEC_10Q_2026Q3.txt"


def test_identical_has_no_changes():
    t = read_text(Q2)
    r = filing_diff.diff(t, t)
    assert not (r["added"] or r["removed"] or r["changed"])


def test_risk_factor_diff_finds_only_what_changed():
    old = filing_diff.section(read_text(Q2), filing_diff.RISK_START, filing_diff.RISK_END)
    new = filing_diff.section(read_text(Q3), filing_diff.RISK_START, filing_diff.RISK_END)
    r = filing_diff.diff(old, new)
    assert len(r["added"]) == 1 and "GPU-backed financing" in r["added"][0]
    assert len(r["changed"]) == 1 and "{+facilities and the issuance" in r["changed"][0][2]
    assert not r["removed"]
    # unchanged risk factors are not shown
    assert "single foundry" not in filing_diff.render(r, "a", "b")


def test_removed_sentence():
    r = filing_diff.diff("Alpha risk is here. Beta risk is here.", "Alpha risk is here.")
    assert r["removed"] == ["Beta risk is here."]


def test_moved_sentence_is_not_a_change():
    r = filing_diff.diff("One thing happens. Two things happen. Three things happen.",
                         "Three things happen. One thing happens. Two things happen.")
    assert not (r["added"] or r["removed"] or r["changed"])


def test_number_change_is_marked():
    r = filing_diff.diff("Gross margin was 41.3% this quarter.", "Gross margin was 38.4% this quarter.")
    assert r["changed"][0][2] == "Gross margin was [-41.3%-] {+38.4%+} this quarter."


def test_html_input(tmp_path):
    a = tmp_path / "a.htm"
    b = tmp_path / "b.htm"
    a.write_text("<p>Item 1A. Risk Factors</p><p>We have one risk.</p><p>Item 2. Other</p>")
    b.write_text("<p>Item 1A. Risk Factors</p><p>We have one risk.</p><p>We have a new risk.</p><p>Item 2. Other</p>")
    assert filing_diff.main([str(a), str(b), "--risk-factors"]) == 0
