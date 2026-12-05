"""Read-only dashboard: renders the pod's files, never offers a control. FAKE data only."""
import datetime as dt
import json
import re
import shutil

import dashboard
import positions
from conftest import POD

TODAY = dt.date(2026, 12, 4)


def demo(tmp_path):
    return dashboard.demo_pod(tmp_path)


def build(pod, tmp_path, as_of=TODAY):
    out = dashboard.build(pod, as_of, tmp_path / "out" / "index.html")
    return out.read_text()


def test_demo_page_has_every_screen(tmp_path):
    html = build(demo(tmp_path), tmp_path)
    for sid in ("board", "names", "bears", "monitor", "calls", "positions", "desk", "evals"):
        assert f'<section class="page" id="{sid}">' in html
    assert 'id="name-FAKECO"' in html and 'id="name-FAKEMART"' in html
    assert "WATCH <span" in html and "FakeCo will bring capacity online" in html   # Zain's one-liner shown as written
    assert "Review 36.00" in html and "Exit 32.00" in html and "Target 60.00" in html   # lines on the price chart
    assert "5 of 5 rebutted" in html
    assert "overconfident by 11 pts" in html                                         # calibration from call log


def test_no_controls_and_no_trade_language(tmp_path):
    html = build(demo(tmp_path), tmp_path).lower()
    for tag in ("<button", "<form", "<input", "<select", "<textarea", "fetch(", "xmlhttprequest", "http://", "https://"):
        assert tag not in html, tag
    text = re.sub(r"<[^>]+>", " ", html)
    for phrase in ("buy now", "sell now", "place order", "submit order", "place a trade"):
        assert phrase not in text, phrase


def test_point_in_time(tmp_path):
    html = build(demo(tmp_path), tmp_path, as_of=dt.date(2026, 11, 15))
    assert "34.0" not in html.split('id="name-FAKECO"')[1].split("namecard")[0]   # 2027 FAKE print not known yet
    assert "2026-12-04" not in html.split('id="name-FAKECO"')[1].split("Rules, with")[0]


def test_escapes_file_text(tmp_path):
    pod = demo(tmp_path)
    th = pod / "names" / "FAKECO" / "thesis.md"
    th.write_text(th.read_text().replace("FakeCo will bring", "<script>alert(1)</script> FakeCo will bring"))
    html = build(pod, tmp_path)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_shows_positions_when_imported(tmp_path):
    pod = demo(tmp_path)
    held = [{"symbol": "FAKEB", "side": "long", "qty": "10", "avg_entry_price": "10", "current_price": "11",
             "market_value": "110", "unrealized_plpc": "0.1"}]
    get = lambda u, h: json.dumps({"equity": "1000"} if u.endswith("account") else held).encode()  # noqa: E731
    positions.import_positions(pod, get=get, env={"ALPACA_API_KEY_ID": "K", "ALPACA_API_SECRET_KEY": "S"}, today=TODAY)
    html = build(pod, tmp_path)
    assert "#name-FAKEB'><b>FAKEB</b>" in html and "NO RULES SHEET" not in html   # held names exempt by default
    (pod / "pod_config.json").write_text('{"held_exception": false}')
    assert "NO RULES SHEET" in build(pod, tmp_path)


def test_empty_pod_does_not_break(tmp_path):
    pod = tmp_path / "empty"
    (pod / "names").mkdir(parents=True)
    html = build(pod, tmp_path)
    assert "No names yet" in html and "No calls logged yet" in html


def test_markdown_renderer_basics():
    out = dashboard.md("# T\n\n| a | b |\n|---|---|\n| 1 | **2** |\n\n- x [src: f.txt]\n")
    assert "<h2>T</h2>" in out and "<td><b>2</b></td>" in out and '<span class="tag">[src: f.txt]</span>' in out
