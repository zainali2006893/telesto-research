"""Monitor and rules-sheet tests, on FAKE data only."""
import datetime as dt
import shutil

import pytest

import monitor
import rules_sheet as rs
from conftest import EXAMPLE, POD

D = dt.date.fromisoformat


@pytest.fixture
def pod(tmp_path):
    shutil.copytree(EXAMPLE, tmp_path / "names" / "FAKECO")
    shutil.copytree(POD / "examples" / "prices", tmp_path / "data" / "prices")
    return tmp_path


def kinds(pod, day, **kw):
    alerts, gaps, n = monitor.run(pod, D(day), **kw)
    return [a.kind for a in alerts], gaps


def test_parse_fake_sheet():
    s = rs.parse(EXAMPLE / "rules_sheet.md")
    assert s.ticker == "FAKECO" and s.get("status") == "Watch"
    assert s.number("entry price") == 40.0
    assert len(s.rules) == 5 and not s.problems
    assert s.rules[-1].value == 35.0 and s.rules[-1].deadline == D("2027-03-31")


def test_vague_rules_are_flagged(tmp_path):
    p = tmp_path / "rules_sheet.md"
    p.write_text("## Rules\n| Type | Metric | Comparison | Value | Deadline |\n|---|---|---|---|---|\n"
                 "| kill | margins | get worse | a lot | soon |\n| | | | | |\n")
    s = rs.parse(p)
    assert not s.rules and len(s.problems) == 1 and "too vague" in s.problems[0]


def test_review_line_on_drawdown(pod):
    k, gaps = kinds(pod, "2026-12-05")
    assert k == ["REVIEW"]  # 17.25% drawdown: past review (10%), not yet exit (20%)
    assert any("new hyperscaler contracts" in g for g in gaps)


def test_kill_on_drawdown(pod):
    assert kinds(pod, "2027-01-15")[0] == ["EXIT LINE"]   # REVIEW is dropped once the exit line is crossed


def test_point_in_time_metrics(pod):
    # On 2026-12-05 the FAKE 2027 print is not public yet, so the margin kill rule must not fire.
    assert "KILL" not in kinds(pod, "2026-12-05")[0]
    assert set(kinds(pod, "2027-03-01")[0]) == {"KILL", "UPGRADE"}


def test_signpost_missed_after_deadline(pod):
    assert "SIGNPOST MISSED" in kinds(pod, "2027-04-02")[0]


def test_deadline_soon_warning(pod):
    # remove the future print so the upgrade is not met
    (pod / "names" / "FAKECO" / "metrics.csv").write_text(
        "date,metric,value,source\n2026-11-04,live capacity MW,131,FAKE\n")
    k, _ = kinds(pod, "2027-03-25")
    assert k.count("DEADLINE SOON") == 2  # upgrade and signpost both due 2027-03-31


def test_watch_expires(pod):
    (pod / "names" / "FAKECO" / "metrics.csv").write_text(
        "date,metric,value,source\n2026-11-04,live capacity MW,131,FAKE\n")
    assert "WATCH EXPIRED" in kinds(pod, "2027-04-02")[0]


def test_short_drawdown_is_price_rise(pod):
    p = pod / "names" / "FAKECO" / "rules_sheet.md"
    p.write_text(p.read_text().replace("| Direction | long |", "| Direction | short |"))
    # price rose from 40 to 45 by 2027-03-01: a 12.5% loss for a short, past the 10% review line
    alerts, _, _ = monitor.run(pod, D("2027-03-01"))
    assert "REVIEW" in [a.kind for a in alerts]
    assert "REVIEW" not in kinds(pod, "2026-11-20")[0]  # price fell: a gain for a short
    s = rs.parse(p)
    vals = monitor.derived(s, monitor.load_prices(pod / "data/prices/FAKECO.csv", D("2027-03-01")), D("2027-03-01"))
    assert vals["drawdown from entry"][1] == pytest.approx(12.5)


def test_target_reached(pod):
    p = pod / "names" / "FAKECO" / "rules_sheet.md"
    p.write_text(p.read_text().replace("| Target price | 60.00 |", "| Target price | 44.00 |"))
    assert "TARGET" in kinds(pod, "2027-03-01")[0]


def test_closed_and_radar_ideas_skipped(pod):
    p = pod / "names" / "FAKECO" / "rules_sheet.md"
    p.write_text(p.read_text().replace("| Status | Watch |", "| Status | Closed |"))
    alerts, gaps, n = monitor.run(pod, D("2027-01-15"))
    assert n == 0 and not alerts


def test_watch_without_triggers_is_a_problem(pod):
    p = pod / "names" / "FAKECO" / "rules_sheet.md"
    p.write_text(p.read_text().replace("| upgrade |", "| signpost |"))
    assert "SHEET PROBLEM" in kinds(pod, "2026-11-20")[0]


def test_no_trade_words_in_output(pod):
    alerts, gaps, n = monitor.run(pod, D("2027-04-02"))
    text = monitor.render(alerts, gaps, n, D("2027-04-02")).lower()
    for word in ("buy", "sell", "order", "cover the short"):
        assert word not in text


def test_cli_saves(pod):
    assert monitor.main(["--pod", str(pod), "--as-of", "2027-01-15", "--save"]) == 0
    assert (pod / "alerts" / "2027-01-15.md").exists()


# ---- Winners and losers (proposed defaults: review 15%, exit 20%, no cap, no trailing stop) ----

def sheet_path(pod):
    return pod / "names" / "FAKECO" / "rules_sheet.md"


def edit(pod, *pairs):
    p = sheet_path(pod)
    text = p.read_text()
    for old, new in pairs:
        assert old in text, old
        text = text.replace(old, new)
    p.write_text(text)


def drop_drawdown_rows(pod):
    p = sheet_path(pod)
    p.write_text("\n".join(l for l in p.read_text().splitlines() if "| drawdown from entry |" not in l) + "\n")


def prices(pod, rows):
    (pod / "data" / "prices" / "FAKECO.csv").write_text("date,close\n" + "".join(f"{d},{c}\n" for d, c in rows))


def test_template_has_risk_line():
    s = rs.parse(POD / "templates" / "name_folder" / "rules_sheet.md")
    assert s.risk_number("review line") == 10 and s.risk_number("exit line") == 20
    assert s.get("horizon") == "trade"


def test_loser_lines_apply_even_without_rule_rows(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"))
    drop_drawdown_rows(pod)
    assert kinds(pod, "2026-12-05")[0] == ["REVIEW"]          # down 17.25%
    assert kinds(pod, "2027-01-15")[0] == ["EXIT LINE"]   # REVIEW is dropped once the exit line is crossed  # down 22.5%


def test_risk_line_numbers_can_be_changed(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"),
         ("| Review line (drawdown from entry) | 10% |", "| Review line (drawdown from entry) | 6% |"),
         ("| Exit line (drawdown from entry) | 20% |", "| Exit line (drawdown from entry) | 12% |"))
    drop_drawdown_rows(pod)
    assert kinds(pod, "2026-11-20")[0] == []                  # down 3.75%
    assert kinds(pod, "2026-12-01")[0] == ["REVIEW"]          # down 10%: past 6% review, short of 12% exit
    assert "EXIT LINE" in kinds(pod, "2026-12-05")[0]


def test_kill_rule_wider_than_exit_line_is_flagged(pod):
    edit(pod, ("| kill | drawdown from entry | >= | 20% |", "| kill | drawdown from entry | >= | 35% |"),
         ("| Status | Watch |", "| Status | Long |"))
    alerts, _, _ = monitor.run(pod, D("2026-11-20"))
    assert any(a.kind == "SHEET PROBLEM" and "past your Exit line" in a.message for a in alerts)


def test_no_trailing_stop_on_winners(pod):
    # Up 50%, then gives back 20% from the high: still +20% from entry, so no loser alert.
    edit(pod, ("| Status | Watch |", "| Status | Long |"))
    prices(pod, [("2026-11-12", 40), ("2026-12-01", 60), ("2026-12-04", 48)])
    k, _ = kinds(pod, "2026-12-04")
    assert not {"REVIEW", "EXIT LINE", "KILL"} & set(k)


def test_target_is_a_prompt_not_a_cap(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"), ("| Target price | 60.00 |", "| Target price | 44.00 |"))
    alerts, _, _ = monitor.run(pod, D("2027-03-01"))
    msg = next(a.message for a in alerts if a.kind == "TARGET")
    assert "no profit cap" in msg


def test_averaging_down_needs_a_written_re_underwrite(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"),
         ("| Last add date | |", "| Last add date | 2026-12-04 |"),
         ("| Last add price | |", "| Last add price | 33.10 |"))
    assert "AVERAGED DOWN" in kinds(pod, "2026-12-05")[0]
    # a note written AFTER the add does not count
    note = pod / "names" / "FAKECO" / "notes" / "re_underwrite_2026-12-05.md"
    note.write_text("FAKE re-underwrite\n")
    edit(pod, ("| Re-underwrite note | |", "| Re-underwrite note | notes/re_underwrite_2026-12-05.md |"))
    alerts, _, _ = monitor.run(pod, D("2026-12-05"))
    assert any(a.kind == "AVERAGED DOWN" and "after the add" in a.message for a in alerts)
    # written the day before the add: fine
    note.rename(note.with_name("re_underwrite_2026-12-03.md"))
    edit(pod, ("re_underwrite_2026-12-05.md |", "re_underwrite_2026-12-03.md |"))
    assert "AVERAGED DOWN" not in kinds(pod, "2026-12-05")[0]


def test_adding_to_a_winner_is_fine(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"),
         ("| Last add date | |", "| Last add date | 2027-03-01 |"),
         ("| Last add price | |", "| Last add price | 45.00 |"))
    assert "AVERAGED DOWN" not in kinds(pod, "2027-03-01")[0]


def test_averaging_down_on_a_short_is_a_price_rise(pod):
    edit(pod, ("| Status | Watch |", "| Status | Short |"), ("| Direction | long |", "| Direction | short |"),
         ("| Last add price | |", "| Last add price | 45.00 |"))
    assert "AVERAGED DOWN" in kinds(pod, "2027-03-01")[0]


def test_trade_to_investment_check(pod):
    # catalyst 2027-02-25 has passed and FAKECO is up 12.5% on 2027-03-01
    edit(pod, ("| Status | Watch |", "| Status | Long |"))
    alerts, _, _ = monitor.run(pod, D("2027-03-01"))
    msg = next(a.message for a in alerts if a.kind == "INVESTMENT CHECK")
    assert "12 months" in msg
    edit(pod, ("| Horizon | trade |", "| Horizon | investment |"))
    assert "INVESTMENT CHECK" not in kinds(pod, "2027-03-01")[0]


def test_trade_spent_when_catalyst_passes_and_it_is_not_working(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"), ("| Main catalyst date | 2027-02-25 |", "| Main catalyst date | 2027-01-10 |"))
    k, _ = kinds(pod, "2027-01-15")
    assert "TRADE SPENT" in k and "INVESTMENT CHECK" not in k
    assert "TRADE SPENT" not in kinds(pod, "2026-12-05")[0]  # catalyst not passed yet


def test_timeframe_up_without_catalyst_date(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"), ("| Main catalyst date | 2027-02-25 |", "| Main catalyst date | |"))
    assert "TRADE SPENT" in kinds(pod, "2027-03-01")[0] or "INVESTMENT CHECK" in kinds(pod, "2027-03-01")[0]
    assert not {"TRADE SPENT", "INVESTMENT CHECK"} & set(kinds(pod, "2027-01-15")[0])  # 64 days < 3 months


def test_no_trade_words_in_winner_loser_alerts(pod):
    edit(pod, ("| Status | Watch |", "| Status | Long |"), ("| Last add price | |", "| Last add price | 30.00 |"),
         ("| Target price | 60.00 |", "| Target price | 44.00 |"))
    for day in ("2026-12-05", "2027-01-15", "2027-03-01"):
        alerts, gaps, n = monitor.run(pod, D(day))
        text = monitor.render(alerts, gaps, n, D(day)).lower()
        for word in ("buy", "sell", "order", "cover the short", "take profit"):
            assert word not in text, (day, word)
