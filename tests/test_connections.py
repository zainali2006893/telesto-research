"""Connections engine: links between themes, companies and concepts. FAKE data only."""
import datetime as dt
import json

import connections as cx

AS_OF = dt.date(2026, 12, 8)

MAP = """# FAKE supply-chain map
### FAKEA
Suppliers: FAKEB
Peers: FAKEP
Shared bottlenecks: FAKEHBM

### FAKEB
Customers: FAKEA

### FAKEL
Shared bottlenecks: FAKEHBM

### FAKES
Shared bottlenecks: FAKEHBM
"""


def make_pod(tmp_path):
    p = tmp_path / "pod"
    (p / "desk" / "themes").mkdir(parents=True)
    (p / "desk" / "supply_chain_map.md").write_text(MAP)
    (p / "desk" / "themes" / "fake.md").write_text("# FAKE memory theme\nQuestion: ?\nTickers: FAKEA\n")
    for t in ("FAKEA", "FAKEB", "FAKEL", "FAKES", "FAKEP", "FAKEC", "FAKED", "FAKEE"):
        (p / "names" / t / "raw").mkdir(parents=True)
    (p / "names" / "FAKEL" / "rules_sheet.md").write_text("| Field | Value |\n|---|---|\n| Status | Long |\n")
    (p / "names" / "FAKES" / "rules_sheet.md").write_text("| Field | Value |\n|---|---|\n| Status | Short |\n")
    return p


def call(pod, t, day, text):
    d = pod / "names" / t / "raw" / day
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{t}_TRANSCRIPT_FAKE.txt").write_text(text)


def prices(pod, t, vals):
    d = pod / "data" / "prices"
    d.mkdir(parents=True, exist_ok=True)
    start = AS_OF - dt.timedelta(days=len(vals) - 1)
    (d / f"{t}.csv").write_text("date,close\n" + "".join(
        f"{start + dt.timedelta(days=i)},{v}\n" for i, v in enumerate(vals)))


def test_long_and_short_sharing_a_bottleneck_is_loud(tmp_path):
    pod = make_pod(tmp_path)
    res = cx.build(pod, AS_OF)
    swp = [x for x in res["found"] if x["kind"] == "shared weak point"]
    loud = [x for x in swp if x["loud"]]
    assert loud and {"FAKEL", "FAKES"} <= set(loud[0]["path"])
    assert res["found"][0]["loud"]                       # loud ones lead
    assert "Weakest link" in loud[0]["steps"][-1]
    assert (pod / "data" / "connections" / f"links_{AS_OF}.json").exists()


def test_who_loses_names_map_peers_outside_the_theme(tmp_path):
    pod = make_pod(tmp_path)
    res = cx.build(pod, AS_OF)
    wl = [x for x in res["found"] if x["kind"] == "who loses"]
    assert [x["path"][-1] for x in wl] == ["FAKEP"]
    assert "never a call" in wl[0]["steps"][2]


def test_bridge_via_a_reported_concept(tmp_path):
    pod = make_pod(tmp_path)
    call(pod, "FAKEC", "2026-11-20", "Our FAKEHBM supply is tight. Demand for FAKEHBM grew.")
    res = cx.build(pod, AS_OF)
    br = [x for x in res["found"] if x["kind"] == "hidden bridge"]
    ends = {x["path"][-1] for x in br}
    assert "FAKEC" in ends                               # theme -> FAKEA -> FAKEHBM -> FAKEC
    one = [x for x in br if x["path"][-1] == "FAKEC"][0]
    assert any("FAKEC_TRANSCRIPT_FAKE.txt" in s for s in one["sources"])


def test_spreading_needs_three_new_and_few_before(tmp_path):
    pod = make_pod(tmp_path)
    (pod / "names" / "FAKEC" / "kpi_terms.txt").write_text("FAKEWORD\n")
    for t in ("FAKEC", "FAKED", "FAKEE"):
        call(pod, t, "2026-11-30", f"We now see FAKEWORD everywhere at {t}.")
    res = cx.build(pod, AS_OF)
    assert not [x for x in res["found"] if x["kind"] == "spreading"]   # no older filings: "new" means nothing
    for t in ("FAKEC", "FAKED", "FAKEE"):
        d = pod / "names" / t / "raw" / "2026-03-01"
        d.mkdir(parents=True)
        (d / f"{t}_10Q_FAKE.txt").write_text("An older FAKE report about other things.")
    res = cx.build(pod, AS_OF)
    sp = [x for x in res["found"] if x["kind"] == "spreading"]
    assert sp and "FAKEWORD" in sp[0]["title"]
    # the same word mentioned by two firms in the window before: no longer new
    for t in ("FAKEC", "FAKED"):
        call(pod, t, "2026-07-01", "FAKEWORD was already here.")
    res = cx.build(pod, AS_OF)
    assert not [x for x in res["found"] if x["kind"] == "spreading"]


def test_future_and_stale_files_are_not_read(tmp_path):
    pod = make_pod(tmp_path)
    call(pod, "FAKEC", "2026-12-20", "FAKEHBM from the future.")
    call(pod, "FAKED", "2025-06-01", "FAKEHBM from long ago.")
    g = cx.graph(pod, AS_OF)
    assert "FAKEC" not in g["mentions"] and "FAKED" not in g["mentions"]


def test_not_moved_yet_on_map_links(tmp_path):
    pod = make_pod(tmp_path)
    prices(pod, "FAKEA", [100] * 5 + [100, 103, 106, 108, 110, 112])
    prices(pod, "FAKEB", [50] * 11)
    res = cx.build(pod, AS_OF)
    nm = [x for x in res["found"] if x["kind"] == "not moved yet"]
    assert nm and nm[0]["path"] == ["FAKEA", "FAKEB"]


def test_hubs_are_left_out_of_bridges():
    edges = [("H", f"X{i}", "b", "", "") for i in range(8)] + [(f"Y{i}", f"Z{i}", "b", "", "") for i in range(3)]
    assert "H" in cx.hubs(edges)
    assert cx.hubs(edges[:5]) == set()                   # too small a map to judge


def test_map_and_themes_never_written(tmp_path):
    pod = make_pod(tmp_path)
    before = (pod / "desk" / "supply_chain_map.md").read_text(), (pod / "desk" / "themes" / "fake.md").read_text()
    cx.build(pod, AS_OF)
    after = (pod / "desk" / "supply_chain_map.md").read_text(), (pod / "desk" / "themes" / "fake.md").read_text()
    assert before == after


def test_cards_and_markdown(tmp_path):
    pod = make_pod(tmp_path)
    assert cx.cards_html(pod) == ""
    cx.build(pod, AS_OF)
    h = cx.cards_html(pod, limit=2)
    assert h.count("ovcard link") == 2 and "never a call" in h
    md = cx.markdown(cx.latest(pod))
    assert "Reasoning:" in md and "1. " in md
    json.loads((pod / "data" / "connections" / f"links_{AS_OF}.json").read_text())


def test_overnight_builds_links_and_morning_shows_them(tmp_path):
    import overnight
    pod = make_pod(tmp_path)
    out = overnight.run(pod, AS_OF, dry_run=True)
    assert "worth a look" in out["links"]
    assert "Connections:" in (pod / "data" / "overnight" / f"log_{AS_OF}.md").read_text()
    h = overnight.morning_html(pod)
    assert "New link" in h and "ovgrid" in h


def two_themes(pod):
    (pod / "desk" / "themes" / "fake2.md").write_text("# FAKE short theme\nQuestion: ?\nTickers: FAKES\n")


def test_themes_link_to_each_other_through_a_shared_bottleneck(tmp_path):
    pod = make_pod(tmp_path)
    (pod / "desk" / "supply_chain_map.md").write_text(MAP.replace("### FAKEA\nSuppliers: FAKEB\nPeers: FAKEP\n"
                                                                  "Shared bottlenecks: FAKEHBM",
                                                                  "### FAKEA\nSuppliers: FAKEB\nPeers: FAKEP\n"
                                                                  "Shared bottlenecks: FAKEHBM"))
    two_themes(pod)
    res = cx.build(pod, AS_OF)
    tl = [x for x in res["edges"] if x[2] == "linked themes"]
    assert tl and "FAKEHBM" in tl[0][4]
    assert res["themes"]["FAKE short theme"] == "fake2"


def test_linked_line_and_drawer_click_through(tmp_path):
    pod = make_pod(tmp_path)
    two_themes(pod)
    call(pod, "FAKEC", "2026-11-20", "Our FAKEHBM supply is tight.")
    cx.build(pod, AS_OF)
    line = cx.linked_line(pod, "FAKEA")
    assert "Linked to" in line and "href='#name-FAKEB'" in line and "goTheme" in line and "openLinks" in line
    th = cx.linked_line(pod, "theme:FAKE memory theme")
    assert "FAKE short theme" in th and "#name-FAKEA" not in th       # its own tickers are already on the page
    d = cx.api_links(pod, "concept:FAKEHBM")
    assert d["ok"] and "FAKEC" in d["html"] and "Said in filings and calls" in d["html"]
    assert "tight" in d["html"]
    assert not cx.api_links(pod, "")["ok"]


def test_company_page_and_theme_page_show_the_line(tmp_path):
    import company_page
    import themes
    pod = make_pod(tmp_path)
    two_themes(pod)
    cx.build(pod, AS_OF)
    assert "Linked to" in company_page._linked_themes(pod, "FAKEA", AS_OF)
    page = themes.render(pod, AS_OF)
    assert "id='theme-fake2'" in page and "Linked to" in page


def test_mentions_fast_on_big_filings(tmp_path):
    """FAKE: a 4 MB filing and 300 terms, most never mentioned, must scan in well under a few seconds."""
    import time
    d = tmp_path / "names" / "FAKEZ" / "raw" / "2026-12-01"
    d.mkdir(parents=True)
    (d / "FAKEZ_SEC_10K_2026-12-01.txt").write_text(("FAKE filler about revenue and costs. " * 110_000)
                                                     + "Supply of HBM stayed tight. ")
    terms = ["HBM"] + [f"fake term {i}" for i in range(300)]
    t0 = time.time()
    m = cx.mentions(tmp_path, terms, dt.date(2026, 12, 8))
    assert time.time() - t0 < 5
    assert "HBM" in m["FAKEZ"] and len(m["FAKEZ"]) == 1


def test_accounting_sense_does_not_count(tmp_path):
    pod = make_pod(tmp_path)
    (pod / "names" / "FAKEC" / "kpi_terms.txt").write_text("allocation\n")
    call(pod, "FAKEC", "2026-11-20", "The purchase price allocation was final. Compute allocation to FAKE labs grew.")
    call(pod, "FAKED", "2026-11-20", "The allocation of income tax expense was updated.")
    m = cx.mentions(pod, ["allocation"], AS_OF)
    assert "Compute allocation" in m["FAKEC"]["allocation"][0][2]
    assert "FAKED" not in m


def test_hubs_scale_with_the_pod():
    edges = [(t, f"concept:w{i}", "reported", "", "") for t in ("A", "B", "C", "D", "E", "F", "G", "H") for i in range(9)]
    assert cx.hubs(edges) == {f"concept:w{i}" for i in range(9)}          # words every company uses
    edges = [(t, f"concept:w{i}", "reported", "", "") for t in ("A", "B", "C", "D", "E", "F", "G", "H") for i in range(9) if i < 2 or t < "C"]
    assert all(not h.startswith("concept:w") or h in ("concept:w0", "concept:w1") for h in cx.hubs(edges))
    assert not {"A", "B"} & cx.hubs(edges)                               # a wordy filing doesn't make a company a hub


def test_morning_only_shows_findings_that_pass():
    assert cx.passes({"kind": "shared weak point", "loud": True, "sources": ["names/A/raw/x", "names/B/raw/y"]})
    assert not cx.passes({"kind": "shared weak point", "loud": False, "sources": ["names/A/raw/x"]})
    assert not cx.passes({"kind": "hidden bridge", "sources": ["names/A/raw/x", "names/C/raw/y"]})
    assert cx.passes({"kind": "hidden bridge", "sources": ["desk/supply_chain_map.md", "names/C/raw/y"]})
    assert not cx.passes({"kind": "who loses", "sources": []})
