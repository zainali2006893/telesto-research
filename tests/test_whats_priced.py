"""Theme page 'What the price assumes': reverse DCF on SEC numbers per ticker. FAKE data only."""
import datetime as dt

import idea_screens
import reverse_dcf
import themes
from test_idea_screens import AS_OF, facts, save
from test_pod_app import pod  # noqa: F401


def fake(price=40.0):
    f = facts(rev=[100e6, 110e6, 120e6, 130e6, 140e6, 150e6, 160e6, 170e6], gm=[0.5] * 8, om=[0.2] * 8,
              cfo=[20e6] * 8, capex=[5e6] * 8, shares=50e6)
    f["facts"]["us-gaap"]["CashAndCashEquivalentsAtCarryingValue"] = {"units": {"USD": [
        {"end": "2026-09-30", "val": 300e6, "form": "10-Q", "filed": "2026-11-04"}]}}
    return f


def test_priced_matches_reverse_dcf_by_hand():
    f = fake()
    m = idea_screens.fundamentals(f, 40.0)
    r = themes.priced(m, f)
    inp = reverse_dcf.Inputs(price=40.0, shares=50.0, net_debt=-300.0, revenue=620.0, margin_now=60 / 620,
                             margin_target=0.25)
    assert abs(r["implied"] - reverse_dcf.implied_growth(inp) * 100) < 1e-6
    assert r["net_debt_known"] and r["now"] is not None and abs(r["gap"] - (r["implied"] - r["now"])) < 1e-9


def test_higher_price_assumes_more_growth():
    f = fake()
    lo = themes.priced(idea_screens.fundamentals(f, 20.0), f)["implied"]
    hi = themes.priced(idea_screens.fundamentals(f, 80.0), f)["implied"]
    assert hi > lo


def test_margin_target_line_changes_assumption():
    a = themes.assumptions("# T\nMargin target: 40%\nDiscount: 12%\n")
    assert a["margin"] == 0.40 and a["discount"] == 0.12 and a["terminal"] == 0.03
    f = fake()
    m = idea_screens.fundamentals(f, 40.0)
    assert themes.priced(m, f, a)["implied"] < themes.priced(m, f)["implied"]


def test_priced_says_why_when_it_cannot():
    assert "why" in themes.priced({}, None) and "implied" not in themes.priced({}, None)


def test_column_on_theme_page(pod):  # noqa: F811
    save(pod, "FAKEQ", fake())
    (pod / "desk" / "themes").mkdir(parents=True, exist_ok=True)
    (pod / "desk" / "themes" / "fake.md").write_text("# FAKE theme\nQuestion: ?\nTickers: FAKEQ\n")
    page = themes.render(pod, AS_OF)
    assert "What the price assumes" in page and "% a year" in page and "Reverse DCF on SEC numbers" in page
