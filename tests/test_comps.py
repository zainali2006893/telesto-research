"""Industry comps read through what each price assumes. FAKE data only."""
import datetime as dt
import math

import comps
import ideas
from test_idea_screens import facts, save
from test_valuation import FILE, setup
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def grower(g):
    """FAKE quarterly sales growing g a year, 20% operating margin."""
    q = (1 + g) ** 0.25
    rev = [100e6 * q ** i for i in range(8)]
    return facts(rev=rev, gm=[0.5] * 8, om=[0.2] * 8, cfo=[r * 0.25 for r in rev], capex=[r * 0.05 for r in rev],
                 shares=50e6)


def peers_on_a_line(pod, names=("FAKEA", "FAKEB", "FAKEC", "FAKED")):  # noqa: F811
    for i, t in enumerate(names):
        g = 0.10 + 0.10 * i
        save(pod, t, grower(g), closes=[20.0 * (1 + 3 * g)] * 30)
    nd = setup(pod, FILE.replace("Peers: FAKEP1, FAKEP2", "Peers: " + ", ".join(names)))
    return nd


def test_fit_recovers_a_known_line():
    rows = [{"growth": g, "ev_sales": math.exp(0.5 + 0.03 * g)} for g in (5, 15, 25, 40)]
    f = comps.fit(rows)
    assert abs(f["b"] - 0.03) < 1e-9 and abs(f["a"] - 0.5) < 1e-9 and abs(f["r2"] - 1) < 1e-9
    assert comps.fit(rows[:3]) is None


def test_table_peer_line_and_priced_in(pod):  # noqa: F811
    peers_on_a_line(pod)
    c = comps.build(pod, "FAKEV", AS_OF)
    assert c["where"] == "your valuation file" and [x["ticker"] for x in c["rows"]] == ["FAKEA", "FAKEB", "FAKEC", "FAKED"]
    a = c["rows"][0]
    assert abs(a["growth"] - 10) < 0.5 and abs(a["om"] - 20) < 1e-6 and a["ev_sales"] > 0
    assert a.get("cap") is not None or a.get("cap_why")
    assert c["fit"]["n"] == 4 and c["fit"]["b"] > 0      # faster growers trade higher in this FAKE set
    assert "line" in c and c["line"]["price"] > 0
    steps = comps.reasoning(c)
    assert len(steps) >= 3 and steps[-1].startswith("Weakest link")
    page = comps.html_block(pod, "FAKEV", AS_OF)
    assert "Against peers" in page and "vs peer line" in page and "Years priced in" in page
    assert "Comps for FAKEV" in comps.markdown(c)


def test_too_few_peers_says_so(pod):  # noqa: F811
    peers_on_a_line(pod, ("FAKEA", "FAKEB"))
    c = comps.build(pod, "FAKEV", AS_OF)
    assert c["fit"] is None and "line" not in c
    assert any("no peer line" in s for s in comps.reasoning(c))


def test_no_peers_line_suggests_from_themes(pod):  # noqa: F811
    nd = setup(pod, FILE.replace("Peers: FAKEP1, FAKEP2\n", ""))
    (pod / "desk" / "themes").mkdir(parents=True, exist_ok=True)
    (pod / "desk" / "themes" / "fake.md").write_text("# FAKE\nTickers: FAKEV, FAKEQ\n")
    ps, where = comps.peers(pod, "FAKEV")
    assert ps == ["FAKEQ"] and "suggested" in where
    assert nd.exists()
    assert "Write a <b>Peers:</b> line" not in comps.html_block(pod, "FAKEV", AS_OF)


def test_peers_join_the_idea_universe(pod, monkeypatch):  # noqa: F811
    import sector_pack
    monkeypatch.setattr(sector_pack, "available", lambda p: [])
    setup(pod)
    assert {"FAKEP1", "FAKEP2"} <= set(ideas.universe(pod))
