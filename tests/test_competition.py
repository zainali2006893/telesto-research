"""Competition model tests (FAKE companies only)."""
import datetime as dt

import competition
from test_idea_screens import AS_OF, facts, save
from test_pod_app import pod  # noqa: F401


def theme(pod, extra=""):  # noqa: F811
    d = pod / "desk" / "themes"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "fake_compute.md"
    p.write_text("# FAKE compute\nTickers: FAKEA, FAKEB, FAKEC, FAKEN\n" + extra)
    return p


def setup(pod):  # noqa: F811
    # FAKEA: fast growth, margin up (pricing power). FAKEB: flat sales, margin down. FAKEC: steady, heavy capex.
    save(pod, "FAKEA", facts([100, 105, 110, 115, 160, 175, 190, 205], [0.40] * 4 + [0.50] * 4, [0.2] * 8,
                             [30] * 8, [10] * 8, 100))
    save(pod, "FAKEB", facts([200] * 8, [0.40] * 4 + [0.30] * 4, [0.1] * 8, [30] * 8, [10] * 8, 100))
    save(pod, "FAKEC", facts([100, 100, 100, 100, 110, 110, 110, 110], [0.40] * 8, [0.15] * 8, [30] * 8,
                             [10, 10, 10, 10, 40, 40, 40, 40], 100))


def test_pricing_words():
    assert competition.pricing_word({"growth": 10, "gm_change": 2}) == "pricing power"
    assert competition.pricing_word({"growth": 10, "gm_change": -2}) == "buying share with price"
    assert competition.pricing_word({"growth": -5, "gm_change": 2}) == "holding price, losing volume"
    assert competition.pricing_word({"growth": -5, "gm_change": -2}) == "losing on both"
    assert competition.pricing_word({"growth": None, "gm_change": 1}) == "not enough history"


def test_market_size_line():
    m = competition.market_size("# x\nMarket size: $400bn by 2030 (FAKE estimate)\n")
    assert m["value"] == 400e9 and m["year"] == 2030
    assert competition.market_size("Market size: 1.5tn")["value"] == 1.5e12
    assert competition.market_size("no line here") is None


def test_share_pricing_capacity_and_ranking(pod):  # noqa: F811
    setup(pod)
    r = competition.analyse(pod, theme(pod), AS_OF)
    by = {c["ticker"]: c for c in r["companies"]}
    assert by["FAKEN"]["why"] == "no SEC numbers yet"
    assert by["FAKEA"]["share_change"] > 0 > by["FAKEB"]["share_change"]
    assert by["FAKEA"]["pricing"] == "pricing power"
    assert by["FAKEB"]["pricing"] == "losing on both"
    assert r["capacity"]["capex_growth"] > r["capacity"]["sales_growth"]
    assert r["ranked"][0]["ticker"] == "FAKEA" and r["ranked"][-1]["ticker"] == "FAKEB"
    steps = competition.why(by["FAKEB"], 0.0, False)
    assert steps[-1].startswith("Weakest link") and len(steps) >= 3


def test_html_block_tests_prices_against_market(pod):  # noqa: F811
    setup(pod)
    h = competition.html_block(pod, theme(pod, "Market size: $0.001m by 2030\n"), AS_OF)
    assert "Competition" in h and "Who is winning" in h and "never a trade" in h
    assert "Do the implied numbers add up?" in h
    assert "no SEC numbers yet" in h
    assert "some of these prices must be wrong" in h
    assert h.count("<span class='muted small'>winning</span>") == 1 and h.count("losing</span>") == 1
    for word in ("buy now", "sell now", "place an order"):
        assert word not in h.lower()


def test_needs_two_companies(pod):  # noqa: F811
    d = pod / "desk" / "themes"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "solo.md"
    p.write_text("# FAKE solo\nTickers: FAKEZ\n")
    assert "Needs two or more" in competition.html_block(pod, p, AS_OF)


def test_build_digest_and_company_line(pod):  # noqa: F811
    setup(pod)
    theme(pod)
    out = competition.build(pod, AS_OF)
    text = out.read_text()
    assert "FAKE compute" in text and "FAKEA" in text and "leads, never a source" in text
    line = competition.company_line(pod, "FAKEA", AS_OF)
    assert "Competition in FAKE compute" in line and "pricing power" in line
    assert competition.company_line(pod, "NOPE", AS_OF) == ""


def test_point_in_time(pod):  # noqa: F811
    setup(pod)
    r = competition.analyse(pod, theme(pod), dt.date(2025, 6, 1))
    assert all(not c.get("share_change") for c in r["companies"])
