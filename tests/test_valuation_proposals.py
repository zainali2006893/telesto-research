"""Proposed valuation changes: one quoted fact each, arithmetic shown, Zain approves, edits or rejects. FAKE data only."""
import csv
import datetime as dt

import agent_inputs
import check_agent_output as cao
import review_queue
import valuation
import valuation_proposals as vp
from test_valuation import AS_OF, FILE, setup
from test_pod_app import pod  # noqa: F401

QUOTE = "We expect operating margin of 22% next year as the FAKE plant ramps"
GOOD = f"""# FAKEV valuation proposals

## Proposal 1: Operating margin
- Change: 25% -> 22%
- Fact: "{QUOTE}" [src: FAKEV_TRANSCRIPT_2026Q3.txt]
- Arithmetic: management's guide is the new margin, 22% [calc]

Reasoning:
1. Management guided operating margin to 22% [src: FAKEV_TRANSCRIPT_2026Q3.txt].
2. The file says 25%, three points higher [calc].
3. Weakest link: the guide covers one year, and the file is about the whole advantage period.

## Open questions for Zain
- Is the plant ramp a one-off?
"""


def with_raw(pod):  # noqa: F811
    nd = setup(pod)
    r = nd / "raw" / "2026-11-05"
    r.mkdir(parents=True)
    (r / "FAKEV_TRANSCRIPT_2026Q3.txt").write_text(f"CFO: {QUOTE}. Thank you.\n")
    (nd / "agents").mkdir()
    (nd / "agents" / "valuation_proposals.md").write_text(GOOD)
    return nd


def test_parse_and_check_a_good_file(pod):  # noqa: F811
    nd = with_raw(pod)
    ps = vp.parse(GOOD)
    assert len(ps) == 1 and ps[0]["key"] == "margin" and ps[0]["old"] == 0.25 and ps[0]["new"] == 0.22
    assert vp.check(GOOD, nd) == []
    assert cao.check("A16", nd / "agents" / "valuation_proposals.md", pod=pod) == []


def test_check_refuses_a_number_without_a_fact_or_a_wrong_old_value(pod):  # noqa: F811
    nd = with_raw(pod)
    bad = GOOD.replace(f'"{QUOTE}" ', "").replace("[calc]\n", "\n", 1)
    probs = vp.check(bad, nd)
    assert any("exact quote" in p for p in probs) and any("Arithmetic" in p for p in probs)
    assert any("your file says '25%'" in p for p in vp.check(GOOD.replace("25% -> 22%", "30% -> 22%"), nd))
    assert vp.check("# nothing\n", nd)
    assert vp.check("## No change\nThe newest filing repeats last quarter.\n", nd) == []


def test_approve_changes_only_the_value_and_logs_the_fact(pod):  # noqa: F811
    nd = with_raw(pod)
    valuation.record(pod, nd, now=dt.datetime(2026, 12, 6), as_of=AS_OF)
    ps = vp.pending(pod, nd, AS_OF)
    assert len(ps) == 1 and ps[0]["preview"]["after"] < ps[0]["preview"]["before"]
    c = vp.card(ps[0])
    assert c["priced"] and c["toward"] and c["value_before"].startswith("$")
    r = vp.decide(pod, nd, ps[0]["id"], "approve", now=dt.datetime(2026, 12, 7, 10))
    assert r["ok"], r
    text = (nd / "valuation.md").read_text()
    assert text == FILE.replace("| Operating margin | 25% |", "| Operating margin | 22% |")
    log = list(csv.DictReader(open(nd / valuation.LOG)))
    assert log[-1]["source"] == "proposal approved" and QUOTE in log[-1]["why"]
    assert vp.pending(pod, nd, AS_OF) == []           # decided: never comes back


def test_edit_uses_your_number_and_reject_changes_nothing(pod):  # noqa: F811
    nd = with_raw(pod)
    pid = vp.pending(pod, nd, AS_OF)[0]["id"]
    assert not vp.decide(pod, nd, pid, "edit", "lots")["ok"]
    assert vp.decide(pod, nd, pid, "edit", "23%")["ok"]
    assert "| Operating margin | 23% |" in (nd / "valuation.md").read_text()
    (nd / "valuation.md").write_text(FILE)
    (nd / "agents" / "valuation_proposals.md").write_text(GOOD.replace("22%", "21%"))
    pid = vp.pending(pod, nd, AS_OF)[0]["id"]
    assert vp.decide(pod, nd, pid, "reject")["ok"]
    assert (nd / "valuation.md").read_text() == FILE and vp.pending(pod, nd, AS_OF) == []


def test_stale_proposal_is_hidden_once_your_file_moved(pod):  # noqa: F811
    nd = with_raw(pod)
    (nd / "valuation.md").write_text(FILE.replace("| Operating margin | 25% |", "| Operating margin | 24% |"))
    assert vp.pending(pod, nd, AS_OF) == []


def test_review_queue_and_valuation_section_show_proposals(pod):  # noqa: F811
    with_raw(pod)
    xs = [x for x in review_queue.items(pod) if x.get("kind") == "proposal"]
    assert len(xs) == 1 and xs[0]["ticker"] == "FAKEV" and "Operating margin" in xs[0]["section"]
    assert "rqProposal" in review_queue.JS and "/api/proposal" in review_queue.JS
    assert "Review 1 proposed change" in valuation.html_block(pod, pod / "names" / "FAKEV", AS_OF)


def test_gate_bundle_and_guard(pod):  # noqa: F811
    import agent_runner
    nd = with_raw(pod)
    assert agent_inputs.allowed("A16", nd, pod)[0]
    (nd / "valuation.md").rename(nd / "v.bak")
    ok, why = agent_inputs.allowed("A16", nd, pod)
    assert not ok and "valuation assumptions" in why
    (nd / "v.bak").rename(nd / "valuation.md")
    ok, msg, path = agent_inputs.build("A16", nd, pod)
    text = path.read_text()
    assert ok and "what the price assumes" in text and "Operating margin | 25%" in text
    assert "valuation.md" in agent_runner.YOURS_PER_NAME and agent_runner.SKILLS["A16"] == "a16-valuation-checker"
