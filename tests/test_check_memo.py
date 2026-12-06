"""Checker tests, on FAKE data only."""
import shutil

import pytest

import check_memo
from conftest import EXAMPLE


@pytest.fixture
def name_dir(tmp_path):
    d = tmp_path / "FAKECO"
    shutil.copytree(EXAMPLE / "raw", d / "raw")
    return d


def run(name_dir, memo_text, **kw):
    memo = name_dir / "memo.md"
    memo.write_text(memo_text)
    return check_memo.check(memo, **kw)


def test_sample_memo_passes():
    assert check_memo.check(EXAMPLE / "memo.md").passed


def test_number_found_in_cited_file(name_dir):
    r = run(name_dir, "Gross margin was 38.4% [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert r.passed and r.findings[0].status == "ok"


def test_number_wrong_value_fails(name_dir):
    r = run(name_dir, "Gross margin was 38.5% [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert not r.passed


def test_number_in_wrong_file_fails(name_dir):
    # 41.3% is in the Q2 filing, not the Q3 one that is cited
    r = run(name_dir, "Gross margin was 41.3% [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert not r.passed


def test_partial_number_does_not_match(name_dir):
    # "34.2" appears inside "1,034.2" but is not the same number
    r = run(name_dir, "Revenue was $34.2 million [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert not r.passed


def test_commas_optional(name_dir):
    r = run(name_dir, "Revenue was $1034.2 million [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert r.passed


def test_untagged_number_fails(name_dir):
    r = run(name_dir, "Revenue was $1,034.2 million.")
    assert not r.passed
    assert "cite or drop" in r.failures[0].note


def test_mine_and_calc_are_listed_not_checked(name_dir):
    r = run(name_dir, "I expect $5,000m next year [mine]. That is 383% growth [calc].")
    assert r.passed
    assert {f.status for f in r.findings} == {"mine", "calc"}


def test_quote_exact_passes_and_altered_fails(name_dir):
    good = 'She said "dedicated capacity carries a premium price" on the call.'
    bad = 'She said "dedicated capacity carries a huge premium price" on the call.'
    assert run(name_dir, good).passed
    assert not run(name_dir, bad).passed


def test_quote_with_ellipsis(name_dir):
    r = run(name_dir, 'She said "We are not going to guide ... dedicated capacity carries a premium price".')
    assert r.passed


def test_curly_quotes(name_dir):
    r = run(name_dir, "She said “dedicated capacity carries a premium price”.")
    assert r.passed


def test_missing_source_fails(name_dir):
    r = run(name_dir, "Margin was 38.4% [src: NO_SUCH_FILE.txt].")
    assert not r.passed and r.failures[0].kind == "source"


def test_dates_years_quarters_and_names_ignored(name_dir):
    text = "In Q3 2026 FakeCo filed its 10-K on 31 March 2027 and 2027-03-31, using H100 chips. It has 3 sites."
    r = run(name_dir, text)
    assert r.passed and not r.findings


def test_strict_checks_small_numbers(name_dir):
    assert not run(name_dir, "It has 3 sites.", strict=True).passed


def test_table_cells_tagged_separately(name_dir):
    table = "| Line | Street | Mine |\n|---|---|---|\n| Rev | 4210.5 [src: FAKECO_BBG_EE_consensus.csv] | 4,900 [mine] |\n"
    assert run(name_dir, table).passed


def test_html_comments_and_headings_ignored(name_dir):
    assert run(name_dir, "# Part 12 of 99\n<!-- 55% guidance text -->\n").passed


def test_edited_raw_file_fails(name_dir):
    import raw_guard
    raw_guard.lock(name_dir)
    f = name_dir / "raw" / "2026-11-04" / "FAKECO_SEC_10Q_2026Q3.txt"
    f.chmod(0o644)
    f.write_text(f.read_text() + "\nsneaky edit")
    r = run(name_dir, "Gross margin was 38.4% [src: FAKECO_SEC_10Q_2026Q3.txt].")
    assert not r.passed and r.raw_problems["changed"]


def test_cli_exit_codes(name_dir, capsys):
    (name_dir / "memo.md").write_text("Revenue was $9.9 million.")
    assert check_memo.main([str(name_dir / "memo.md"), "--save"]) == 1
    assert list((name_dir / "check_reports").glob("*_check.md"))


def test_csv_row_quoted_as_it_sits_in_the_file(tmp_path):
    """FAKE: a quote copied straight from a CSV line ("a (%),1.5,2.5") matches, as does the table view."""
    raw = tmp_path / "raw" / "2026-01-02"
    raw.mkdir(parents=True)
    (raw / "FAKE_consensus.csv").write_text("metric,FY1,FY2\nGross margin (%),39.1,40.2\n")
    memo = tmp_path / "memo.md"
    memo.write_text('Line "Gross margin (%),39.1,40.2" [src: FAKE_consensus.csv].\n\n'
                    'Table view "Gross margin (%) | 39.1 | 40.2" [src: FAKE_consensus.csv].\n\n'
                    'Wrong "Gross margin (%),39.1,41.0" [src: FAKE_consensus.csv].\n')
    rep = check_memo.check(memo, tmp_path / "raw")
    quotes = [f for f in rep.findings if f.kind == "quote"]
    assert [f.status for f in quotes] == ["ok", "ok", "FAIL"]
