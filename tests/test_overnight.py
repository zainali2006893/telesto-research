"""The overnight analyst: triggers, budget, log. FAKE data only; no agent really runs."""
import datetime as dt
import json

import overnight
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 8)


def setup(pod):
    t = "FAKECO"
    (pod / "names" / t / "raw" / "2026-12-07").mkdir(parents=True, exist_ok=True)
    (pod / "names" / t / "raw" / "2026-12-07" / "FAKECO_SEC_8K_2026-12-07.txt").write_text("FAKE 8-K")
    (pod / "data" / "prices").mkdir(parents=True, exist_ok=True)
    (pod / "data" / "prices" / f"{t}.csv").write_text("date,close\n2026-12-04,100\n2026-12-07,92\n")
    return t


def test_triggers_new_files_then_moves(pod):  # noqa: F811
    setup(pod)
    jobs = overnight.triggers(pod, AS_OF, dt.date(2026, 12, 5))
    kinds = [(j["agent"], j["ticker"]) for j in jobs]
    assert ("A2", "FAKECO") in kinds and ("A9", "FAKECO") in kinds
    assert kinds.index(("A2", "FAKECO")) < kinds.index(("A9", "FAKECO"))
    a9 = [j for j in jobs if j["agent"] == "A9"][0]
    assert "buy" not in a9["request"].lower() and "sell" not in a9["request"].lower()


def test_budget_zero_starts_nothing(pod):  # noqa: F811
    setup(pod)
    out = overnight.run(pod, AS_OF, dry_run=True)
    assert out["started"] == [] and out["left"]
    log = (pod / "data" / "overnight" / f"log_{AS_OF}.md").read_text()
    assert "Left for later" in log and "Chart finder" in log and "Evidence ledger" in log


def test_budget_caps_runs_and_morning_line(pod):  # noqa: F811
    setup(pod)
    cfg = pod / "pod_config.json"
    c = json.loads(cfg.read_text()) if cfg.exists() else {}
    c["overnight_budget"] = 1
    cfg.write_text(json.dumps(c))
    out = overnight.run(pod, AS_OF, dry_run=True)
    assert len(out["started"]) == 1 and out["started"][0]["agent"] == "A2"
    line = overnight.summary_line(pod)
    assert "1 draft(s) started" in line and "left over budget" in line
    assert "Overnight" in overnight.morning_html(pod)


def test_schedule_file_has_no_secrets(tmp_path):
    x = overnight.plist(tmp_path)
    assert "<integer>5</integer>" in x and "overnight.py run" in x
    assert "KEY" not in x and "SECRET" not in x
