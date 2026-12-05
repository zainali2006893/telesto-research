"""Sector packs: core for everyone, one pack per name, nothing sector-specific baked into the pod. FAKE data only."""
import shutil

import pytest

import agent_inputs as ai
import collector
import new_name
import packet
import sector_pack
from conftest import EXAMPLE, POD


def fake_pod(tmp_path, watchlist="ticker,company,aliases,theme,core,sector\n"):
    pod = tmp_path / "pod"
    pod.mkdir(parents=True)
    shutil.copytree(POD / "sectors", pod / "sectors")
    shutil.copytree(POD / "templates", pod / "templates")
    (pod / "watchlist.csv").write_text(watchlist)
    return pod


def test_all_packs_on_disk_pass_the_check():
    assert sector_pack.check(POD) == []
    assert {"core", "semis_ai_infra"} <= set(sector_pack.available(POD))
    assert "_template" not in sector_pack.available(POD)


def test_check_catches_a_base_rate_with_no_source(tmp_path):
    pod = fake_pod(tmp_path)
    shutil.copytree(pod / "sectors" / "_template", pod / "sectors" / "fakebanks")
    pj = pod / "sectors" / "fakebanks" / "pack.json"
    pj.write_text(pj.read_text().replace("CHANGE_ME", "fakebanks"))
    md = pod / "sectors" / "fakebanks" / "pack.md"
    md.write_text(md.read_text().replace("|---|---|---|\n", "|---|---|---|\n| FAKE loss rate | 3% | |\n", 1)
                  .replace("## 4. Base rates (outside view; background, not memo facts)\n\n| Base rate | Number | Source (checked YYYY-MM-DD) |\n|---|---|---|\n",
                           "## 4. Base rates (outside view; background, not memo facts)\n\n| Base rate | Number | Source (checked YYYY-MM-DD) |\n|---|---|---|\n| FAKE default rate | 2% | |\n"))
    probs = sector_pack.check(pod)
    assert any("FAKE default rate" in p for p in probs)


def test_merge_core_plus_sector():
    core = sector_pack.load(None, POD)
    semis = sector_pack.load("semis_ai_infra", POD)
    assert core["benchmarks"] == ["SPY", "QQQ"]               # no sector ETF unless the name has a sector
    assert semis["benchmarks"][:2] == ["SPY", "QQQ"] and "SMH" in semis["benchmarks"]
    assert set(core["kpi_terms"]) < set(semis["kpi_terms"])   # sector adds, never removes
    assert semis["packs"] == ["core", "semis_ai_infra"]
    with pytest.raises(SystemExit):
        sector_pack.load("no_such_pack", POD)


def test_core_pack_has_no_ai_or_company_assumptions():
    text = (POD / "sectors" / "core" / "pack.md").read_text() + (POD / "sectors" / "core" / "pack.json").read_text()
    for word in ("GPU", "AI ", "inference", "token", "SMH", "CBRS", "Cerebras", "Anthropic", "OpenAI", "neocloud"):
        assert word not in text, word


def test_new_name_with_sector_sets_watchlist_and_kpi_terms(tmp_path):
    pod = fake_pod(tmp_path, "ticker,company,aliases,theme,core\nFAKECO,FakeCo Inc.,FakeCo,FAKE,yes\n")
    d = new_name.create("FAKECO", sector="semis_ai_infra", pod=pod)
    assert "HBM" in (d / "kpi_terms.txt").read_text()
    assert sector_pack.sector_of("FAKECO", pod) == "semis_ai_infra"
    assert "FakeCo Inc." in (pod / "watchlist.csv").read_text()   # existing columns kept
    d2 = new_name.create("FAKEMART", sector="core", pod=pod)
    assert "HBM" not in (d2 / "kpi_terms.txt").read_text()
    assert sector_pack.sector_of("FAKEMART", pod) == ""
    with pytest.raises(SystemExit):
        new_name.create("FAKEX", sector="no_such_pack", pod=pod)
    assert not (pod / "names" / "FAKEX").exists()                 # nothing half-made


def test_benchmarks_follow_the_pack(tmp_path):
    pod = fake_pod(tmp_path, "ticker,company,aliases,theme,core,sector\nFAKECO,,,,,semis_ai_infra\nFAKEMART,,,,,\n")
    assert "SMH" in packet.benchmarks_for("FAKECO", pod)
    assert packet.benchmarks_for("FAKEMART", pod) == ["SPY", "QQQ"]
    assert "SMH" in sector_pack.all_benchmarks(pod)
    pod2 = fake_pod(tmp_path / "b", "ticker,company,aliases,theme,core,sector\nFAKEMART,,,,,\n")
    assert sector_pack.all_benchmarks(pod2) == ["SPY", "QQQ"]
    assert "SMH" not in collector.DEFAULTS["benchmarks"]


def test_bundles_carry_the_right_pack(tmp_path):
    pod = fake_pod(tmp_path, "ticker,company,aliases,theme,core,sector\nFAKECO,,,,,semis_ai_infra\nFAKEMART,,,,,\n")
    shutil.copytree(EXAMPLE, pod / "names" / "FAKECO")
    shutil.copytree(POD / "examples" / "FAKEMART", pod / "names" / "FAKEMART")
    ok, msg, out = ai.build("A2", pod / "names" / "FAKECO", pod)
    assert ok, msg
    text = out.read_text()
    assert "===== FILE: sectors/core + semis_ai_infra =====" in text and "--- pack: semis_ai_infra ---" in text
    ok, msg, out = ai.build("A2", pod / "names" / "FAKEMART", pod)
    assert ok, msg
    text = out.read_text()
    assert "===== FILE: sectors/core =====" in text and "semis_ai_infra" not in text
    assert "FAKEMART_SEC_10Q_2026Q3.txt" in text
    ok, msg, out = ai.build("A6", pod / "names" / "FAKEMART", pod)
    assert ok, msg
    assert "markdowns" in out.read_text() and "What I think is going on" not in out.read_text()


def test_desk_bundles_get_bottleneck_map_latest_digest_and_all_packs(tmp_path):
    pod = fake_pod(tmp_path, "ticker,company,aliases,theme,core,sector\nFAKECO,,,,,semis_ai_infra\n")
    (pod / "desk").mkdir()
    (pod / "desk" / "bottleneck_map.md").write_text("# FAKE map\n## Power\nFAKECO\n")
    (pod / "desk" / "private_marks.csv").write_text("date,company,mark_type,valuation_usd_bn,amount_usd_bn,price_per_share,source,note\n")
    t = pod / "data" / "trackers"
    t.mkdir(parents=True)
    (t / "digest_2026-11-27.md").write_text("OLD FAKE DIGEST")
    (t / "digest_2026-12-04.md").write_text("NEW FAKE DIGEST")
    for agent in ("A0", "A1"):
        ok, msg, out = ai.build(agent, None, pod)
        text = out.read_text()
        assert "FILE: desk/bottleneck_map.md" in text, agent
        assert "NEW FAKE DIGEST" in text and "OLD FAKE DIGEST" not in text, agent
        assert "--- pack: semis_ai_infra ---" in text, agent
    import datetime as dt
    ok, msg, out = ai.build("A1", None, pod, as_of=dt.date(2026, 11, 30))
    assert "OLD FAKE DIGEST" in out.read_text() and "NEW FAKE DIGEST" not in out.read_text()


def test_fakemart_runs_through_the_generic_tools(tmp_path):
    import check_memo  # noqa: F401
    import gatekeeper
    import rules_sheet as rs
    d = POD / "examples" / "FAKEMART"
    sheet = rs.parse(d / "rules_sheet.md")
    assert sheet.problems == [] and len(sheet.rules) == 3
    res = gatekeeper.evaluate(d)
    assert res["fact_base"][0] and res["bear_panel"][0]
