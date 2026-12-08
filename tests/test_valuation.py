"""Live valuation: your assumptions -> value per share, gap to the price, biggest lever, dated log. FAKE data only."""
import csv
import datetime as dt
import json

import editor
import reverse_dcf
import valuation
from test_idea_screens import facts
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)

FILE = """# FAKEV valuation
Peers: FAKEP1, FAKEP2

| Assumption | Value | Why |
|---|---|---|
| Sales growth a year | 20% | FAKE: backlog covers two years |
| Operating margin | 25% | FAKE: where mature peers sit |
| Cash tax rate | auto | |
| Investment per $ of extra sales | 30% | FAKE |
| Cost of capital | 10% | |
| Years of advantage | 8 | |
"""


def setup(pod, text=FILE, price=40.0):  # noqa: F811
    nd = pod / "names" / "FAKEV"
    nd.mkdir(parents=True)
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / "FAKEV.csv").write_text(f"date,close\n2026-12-04,{price}\n")
    f = facts(rev=[100e6, 110e6, 120e6, 130e6, 140e6, 150e6, 160e6, 170e6], gm=[0.5] * 8, om=[0.2] * 8,
              cfo=[20e6] * 8, capex=[5e6] * 8, shares=50e6)
    f["facts"]["us-gaap"]["CashAndCashEquivalentsAtCarryingValue"] = {"units": {"USD": [
        {"end": "2026-09-30", "val": 300e6, "form": "10-Q", "filed": "2026-11-04"}]}}
    x = pod / "data" / "sec" / "xbrl" / "FAKEV"
    x.mkdir(parents=True)
    (x / "2026-11-05.json").write_text(json.dumps(f))
    (nd / "valuation.md").write_text(text)
    return nd


def test_parse_reads_values_reasons_and_peers():
    p = valuation.parse(FILE)
    assert p["rows"]["growth"]["value"] == 0.20 and "backlog" in p["rows"]["growth"]["why"]
    assert p["rows"]["tax"]["value"] == "auto" and p["rows"]["cap"]["value"] == 8
    assert p["peers"] == ["FAKEP1", "FAKEP2"] and not p["problems"]
    assert valuation.parse_value("0.3", "pct") == 0.3 and valuation.parse_value("30%", "pct") == 0.3
    assert valuation.parse("| Sales growth a year | lots | |")["problems"]
    assert valuation.parse("| Cost of capital | auto | |")["problems"]


def by_hand(sales, g, m, tax, inv, r, cap, net_debt, shares):
    pv, s = 0.0, sales
    for t in range(1, cap + 1):
        s1 = s * (1 + g)
        pv += (s1 * m * (1 - tax) - inv * (s1 - s)) / (1 + r) ** t
        s = s1
    pv += s * m * (1 - tax) / r / (1 + r) ** cap
    return (pv - net_debt) / shares


def test_value_matches_the_model_by_hand(pod):  # noqa: F811
    nd = setup(pod)
    r = valuation.compute(pod, nd, AS_OF)
    assert r["ok"], r
    want = by_hand(620.0, 0.20, 0.25, 0.21, 0.30, 0.10, 8, -300.0, 50.0)
    assert abs(r["value"] - want) < 1e-9
    assert r["implied"] is not None and abs(r["gap"] - (0.20 - r["implied"])) < 1e-12
    steps = valuation.reasoning(r)
    assert len(steps) >= 3 and steps[-1].startswith("Weakest link")
    assert any("Cash tax rate" in n and "standard" in n for n in r["notes"])   # no tax in the FAKE filings


def test_missing_growth_says_what_to_fill_in(pod):  # noqa: F811
    nd = setup(pod, FILE.replace("| Sales growth a year | 20% |", "| Sales growth a year | |"))
    r = valuation.compute(pod, nd, AS_OF)
    assert not r["ok"] and "Sales growth a year" in r["why"]
    assert "Can't work out a value yet" in valuation.html_block(pod, nd, AS_OF)


def test_no_file_offers_a_start_that_writes_no_numbers(pod):  # noqa: F811
    nd = setup(pod)
    (nd / "valuation.md").unlink()
    page = valuation.html_block(pod, nd, AS_OF)
    assert "Start my valuation" in page and "editFile('names/FAKEV/valuation.md')" in page
    starter = editor.template_text(pod, "names/FAKEV/valuation.md", "valuation.md")
    p = valuation.parse(starter)
    assert p["rows"]["growth"]["value"] is None and p["rows"]["cap"]["value"] is None


def test_log_records_old_new_and_reason(pod):  # noqa: F811
    nd = setup(pod)
    now = dt.datetime(2026, 12, 7, 9)
    first = valuation.record(pod, nd, now=now, as_of=AS_OF)
    assert first[0]["assumption"] == "start"
    assert valuation.record(pod, nd, now=now, as_of=AS_OF) == []       # nothing changed, nothing logged
    (nd / "valuation.md").write_text(FILE.replace("| 20% | FAKE: backlog covers two years |",
                                                  "| 15% | FAKE: backlog shrank |"))
    rows = valuation.record(pod, nd, now=now + dt.timedelta(days=1), as_of=AS_OF)
    assert len(rows) == 1 and rows[0]["old"] == "20%" and rows[0]["new"] == "15%"
    assert rows[0]["why"] == "FAKE: backlog shrank"
    logged = list(csv.DictReader(open(nd / valuation.LOG)))
    assert float(logged[-1]["value_before"]) > float(logged[-1]["value_after"])
    assert "How the value moved and why" in valuation.html_block(pod, nd, AS_OF)


def test_set_value_changes_only_the_number():
    out = valuation.set_value(FILE, "growth", "18%")
    assert "| Sales growth a year | 18% | FAKE: backlog covers two years |" in out
    assert out.replace("18%", "20%", 1) == FILE
    assert valuation.set_value(FILE, "growth", "18%").count("18%") == 1
    assert valuation.set_value("no table", "growth", "1%") is None


def test_editor_save_logs_and_agents_are_kept_out(pod):  # noqa: F811
    import agent_runner
    nd = setup(pod)
    assert "valuation.md" in agent_runner.YOURS_PER_NAME
    r = editor.save(pod, "names/FAKEV/valuation.md", FILE.replace("20%", "22%", 1), editor.version(nd / "valuation.md"))
    assert r["ok"], r
    assert (nd / valuation.LOG).exists()


def test_company_page_valuation_section_shows_it(pod):  # noqa: F811
    import company_page
    import pod_app
    d = pod / "names" / "FAKECO"
    (d / "valuation.md").write_text(FILE.replace("FAKEV", "FAKECO"))
    g = pod_app.dashboard.gather(pod, AS_OF)
    n = next(x for x in g["names"] if x["ticker"] == "FAKECO")
    html = company_page.sections_html(n, n["dir"], pod, [], AS_OF)
    assert "Your valuation" in html and "Edit my assumptions" in html
