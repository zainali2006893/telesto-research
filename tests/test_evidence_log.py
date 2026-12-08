"""One evidence stream for theme pages, company pages and helper packs. FAKE data only."""
import datetime as dt

import agent_inputs
import company_page
import evidence_log
import themes
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 8)


def setup(pod):  # noqa: F811
    t = "FAKEX"
    (pod / "names" / t / "raw" / "2026-12-01").mkdir(parents=True)
    (pod / "names" / t / "raw" / "2026-12-01" / "FAKEX_SEC_10Q_2026Q3.txt").write_text("FAKE 10-Q")
    (pod / "names" / t / "raw" / "2025-01-01").mkdir(parents=True)
    (pod / "names" / t / "raw" / "2025-01-01" / "FAKEX_SEC_10K_2024.txt").write_text("FAKE old")
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / f"{t}.csv").write_text(
        "date,close\n2026-12-03,100\n2026-12-04,108\n2026-12-05,107\n")
    (pod / "data" / "read_throughs").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "read_throughs" / "index.csv").write_text(
        "date,source,target,relation,kind,headline,id\n2026-12-06,FAKESUP,FAKEX,supplier,filing,FAKE supplier 8-K,rt-1\n")
    (pod / "data" / "trackers").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "trackers" / "dram_spot.csv").write_text(
        "date,series,value,unit,tickers,source\n2026-11-20,dram:fake,10,usd,FAKEX,FAKE page\n"
        "2026-12-07,dram:fake,15,usd,FAKEX,FAKE page\n")
    (pod / "desk" / "themes").mkdir(parents=True, exist_ok=True)
    (pod / "desk" / "themes" / "fake.md").write_text(
        "# FAKE theme\nQuestion: ?\nTickers: FAKEX\n\n## Indicators\n- dram:fake | down | FAKE short wants falling\n")
    return t


def test_stream_gathers_every_kind_newest_first(pod):  # noqa: F811
    t = setup(pod)
    inds = themes.load(pod)[0][1]["indicators"]
    items = evidence_log.stream(pod, [t], AS_OF, indicators=inds)
    kinds = [x["kind"] for x in items]
    assert {"New file", "Big move", "Read-through", "Indicator"} <= set(kinds)
    assert "Tracker" not in kinds                      # dram:fake is shown once, as the indicator
    assert "Tracker" in [x["kind"] for x in evidence_log.stream(pod, [t], AS_OF)]
    assert [x["date"] for x in items] == sorted([x["date"] for x in items], reverse=True)
    assert not any("old" in x["text"] or "10K" in x["text"] for x in items)        # older than 45 days
    ind = next(x for x in items if x["kind"] == "Indicator")
    assert ind["tone"] == "against you" and "+50.0%" in ind["text"]


def test_point_in_time(pod):  # noqa: F811
    t = setup(pod)
    items = evidence_log.stream(pod, [t], dt.date(2026, 12, 2))
    assert not any(x["date"] > dt.date(2026, 12, 2) for x in items)
    assert any(x["kind"] == "New file" for x in items)


def test_theme_page_and_company_page_show_same_stream(pod):  # noqa: F811
    t = setup(pod)
    page = themes.render(pod, AS_OF)
    assert "What&#x27;s new" in page and "FAKE supplier 8-K" in page
    assert (pod / "data" / "evidence" / "theme_fake.md").exists()
    side = company_page._linked_themes(pod, t, AS_OF)
    assert "In your themes:" in side and "FAKE theme" in side and "FAKE supplier 8-K" in side


def test_markdown_never_cites_agent_drafts(pod):  # noqa: F811
    t = setup(pod)
    md = evidence_log.markdown(evidence_log.stream(pod, [t], AS_OF), "x")
    assert "agents/" not in md and "[src: data/read_throughs/index.csv]" in md
