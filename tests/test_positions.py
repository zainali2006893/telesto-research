"""Read-only Alpaca positions import, and how the Monitor uses it. FAKE data only, no network."""
import datetime as dt
import json
import re
import shutil

import monitor
import positions
from conftest import EXAMPLE, POD

TODAY = dt.date(2026, 12, 4)
ENV = {"ALPACA_API_KEY_ID": "FAKEKEY", "ALPACA_API_SECRET_KEY": "FAKESECRET"}
ACCOUNT = {"equity": "100000", "account_number": "FAKE"}
HELD = [  # shaped like Alpaca's /v2/positions reply (FAKE)
    {"symbol": "FAKECO", "side": "long", "qty": "300", "avg_entry_price": "41.00", "current_price": "33.10",
     "market_value": "9930", "unrealized_plpc": "-0.1927"},
    {"symbol": "FAKEB", "side": "long", "qty": "1000", "avg_entry_price": "12.00", "current_price": "12.50",
     "market_value": "12500", "unrealized_plpc": "0.0417"},
]


def fake_get(seen):
    def get(url, headers):
        seen.append(url)
        assert headers["APCA-API-KEY-ID"] == "FAKEKEY"
        return json.dumps(ACCOUNT if url.endswith("/v2/account") else HELD).encode()
    return get


def fake_pod(tmp_path, status="Long"):
    pod = tmp_path / "pod"
    shutil.copytree(EXAMPLE, pod / "names" / "FAKECO")
    sheet = pod / "names" / "FAKECO" / "rules_sheet.md"
    sheet.write_text(sheet.read_text().replace("| Status | Watch |", f"| Status | {status} |"))
    (pod / "data" / "prices").mkdir(parents=True)
    shutil.copy(POD / "examples" / "prices" / "FAKECO.csv", pod / "data" / "prices" / "FAKECO.csv")
    return pod


def test_import_reads_only_two_get_paths_and_saves_csv(tmp_path):
    pod = fake_pod(tmp_path)
    seen = []
    out = positions.import_positions(pod, "paper", get=fake_get(seen), env=ENV, today=TODAY)
    assert seen == ["https://paper-api.alpaca.markets/v2/account", "https://paper-api.alpaca.markets/v2/positions"]
    text = out.read_text()
    assert out.name == "2026-12-04.csv" and "FAKECO,long,300,41.00,33.10" in text
    assert ",9.93," in text and ",12.50,paper" in text   # % of book from equity
    assert "FAKEKEY" not in text and "FAKESECRET" not in text


def test_read_refuses_any_other_path():
    for bad in ("/v2/orders", "/v2/positions/FAKECO", "/v2/account/configurations"):
        try:
            positions.read("https://x", bad, {}, lambda u, h: b"{}")
        except ValueError:
            continue
        raise AssertionError(f"{bad} should be refused")


def test_module_is_get_only():
    src = (POD / "tools" / "positions.py").read_text().lower()
    assert re.findall(r"method=\"(\w+)\"", src) == ["get"]       # one request, and it is a GET
    assert "urlopen(" in src and src.count("urlopen(") == 1
    for bad in ("/orders", "submit_order", "place_order", "liquidate", "close_position", "data=", "body="):
        assert bad not in src, bad


def test_check_flags_unwatched_oversize_and_entry_gap(tmp_path):
    pod = fake_pod(tmp_path)
    positions.import_positions(pod, "paper", get=fake_get([]), env=ENV, today=TODAY)
    day, findings, table = positions.check(pod, TODAY)
    kinds = {(t, k) for t, k, _ in findings}
    assert day == TODAY
    assert ("FAKEB", "NO RULES SHEET") in kinds          # held, but no rules sheet
    assert ("FAKEB", "OVER SIZE") not in kinds           # no sheet: size not judged against a sheet
    assert ("FAKECO", "ENTRY CHECK") in kinds            # 41.00 avg vs 40.00 sheet entry = 2.5% gap
    row = {r["ticker"]: r for r in table}["FAKECO"]
    assert round(row["lines"]["review_price"], 2) == 36.00 and round(row["lines"]["exit_price"], 2) == 32.00
    text = positions.render(day, findings, table, TODAY)
    assert "| FAKECO | long | 9.93 | 40.00 | 41.00 | 33.10 | 36.00 | 32.00 | Long |" in text


def test_oversize_and_status_check(tmp_path):
    pod = fake_pod(tmp_path, status="Short")
    big = [dict(HELD[0], market_value="15000")]
    get = lambda u, h: json.dumps(ACCOUNT if u.endswith("account") else big).encode()  # noqa: E731
    positions.import_positions(pod, "paper", get=get, env=ENV, today=TODAY)
    kinds = {k for _, k, _ in positions.check(pod, TODAY)[1]}
    assert {"OVER SIZE", "STATUS CHECK"} <= kinds


def test_point_in_time_uses_file_dated_before_as_of(tmp_path):
    pod = fake_pod(tmp_path)
    positions.import_positions(pod, "paper", get=fake_get([]), env=ENV, today=TODAY)
    assert positions.load_latest(pod, TODAY - dt.timedelta(days=1)) == (None, {})


def test_monitor_uses_positions(tmp_path):
    pod = fake_pod(tmp_path)
    sheet = pod / "names" / "FAKECO" / "rules_sheet.md"
    sheet.write_text(sheet.read_text().replace("| Entry price | 40.00 |", "| Entry price | |"))
    positions.import_positions(pod, "paper", get=fake_get([]), env=ENV, today=TODAY)
    alerts, gaps, _ = monitor.run(pod, TODAY)
    kinds = {(a.ticker, a.kind) for a in alerts}
    assert ("FAKEB", "NO RULES SHEET") not in kinds   # held names are exempt by default (held_exception)
    (pod / "pod_config.json").write_text('{"held_exception": false}')
    alerts, gaps, _ = monitor.run(pod, TODAY)
    kinds = {(a.ticker, a.kind) for a in alerts}
    assert ("FAKEB", "NO RULES SHEET") in kinds
    # entry falls back to Alpaca's 41.00: 33.10 is a 19.3% drawdown -> REVIEW, not yet the 20% exit line
    assert ("FAKECO", "REVIEW") in kinds and ("FAKECO", "EXIT LINE") not in kinds
    assert not any("FAKECO" in g and "Entry price" in g for g in gaps)   # Alpaca's cost is the entry: not a gap


def test_legacy_list_is_kept_in_pod_config(tmp_path):
    (tmp_path / "pod_config.json").write_text('{"held_exception": true, "sec_contact": "FAKE"}')
    assert positions.set_legacy(tmp_path, "fakeco", True) == {"FAKECO"}
    positions.set_legacy(tmp_path, "FAKEB", True)
    positions.set_legacy(tmp_path, "FAKECO", False)
    assert positions.legacy(tmp_path) == {"FAKEB"}
    import json
    cfg = json.loads((tmp_path / "pod_config.json").read_text())
    assert cfg["sec_contact"] == "FAKE" and cfg["held_exception"] is True


def test_monitor_unchanged_without_positions(tmp_path):
    pod = fake_pod(tmp_path)
    alerts, _, _ = monitor.run(pod, TODAY)
    assert not any(a.kind in ("NO RULES SHEET", "OVER SIZE", "ENTRY CHECK", "STATUS CHECK") for a in alerts)
