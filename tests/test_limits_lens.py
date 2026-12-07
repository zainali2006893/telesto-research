"""Limits to growth as KPIs (tools/limits.py, A13) and the investor-lens thesis debate (A14). FAKE data only."""
import datetime as dt

import agent_chat
import agent_inputs
import agent_runner
import check_agent_output as cao
import company_page
import drafts
import limits
import morning
from conftest import POD
from test_pod_app import pod  # noqa: F401  (the FAKE pod fixture)

NOW = dt.datetime(2026, 12, 6, 23, 0)

FAKE_LIMITS = """# Limits to growth: FAKECO (FAKE)

## Limit 1: Margins capped by chip yield
- Metric: gross_margin_pct
- Now: 38 [src: FAKECO_Q3_call.txt]
- Bites at: below 35
- Lifts at: above 45
- Applies to: this company
- Why it matters: every wafer is one chip, so a small yield gain lifts margins a lot.
- Watch for: yield update in the Q4 call; end date of the supply agreements

Reasoning:
1. Margins sit at 38 [src: FAKECO_Q3_call.txt].
2. Management tied them to yield.
3. So yield sets the ceiling on margins.
4. Weakest link: contract terms may matter more than yield.

## Limit 2: Power for data centres
- Metric: sector_power_gw
- Now: not reported [skip]
- Bites at: set by you
- Applies to: whole sector
- Why it matters: every compute company needs grid power, so it doesn't set FakeCo apart.

Reasoning:
1. Power is short for everyone in the FAKE sector pack.
2. It caps deployment, not one company's share.
3. So it is shared.
4. Weakest link: FakeCo may have power others lack.
"""


def test_parse_and_status():
    lims = limits.parse(FAKE_LIMITS)
    assert [x["title"] for x in lims] == ["Margins capped by chip yield", "Power for data centres"]
    one = lims[0]
    assert limits.comparison(one["bites_at"]) == ("below", 35.0)
    assert limits.status(one, 34) == "hit"
    assert limits.status(one, 37) == "near"          # within 10% of 35
    assert limits.status(one, 41) == "ok"
    assert limits.status(one, 46) == "lifting"
    assert limits.status(one, None) == "nonumber"
    assert limits.status(lims[1], 3.0) == "nolevel"  # "set by you"
    assert limits.check(FAKE_LIMITS) == []


def test_check_catches_vague_limits():
    bad = "## Limit 1: Something\n- Metric: x\n- Now: 12\n- Bites at: when it gets bad\n- Applies to: everyone\n"
    probs = limits.check(bad)
    assert any("Why it matters" in p for p in probs)
    assert any("'Bites at:' needs" in p for p in probs)
    assert any("no tag" in p for p in probs)
    assert any("'Applies to:'" in p for p in probs)
    assert limits.check("no limits here") == ["no '## Limit N: <name>' sections"]


def test_metrics_csv_wins_over_the_text(tmp_path):
    d = tmp_path / "FAKECO"
    (d / "report").mkdir(parents=True)
    (d / "report" / "limits.md").write_text("<!-- telesto-report {\"by\": \"x\"} -->\n" + FAKE_LIMITS)
    (d / "metrics.csv").write_text("date,metric,value,source\n2026-08-01,gross_margin_pct,40,FAKE\n"
                                   "2026-11-05,gross_margin_pct,36.5,FAKE Q3\n")
    got = limits.for_name(d)
    assert got[0]["value"] == 36.5 and got[0]["status"] == "near" and "2026-11-05" in got[0]["value_from"]
    html = limits.cards_html(got)
    assert "Near" in html and "Limits the whole sector shares" in html


def test_a13_output_passes_the_checker_and_reasoning(pod, tmp_path):  # noqa: F811
    p = pod / "names" / "FAKECO" / "agents" / "limits.md"
    p.write_text(FAKE_LIMITS)
    assert cao.check("A13", p, pod=pod) == []
    p.write_text(FAKE_LIMITS.replace("Reasoning:\n1. Margins", "Notes:\n1. Margins"))
    assert any("Reasoning" in x for x in cao.check("A13", p, pod=pod))


def test_skill_examples_pass():
    ex = (POD / "skills" / "a13-limits-to-growth" / "SKILL.md").read_text().split("## Worked example")[1]
    ex = ex.split("## Mistakes")[0]
    assert limits.check(ex) == []


def test_limits_draft_routes_approves_and_shows_as_kpis(pod):  # noqa: F811
    assert drafts.route("what limits growth here?")[0] == "A13"
    assert drafts.route("how much of the total addressable market do they have")[0] == "A13"
    assert drafts.route("hmm")[0] == "A9"
    d = pod / "names" / "FAKECO"
    (d / "agents" / "limits.md").write_text(FAKE_LIMITS)
    w = [x for x in drafts.pending(pod, d) if x["file"] == "limits.md"]
    assert w and w[0]["section"] == "limits" and w[0]["who"] == "Limits-to-growth analyst"
    assert drafts.approve(pod, d, "limits.md", now=NOW)["ok"]
    n = {"ticker": "FAKECO", "status": "Watch", "dir": d}
    page = company_page.sections_html(n, d, pod)
    assert "Limits to growth" in page and "class='kpis'" in page and "Margins capped by chip yield" in page
    (d / "metrics.csv").write_text("date,metric,value,source\n2026-11-05,gross_margin_pct,34,FAKE\n")
    near = limits.alerts([n])
    assert near and near[0][1]["status"] == "hit"
    todo = morning.todo_html(pod, {"names": [n]}, [], {}, dt.date(2026, 12, 6))
    assert "Limits to growth" in todo and "hit" in todo


def test_a13_bundle_reads_only_the_newest_calls(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        f = d / "raw" / day / f"FAKECO_{day}_TRANSCRIPT.txt"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"FAKE call {day}\n")
    ok, msg, out = agent_inputs.build("A13", d, pod)
    assert ok, msg
    text = out.read_text()
    assert "FAKE call 2026-12-03" in text and "FAKE call 2026-12-02" in text and "FAKE call 2026-12-01" not in text
    assert "thesis.md" not in [ln for ln in text.splitlines() if ln.startswith("- ") and "FILE" in ln]


def test_lens_is_a_company_chat_with_the_rulebook(pod):  # noqa: F811
    assert "A14" in agent_runner.INTERACTIVE and agent_chat.MODES["A14"] == [""]
    assert "Behavioural sparring partner" in agent_chat.label({"agent": "A14", "ticker": "FAKECO"})
    import shutil
    dst = pod / "skills" / "a14-investor-lens"
    dst.mkdir(parents=True)
    shutil.copy(POD / "skills" / "a14-investor-lens" / "principles.md", dst / "principles.md")
    ok, msg, out = agent_inputs.build("A14", pod / "names" / "FAKECO", pod)
    assert ok, msg
    text = out.read_text()
    assert "P6. How big is the mistake? You'll be wrong often" in text
    assert "raw/" not in "".join(ln for ln in text.splitlines() if ln.startswith("===== FILE"))
    rules = agent_runner.disallowed("A14", "FAKECO")
    assert "Read(./names/*/raw/**)" in rules and "Edit(./names/*/thesis.md)" in rules


def test_lens_log_never_names_the_investor_or_invents_quotes(pod):  # noqa: F811
    ok_log = ("## Questions asked\n- P2: how big is the mistake?\n## Principles used\n- P2 downside\n"
              "## Open for you\n- the date the factory must be full\n"
              "Per the rulebook: \"Great investors are going to be good maybe 54% of the time.\"\n")
    p = pod / "names" / "FAKECO" / "agents" / "lens_debate.md"
    p.write_text(ok_log)
    assert cao.check("A14", p, pod=POD) == []
    p.write_text(ok_log + "The rulebook says \"always buy the dip in chip stocks before earnings\"\n")
    probs = cao.check("A14", p, pod=POD)
    assert any("isn't word for word in the rulebook" in x for x in probs)
    p.write_text(ok_log + "As Alix Pasquet would say, size it up.\n")
    assert any("names the investor" in x for x in cao.check("A14", p, pod=POD))
    p.write_text("## Questions asked\n- one\n")
    assert any("Principles used" in x for x in cao.check("A14", p, pod=POD))


def test_principles_quotes_are_marked_and_skill_never_claims_to_be_him():
    skill = (POD / "skills" / "a14-investor-lens" / "SKILL.md").read_text()
    assert "You are NOT the investor behind the principles" in skill and "never invents his words" in skill
    assert "background, not a script" in skill and 'no principle numbers ("P1", "P6")' in skill
    for f in ("SKILL.md", "principles.md"):
        text = (POD / "skills" / "a14-investor-lens" / f).read_text()
        assert "Pasquet" not in text and "Alix" not in text
    page_btn = company_page.rail_html(POD, "FAKECO", POD / "examples" / "FAKECO", [], True)
    assert "openChat('A14','FAKECO')" in page_btn and "Debate my thesis" in page_btn
