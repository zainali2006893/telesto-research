"""Credit: debt stack, ability to pay, lines worth reading, and the share price as a view on credit. FAKE data only."""
import datetime as dt
import json
import math

import credit
from test_idea_screens import QENDS, facts
from test_valuation import setup
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def test_merton_solves_both_equations():
    m = credit.merton(100.0, 0.6, 80.0, 0.04)
    n = credit._n
    v, sv = m["assets"], m["asset_vol"]
    assert abs(v * n(m["d1"]) - 80 * math.exp(-0.04) * n(m["d2"]) - 100) < 1e-6
    assert abs(n(m["d1"]) * sv * v - 0.6 * 100) < 1e-6
    safer = credit.merton(100.0, 0.3, 80.0, 0.04)
    assert safer["dd"] > m["dd"] and safer["spread"] < m["spread"] + 1e-12


def indebted():
    f = facts(rev=[100e6] * 8, gm=[0.4] * 8, om=[0.1] * 8, cfo=[5e6] * 8, capex=[8e6] * 8, shares=50e6)
    g = f["facts"]["us-gaap"]
    day = QENDS[-1].isoformat()
    inst = lambda v: {"units": {"USD": [{"end": day, "val": v, "form": "10-Q", "filed": "2026-11-04"}]}}  # noqa: E731
    g["LongTermDebtNoncurrent"] = inst(900e6)
    g["LongTermDebtCurrent"] = inst(150e6)
    g["CashAndCashEquivalentsAtCarryingValue"] = inst(50e6)
    g["LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"] = inst(150e6)
    g["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo"] = inst(300e6)
    flow = dict(g["OperatingIncomeLoss"])
    g["InterestExpense"] = {"units": {"USD": [dict(x, val=20e6) for x in flow["units"]["USD"]]}}
    g["DepreciationDepletionAndAmortization"] = {"units": {"USD": [dict(x, val=5e6) for x in flow["units"]["USD"]]}}
    return f


def put(pod, f, closes):  # noqa: F811
    nd = setup(pod)
    x = next((pod / "data" / "sec" / "xbrl" / "FAKEV").glob("*.json"))
    x.write_text(json.dumps(f))
    start = AS_OF - dt.timedelta(days=len(closes))
    (pod / "data" / "prices" / "FAKEV.csv").write_text(
        "date,close\n" + "".join(f"{start + dt.timedelta(days=i)},{c}\n" for i, c in enumerate(closes)))
    return nd


def test_stack_cover_and_flags(pod):  # noqa: F811
    closes = [10 * (1.04 if i % 2 else 0.96) ** 1 for i in range(300)]
    nd = put(pod, indebted(), closes)
    raw = nd / "raw" / "2026-11-04"
    raw.mkdir(parents=True)
    (raw / "FAKEV_SEC_10Q_2026Q3.txt").write_text(
        "FAKE. Revenue was flat. These conditions raise substantial doubt about our ability to continue as a going "
        "concern. Our credit agreement contains a minimum liquidity covenant of $25 million. Our loans are secured by "
        "our GPU fleet through a special purpose vehicle.")
    r = credit.analyse(pod, nd, AS_OF)
    s = r["s"]
    assert abs(s["debt"] - 1050) < 1e-6 and abs(s["short"] - 150) < 1e-6 and abs(s["net_debt"] - 1000) < 1e-6
    assert abs(s["cover"] - 40 / 80) < 1e-9 and abs(s["leverage"] - 1000 / 60) < 1e-9 and s["due24"] == 450
    titles = " | ".join(f["title"] for f in r["flags"])
    assert "years of cash profit" in titles and "covers interest" in titles and "24 months" in titles
    assert "carrying on" in titles
    assert all(len(f["steps"]) >= 3 and f["steps"][-1].startswith("Weakest link") for f in r["flags"])
    terms = {x["term"] for x in r["lines"]}
    assert {"going concern", "covenant", "secured by"} <= terms
    assert "merton" in r and r["merton"]["dd"] is not None
    page = credit.html_block(pod, nd, AS_OF)
    assert "Distance to default" in page and "Lines worth reading" in page
    steps = credit.reasoning(r)
    assert len(steps) >= 3 and steps[-1].startswith("Weakest link")


def test_sector_pack_terms_are_added(pod, monkeypatch):  # noqa: F811
    import sector_pack
    monkeypatch.setattr(sector_pack, "sector_of", lambda t, p: "fake_pack")
    real = sector_pack.read_pack
    monkeypatch.setattr(sector_pack, "read_pack", lambda n, p: {"credit_terms": ["FAKE-backed"]} if n == "fake_pack"
                        else real(n, p))
    assert "fake-backed" in credit.terms(pod, "FAKEV")


def test_no_debt_and_no_numbers(pod):  # noqa: F811
    nd = setup(pod)
    assert "No borrowings" in credit.html_block(pod, nd, AS_OF)
    empty = pod / "names" / "FAKEZ"
    empty.mkdir()
    assert "no SEC numbers yet" in credit.html_block(pod, empty, AS_OF)


def test_market_spreads_from_fred(pod):  # noqa: F811
    m = pod / "data" / "macro"
    m.mkdir(parents=True)
    (m / "BAMLH0A0HYM2.csv").write_text("date,value\n2026-11-01,3.10\n2026-12-05,3.40\n")
    out = credit.market_spreads(pod, AS_OF)
    assert out["hy"]["now"] == 3.40 and out["hy"]["month_ago"] == 3.10 and "ig" not in out


def test_new_borrowing_files(pod):  # noqa: F811
    nd = setup(pod)
    r = nd / "raw" / "2026-10-01"
    r.mkdir(parents=True)
    (r / "FAKEV_SEC_424B5_notes.txt").write_text("FAKE prospectus")
    (r / "FAKEV_SEC_8K_loan.txt").write_text("FAKE. Item 2.03 Creation of a Direct Financial Obligation.")
    (r / "FAKEV_SEC_8K_other.txt").write_text("FAKE. Item 7.01 Regulation FD.")
    got = credit.new_borrowing_files(nd, AS_OF)
    assert len(got) == 2 and any("424B5" in x for x in got) and any("2.03" in x for x in got)
