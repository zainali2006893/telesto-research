"""Coverage grid: same questions for every company, cached. No AI. FAKE data only."""
import datetime as dt
import json
from pathlib import Path

import coverage
import pod_app
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 8)


def setup(p: Path, t: str, thesis: bool):
    nd = p / "names" / t
    (nd / "raw" / "2026-12-01").mkdir(parents=True)
    (nd / "agents").mkdir()
    if thesis:
        (nd / "thesis.md").write_text("FAKE thesis: margins rise as yield improves over the next four quarters.\n")
    return {"ticker": t, "dir": nd, "status": "Watch"}


def test_rows_answer_the_same_questions_and_sort_by_gaps(tmp_path):
    a, b = setup(tmp_path, "FAKEA", True), setup(tmp_path, "FAKEB", False)
    g = {"names": [a, b], "as_of": AS_OF}
    rows = coverage.grid(tmp_path, g, AS_OF)
    assert [r["ticker"] for r in rows] == ["FAKEB", "FAKEA"]
    for r in rows:
        assert set(r["cells"]) == {k for k, _, _ in coverage.QUESTIONS}
    fa = next(r for r in rows if r["ticker"] == "FAKEA")
    assert fa["cells"]["thesis"]["state"] == "ok" and fa["cells"]["facts"]["state"] == "gap"


def test_bear_rebuttal_and_new_files_after_fact_base(tmp_path):
    a = setup(tmp_path, "FAKEA", True)
    nd = a["dir"]
    (nd / "agents" / "bear_panel.md").write_text("## Short seller\nFAKE point\nRebuttal: FAKE answer\n")
    fb = nd / "agents" / "fact_base.md"
    fb.write_text("FAKE facts\n")
    import os
    old = dt.datetime(2026, 11, 20).timestamp()
    os.utime(fb, (old, old))
    r = coverage.row(tmp_path, a, {"names": [a]}, AS_OF)
    assert r["cells"]["bear"]["text"] == "Answered"
    assert r["cells"]["facts"]["state"] == "late" and "new files" in r["cells"]["facts"]["text"]


def test_cache_reused_until_files_change(tmp_path, monkeypatch):
    a = setup(tmp_path, "FAKEA", False)
    g = {"names": [a], "as_of": AS_OF}
    coverage.grid(tmp_path, g, AS_OF)
    assert "FAKEA" in json.loads((tmp_path / coverage.CACHE).read_text())
    calls = []
    real = coverage.row
    monkeypatch.setattr(coverage, "row", lambda *x: calls.append(1) or real(*x))
    coverage.grid(tmp_path, g, AS_OF)
    assert calls == []
    (a["dir"] / "thesis.md").write_text("FAKE thesis now written with enough words to count here.\n")
    coverage.grid(tmp_path, g, AS_OF)
    assert calls == [1]


def test_page_wiring(pod):  # noqa: F811
    html = pod_app.page(pod)
    assert "function openCoverage" in html and html.count("id='covsrc'") <= 1
