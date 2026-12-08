"""First-run card: five steps that tick themselves, contact form, hide. FAKE pod only."""
import json

import first_run
import pod_app
from test_pod_app import pod  # noqa: F401


def test_steps_tick_as_files_appear(tmp_path):
    p = tmp_path / "pod"
    p.mkdir()
    assert [s["done"] for s in first_run.steps(p)] == [False] * 5
    assert "Step 1 of 5" in first_run.card_html(p)
    assert first_run.save_contact(p, "Fake Person", "fake@fakeco.test")["ok"]
    (p / "names" / "FAKEX" / "agents").mkdir(parents=True)
    (p / "names" / "FAKEX" / "agents" / "fact_base.md").write_text("FAKE")
    (p / "desk" / "themes").mkdir(parents=True)
    (p / "desk" / "themes" / "t.md").write_text("# T\nQuestion: ?\n")
    done = [s["done"] for s in first_run.steps(p)]
    assert done == [True, False, True, True, False]            # a theme still at "?" is not written yet
    card = first_run.card_html(p)
    assert "Step 2 of 5" in card and "./pod setup alpaca" in card and "new</b> Terminal window" in card
    cfg = json.loads((p / "pod_config.json").read_text())
    assert cfg["your_name"] == "Fake Person" and pod_app.first_name(p) == "Fake"


def test_contact_refuses_placeholders(tmp_path):
    assert not first_run.save_contact(tmp_path, "Your Name", "your@email.com")["ok"]
    assert not first_run.save_contact(tmp_path, "Fake", "not-an-email")["ok"]
    assert not (tmp_path / "pod_config.json").exists()


def test_hide_removes_card(tmp_path):
    first_run.hide(tmp_path)
    assert first_run.card_html(tmp_path) == ""
