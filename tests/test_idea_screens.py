"""Idea finder rebuild (2026-12-07): style screens on names Zain doesn't have; his book is never pitched.
FAKE data only, no network."""
import datetime as dt
import json

import check_agent_output as cao
import idea_screens
import ideas
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)
QENDS = [dt.date(2024, 12, 31), dt.date(2025, 3, 31), dt.date(2025, 6, 30), dt.date(2025, 9, 30),
         dt.date(2025, 12, 31), dt.date(2026, 3, 31), dt.date(2026, 6, 30), dt.date(2026, 9, 30)]


def facts(rev, gm, om, cfo, capex, shares):
    """FAKE SEC companyfacts: 8 quarters of 3-month figures plus a share count."""
    def rows(vals):
        out = []
        for e, v in zip(QENDS, vals):
            s = (e - dt.timedelta(days=89)).isoformat()
            out.append({"start": s, "end": e.isoformat(), "val": v, "form": "10-Q",
                        "filed": (e + dt.timedelta(days=35)).isoformat()})
        return {"units": {"USD": out}}
    g = {"RevenueFromContractWithCustomerExcludingAssessedTax": rows(rev),
         "GrossProfit": rows([r * m for r, m in zip(rev, gm)]),
         "OperatingIncomeLoss": rows([r * m for r, m in zip(rev, om)]),
         "NetIncomeLoss": rows([r * m * 0.8 for r, m in zip(rev, om)]),
         "NetCashProvidedByUsedInOperatingActivities": rows(cfo),
         "PaymentsToAcquirePropertyPlantAndEquipment": rows(capex)}
    dei = {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2026-10-20", "val": shares, "form": "10-Q", "filed": "2026-11-04"}]}}}
    return {"entityName": "FAKE", "facts": {"us-gaap": g, "dei": dei}}


def save(pod, t, f, closes=None):  # noqa: F811
    d = idea_screens.xbrl_dir(pod)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{t}.json").write_text(json.dumps(f))
    px = ideas.universe_dir(pod)
    px.mkdir(parents=True, exist_ok=True)
    closes = closes or [10.0] * 500
    start = AS_OF - dt.timedelta(days=len(closes) - 1)
    (px / f"{t}.csv").write_text("date,close\n" + "".join(f"{start + dt.timedelta(days=i)},{c}\n"
                                                         for i, c in enumerate(closes)))


def universe(monkeypatch, names):
    import sector_pack
    monkeypatch.setattr(sector_pack, "available", lambda p: ["semis_fake"])
    monkeypatch.setattr(sector_pack, "read_pack", lambda n, p: {"universe": names})


def test_book_and_board_are_always_left_out(pod, monkeypatch):  # noqa: F811
    universe(monkeypatch, ["FAKEMART", "PAIRCO", "NEWCO"])
    sp = pod / "names" / "FAKECO" / "rules_sheet.md"
    sp.write_text(sp.read_text() + "\n| Pair other leg | PAIRCO |\n" if "Pair other leg" not in sp.read_text()
                  else sp.read_text().replace("| Pair other leg | |", "| Pair other leg | PAIRCO |"))
    skip = idea_screens.excluded(pod, AS_OF)
    assert {"FAKECO", "FAKEMART", "PAIRCO"} <= skip and "NEWCO" not in skip
    assert ideas.universe(pod) == ["PAIRCO", "NEWCO"] or "FAKEMART" not in ideas.universe(pod)
    # a board name that crashed 40% still never becomes a candidate
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / "FAKECO.csv").write_text(
        "date,close\n" + "".join(f"{AS_OF - dt.timedelta(days=40 - i)},{100 - i}\n" for i in range(41)))
    assert all(c["ticker"] not in skip for c in ideas.screen(pod, AS_OF))


def test_style_screens_and_intersections_rank_first(pod, monkeypatch):  # noqa: F811
    universe(monkeypatch, ["GROWCO", "SLOWCO", "CASHCO", "MIDCO"])
    # GROWCO: growth 10% -> 40% a year, margins up, and lots of cash for its price (growth + value)
    save(pod, "GROWCO", facts([100, 100, 100, 100, 110, 115, 125, 140], [.5] * 4 + [.55] * 4, [.2] * 4 + [.25] * 4,
                              [40] * 8, [5] * 8, 50))
    # SLOWCO: growth collapsing, gross margin down 10 points, share count jump via price (short)
    save(pod, "SLOWCO", facts([50, 60, 80, 100, 100, 100, 100, 100], [.6] * 4 + [.5] * 4, [.1] * 8, [5] * 8, [5] * 8, 100),
         closes=[30.0] * 500)
    save(pod, "CASHCO", facts([100] * 8, [.4] * 8, [.1] * 8, [10] * 8, [8] * 8, 100), closes=[40.0] * 500)
    save(pod, "MIDCO", facts([100, 101, 102, 103, 104, 106, 108, 110], [.4] * 8, [.1] * 8, [10] * 8, [8] * 8, 100))
    cands, pr, all_m = idea_screens.run(pod, AS_OF)
    by = {c["ticker"]: c for c in cands}
    assert {"growth", "value"} <= set(by["GROWCO"]["styles"]) and by["GROWCO"]["side"] == "long"
    assert "short" in by["SLOWCO"]["styles"] and by["SLOWCO"]["side"] == "short"
    assert cands[0]["ticker"] == "GROWCO"                                    # the intersection ranks first
    for c in cands:
        for h in c["hits"]:
            assert len(h["steps"]) >= 3 and h["steps"][-1].startswith("Weakest link")
    assert all_m["GROWCO"]["rev_yoy"] > 35 and pr["rev_yoy"] is not None


def test_candidates_file_has_left_out_line_table_and_reasoning(pod, monkeypatch):  # noqa: F811
    universe(monkeypatch, ["GROWCO"])
    save(pod, "GROWCO", facts([100, 100, 100, 100, 110, 115, 125, 140], [.5] * 4 + [.55] * 4, [.2] * 4 + [.25] * 4,
                              [40] * 8, [5] * 8, 50))
    p, n = ideas.save_candidates(pod, AS_OF)
    text = p.read_text()
    assert n >= 1 and "Left out because you already hold or follow them" in text and "FAKECO" in text.split("\n")[4]
    assert "## Against the universe" in text and "Universe median" in text
    assert "Reasoning (growth):" in text and "Likely next report" in text
    assert "### 1. GROWCO" in text


def test_pitch_of_a_book_name_fails_the_check(pod):  # noqa: F811
    pitch = """## Pitch 1: FAKECO
Side: Long
Screen: growth [src: desk/ideas/candidates_2026-12-07.md]
The idea in one line: FAKE.
Why it looks mispriced: FAKE [calc]
What the market may be missing: FAKE.
What would prove us wrong: FAKE revenue below 1 by 2027-03-31.
Next catalyst: FAKE 2027-02-01.
Against peers: FAKE [calc]
Key risks: FAKE.
Next research steps: FAKE.
Reasoning:
1. FAKE.
2. FAKE.
3. Weakest link: FAKE.
"""
    probs = cao.check_pitches(pitch, pod)
    assert any("already in your book" in p for p in probs)
    assert cao.check_pitches(pitch.replace("FAKECO", "NEWCO"), pod) == []


def test_fetch_saves_trimmed_facts_and_skips_fresh_ones(pod, monkeypatch):  # noqa: F811
    universe(monkeypatch, ["NEWCO"])
    monkeypatch.setattr("collector.sec_headers", lambda cfg: {"User-Agent": "FAKE"})
    calls = []

    def get(url, headers):
        calls.append(url)
        if "company_tickers" in url:
            return json.dumps({"0": {"ticker": "NEWCO", "cik_str": 123}}).encode()
        return json.dumps({"entityName": "FAKE", "facts": {"us-gaap": {"GrossProfit": {"units": {}},
                                                                     "SomethingElse": {"units": {}}}}}).encode()
    assert idea_screens.fetch(pod, get, pause=0)["NEWCO"] == "saved"
    saved = json.loads((idea_screens.xbrl_dir(pod) / "NEWCO.json").read_text())
    assert "GrossProfit" in saved["facts"]["us-gaap"] and "SomethingElse" not in saved["facts"]["us-gaap"]
    n = len(calls)
    assert idea_screens.fetch(pod, get, pause=0)["NEWCO"] == "fresh" and len(calls) == n


def test_hit_rate_per_screen(pod):  # noqa: F811
    assert ideas.screen_names("growth and value, plus on your map [src: x]") == "growth;value;on your map"
    px = ideas.universe_dir(pod)
    px.mkdir(parents=True, exist_ok=True)
    (px / "NEWCO.csv").write_text("date,close\n2026-11-01,10\n2026-12-07,12\n")
    rows = [{"date": "2026-11-01", "ticker": "NEWCO", "side": "Long", "price_then": "10", "screen": "growth;value"},
            {"date": "2026-11-01", "ticker": "NEWCO", "side": "Short", "price_then": "10", "screen": "short"}]
    got = {n: (k, round(a, 6), up) for n, k, a, up in ideas.hit_rates(pod, rows, AS_OF)}
    assert got["growth"] == (1, 20.0, 1) and got["short"] == (1, -20.0, 0)
