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
| Years | 5 | |
| Cash margin now | auto | |
| Cash margin at the end | 25% | FAKE: where mature peers sit |
| Discount rate | 10% | |
| Growth after that | 3% | |
| Exit EV/sales | | |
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
    assert p["rows"]["margin_now"]["value"] == "auto" and p["rows"]["exit_multiple"]["value"] is None
    assert p["peers"] == ["FAKEP1", "FAKEP2"] and not p["problems"]
    assert valuation.parse_value("8x", "x") == 8.0 and valuation.parse_value("0.3", "pct") == 0.3
    assert valuation.parse("| Sales growth a year | lots | |")["problems"]


def test_value_matches_reverse_dcf_by_hand(pod):  # noqa: F811
    nd = setup(pod)
    r = valuation.compute(pod, nd, AS_OF)
    assert r["ok"], r
    inp = reverse_dcf.Inputs(price=40.0, shares=50.0, net_debt=-300.0, revenue=620.0, margin_now=60 / 620,
                             margin_target=0.25)
    assert abs(r["value"] - reverse_dcf.per_share(inp, reverse_dcf.dcf_value(inp, 0.20)["ev"])) < 1e-9
    assert abs(r["implied"] - reverse_dcf.implied_growth(inp)) < 1e-9
    assert abs(r["gap"] - (0.20 - r["implied"])) < 1e-12
    steps = valuation.reasoning(r)
    assert len(steps) >= 3 and steps[-1].startswith("Weakest link")


def test_exit_multiple_replaces_growth_after(pod):  # noqa: F811
    nd = setup(pod, FILE.replace("| Exit EV/sales | | |", "| Exit EV/sales | 4x | FAKE |"))
    r = valuation.compute(pod, nd, AS_OF)
    assert r["ok"] and r["a"]["exit_multiple"] == 4.0
    assert "exit_multiple" in [x["key"] for x in r["levers"]] and "terminal" not in [x["key"] for x in r["levers"]]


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
    assert p["rows"]["growth"]["value"] is None and p["rows"]["margin_target"]["value"] is None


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
