"""Price-implied expectations: the model run backwards from the price. FAKE data only."""
import datetime as dt
import json

import pie
import valuation
from test_valuation import FILE, by_hand, setup
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)
START = {"price": 40.0, "shares": 50.0, "net_debt": -300.0, "sales": 620.0}
D = {"growth": 0.15, "margin": 0.20, "tax": 0.21, "invest": 0.30, "discount": 0.10, "cap": 8}


def test_value_matches_hand_calculation():
    assert abs(pie.per_share(START, D) - by_hand(620.0, 0.15, 0.20, 0.21, 0.30, 0.10, 8, -300.0, 50.0)) < 1e-9


def test_solves_round_trip():
    price = pie.per_share(START, D)
    for k in ("growth", "margin", "cap"):
        r = pie.solve(START, {**D, k: D[k] * 0.5}, k, price)
        assert abs(r["value"] - D[k]) < 1e-6, (k, r)


def test_part_year_of_advantage_sits_between_whole_years():
    a, b = pie.per_share(START, {**D, "cap": 8}), pie.per_share(START, {**D, "cap": 9})
    assert min(a, b) < pie.per_share(START, {**D, "cap": 8.5}) < max(a, b)


def test_says_why_when_growth_destroys_value():
    bad = {**D, "margin": 0.02, "invest": 2.0}    # each new dollar earns far less than it costs
    r = pie.solve(START, bad, "cap", 500.0)
    assert "why" in r and "destroys value" in r["why"]


def test_analyse_on_fake_sec_numbers(pod):  # noqa: F811
    nd = setup(pod)
    f = json.loads(next((pod / "data" / "sec" / "xbrl" / "FAKEV").glob("*.json")).read_text())
    da = dict(f["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"])
    da["units"] = {"USD": [dict(x, val=2e6) for x in da["units"]["USD"]]}
    f["facts"]["us-gaap"]["DepreciationDepletionAndAmortization"] = da
    next((pod / "data" / "sec" / "xbrl" / "FAKEV").glob("*.json")).write_text(json.dumps(f))
    r = pie.analyse(pod, nd, AS_OF, yours=valuation.yours(nd))
    assert r["ok"], r
    assert abs(r["d"]["margin"] - 0.20) < 1e-9 and r["src"]["tax"] == "standard default"
    # growth: last 4 quarters 620 vs 460 before; investment: (4 x 5 capex - 4 x 2 D&A) / 160 extra sales
    assert abs(r["d"]["growth"] - (620 / 460 - 1)) < 1e-9 and abs(r["d"]["invest"] - 12 / 160) < 1e-9
    assert {t["key"] for t in r["triggers"]} == {"growth", "margin", "invest"}
    assert r["triggers"][0]["swing"] >= r["triggers"][-1]["swing"]
    steps = pie.reasoning(r)
    assert len(steps) >= 3 and steps[-1].startswith("Weakest link")
    assert [x["key"] for x in r["yours"]] == ["growth", "margin", "cap"]
    page = pie.html_block(pod, nd, AS_OF, valuation.yours(nd))
    assert "What today's price assumes" in page and "Where you differ from what's priced in" in page
    assert "Trigger to research first" in page
    assert "Years of advantage" in pie.markdown(r, "FAKEV")


def test_no_numbers_says_why(pod):  # noqa: F811
    nd = pod / "names" / "FAKEZ"
    nd.mkdir(parents=True)
    assert "Can't work this out yet" in pie.html_block(pod, nd, AS_OF)


def test_valuation_file_unchanged_by_pie(pod):  # noqa: F811
    nd = setup(pod)
    before = (nd / "valuation.md").read_text()
    pie.analyse(pod, nd, AS_OF, yours=valuation.yours(nd))
    assert (nd / "valuation.md").read_text() == before == FILE


# ---------- new listings (FAKE) ----------

def test_matched_growth_with_a_gap_in_the_quarters():
    D = dt.date
    rev = [(D(2025, 3, 31), 100.0, ""), (D(2025, 6, 30), 100.0, ""), (D(2025, 9, 30), 100.0, ""),
           (D(2026, 3, 31), 150.0, ""), (D(2026, 6, 30), 150.0, ""), (D(2026, 9, 30), 200.0, "")]
    g, n = pie.matched_growth(rev)
    assert n == 3 and abs(g - (500 / 300 - 1)) < 1e-9
    assert pie.matched_growth(rev[:2]) is None


def test_new_listing_with_no_sec_numbers_uses_its_metrics_and_your_margin(pod):  # noqa: F811
    nd = pod / "names" / "FAKEN"
    nd.mkdir(parents=True)
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / "FAKEN.csv").write_text("date,close\n2026-12-04,50\n")
    (nd / "metrics.csv").write_text(
        "date,metric,value,source\n"
        "2026-11-18,Class A shares sold by company m,10,FAKE prospectus\n"
        "2026-11-18,total shares outstanding after offering m,1000,FAKE prospectus\n"
        "2026-11-18,Q3-26 revenue $bn,2.5,FAKE prospectus\n"
        "2026-11-18,Q3-26 cloud revenue $bn,1.0,FAKE prospectus\n"
        "2026-11-18,cash and equivalents 30-Sep-26 $bn,4.0,FAKE prospectus\n"
        "2026-11-18,short-term investments 30-Sep-26 $bn,1.0,FAKE prospectus\n")
    sv = pie.start_values(pod, nd, AS_OF)
    assert sv["shares"] == 1000 and sv["sales"] == 10000 and sv["net_debt"] == -5000
    assert "x 4" in sv["src"]["sales"] and "not yet checked" in sv["src"]["shares"]
    r = pie.analyse(pod, nd, AS_OF)
    assert not r["ok"] and "Operating margin in your valuation file" in r["why"]
    r = pie.analyse(pod, nd, AS_OF, yours={"margin": 0.2})
    assert r["ok"], r
    assert r["src"]["margin"].startswith("yours") and "priced in at 10 years" in r["src"]["growth"]
    assert abs(pie.per_share(sv, {**r["d"], "cap": 10}) - 50) < 0.01
