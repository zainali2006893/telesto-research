"""Base-functionality pass: blank templates read as 'not started', never as problems. FAKE data only."""
import datetime as dt
import shutil
from pathlib import Path

import pytest

import dashboard
import monitor
import pod_app
import rules_sheet as rs

ROOT = Path(__file__).resolve().parent.parent
D = dt.date(2026, 12, 5)


@pytest.fixture
def pod(tmp_path):
    p = tmp_path / "pod"
    for sub in ("templates", "sectors"):
        shutil.copytree(ROOT / sub, p / sub)
    (p / "watchlist.csv").write_text("ticker,company,aliases,theme,core,sector\nFAKEA,FakeA (FAKE),,,yes,\n")
    d = p / "names" / "FAKEA"
    shutil.copytree(ROOT / "templates" / "name_folder", d)
    for f in d.rglob("*.md"):
        f.write_text(f.read_text().replace("TICKER", "FAKEA"))
    (p / "data" / "prices").mkdir(parents=True)
    return p


def test_template_sheet_is_not_started(pod):
    sheet = rs.parse(pod / "names" / "FAKEA" / "rules_sheet.md")
    assert sheet.get("direction") == "" and not sheet.started and not sheet.problems


def test_sheet_counts_as_started_once_filled(pod):
    p = pod / "names" / "FAKEA" / "rules_sheet.md"
    p.write_text(p.read_text().replace("| Direction | |", "| Direction | long |"))
    assert not rs.parse(p).started  # older templates pre-filled "long": that alone isn't a start
    p.write_text(p.read_text().replace("| Entry price | |", "| Entry price | 100 |"))
    assert rs.parse(p).started
    p2 = pod / "names" / "FAKEA" / "rules_sheet.md"
    p2.write_text(p2.read_text().replace("| Entry price | 100 |", "| Entry price | |").replace("| Status | Watch |", "| Status | Long |"))
    assert rs.parse(p2).started


def test_no_alerts_for_template_names(pod):
    alerts, _, checked = monitor.run(pod, D)
    assert alerts == [] and checked == 0


def test_one_liner_ignores_blank_template():
    tpl = (ROOT / "templates" / "name_folder" / "thesis.md").read_text()
    assert dashboard.one_liner(tpl) == ""
    filled = tpl.replace("## The call in one sentence\n", "## The call in one sentence\nFAKE: capacity ramps faster.\n")
    assert dashboard.one_liner(filled) == "FAKE: capacity ramps faster."


def test_board_and_name_page_show_not_started(pod):
    html = dashboard.render(dashboard.gather(pod, D))
    sp = pod / "names" / "FAKEA" / "rules_sheet.md"
    sp.write_text(sp.read_text().replace("| Direction | |", "| Direction | long |"))  # old template
    html = dashboard.render(dashboard.gather(pod, D))
    assert ">long<" not in html
    assert "Not started" in html and "SHEET PROBLEM" not in html and "## Causal chain" not in html
    assert "Rules, with the latest value" not in html and "<code>README.md</code>" not in html


def test_held_name_with_template_sheet_still_gets_loser_lines(pod):
    pos = pod / "data" / "positions"
    pos.mkdir(parents=True)
    pos.joinpath("2026-12-05.csv").write_text("ticker,side,qty,avg_entry_price,current_price,market_value,pct_of_book\n"
                                              "FAKEA,long,10,100,75,750,5\n")
    alerts, _, _ = monitor.run(pod, D)
    kinds = {a.kind for a in alerts}
    assert "EXIT LINE" in kinds and "NO RULES SHEET" not in kinds and "SHEET PROBLEM" not in kinds
    (pod / "pod_config.json").write_text('{"held_exception": false}')
    assert "NO RULES SHEET" in {a.kind for a in monitor.run(pod, D)[0]}
    assert dashboard.ALERT_TONE["NO RULES SHEET"] == "warn"


def test_drill_box_explains_why_empty(pod):
    assert "Nothing to ask yet" in pod_app.drill_card(pod, D)
