"""Desk upgrades part 2 (2026-12-07): XBRL quarters, capex ledger, unit economics, evidence charts, link table,
read-through meaning. FAKE data only, no network."""
import datetime as dt
import json

import agent_runner
import capex_ledger
import documents
import editor
import evidence
import read_throughs
import unit_econ
import xbrl
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def fake_facts(concept, quarters, ytd=False, filed_lag=30):
    """FAKE companyfacts: one value per quarter, either as 3-month figures or year-to-date (cash-flow style)."""
    rows = []
    for year in sorted({q[0] for q in quarters}):
        run = 0.0
        for (y, qn, v) in [q for q in quarters if q[0] == year]:
            start = dt.date(y, 1, 1) if ytd else dt.date(y, 3 * qn - 2, 1)
            end = dt.date(y, 3 * qn, 28)
            run += v
            rows.append({"start": start.isoformat(), "end": end.isoformat(), "val": run if ytd else v,
                         "form": "10-Q", "filed": (end + dt.timedelta(days=filed_lag)).isoformat()})
    return {"facts": {"us-gaap": {concept: {"units": {"USD": rows}}}}}


def save(pod, t, facts):  # noqa: F811
    d = pod / "data" / "ledger" / "xbrl"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{t}.json").write_text(json.dumps(facts))


def test_year_to_date_becomes_quarters():
    f = fake_facts("PaymentsToAcquirePropertyPlantAndEquipment", [(2025, 1, 10), (2025, 2, 12), (2025, 3, 15)], ytd=True)
    q = xbrl.quarterly(f, capex_ledger.CAPEX)
    assert [round(x[2]) for x in q] == [10, 12, 15]
    assert xbrl.cal_quarter(dt.date(2025, 7, 28), dt.date(2025, 10, 26)) == "2025Q3"


def test_ledger_and_reading(pod):  # noqa: F811
    pack = pod / "sectors" / "semis_ai_infra" / "pack.json"
    d = json.loads(pack.read_text())
    d["capex_ledger"] = {"spenders": ["FAKEBUY"], "suppliers": ["FAKESUP"]}
    pack.write_text(json.dumps(d))
    qs = [(y, q) for y in (2025, 2026) for q in (1, 2, 3)]
    save(pod, "FAKEBUY", fake_facts("PaymentsToAcquirePropertyPlantAndEquipment",
                                    [(y, q, 10e9 * (1.2 if y == 2026 else 1)) for y, q in qs], ytd=True))
    save(pod, "FAKESUP", fake_facts("Revenues", [(y, q, 5e9 * (1.8 if y == 2026 else 1)) for y, q in qs]))
    led = capex_ledger.ledger(pod)
    last = led["rows"][-1]
    assert last["quarter"] == "2026Q3" and round(last["capex_yoy"]) == 20 and round(last["revenue_yoy"]) == 80
    steps = capex_ledger.reading(led)
    assert "faster" in steps[2] and "double-ordering" in steps[3] and steps[-1].startswith("Weakest link")
    assert "<svg" in capex_ledger.render(pod)
    ev = capex_ledger.capex_events(pod, {"FAKEBUY"}, dt.date(2026, 1, 1), AS_OF)
    assert ev and "capex 2026Q3" in ev[-1][2] and "+20%" in ev[-1][2]


def test_fetch_trims_and_never_hits_network(pod):  # noqa: F811
    pack = pod / "sectors" / "semis_ai_infra" / "pack.json"
    d = json.loads(pack.read_text())
    d["capex_ledger"] = {"spenders": ["FAKEBUY"], "suppliers": []}
    pack.write_text(json.dumps(d))
    (pod / "pod_config.json").write_text(json.dumps({"sec_user_agent": "FAKE Tester fake@test.invalid"}))
    big = fake_facts("Revenues", [(2025, 1, 1.0)])
    big["facts"]["us-gaap"]["SomethingElse"] = {"units": {"USD": []}}

    def get(url, headers):
        if "company_tickers" in url:
            return json.dumps({"0": {"ticker": "FAKEBUY", "cik_str": 1}}).encode()
        return json.dumps(big).encode()
    assert capex_ledger.fetch(pod, get, pause=0)["FAKEBUY"] == "saved"
    saved = json.loads((pod / "data" / "ledger" / "xbrl" / "FAKEBUY.json").read_text())
    assert "Revenues" in saved["facts"]["us-gaap"] and "SomethingElse" not in saved["facts"]["us-gaap"]


def test_unit_economics_does_only_arithmetic(pod):  # noqa: F811
    (pod / "data" / "trackers").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "trackers" / "gpu.csv").write_text(
        "date,series,value,unit,tickers,source\n2026-12-01,gpu:fake-h100,2.0,usd,,FAKE\n")
    m = unit_econ.parse("# FAKE model\ninput gpu_hour = tracker:gpu:fake-h100 $/h\ninput tps = 1000 tokens/s | mine\n"
                        "calc tph = tps * 3600  tokens\ncalc cost = gpu_hour / tph * 1000000  $/m\n"
                        "input later = ? x\ncalc bad = later * 2  x\ncalc evil = __import__('os')  x\nexposed FAKECO: rents GPUs\n")
    rows = {r["name"]: r for r in unit_econ.compute(m, pod, AS_OF)}
    assert round(rows["cost"]["result"], 4) == round(2.0 / 3_600_000 * 1e6, 4)
    assert "tracker gpu:fake-h100" in rows["gpu_hour"]["from"]
    assert rows["later"]["error"] == "no number yet" and "no value yet" in rows["bad"]["error"]
    assert "only numbers" in rows["evil"]["error"]
    assert unit_econ.add_starter(pod)["ok"] and "?" in (pod / "desk" / "models" / "cost_per_million_tokens.md").read_text()
    assert "Companies it touches" in unit_econ.render(pod) or "cost_per_m" in unit_econ.render(pod)


def test_evidence_refuses_without_notes_and_licensed(pod):  # noqa: F811
    d = pod / "desk" / "evidence"
    d.mkdir(parents=True)
    (d / "a.md").write_text("# FAKE\nSeries: price:FAKECO | FakeCo\nSeries: price:FAKEMART | FakeMart\n")
    r = evidence.build(pod, d / "a.md", AS_OF)
    assert any("Why linked" in p for p in r["problems"]) and "<svg" not in evidence.render(pod)
    (d / "b.md").write_text("# FAKE\nSeries: tracker:bbg_fake | Bloomberg thing\nSeries: price:FAKECO | x\n"
                            "Why linked: a\nHow strong: b\nLimits: c\n")
    assert any("licensed" in p for p in evidence.build(pod, d / "b.md", AS_OF)["problems"])


def test_evidence_measures_strength_honestly():
    a = {f"2025-{m:02d}": 100 + m * (1 if m % 2 else -1) for m in range(1, 13)}
    a.update({f"2026-{m:02d}": 100 + m for m in range(1, 9)})
    st = evidence.stats(a, dict(a))
    words = " ".join(evidence.strength_words(st))
    assert "strong correlation" in words and "not that one causes the other" in words
    few = evidence.stats({"2026-01": 1, "2026-02": 2}, {"2026-01": 1, "2026-02": 3})
    assert "too few" in evidence.strength_words(few)[0]


def test_starters_and_editor_and_guard(pod):  # noqa: F811
    assert evidence.add_starters(pod)["ok"]
    assert (pod / "desk" / "evidence" / "taiwan_sales_vs_nvda.md").exists()
    assert editor.editable("desk/evidence/taiwan_sales_vs_nvda.md") and editor.editable("desk/models/x.md")
    assert not editor.editable("desk/evidence/../x.md")
    rules = agent_runner.disallowed("A9", "FAKECO")
    assert "Edit(./desk/models/**)" in rules and "Edit(./desk/evidence/**)" in rules


def test_link_table_and_meaning(pod):  # noqa: F811
    (pod / "desk" / "supply_chain_map.md").write_text("Date: 2026-12-01\n\n## 1. Chips\n\n### FAKECO\nSuppliers: FAKEMART\n")
    html = documents.link_table(pod, True)
    assert "Links, as a table" in html and "FAKEMART" in html and "Draft first links from my names" in html
    what, strength = read_throughs.meaning("FAKEMART is a supplier of FAKECO")
    assert "lead" in what and strength.startswith("How strong")
