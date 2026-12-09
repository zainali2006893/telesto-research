"""The Figma look (2026-12-07): report markdown, side-by-side review, confirm card, consensus model vs yours,
Morning desk cards and the no-stock-AI-phrasing check. FAKE data only."""
import datetime as dt
import re

import agent_runner
import check_agent_output
import company_page
import drafts
import models
import morning
import pod_app
import structured_forms as sf
from test_pod_app import pod  # noqa: F401  (the FAKE pod fixture)

AS_OF = dt.date(2026, 12, 7)


def test_reasoning_folds_under_why_this_claim():
    text = ("## FAKE claim\nRevenue grew 40% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt].\n\nReasoning:\n"
            "1. FAKE step one.\n2. FAKE step two.\n3. Weakest link: FAKE only one quarter.\n\nMore text.\n")
    html = company_page.report_md(text)
    assert "<details class='why'><summary>Why this claim?</summary><ol>" in html
    assert "<li class='weak'><b>Weakest link:</b> FAKE only one quarter.</li>" in html
    assert "FAKE step two." in html and "More text." in html and "WHYBLOCK" not in html
    assert "[10-Q 2026Q3]" in html          # compact source chip


def test_headline_uses_a_real_claim_but_not_a_label():
    assert company_page.split_headline("# FAKECO fact base\nx", "Facts", "FAKECO")[0] == "Facts"
    h, rest = company_page.split_headline("# Margins are capped by FAKE yield\nbody", "Thesis", "FAKECO")
    assert h == "Margins are capped by FAKE yield" and rest.strip() == "body"
    assert company_page.split_headline("No heading here", "Facts", "FAKECO")[0] == "Facts"


def test_side_by_side_marks_changed_numbers():
    left, right = drafts.side_by_side("Revenue was $40m [src: a].\nSame line.\n", "Revenue was $44m [src: a].\nSame line.\nNew.\n")
    assert "<div class='ln del'>Revenue was <mark>$40m</mark>" in left
    assert "<div class='ln ins'>Revenue was <mark>$44m</mark>" in right and "<div class='ln ins'>New.</div>" in right
    assert "<div class='ln'>Same line.</div>" in left and "<div class='ln'>Same line.</div>" in right
    first, _ = drafts.side_by_side("", "Only new.\n")
    assert "Nothing in the report" in first
    assert drafts.changed_numbers("40 and 30", "44 and 30") == 1


def test_compare_action_and_review_drawer_inputs(pod):  # noqa: F811
    r = pod_app.draft_action(pod, "compare", "FAKECO", "fact_base.md")
    assert r["ok"] and r["section_title"] == "Facts" and "First draft for this section." in r["summary"]
    assert r["right"] and "Nothing in the report" in r["left"]
    assert not pod_app.draft_action(pod, "compare", "FAKECO", "notes.md")["ok"]


def test_confirm_card_says_who_what_and_how_long_without_queueing(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    (d / "raw" / "2026-12-01").mkdir(parents=True, exist_ok=True)
    (d / "raw" / "2026-12-01" / "FAKECO_SEC_8K_2026-12-01__FAKE.txt").write_text("FAKE 8-K")
    before = pod_app.queue_for(pod).snapshot()
    r = pod_app.ask_preview(pod, "FAKECO", "what could go wrong here?")
    assert r["ok"] and r["agent"] == "A6" and r["who"] == "Bear panel" and "you mentioned" in r["why"].lower()
    assert r["sources"][0] == {"date": "1 Dec", "label": "8-K 2026-12-01"}
    assert r["time"] == "Usually a few minutes"
    assert pod_app.queue_for(pod).snapshot() == before            # nothing queued until Start
    assert not pod_app.ask_preview(pod, "FAKECO", "")["ok"]
    assert not pod_app.ask_preview(pod, "NOPE", "x")["ok"]


def test_consensus_model_vs_yours_over_time(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    assert "Optional." in models.render(pod / "names" / "FAKEMART", AS_OF) or models.compare(pod / "names" / "FAKEMART", AS_OF)["rows"]
    for day, rev in (("2026-11-20", "4600"), ("2026-12-03", "4750")):
        (d / "raw" / day).mkdir(parents=True, exist_ok=True)
        (d / "raw" / day / f"FAKECO_BBG_EXPORT_FY2027__FAKECO_BBG_consensus_model_{day}.csv").write_text(
            f"Line item,FY2026,FY2027\nRevenue $m,3100,{rev}\nNote,FAKE,FAKE\n")
    (d / "models").mkdir(exist_ok=True)
    (d / "models" / "ours_2026-11-25.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2027,4500,FAKE\n")
    c = models.compare(d, AS_OF)
    row = next(r for r in c["rows"] if r["period"] == "FY2027" and "revenue" in r["metric"].lower())
    assert row["consensus"] == 4750 and row["ours"] == 4900 and round(row["gap_pct"], 1) == 3.2
    rev = [m for m in c["moves"] if m["period"] == "FY2027" and "revenue" in m["metric"].lower()]
    who = {m["who"]: m for m in rev}
    assert who["Consensus"]["to"] == 4750 and str(who["Consensus"]["since"]) <= "2026-11-20"
    assert who["You"]["from"] == 4500 and who["You"]["to"] == 4900
    html = models.render(d, AS_OF, "FAKECO")
    assert "Consensus model and your model" in html and "How the numbers moved" in html and "stays on this Mac" in html
    # point in time: on 1 Dec only the first file existed
    assert next(r for r in models.compare(d, dt.date(2026, 12, 1))["rows"] if r["period"] == "FY2027"
                and "revenue" in r["metric"].lower())["consensus"] == 4600


def test_saving_estimates_keeps_a_dated_copy_guarded_from_agents(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    r = sf.save_estimates(pod, d, [{"metric": "revenue $m", "period": "FY2027", "value": "5000", "reasoning": "FAKE"}])
    assert r["ok"]
    snap = d / "models" / f"ours_{dt.date.today().isoformat()}.csv"
    assert snap.read_text() == (d / "estimates.csv").read_text()
    assert "models/**" in agent_runner.YOURS_PER_NAME


def test_ai_tics_flagged_but_quotes_are_fine():
    bad = ["Demand is not the question. The cost of serving it is.", "It's not a chip story, it's a power story.",
           "This isn't about price; it's about supply.", "Not just faster but cheaper.", "Let's dive in.", "We delve."]
    for line in bad:
        assert check_agent_output.ai_tics(line), line
    ok = ["Revenue is not reported by segment [src: a].", "It is not clear whether the FAKE contract renews.",
          'The CEO said "it\'s not a demand problem, it\'s supply" [src: a].', "> It's not X, it's Y.",
          "The question is whether margin holds."]
    for line in ok:
        assert not check_agent_output.ai_tics(line), line


def test_ai_tic_fails_an_agent_check(tmp_path):
    out = tmp_path / "names" / "FAKECO" / "agents" / "links.md"
    out.parent.mkdir(parents=True)
    out.write_text("# FAKE\nHere's the thing: nothing.\n")
    probs = check_agent_output.check("A12", out, pod=tmp_path)
    assert any("writing tic" in p for p in probs)


def test_every_skill_bans_the_tics():
    from pathlib import Path
    for sk in (Path(__file__).resolve().parent.parent / "skills").glob("*/SKILL.md"):
        assert "No stock AI phrasing" in sk.read_text(), sk
    rules = (Path(__file__).resolve().parent.parent / "tools" / "agent_rules.md").read_text()
    assert "No stock AI phrasing" in rules


def test_morning_desk_cards_have_one_primary_button(pod):  # noqa: F811
    g = pod_app.dashboard.gather(pod, AS_OF)
    items = morning.desk_items(pod, g, [], {}, AS_OF, g["alerts"])
    assert items and all(x["primary"].count("class='run'") == 1 for x in items)
    html = morning.desk_html(items)
    assert "<div class='num'>01</div>" in html and "AI work ready" in html
    assert not re.search(r"(?i)\b(buy now|sell now|place order)\b", html)
    assert morning.headline_count(2) == "Two things deserve your attention before the open."


def test_company_page_has_three_columns_and_no_order_controls(pod):  # noqa: F811
    html = pod_app.page(pod, main_only=True)
    names = html.split('id="names"')[1].split("<section")[0]
    assert "<nav class='lnav'" in names and "<div class='rep'>" in names and "<details class='rail tray'" in names
    assert "askPreview('FAKECO')" in names and "Review side by side" in names and "THE VIEW IN ONE LINE" in names
    assert "data-k='activity'" in names and "Running quietly" not in names
    assert not re.search(r"(?i)\b(buy|sell) (now|order)\b|place order", names)
