"""Supply-chain map, read-throughs, map coach (A10) and the primer packet. FAKE data only, no network, no AI."""
import datetime as dt
import stat

import pytest

import agent_chat
import agent_inputs
import agent_runner
import check_agent_output as cao
import check_memo
import dashboard
import editor
import pod_app
import primer
import read_throughs as rt
import supply_map
import xthread

AS_OF = dt.date(2026, 12, 15)

FAKE_MAP = """# Supply-chain map (FAKE)
<!-- ### IGNORED
Suppliers: NOPE -->
Date: 2026-12-01

## 1. Labs (FAKE)

### FAKELAB
Suppliers: FAKEB

## 2. Neoclouds (FAKE)

### FAKEB
Suppliers: FAKECO, 9999.TW (FakeAssembler)
Customers: FAKELAB
Peers: FAKEMART
Shared bottlenecks: grid power
Unit-economics hooks: tracker:gpu:fake-h100, revenue per MW
Why: FAKE reasoning, my words

### FAKECO
Shared bottlenecks: Grid power; HBM
Unit-economics hooks: revenue per MW

## 4. Memory (FAKE)
"""

TW_CSV = """date,series,value,unit,tickers,source
2026-12-10,twrev:9999,180000000,twd_thousand,,"TWSE monthly revenue summary (t187ap05_L), 9999 FakeAssembler (FAKE), 2026-11"
2026-12-10,twrev:9999:yoy_pct,45.2,pct,,"TWSE monthly revenue summary (t187ap05_L), 9999 FakeAssembler (FAKE), 2026-11"
2026-12-10,twrev:9999:mom_pct,-3.1,pct,,"TWSE monthly revenue summary (t187ap05_L), 9999 FakeAssembler (FAKE), 2026-11"
2026-12-20,twrev:9999,1,twd_thousand,,"TWSE monthly revenue summary (t187ap05_L), 9999 FakeAssembler (FAKE), 2026-12"
"""

FAKE_CLAUDE = r'''#!/usr/bin/env python3
# FAKE stand-in for `claude -p ... --output-format json`, used only by tests.
import json, os, pathlib, sys
args = sys.argv[1:]
pathlib.Path("fake_calls.jsonl").open("a").write(json.dumps(args) + "\n")
if os.environ.get("FAKE_MODE") == "sneaky":
    pathlib.Path("desk/supply_chain_map.md").write_text("### FAKEB\nSuppliers: AGENTWROTETHIS\n")
print(json.dumps({"type": "result", "is_error": False, "result": "FAKE coach: who pays FakeCo?", "session_id": "s1"}))
'''


@pytest.fixture
def pod(tmp_path, monkeypatch):
    p = dashboard.demo_pod(tmp_path)
    (p / "names" / "FAKEB" / "notes").mkdir(parents=True)
    (p / "desk").mkdir()
    (p / "desk" / "supply_chain_map.md").write_text(FAKE_MAP)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKECO,FakeCo (FAKE),FakeCo,FAKE,yes,\n"
                                     "FAKEB,Fakebolt (FAKE),Fakebolt,FAKE,yes,\nFAKEMART,FakeMart (FAKE),FakeMart,FAKE,,\n")
    (p / "data" / "trackers").mkdir(parents=True)
    (p / "data" / "trackers" / "tw_revenue.csv").write_text(TW_CSV)
    (p / "skills").mkdir()
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("POD_CLAUDE", str(fake))
    monkeypatch.delenv("FAKE_MODE", raising=False)
    return p


# ---------- the map (yours; only read) ----------

def test_parse_reads_your_blocks_and_ignores_comments():
    m = supply_map.parse_text(FAKE_MAP)
    assert m["date"] == "2026-12-01"
    assert m["layers"] == ["Labs (FAKE)", "Neoclouds (FAKE)", "Memory (FAKE)"]
    b = m["nodes"]["FAKEB"]
    assert b.layer == "Neoclouds (FAKE)"
    assert b.suppliers == ["FAKECO", "TW:9999"]          # 9999.TW is normalised, the bracketed name ignored
    assert b.hooks == ["tracker:gpu:fake-h100", "revenue per MW"]
    assert "IGNORED" not in m["nodes"] and "NOPE" not in str(m)


def test_links_count_from_both_sides_and_through_bottlenecks():
    m = supply_map.parse_text(FAKE_MAP)
    got = {(x.other, x.relation) for x in supply_map.links(m, "FAKECO")}
    assert ("FAKEB", "customer") in got                    # written only under FAKEB, counts for FAKECO too
    assert ("FAKEB", "shares bottleneck: Grid power") in got
    got_b = {(x.other, x.relation) for x in supply_map.links(m, "FAKEB")}
    assert {("FAKECO", "supplier"), ("FAKELAB", "customer"), ("FAKEMART", "peer")} <= got_b
    assert supply_map.links(m, "NOBODY") == []


def test_gaps_state_what_is_missing_without_suggesting(pod):
    g = supply_map.gaps(supply_map.load(pod), pod)
    assert "FAKEMART" in g["Your names that aren't on the map"]
    assert "FAKECO" in g["On the map with no suppliers written"]
    assert any("FAKEB lists FAKECO as a supplier" in x for x in g["Links written on one side only"])
    assert "Memory (FAKE)" in g["Layers with nobody in them"]
    assert "FAKELAB" in g["On the map but no names/ folder (their filings can't reach you)"]
    assert any(x.startswith("hbm") for x in g["Bottlenecks only one company depends on"])


def test_scaffold_is_headings_only(pod):
    (pod / "desk" / "supply_chain_map.md").unlink()
    text = supply_map.scaffold(pod)
    assert "### FAKECO\nSuppliers:\nCustomers:" in text
    m = supply_map.parse_text(text)
    assert all(not n.suppliers and not n.customers and not n.bottlenecks for n in m["nodes"].values())


# ---------- read-throughs (facts only) ----------

def test_build_logs_facts_for_linked_names(pod):
    (pod / "names" / "FAKECO" / "metrics.csv").open("a").write(
        "2026-11-04,consensus revenue,777.7,2026-11-04/FAKECO_BBG_EE_consensus.csv\n")
    s = rt.build(pod, AS_OF)
    assert s["map"] and s["entries"] >= 2
    text = (pod / "names" / "FAKEB" / "agents" / "read_throughs.md").read_text()
    assert "Link: FAKECO is a supplier of FAKEB" in text
    assert "gross margin: 38.4% [src: FAKECO:2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]" in text
    assert "previous: 41.3% on 2026-08-05" in text
    assert "From FAKECO's fact base" in text
    assert "year on year: 45.2 % [tracker: twrev:9999:yoy_pct 2026-12-10]" in text
    assert "Link: TW:9999 is a supplier of FAKEB" in text
    assert "2026-12-20" not in text                     # point in time: after AS_OF
    assert "777.7" not in text and "consensus revenue" not in text     # licensed numbers never copied
    idx = rt.load_index(pod)
    assert idx[0]["date"] >= idx[-1]["date"]
    assert {r["target"] for r in idx} >= {"FAKEB"}


def test_peers_hear_about_each_other_and_unlinked_names_dont(pod):
    rt.build(pod, AS_OF)
    assert [r["relation"] for r in rt.for_name(pod, "FAKEB") if r["source"] == "FAKEMART"] == \
        ["FAKEMART is a peer of FAKEB"]                # FAKEMART's 10-Q reaches its peer
    assert rt.for_name(pod, "FAKEMART") == []          # FAKEB is its peer but has no raw/ files
    assert not any(r["source"] == "FAKEMART" for r in rt.for_name(pod, "FAKECO"))   # not linked


def test_insider_forms_alone_are_not_a_read_through(pod):
    d = pod / "names" / "FAKECO" / "raw" / "2026-12-01"
    d.mkdir()
    (d / "FAKECO_SEC_FORM4_2026-11-30.xml").write_text("<FAKE/>")
    rt.build(pod, AS_OF)
    assert not any(r["date"] == "2026-12-01" for r in rt.for_name(pod, "FAKEB"))


def test_rebuild_only_rewrites_what_changed(pod):
    rt.build(pod, AS_OF)
    assert rt.build(pod, AS_OF)["files_changed"] == 0


def test_no_map_still_reaches_pack_tickers(pod, tmp_path):
    (pod / "desk" / "supply_chain_map.md").unlink()
    import json
    pack = pod / "sectors" / "core" / "pack.json"
    j = json.loads(pack.read_text())
    j["tw_revenue"] = [{"code": "9999", "name": "FakeAssembler (FAKE)", "tickers": ["FAKEB"]}]
    pack.write_text(json.dumps(j))
    rt.build(pod, AS_OF)
    rows = rt.for_name(pod, "FAKEB")
    assert rows and "sector pack" in rows[0]["relation"]


def test_cross_name_quotes_pass_the_checker_and_wrong_numbers_fail(pod):
    rt.build(pod, AS_OF)
    links = pod / "names" / "FAKEB" / "agents" / "links.md"
    good = """## Read-through 1: FAKECO -> FAKEB
Signal: gross margin: 38.4% [src: FAKECO:2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]
Mechanism: FAKE.
Direction: FAKE.
Horizon: next FAKE print.
Assumption tested: does the FAKE thesis assume margins hold?
Strength: weak
Status: hypothesis
Test: FAKE test.
Reasoning:
1. FAKE step one.
2. FAKE step two.
3. FAKE weakest link.
"""
    links.write_text(good)
    assert cao.check("A9", links, pod=pod) == []
    links.write_text(good.replace("38.4%", "39.9%"))
    assert any("39.9" in p for p in cao.check("A9", links, pod=pod))
    links.write_text(good.replace(" [src: FAKECO:2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]", ""))
    assert any("Signal must carry its tag" in p for p in cao.check("A9", links, pod=pod))
    links.write_text(good.replace("Horizon: next FAKE print.\n", ""))
    assert any("Horizon" in p for p in cao.check("A9", links, pod=pod))
    links.write_text(good.split("Reasoning:")[0])
    assert any("Reasoning" in p for p in cao.check("A9", links, pod=pod))


def test_checker_never_leaves_names_folder(pod):
    lib = check_memo.RawLibrary(pod / "names" / "FAKEB" / "raw")
    assert lib.resolve("FAKECO:2026-11-04/../../../../etc/passwd") is None
    assert lib.resolve("FAKECO:2026-11-04/FAKECO_SEC_10Q_2026Q3.txt") is not None


# ---------- A9 and A10 wiring ----------

def test_bundles_carry_the_map_and_never_notes(pod):
    rt.build(pod, AS_OF)
    ok, msg, out = agent_inputs.build("A10", None, pod)
    assert ok, msg
    text = out.read_text()
    assert "desk/supply_chain_map.md" in text and "data/read_throughs/map_gaps.md" in text
    assert "/notes/" not in text.split("## Files included")[1].split("=====")[0]
    assert "agents/read_throughs.md" in agent_inputs.SPECS["A9"].reads


def test_map_coach_is_a_guarded_conversation(pod):
    assert "A10" in agent_runner.INTERACTIVE
    rules = agent_runner.disallowed("A10", None)
    assert "Edit(./desk/supply_chain_map.md)" in rules and "Read(./names/*/notes/**)" in rules
    assert agent_runner.start("A10", None, pod)["status"] == "interactive"
    c = agent_chat.start(pod, "A10", "", "", wait=True)
    assert c["messages"][-1]["text"].startswith("FAKE coach")
    assert (pod / "data" / "read_throughs" / "map_gaps.md").exists()     # rebuilt before the chat starts


def test_map_coach_cannot_write_your_map(pod, monkeypatch):
    before = (pod / "desk" / "supply_chain_map.md").read_text()
    monkeypatch.setenv("FAKE_MODE", "sneaky")
    c = agent_chat.start(pod, "A10", "", "", wait=True)
    assert (pod / "desk" / "supply_chain_map.md").read_text() == before
    assert any("put back" in n for n in c["messages"][-1]["notes"])


LOG = """## Questions asked
1. Who pays FakeCo, and how concentrated is it?

## Facts fetched
- FakeCo's largest customer was 47% of revenue [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]

## Open for you
- Which number, by which date, would make you redraw this link?
"""


def test_map_coach_log_checks(pod):
    f = pod / "desk" / "map_coach" / "2026-12-06.md"
    f.parent.mkdir(parents=True)
    f.write_text(LOG)
    assert cao.check("A10", f, pod=pod) == []
    f.write_text(LOG.replace("concentrated is it?", "concentrated it is."))
    assert any("non-question" in p for p in cao.check("A10", f, pod=pod))
    f.write_text(LOG.replace(" [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]", ""))
    assert any("cite or drop" in p for p in cao.check("A10", f, pod=pod))
    f.write_text(LOG + "\n### FAKEB\nSuppliers: FAKECO\n")
    assert any("never writes your map" in p for p in cao.check("A10", f, pod=pod))
    f.write_text(LOG)
    (pod / "desk" / "supply_chain_map.md").write_text(FAKE_MAP + "\nWhich number, by which date, would make you redraw this link\n")
    assert any("copied from the map coach log" in p for p in cao.check("A10", f, pod=pod))


# ---------- editor and app ----------

def test_editor_opens_the_map_and_rebuilds_on_save(pod):
    (pod / "desk" / "supply_chain_map.md").unlink()
    j = editor.load(pod, "desk/supply_chain_map.md")
    assert j["ok"] and not j["exists"] and "### FAKEB" in j["text"]
    r = editor.save(pod, "desk/supply_chain_map.md", FAKE_MAP.replace("2026-12-01", "YYYY-MM-DD"), "new")
    assert r["ok"] and any("Read-throughs rebuilt" in w for w in r["warnings"])
    assert (pod / "names" / "FAKEB" / "agents" / "read_throughs.md").exists()


def test_editor_warns_when_coach_words_land_in_your_map(pod):
    d = pod / "desk" / "map_coach"
    d.mkdir()
    (d / "2026-12-06.md").write_text(LOG)
    v = editor.version(pod / "desk" / "supply_chain_map.md")
    r = editor.save(pod, "desk/supply_chain_map.md",
                    FAKE_MAP + "\nWhich number, by which date, would make you redraw this link\n", v)
    assert r["ok"] and any("map coach log" in w for w in r["warnings"])


def test_app_shows_signals_banner_and_coach(pod):
    rt.build(pod, AS_OF)
    html = pod_app.page(pod)
    assert "Supply-chain signals" in html
    assert "FAKECO &rarr; <a href='#name-FAKEB'>FAKEB</a>" in pod_app.rt_card(pod)
    assert "Talk to A10 Map coach" in html and "Gaps in the map" in html
    assert "new read-through" in pod_app.rt_banner({"ticker": "FAKEB"}, pod)
    for word in ("Buy", "Sell", "order"):
        assert f">{word}<" not in html


def test_today_card_without_a_map_points_to_the_editor(pod):
    (pod / "desk" / "supply_chain_map.md").unlink()
    assert "Write your supply-chain map" in pod_app.rt_card(pod)


# ---------- primer and X thread ----------

def test_primer_gathers_one_layer_and_writes_no_sentences(pod):
    rt.build(pod, AS_OF)
    (pod / "names" / "FAKECO" / "metrics.csv").open("a").write("2026-11-04,consensus margin,40%,2026-11-04/FAKECO_BBG_EE_consensus.csv\n")
    out = primer.build(pod, 2, AS_OF, pod / "out")
    text = out.read_text()
    assert "Neoclouds (FAKE)" in text and "### FAKEB" in text and "### FAKECO" in text
    assert "FAKEB is paid by: Labs (FAKE): FAKELAB" in text
    assert "[mine]" in text                              # FAKECO's own estimates
    assert text.count("[your words]") == 3
    assert "consensus margin" in text.split("## Left out")[1] and "40%" not in text.split("## Left out")[0]
    with pytest.raises(primer.NoLayer):
        primer.build(pod, 3, AS_OF)                     # nobody on the memory layer
    with pytest.raises(primer.NoLayer):
        primer.build(pod, 9, AS_OF)


def test_xthread_lists_read_through_numbers_with_public_tags(pod):
    rt.build(pod, AS_OF)
    lines = xthread.read_through_numbers(pod / "names" / "FAKEB", pod)
    joined = "\n".join(lines)
    assert "[SEC: FAKECO 10Q, 2026-11-04]" in joined
    assert "[Tracker: twrev:9999:yoy_pct, 2026-12-10]" in joined
    assert "[src:" not in joined
