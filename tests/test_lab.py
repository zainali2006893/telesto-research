"""Tests for the earnings judgement lab (lab/tools). FAKE data only, no network."""
import csv
import json
import sys
from pathlib import Path

import pytest

LABTOOLS = Path(__file__).resolve().parent.parent / "lab" / "tools"
sys.path.insert(0, str(LABTOOLS))
import build_cases  # noqa: E402
import lab  # noqa: E402
import seal as sealmod  # noqa: E402
import fetch  # noqa: E402


def test_seal_round_trip(tmp_path):
    p = tmp_path / "x.sealed"
    sealmod.seal({"FAKE": [1, 2]}, p)
    text = p.read_text()
    assert text.startswith("SEALED") and "FAKE" not in text
    assert sealmod.unseal(p) == {"FAKE": [1, 2]}


def test_results_filings_and_pick():
    sub = {"filings": {"recent": {
        "form": ["8-K", "8-K", "10-Q", "8-K"],
        "items": ["2.02,9.01", "5.02", "", "2.02,9.01"],
        "filingDate": ["2026-10-28", "2026-09-01", "2026-08-01", "2026-07-29"],
        "acceptanceDateTime": ["2026-10-28T20:05:00.000Z", "2026-09-01T12:00:00.000Z", "2026-08-01T12:00:00.000Z",
                               "2026-07-29T20:05:00.000Z"],
        "accessionNumber": ["A3", "A2", "A1", "A0"], "primaryDocument": ["a.htm"] * 4}}}
    f = fetch.results_filings(sub)
    assert [x["accession"] for x in f] == ["A0", "A3"]
    cur, prev = fetch.pick(f)
    assert cur["accession"] == "A3" and prev["accession"] == "A0"


def test_timing_and_window():
    days = ["2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02"]
    t, when = build_cases.timing("2026-10-28T20:05:00.000Z")     # 16:05 New York
    assert when == "after the market closed"
    assert build_cases.reaction_window(t, when, days) == ("2026-10-28", "2026-10-29")
    t, when = build_cases.timing("2026-10-28T11:00:00.000Z")     # 07:00 New York
    assert when == "before the market opened"
    assert build_cases.reaction_window(t, when, days) == ("2026-10-27", "2026-10-28")
    t, when = build_cases.timing("2026-10-31T12:00:00.000Z")     # Saturday
    assert build_cases.reaction_window(t, when, days) == ("2026-10-30", "2026-11-02")
    assert build_cases.timing("2026-10-28T16:00:00.000Z")[1] == "during market hours"


def _fake_lab(tmp_path, n_up=4, n_down=4):
    """A tiny FAKE lab: cases, index and sealed outcomes."""
    (tmp_path / "cases").mkdir()
    rows, oc = [], {}
    for i in range(n_up + n_down):
        cid = f"CFAKE{i}"
        half = "oct" if i % 2 == 0 else "nov"
        rows.append({"id": cid, "half": half, "ticker": f"FK{i}", "name": f"FAKECO {i}", "group": "Semiconductors",
                     "release_ny": "2026-10-28 16:05", "when": "after the market closed", "base": "2026-10-28",
                     "react": "2026-10-29"})
        oc[cid] = {"excess": 3.0 if i < n_up else -3.0, "stock_ret": 0, "spy_ret": 0, "half": half}
        (tmp_path / "cases" / f"{cid}.md").write_text(f"# Case {cid}\n- last 5 trading days: x\n"
                                                      "## This quarter's results press release\nFAKE\n")
    with (tmp_path / "cases" / "index.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    sealmod.seal(oc, tmp_path / "sealed" / "outcomes.sealed")
    sealmod.seal({r["id"]: "FAKE peers" for r in rows}, tmp_path / "sealed" / "season.sealed")
    return rows, oc


def _answer(cid, call, p=None):
    p = p if p is not None else (0.7 if call == "beat" else 0.3)
    return {"case_id": cid, "call": call, "probability_beat": p, "expected_move_pts": 2 if call == "beat" else -2,
            "key_metrics": "k", "what_was_expected": "e", "peers_and_season": "not given", "management_check": "m",
            "reasoning": ["1. a", "2. b", "3. c"], "weakest_link": "w", "wrong_if": "x", "rules_used": ["M1"],
            "rule_notes": ""}


def test_check_answer(tmp_path):
    f = tmp_path / "a.json"
    f.write_text("```json\n" + json.dumps(_answer("C1", "beat")) + "\n```")
    a, probs = lab.check_answer(f, "C1")
    assert a and not probs
    bad = _answer("C1", "beat", 0.2)
    f.write_text(json.dumps(bad))
    assert "call and probability disagree" in lab.check_answer(f, "C1")[1]


def test_priors(tmp_path):
    p = tmp_path / "zain_priors.md"
    p.write_text("Date written: \nP1: FAKE rule one\nP2: \n")
    assert lab.read_priors(p) == [{"id": "P1", "text": "FAKE rule one", "season": False}]
    assert not lab.priors_ready(p)[0]
    p.write_text("Date written: 2026-12-20\n" + "".join(f"P{i}: FAKE rule {i}{' (S)' if i == 3 else ''}\n"
                                                        for i in range(1, 12)))
    ok, why = lab.priors_ready(p)
    assert ok and "1 marked (S)" in why
    mod = lab.priors_module(lab.read_priors(p), drop_season=True)
    assert "P3" not in mod and "(S)" not in mod


def test_jobs_and_score(tmp_path):
    rows, oc = _fake_lab(tmp_path)
    js = lab.jobs("bare", "all", 3, tmp_path)
    assert len(js) == 8 * 3 and js[0]["module"] == ""
    assert "Read and Write" in lab.agent_prompt(js[0], tmp_path)
    # FAKE answers: always right on up cases, always wrong on down cases
    for r in rows:
        for k in (1, 2, 3):
            o = lab.out_file("bare", r["id"], k, tmp_path)
            o.parent.mkdir(parents=True, exist_ok=True)
            o.write_text(json.dumps(_answer(r["id"], "beat")))
    assert lab.jobs("bare", "all", 3, tmp_path) == []
    packed = lab.pack(tmp_path)
    assert packed["bare"] == 24
    res = lab.score(tmp_path, "spy")
    t = res["arms_nov"]["bare"]
    assert t["n"] == 4 and t["accuracy"] == 0.5 and t["share_lag_calls"] == 0
    assert "Test 1" in lab.summary(res)
    # season module comes out of the sealed file
    js = lab.jobs("season", "nov", 1, tmp_path)
    assert Path(js[0]["module"]).read_text().startswith("# Season so far")


def test_machine_module_needs_rules(tmp_path):
    _fake_lab(tmp_path)
    with pytest.raises(SystemExit):
        lab.module_for("machine", "CFAKE1", tmp_path)
    sealmod.seal({"rules": "# Rules\nM1: FAKE [applies 3, right 2]\n## How the no-rules agent went wrong\n- x"},
                 tmp_path / "sealed" / "machine_rules.sealed")
    m = lab.module_for("machine", "CFAKE1", tmp_path).read_text()
    assert "M1: FAKE" in m and "went wrong" not in m


def test_paired_and_binom():
    assert lab.binom_two_sided(0, 0) == 1.0
    assert lab.binom_two_sided(0, 10) < 0.01
    a = {"arm": "bare", "rows": [{"id": "x", "right": False}, {"id": "y", "right": True}]}
    b = {"arm": "machine", "rows": [{"id": "x", "right": True}, {"id": "y", "right": True}]}
    p = lab.paired(a, b)
    assert p["machine_right_only"] == 1 and p["accuracy_gap_pts"] == 50.0


def test_twin_test_and_trace_test():
    oc = {"A": {"excess": 2}, "B": {"excess": -2}}
    bare = {"A": [_answer("A", "beat", 0.7)] * 3, "B": [_answer("B", "lag", 0.3)] * 3}
    twins = {"flip": {"A": [_answer("A", "lag", 0.2)] * 3}, "tone": {"B": [_answer("B", "lag", 0.32)] * 3}}
    res = lab.twin_test(oc, bare, twins, {"A": {"flip_expected": "towards lag"}})
    assert res["flip"]["prob_moved_right_way_share"] == 1.0 and res["flip"]["call_flipped_right_way_share"] == 1.0
    assert res["tone"]["call_changed_share"] == 0.0
    for v in bare.values():
        for k, a in enumerate(v):
            v[k] = dict(a, _run=f"x_r{k + 1}")
    tr = lab.trace_test(oc, bare, {"A": 8.0, "B": 2.0}, {})
    assert tr["traces"] == 2 and tr["claude"]["graded"] == 2


def test_grading_page_hides_outcomes(tmp_path):
    rows, oc = _fake_lab(tmp_path)
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "grade_template.html").write_text((LABTOOLS / "grade_template.html").read_text())
    for r in rows:
        o = lab.out_file("bare", r["id"], 1, tmp_path)
        o.parent.mkdir(parents=True, exist_ok=True)
        o.write_text(json.dumps(_answer(r["id"], "beat")))
    html = lab.grading_page(tmp_path).read_text()
    assert "CFAKE1" in html and "CFAKE0" not in html      # November only
    assert "excess" not in html and "3.0" not in html     # no outcome numbers


def test_build_cases_fake(tmp_path):
    cache = tmp_path / "cache"
    (cache / "prices").mkdir(parents=True)
    days = ["2026-07-01"] + [f"2026-10-{d:02d}" for d in (26, 27, 28, 29, 30)] + ["2026-11-02", "2026-11-03",
                                                                                    "2026-11-04"]
    (cache / "prices" / "SPY.csv").write_text("date,close\n" + "".join(f"{d},100\n" for d in days))
    index = {}
    specs = [("FKA", "2026-10-28T20:05:00.000Z", 110), ("FKB", "2026-10-28T20:05:00.000Z", 90),
             ("FKC", "2026-11-03T21:05:00.000Z", 120), ("FKD", "2026-11-03T21:05:00.000Z", 80),
             ("FKE", "2026-11-03T15:00:00.000Z", 120)]
    for t, acc_time, after in specs:
        sdir = cache / "sec" / t
        sdir.mkdir(parents=True)
        (sdir / f"{t}1_ex99.htm.txt").write_text(f"FAKECO {t} results. " + "Revenue rose. " * 200)
        index[t] = {"name": f"FAKECO {t}", "sic": "3674", "sic_desc": "Semiconductors", "previous": None,
                    "current": {"accession": f"{t}1", "accepted": acc_time, "filed": acc_time[:10],
                                "exhibits": [{"type": "EX-99.1", "doc": "ex99.htm"}]}}
        rows = "".join(f"{d},{after if d > acc_time[:10] else 100}\n" for d in days)
        (cache / "prices" / f"{t}.csv").write_text("date,close\n" + rows)
    (cache / "sec_index.json").write_text(json.dumps(index))
    stats = build_cases.build(cache, tmp_path)
    assert stats["dropped"]["intraday"] == 1
    assert stats["final"] == 4 and stats["oct"] == 2 and stats["nov"] == 2
    oc = sealmod.unseal(tmp_path / "sealed" / "outcomes.sealed")
    assert sorted(round(v["excess"]) for v in oc.values()) == [-20, -10, 10, 20]
    for p in (tmp_path / "cases").glob("C*.md"):
        assert "excess" not in p.read_text() and "+10.0" not in p.read_text()
    season = sealmod.unseal(tmp_path / "sealed" / "season.sealed")
    nov_case = [r for r in csv.DictReader((tmp_path / "cases" / "index.csv").open()) if r["half"] == "nov"][0]
    assert "FKA" in season[nov_case["id"]]   # October peers are visible to November cases


def test_benchmarks_and_outcome_switch(tmp_path):
    import benchmarks
    rows, oc = _fake_lab(tmp_path, 2, 2)
    days = ["2026-06-%02d" % d for d in range(1, 29)] + ["2026-07-%02d" % d for d in range(1, 29)] + \
           ["2026-08-%02d" % d for d in range(1, 29)] + ["2026-10-28", "2026-10-29"]
    spy = {d: 100 + (i % 5) for i, d in enumerate(days)}
    stock = {d: 50 + 2 * (i % 5) for i, d in enumerate(days)}
    assert round(benchmarks.beta(stock, spy, days, "2026-10-28"), 1) > 0
    cache = tmp_path / "cache" / "prices"
    cache.mkdir(parents=True)
    for name, px in [("SPY", spy), ("SMH", {d: 100 for d in days})] + [(f"FK{i}", stock) for i in range(4)]:
        (cache / f"{name}.csv").write_text("date,close\n" + "".join(f"{d},{v}\n" for d, v in px.items()))
    full = sealmod.unseal(tmp_path / "sealed" / "outcomes.sealed")
    for cid, o in full.items():
        o.update(ticker="FK" + cid[-1], base="2026-10-28", react="2026-10-29", stock_ret=3.0 if o["excess"] > 0 else -3.0)
    sealmod.seal(full, tmp_path / "sealed" / "outcomes.sealed")
    with (tmp_path / "cases" / "index.csv").open() as f:
        text = f.read()
    (tmp_path / "cases" / "index.csv").write_text(text.replace("Semiconductors", "Semiconductors and equipment"))
    benchmarks.add(tmp_path)
    sec = lab.outcomes(tmp_path, "sector")
    assert all(o["excess"] == o["excess_sector"] for o in sec.values())
    assert set(lab.outcomes(tmp_path, "spy")) == set(full)
