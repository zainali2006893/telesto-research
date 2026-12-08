"""Zain's feedback on the new look (2026-12-07): plain-English file news, time-aware Morning line, section links,
calendar tags. FAKE data only."""
import datetime as dt
from pathlib import Path

import calendar_page
import company_page  # noqa: F401
import dashboard
import morning
import pod_app
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)
ROOT = Path(__file__).resolve().parent.parent


def test_new_files_become_one_plain_sentence_with_details_behind_a_click(pod):  # noqa: F811
    d = pod / "names" / "FAKECO" / "raw" / "2026-12-06"
    d.mkdir(parents=True, exist_ok=True)
    for f in ("FAKECO_SEC_13G_2026-12-04__FAKE SCHEDULE 13G 0001595888-26-000160.xml",
              "FAKECO_SEC_13G_2026-12-03__FAKE SCHEDULE 13G-A 0001595888-26-000130.xml",
              "FAKECO_SEC_FORM4_2026-12-05__FAKE FORM 4 0001437749-26-037777.xml"):
        (d / f).write_text("FAKE")
    s = morning.files_sentence(morning.new_files(pod, "FAKECO", AS_OF))
    assert s == "3 new files in the pod since Sun 6 Dec: two 13G ownership filings and a Form 4 insider trade."
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / "latest.json").write_text(
        '{"prices":{"FAKECO":{"price":92,"prev_close":100,"time":"2026-12-07T15:00:00Z"}}}')
    g = pod_app.dashboard.gather(pod, AS_OF)
    html = morning.todo_html(pod, g, ["FAKECO"], morning.day_moves(pod), AS_OF)
    assert "two 13G ownership filings" in html and "Show the 3 files" in html
    assert "0001595888" not in html and "__" not in html and ".xml" not in html


def test_morning_line_follows_the_new_york_clock():
    utc = dt.timezone.utc
    assert morning.market_phase(dt.datetime(2026, 12, 7, 12, 0, tzinfo=utc)) == "before the open"      # 7:00 NY
    assert morning.market_phase(dt.datetime(2026, 12, 7, 17, 58, tzinfo=utc)) == "today"               # 12:58 NY
    assert morning.market_phase(dt.datetime(2026, 12, 7, 22, 0, tzinfo=utc)) == "before tomorrow's open"
    assert morning.market_phase(dt.datetime(2026, 12, 11, 22, 0, tzinfo=utc)) == "before Monday's open"  # Friday
    assert morning.market_phase(dt.datetime(2026, 12, 12, 15, 0, tzinfo=utc)) == "before Monday's open"  # Saturday
    assert morning.headline_count(8, dt.datetime(2026, 12, 7, 17, 58, tzinfo=utc)) == \
        "8 things deserve your attention today."


def test_markets_strip_cells_are_all_the_same_shape():
    html = morning.markets_html({"SPY": (-1.0, ""), "QQQ": (-1.7, "")}, -0.67)
    assert html.count("<div class='k'>") == 3 and "<a href='#book'" not in html and "class='book'" in html


def test_section_links_open_the_company_page_not_a_blank_one():
    js = dashboard.JS
    assert "closest('section.page')" in js and "closest('.namecard')" in js and "scrollIntoView" in js


def test_ui_lines_drop_source_tags_and_raw_file_names():
    assert dashboard.strip_tags("Quiet period ends: 25 days after listing [calc]; expect initiations") == \
        "Quiet period ends: 25 days after listing; expect initiations"
    cell = dashboard.src_cell("2026-11-04/FAKECO_SEC_10Q_2026Q3.txt (FAKE)")
    assert ">10-Q 2026Q3 (FAKE)<" in cell and "title='2026-11-04/FAKECO_SEC_10Q_2026Q3.txt'" in cell
    assert dashboard.src_cell("company IR page") == "company IR page"
    assert dashboard.export_name("FAKECO_BBG_EXPORT_FY2027__x.csv") == "Bloomberg export"


def test_calendar_tags_differ_no_empty_column_and_repeats_flagged(pod):  # noqa: F811
    (pod / "desk" / "calendar.csv").write_text(
        "date,ticker,event,what_it_tests,source\n"
        "2026-12-14,FAKECO,FAKE quiet period ends [calc]; initiations,,FAKE\n"
        "2026-12-15,FAKECO,FAKE lock-up: about 303m shares,,FAKE\n"
        "2027-01-05,FAKECO,FAKE lock-up: about 303m shares,,FAKE\n"
        "2027-01-20,MACRO,FAKE jobs report,Rates path,FAKE\n")
    g = pod_app.dashboard.gather(pod, AS_OF)
    html = calendar_page.render(pod, g, AS_OF)
    assert "[calc]" not in html and "Why it matters" not in html
    assert "Same wording as the 15 Dec row" in html and html.count("Same wording") == 1
    assert "<div class='cwhy'>Rates path</div>" in html and "class='cdate'" in html
    css = calendar_page.CSS
    colours = [css.split(f".ctag.{k}{{")[1].split("}")[0] for k in ("held", "ours", "rt", "macro")]
    assert len(set(colours)) == 4 and "#fff" in colours[0]      # four different looks, Held strongest


def test_one_line_view_appears_once_and_rules_table_once(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    (d / "thesis.md").write_text("# Thesis\n\n## The call in one sentence\nFAKE: FakeCo is priced like a monopoly.\n\nMore.\n")
    g = pod_app.dashboard.gather(pod, AS_OF)
    n = next(x for x in g["names"] if x["ticker"] == "FAKECO")
    html = company_page.sections_html(n, n["dir"], pod, [], AS_OF)
    assert html.lower().count("the view in one line") == 1
    th = html.split("id='sec-FAKECO-thesis'")[1].split("class='kick'>")[1].split("</div>")[0]
    assert "FakeCo is priced" not in th           # never inside the small all-caps label


def test_chat_replies_render_markdown_and_no_rulebook_patter():
    c = {"agent": "A14", "ticker": "FAKECO", "mode": "", "messages": [
        {"who": "you", "text": "**mine** stays as typed"},
        {"who": "agent", "text": "Two things:\n\n- supply\n- the DCF\n\n**Which one** pays first?"}]}
    v = pod_app.chat_view(c)
    assert "<b>Which one</b>" in v["messages"][1]["html"] and "<li>supply</li>" in v["messages"][1]["html"]
    assert "html" not in v["messages"][0]
    assert "rulebook" not in v["help"] and "which principle" not in v["help"]


def test_no_uppercase_styling_on_tags_tabs_or_table_heads():
    import theme
    css = theme.CSS + dashboard.CSS + calendar_page.CSS
    for rule in (".stag{", ".pill{", ".ctag{", "th{font-size"):
        body = css.split(rule)[1].split("}")[0]
        assert "uppercase" not in body, rule
