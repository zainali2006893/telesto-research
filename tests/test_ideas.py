"""Idea finder: screens, pitch check, idea log (tools/ideas.py, A11 output check). FAKE data only."""
import datetime as dt

import check_agent_output as cao
import ideas
import pod_app
from conftest import POD
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)

PITCH = """# Ideas 2026-12-07 (FAKE)

## Pitch 1: FAKEDROP
Side: Short
Screen: sell-off [src: desk/ideas/candidates_2026-12-07.md]
The idea in one line: FAKE: the fall has further to go because the FAKE contract is ending.
Why it looks mispriced: FAKE price still 30x sales [calc]
What the market may be missing: FAKE customer leaving.
What would prove us wrong: FAKE revenue above 100 by 2027-03-31.
Next catalyst: FAKE results 2027-02-01.
Who loses / who wins: FAKE rival wins.
Against peers: FAKE 30x sales against a median of 6x [calc]
Key risks: FAKE new contract.
Next research steps: FAKE read the 10-Q.
Reasoning:
1. FAKE step one.
2. FAKE step two.
3. FAKE step three; weakest link: FAKE.
"""


def write_px(pod, t, closes, start=dt.date(2026, 10, 1)):  # noqa: F811
    p = pod / "data" / "prices" / f"{t}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("date,close\n" + "".join(f"{start + dt.timedelta(days=i)},{c}\n" for i, c in enumerate(closes)))


def test_screens_find_selloffs_cheap_multiples(pod):  # noqa: F811
    write_px(pod, "FAKEDROP", [100] * 40 + [70] * 28)        # -30% in the last month
    write_px(pod, "FAKEFLAT", [100] * 68)
    write_px(pod, "SPY", [100] * 40 + [70] * 28)             # benchmarks never pitched
    (pod / "data" / "screen").mkdir(parents=True)
    (pod / "data" / "screen" / "2026-12-06_export.csv").write_text(
        "Ticker,P/B,ev_sales,ev_sales_5y_avg,ev_sales_5y_std,ret_1m\nFAKEBOOK US,0.7,,,,\nFAKEEV,,2,6,2,\nFAKEOK,1.5,5,5,1,3\n")
    c = {x["ticker"]: x for x in ideas.screen(pod, dt.date(2026, 12, 7))}
    assert "sell-off" in c["FAKEDROP"]["screens"] and "FAKEFLAT" not in c and "SPY" not in c
    assert "cheap multiple" in c["FAKEBOOK"]["screens"] and "price-to-book 0.70" in c["FAKEBOOK"]["why"][0]
    assert "cheap multiple" in c["FAKEEV"]["screens"] and "FAKEOK" not in c
    md = ideas.candidates_md(list(c.values()), AS_OF)
    assert "not a buy or sell list" in md and "[calc" in md


def test_pitch_check():
    assert cao.check_pitches(PITCH) == [] and cao.check_reasoning("A11", PITCH) == []
    bad = PITCH.replace("Side: Short", "Side: maybe").replace("Next catalyst:", "Later:")
    probs = cao.check_pitches(bad)
    assert any("Side must be" in p for p in probs) and any("Next catalyst" in p for p in probs)
    assert cao.check_pitches("# nothing\n")
    example = (POD / "skills" / "a11-idea-pitcher" / "SKILL.md").read_text().split("## Worked example (FAKECO, made-up data)")[1]
    example = example.split("## Mistakes")[0]
    assert cao.check_pitches(example) == [], cao.check_pitches(example)


def test_log_records_price_then_and_decisions(pod):  # noqa: F811
    write_px(pod, "FAKEDROP", [100, 90, 80], start=dt.date(2026, 12, 5))
    d = ideas.ideas_dir(pod)
    d.mkdir(parents=True)
    (d / "2026-12-06.md").write_text(PITCH)
    rows = ideas.sync_log(pod)
    assert rows[0]["ticker"] == "FAKEDROP" and rows[0]["price_then"] == "90" and rows[0]["status"] == "new"
    assert (d / "pitches" / "2026-12-06_FAKEDROP.md").exists()
    assert ideas.sync_log(pod) == rows                                     # no duplicates
    r = ideas.decide(pod, "2026-12-06", "FAKEDROP", "pass", AS_OF)
    assert r["ok"] and ideas.load_log(pod)[0]["status"] == "pass"
    assert round(ideas.since_move(pod, ideas.load_log(pod)[0], AS_OF), 1) == 11.1   # a short that fell: a gain
    html = ideas.render(pod, AS_OF, have=True)
    assert "Ideas you passed on" in html and "+11.1%" in html


def test_look_closer_sets_up_a_company_page(pod):  # noqa: F811
    d = ideas.ideas_dir(pod)
    d.mkdir(parents=True)
    (d / "2026-12-06.md").write_text(PITCH)
    r = pod_app.idea_decide(pod, "2026-12-06", "FAKEDROP", "look")
    assert r["ok"] and (pod / "names" / "FAKEDROP" / "rules_sheet.md").exists()
    page = pod_app.page(pod)
    assert 'id="ideas"' in page and "name-FAKEDROP" in page
