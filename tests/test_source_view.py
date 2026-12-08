"""Click a number, see where it came from (tools/source_view.py). FAKE data only."""
from pathlib import Path

import source_view


def _pod(tmp_path: Path) -> Path:
    raw = tmp_path / "names" / "FAKECO" / "raw" / "2026-11-04"
    raw.mkdir(parents=True)
    (raw / "FAKECO_SEC_10Q_2026Q3.txt").write_text(
        "FAKE 10-Q\nPart I\nRevenue was $1,034.2 million for the three months ended September 30, 2026, "
        "compared to $341.7 million for the same period last year.\nGross margin was 38.4%.\n")
    other = tmp_path / "names" / "FAKEMART" / "raw" / "2026-11-20"
    other.mkdir(parents=True)
    (other / "FAKEMART_SEC_10Q_2026Q3.htm").write_text("<p>FAKE: Store count was <b>212</b>.</p>")
    return tmp_path


def test_quote_is_found_and_marked(tmp_path):
    pod = _pod(tmp_path)
    r = source_view.view(pod, "FAKECO", "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt",
                         '"Revenue was $1,034.2 million for the three months ended September 30, 2026"')
    assert r["ok"] and r["found"] and "<mark id='srcmark'>Revenue was $1,034.2 million" in r["html"]
    assert r["title"] == "10-Q 2026Q3" and r["date"] == "2026-11-04" and "quoted words" in r["where"]


def test_number_alone_is_found(tmp_path):
    pod = _pod(tmp_path)
    r = source_view.view(pod, "FAKECO", "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt", "Gross margin 38.4%")
    assert r["found"] and "<mark id='srcmark'>38.4</mark>" in r["html"] and "number" in r["where"]


def test_other_company_tag_and_html_files(tmp_path):
    pod = _pod(tmp_path)
    r = source_view.view(pod, "FAKECO", "FAKEMART:2026-11-20/FAKEMART_SEC_10Q_2026Q3.htm", "212")
    assert r["ok"] and r["found"] and "<b>" not in r["html"].replace("<mark", "")


def test_unknown_or_outside_files_are_refused(tmp_path):
    pod = _pod(tmp_path)
    (tmp_path / "secret.txt").write_text("FAKE")
    assert not source_view.view(pod, "FAKECO", "../../secret.txt")["ok"]
    assert not source_view.view(pod, "FAKECO", "nothing_here.txt")["ok"]
    assert not source_view.view(pod, "FAKECO", "https://example.test/x")["ok"]


def test_no_match_shows_top_of_file(tmp_path):
    pod = _pod(tmp_path)
    r = source_view.view(pod, "FAKECO", "FAKECO_SEC_10Q_2026Q3.txt", "words that are not there at all, really")
    assert r["ok"] and not r["found"] and "top of the file" in r["where"]


def test_numbers_before_a_source_chip_are_clickable():
    import dashboard
    h = dashboard.inline("Revenue $5.0 billion [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt], up 3x [calc]", True)
    assert '<span class="srcnum srclink" data-ref="2026-11-04/FAKECO_SEC_10Q_2026Q3.txt">$5.0 billion</span>' in h
    assert "srcnum" not in dashboard.inline("Revenue $5.0 billion [src: x.txt]", False)
