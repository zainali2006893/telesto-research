"""Agent output checker: structure, cite or drop, no trade talk, no copied words. FAKE data only."""
import shutil

import check_agent_output as cao
from conftest import EXAMPLE

Q3 = "2026-11-04/FAKECO_SEC_10Q_2026Q3.txt"


def name(tmp_path):
    d = tmp_path / "names" / "FAKECO"
    shutil.copytree(EXAMPLE, d)
    return d


def test_examples_pass(tmp_path):
    d = name(tmp_path)
    assert cao.check("A2", d / "agents" / "fact_base.md") == []
    assert cao.check("A6", d / "agents" / "bear_panel.md") == []
    assert cao.check("A7", d / "agents" / "coach_notes.md", memo=d / "memo.md") == []


def test_fact_base_wrong_number_or_missing_quote_fails(tmp_path):
    d = name(tmp_path)
    head = "| # | Topic | Claim | Value | Unit | Period | Exact quote | Source | Location |\n|---|---|---|---|---|---|---|---|---|\n"
    f = d / "agents" / "fact_base.md"
    f.write_text(head + f'| F1 | m | GM | 39% [src: {Q3}] | % | Q3 | "Gross margin was 39%." [src: {Q3}] | {Q3} | MD&A |\n')
    probs = cao.check("A2", f)
    assert any("39%" in p for p in probs)
    f.write_text(head + f"| F1 | m | GM | 38.4% [src: {Q3}] | % | Q3 | margin was fine | {Q3} | MD&A |\n")
    assert any("no exact quote" in p for p in cao.check("A2", f))
    f.write_text("| Claim | Value |\n|---|---|\n| x | y |\n")
    assert any("missing column" in p for p in cao.check("A2", f))


def test_bear_panel_structure(tmp_path):
    d = name(tmp_path)
    f = d / "agents" / "bear_panel.md"
    text = f.read_text()
    f.write_text(text.split("## The short who was right")[0])
    assert any("exactly 5" in p for p in cao.check("A6", f))
    assert not any("exactly 5" in p for p in cao.check("A6", f, partial=True))
    f.write_text(text.replace("Probability: 30%", "Probability: likely"))
    assert any("Probability must be" in p for p in cao.check("A6", f))
    f.write_text(text.replace("Falsification test: High-yield", "Test: High-yield"))
    assert any("Falsification test" in p for p in cao.check("A6", f))


def test_agents_may_not_use_mine_tag(tmp_path):
    d = name(tmp_path)
    f = d / "agents" / "bear_panel.md"
    f.write_text(f.read_text().replace("Probability: 25%\nRebuttal: (FAKE stand-in for your words) Funding",
                                       "Probability: 25%\nRebuttal: (FAKE stand-in for your words) Funding", 1)
                 .replace("Only 131 MW of 612 MW contracted is live", "Revenue will be 5,000 [mine]", 1))
    assert any("[mine] is for your numbers only" in p for p in cao.check("A6", f))


def test_trade_recommendations_are_allowed(tmp_path):   # Zain, 2026-12-10
    d = name(tmp_path)
    f = d / "agents" / "expression_note.md"
    f.write_text("# FAKE\nFits best: directional. You should buy at the open and size the position at 5%.\n")
    probs = cao.check("A5", f)
    assert not any("trade instruction" in p for p in probs)
    f.write_text("# FAKE\nFits best: directional, because the variant is company specific.\nReasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
    assert cao.check("A5", f) == []


def test_coach_questions_only_and_no_copied_words(tmp_path):
    d = name(tmp_path)
    f = d / "agents" / "coach_notes.md"
    f.write_text("## Questions\n1. Who is on the other side?\n2. Lead with the call in one line.\n")
    assert any("non-question" in p for p in cao.check("A7", f))
    f.write_text("## Questions\n1. Who is on the other side of this trade and why do they think they are right today?\n")
    memo = d / "memo.md"
    memo.write_text(memo.read_text() + "\nWho is on the other side of this trade and why do they think they are right today.\n")
    assert any("copied from the coach notes" in p for p in cao.check("A7", f, memo=memo))
    f.write_text("## Grades\n| clarity of the call | 3 | x | Fix: move the call up |\n")
    assert any("missing 'evidence'" in p for p in cao.check("A7", f))


def test_macro_tags_checked_against_data(tmp_path):
    pod = tmp_path / "pod"
    (pod / "data" / "macro").mkdir(parents=True)
    (pod / "data" / "macro" / "DGS10.csv").write_text("date,value\n2026-12-01,4.25\n")
    d = name(tmp_path)
    f = d / "agents" / "links.md"
    base = ("## Link 1: rates -> FAKECO\nMechanism: FAKE\nEvidence: the 10-year yield was {v} [macro: DGS10 2026-12-01].\n"
            "Direction: bad for the FAKECO long\nStrength: weak\nSeries to track: DGS10\nStatus: hypothesis\nReasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n{t}")
    f.write_text(base.format(v="4.25", t="Test: FAKE test\n"))
    assert cao.check("A9", f, pod=pod) == []
    f.write_text(base.format(v="4.30", t="Test: FAKE test\n"))
    assert any("not written exactly" in p for p in cao.check("A9", f, pod=pod))
    f.write_text(base.format(v="4.25", t=""))
    assert any("needs a 'Test:'" in p for p in cao.check("A9", f, pod=pod))


def test_radar_and_post_mortem(tmp_path):
    f = tmp_path / "radar.md"
    card = ("## Card {n}\nTicker: FAKE{n}\nDirection: short\nIdea: FAKE\nTrigger: FAKE\n"
            "Worldview belief: Belief 1\nNext catalyst: 2027-01-05\nLoser check: FAKEWIN gains share\nReasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
    hunt = ("## Loser hunt\n- Theme: FAKE inference speed\n  Winners: FAKEWIN\n  Losers: FAKELOSE\n"
            "  Short candidates: FAKELOSE\n")
    f.write_text("".join(card.format(n=i) for i in range(1, 7)) + hunt + "## Hedge note\nFAKE\n")
    assert any("limit is 5" in p for p in cao.check("A1", f))
    f.write_text(card.format(n=1))
    assert any("Hedge note" in p for p in cao.check("A1", f))
    assert any("Loser hunt" in p for p in cao.check("A1", f))
    f.write_text(card.format(n=1) + hunt + "## Hedge note\nFAKE\n")
    assert cao.check("A1", f) == []
    f.write_text(card.format(n=1).replace("Loser check: FAKEWIN gains share\n", "") + hunt + "## Hedge note\nFAKE\n")
    assert any("Loser check" in p for p in cao.check("A1", f))
    f.write_text(card.format(n=1) + hunt + "- Theme: FAKE second theme\n  Losers: ?\n## Hedge note\nFAKE\n")
    assert any("every theme needs one" in p for p in cao.check("A1", f))
    d = name(tmp_path)
    pm = d / "agents" / "post_mortem.md"
    pm.write_text("# FAKE\nCause: wrong timing and bad luck\n")
    assert any("exactly one" in p for p in cao.check("A8", pm))
    pm.write_text("# FAKE\nCause: wrong timing\nReasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
    assert cao.check("A8", pm) == []


def test_tracker_and_mark_tags_checked_against_data(tmp_path):
    pod = tmp_path / "pod"
    (pod / "data" / "trackers").mkdir(parents=True)
    (pod / "data" / "trackers" / "polymarket.csv").write_text(
        "date,series,value,unit,tickers,source\n2026-12-04,pm:fake-ipo,0.62,prob,FAKECO,FAKE\n")
    (pod / "desk").mkdir()
    (pod / "desk" / "private_marks.csv").write_text(
        "date,company,mark_type,valuation_usd_bn,amount_usd_bn,price_per_share,source,note\n"
        "2026-11-01,FakeLab,secondary,200,,,https://example.com/fake,FAKE\n")
    d = name(tmp_path)
    f = d / "agents" / "links.md"
    base = ("## Link 1: IPO odds -> FAKECO\nMechanism: FAKE\nEvidence: the market gives {p} [tracker: pm:fake-ipo 2026-12-04]; "
            "FakeLab last marked at ${m}bn [mark: FakeLab 2026-11-01].\n"
            "Direction: bad for the FAKECO long\nStrength: weak\nSeries to track: pm:fake-ipo\nStatus: hypothesis\nTest: FAKE\nReasoning:\n1. FAKE step one.\n2. FAKE step two.\n3. FAKE step three.\n")
    f.write_text(base.format(p="62%", m="200"))
    assert cao.check("A9", f, pod=pod) == []
    f.write_text(base.format(p="70%", m="200"))
    assert any("pm:fake-ipo on 2026-12-04 is 0.62" in p for p in cao.check("A9", f, pod=pod))
    f.write_text(base.format(p="62%", m="250"))
    assert any("FakeLab mark" in p for p in cao.check("A9", f, pod=pod))
    f.write_text(base.format(p="62%", m="200").replace("2026-12-04]", "2026-12-05]"))
    assert any("no value on 2026-12-05" in p for p in cao.check("A9", f, pod=pod))


def test_judgement_agents_must_show_their_reasoning(tmp_path):
    d = name(tmp_path)
    f = d / "agents" / "variant_note.md"
    f.write_text("# FAKE\nThe gap is in capacity timing [skip].\n")
    assert any("no 'Reasoning:' block" in p for p in cao.check("A3", f))
    f.write_text("# FAKE\nThe gap is in capacity timing [skip].\nReasoning:\n1. FAKE one.\n2. FAKE two.\n")
    assert any("at least 3" in p for p in cao.check("A3", f))
    f.write_text("# FAKE\nThe gap is in capacity timing [skip].\n**Reasoning:**\n1. FAKE one,\n   which wraps.\n"
                 "2. FAKE two.\n3. FAKE three.\n")
    assert cao.check("A3", f) == []
    fb = d / "agents" / "fact_base.md"   # facts only: no reasoning block required
    assert not any("Reasoning" in p for p in cao.check("A2", fb if fb.exists() else f))
