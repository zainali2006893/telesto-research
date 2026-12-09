"""FAKE data only: desk cards can be dismissed, passed ideas leave the desk, the idea brief, one chat on the
company page."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import agent_inputs  # noqa: E402
import agent_runner  # noqa: E402
import ideas  # noqa: E402
import morning  # noqa: E402


def test_dismissed_card_key_is_remembered_and_old_keys_expire(tmp_path):
    day = dt.date(2026, 12, 9)
    assert morning.dismiss(tmp_path, "move|FAKE|2026-11-01", day - dt.timedelta(days=40))["ok"]
    assert morning.dismiss(tmp_path, "move|FAKE|2026-12-08", day)["ok"]
    assert set(morning.dismissed(tmp_path)) == {"move|FAKE|2026-12-08"}
    assert not morning.dismiss(tmp_path, "", day)["ok"]


def test_row_has_an_x_only_when_it_can_be_dismissed():
    with_key = morning._item("Move", "move", "FAKE +9%", "say", "<a>go</a>", [], key="move|FAKE|2026-12-08")
    without = morning._item("New idea", "newidea", "FAKE idea", "say", "<a>go</a>", [])
    assert "deskDismiss(" in morning._row(1, with_key) and "class='dx'" in morning._row(1, with_key)
    assert "deskDismiss(" not in morning._row(1, without)
    assert "i class='newidea'" in morning._row(1, without)   # not .idea, which the Ideas tab styles as a card


def test_passed_idea_leaves_the_desk(tmp_path):
    ideas.save_log(tmp_path, [{"date": "2026-12-08", "ticker": "FAKEA", "side": "Long", "status": "new",
                               "idea": "FAKE idea", "file": ""}])
    items = [x for x in morning.desk_items(tmp_path, {"names": []}, [], {}, dt.date(2026, 12, 9))
             if x["kind"] == "New idea"]
    assert len(items) == 1
    assert ideas.decide(tmp_path, "2026-12-08", "FAKEA", "pass")["ok"]
    assert not [x for x in morning.desk_items(tmp_path, {"names": []}, [], {}, dt.date(2026, 12, 9))
                if x["kind"] == "New idea"]


def test_idea_brief_saved_word_for_word_and_cleared(tmp_path):
    assert ideas.save_brief(tmp_path, "  FAKE: shorts among small suppliers  ")["ok"]
    assert ideas.read_brief(tmp_path) == "FAKE: shorts among small suppliers"
    assert ideas.save_brief(tmp_path, "")["ok"] and ideas.read_brief(tmp_path) == ""
    assert not ideas.save_brief(tmp_path, "x" * (ideas.BRIEF_MAX + 1))["ok"]
    assert "desk/ideas/brief.md" in agent_inputs.SPECS["A11"].pod_reads
    assert "desk/ideas/brief.md" in agent_runner.YOURS_DESK


def test_ideas_tab_is_short_and_has_the_brief_box(tmp_path):
    page = ideas.render(tmp_path, dt.date(2026, 12, 9), True)
    assert "What kind of ideas do you want?" in page and "id='idea_brief'" in page
    assert "Free Python screens run growth" not in page   # the long paragraph moved under "How it works"
