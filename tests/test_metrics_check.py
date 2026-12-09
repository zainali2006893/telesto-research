"""Seeded metrics checked against raw/. FAKE data only (FakeCo is made up)."""
import shutil

import ledger
import metrics_check as mc
from conftest import EXAMPLE


def fake(tmp_path, rows, files):
    nd = tmp_path / "names" / "FAKECO"
    for rel, text in files.items():
        p = nd / "raw" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (nd / "metrics.csv").write_text("date,metric,value,source\n" + "".join(",".join(r) + "\n" for r in rows))
    return nd


def test_forms_only_scale_money_amounts():
    assert [p for p, _ in mc.forms("12.5", "gross margin %")] == ["12\\.5"]
    pats = [p for p, _ in mc.forms("1.2", "revenue $bn")]
    assert any("\\d" in p for p in pats)          # 1,2dd (millions) and 1,2dd,ddd (thousands) tried
    assert mc.forms("n/a", "revenue") == []


def test_accession_link_is_read_first(tmp_path):
    nd = fake(tmp_path, [("2026-11-04", "revenue $m", "412",
                          "https://www.sec.gov/Archives/edgar/data/1/000000000026000001/x.htm")],
              {"2026-11-04/FAKECO_8K_2026-11-04__0000000000-26-000001_EX99.txt":
                   "FAKE press release. Revenue was $412 million in the quarter.",
               "2026-11-04/FAKECO_10Q_other.txt": "Revenue 999"})
    r = mc.check_name(nd)[0]
    assert r["status"] == "checked" and "EX99" in r["file"] and "Revenue was $412 million" in r["quote"]


def test_thousands_form_counts_as_other_units(tmp_path):
    nd = fake(tmp_path, [("2026-11-04", "cash $m", "41.3", "")],
              {"2026-11-04/FAKECO_10Q_2026-11-04__a.txt": "Cash and cash equivalents $ 41,312 (in thousands)"})
    r = mc.check_name(nd)[0]
    assert r["status"] == "checked in other units"


def test_one_digit_and_missing_rows_are_left_for_zain(tmp_path):
    nd = fake(tmp_path, [("2026-11-04", "power GW", "4", ""), ("2026-11-04", "backlog $m", "777", "")],
              {"2026-11-04/FAKECO_10Q_2026-11-04__a.txt": "Backlog grew. 4 GW of power."})
    a, b = mc.check_name(nd)
    assert a["status"] == "too short to check"
    assert b["status"] == "not found"


def test_ledger_turns_a_found_metric_into_a_checked_fact(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    res = mc.run(tmp_path)
    mc.save(tmp_path, res)
    found = [r for r in res["FAKECO"] if r["status"].startswith("checked")]
    assert found, mc.summary(res)
    ledger.build(tmp_path)
    rows = ledger.facts(tmp_path, ticker="FAKECO", status=("checked", "calculated"))
    assert any(r["location"] == "found by metrics_check" for r in rows)
