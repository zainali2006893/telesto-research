"""Substack exhibit helper: lays out charts, tables and Zain's own memo text; licensed data never gets through. FAKE data only."""
import datetime as dt
import shutil

import pytest

import exhibits
from conftest import EXAMPLE, POD

TODAY = dt.date(2026, 12, 4)


def fake_pod(tmp_path):
    pod = tmp_path / "pod"
    shutil.copytree(EXAMPLE, pod / "names" / "FAKECO")
    shutil.copytree(POD / "sectors", pod / "sectors")
    (pod / "data" / "prices").mkdir(parents=True)
    shutil.copy(POD / "examples" / "prices" / "FAKECO.csv", pod / "data" / "prices" / "FAKECO.csv")
    for t, base in (("SPY", 600.0), ("QQQ", 500.0)):  # FAKE benchmark prices
        (pod / "data" / "prices" / f"{t}.csv").write_text(
            "date,close\n" + "".join(f"{d},{base * m:.2f}\n" for d, m in
                                     (("2026-11-12", 1), ("2026-11-20", 1.01), ("2026-12-04", 1.02))))
    return pod


def build(tmp_path, **kw):
    pod = fake_pod(tmp_path)
    out = exhibits.build(pod / "names" / "FAKECO", pod, TODAY, **kw)
    return out, (out / "post.md").read_text(), (out / "publish_check.md").read_text()


def test_licensed_data_never_reaches_the_post(tmp_path):
    out, post, check = build(tmp_path)
    assert "4210.5" not in post and "39.1%" not in post and "BBG" not in post
    assert "FAKECO_BBG_EE_consensus.csv" in check and "[Removed: this table only held licensed data" in post


def test_licensed_metric_rows_left_out_of_charts(tmp_path):
    pod = fake_pod(tmp_path)
    m = pod / "names" / "FAKECO" / "metrics.csv"
    m.write_text(m.read_text() + "2026-11-04,street revenue,4210.5,2026-11-04/FAKECO_BBG_EE_consensus.csv\n"
                                 "2026-08-05,street revenue,3900,CIQ export\n")
    out = exhibits.build(pod / "names" / "FAKECO", pod, TODAY)
    assert "street revenue" not in (out / "post.md").read_text()
    assert "street revenue" in (out / "publish_check.md").read_text()


def test_memo_words_copied_verbatim_and_tags_become_notes(tmp_path):
    _, post, _ = build(tmp_path)
    assert 'Management said "Demand for fast inference is running well ahead of what we can bring online." [1]' in post
    assert "[mine]" not in post and "[calc]" not in post and "[src:" not in post
    assert "1. FAKECO earnings call 2026Q3" in post and "2. FAKECO 10-Q 2026Q3" in post


def test_exhibits_numbered_with_sources_and_placeholders(tmp_path):
    _, post, _ = build(tmp_path)
    assert "## Exhibit 1: FAKECO against SPY, QQQ since 2026-11-12" in post
    assert "## Exhibit 2: FAKECO gross margin" in post and "| 2026-11-04 | 38.4% |" in post
    assert post.count("[Your one-line takeaway for this exhibit]") == 3
    assert post.startswith("# [YOUR TITLE]") and "[Your disclaimer]" in post


def test_point_in_time(tmp_path):
    _, post, _ = build(tmp_path)
    assert "34.0" not in post and "205" not in post   # 2027 FAKE print not public on 2026-12-04


def test_choose_sections_and_metrics(tmp_path):
    _, post, _ = build(tmp_path, sections=["8"], metrics=["gross margin"])
    assert "## The company" in post and "## Thesis" not in post
    assert "live capacity" not in post


def test_charts_written_when_matplotlib_present(tmp_path):
    pytest.importorskip("matplotlib")
    out, post, _ = build(tmp_path)
    assert sorted(p.name for p in out.glob("*.png")) == ["exhibit_01.png", "exhibit_02.png", "exhibit_03.png"]
    assert "![Exhibit 2](exhibit_02.png)" in post


def test_no_opinion_words_added_by_the_tool():
    src = (POD / "tools" / "exhibits.py").read_text().lower()
    for word in ("bullish", "bearish", "buy", "sell", "undervalued", "upside"):
        assert f'"{word}' not in src and f" {word} " not in src.split('"""')[2], word
