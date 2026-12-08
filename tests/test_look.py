"""The 2027 look: vendored files, chart data, and the page wiring. FAKE data only."""
import datetime as dt
import json
import re

import look
import pod_app
from test_pod_app import pod  # noqa: F401


def test_only_listed_vendor_files_are_served(tmp_path):
    assert look.vendor_file(tmp_path, "lightweight-charts.standalone.production.js") is not None   # falls back to the repo
    assert look.vendor_file(tmp_path, "inter-latin-wght-normal.woff2")[1] == "font/woff2"
    assert look.vendor_file(tmp_path, "../pod_config.json") is None
    assert look.vendor_file(tmp_path, "LICENSE-inter") is None


def test_chart_data_is_safe_json():
    s = look.chart_data([(dt.date(2026, 11, 1), 10.0), (dt.date(2026, 11, 2), 11.5)], {"Entry": 9.0, "Target": None},
                        [(dt.date(2026, 11, 2), "FAKE </script> event")])
    body = re.search(r"<script type='application/json' class='lwc-data'>(.*)</script>$", s, re.S).group(1)
    assert "</script>" not in body
    d = json.loads(body)
    assert d["marks"][0][1] == "FAKE </script> event"
    assert d["px"][1] == ["2026-11-02", 11.5] and d["lines"] == {"Entry": 9.0}


def test_page_carries_the_look(pod):  # noqa: F811
    html = pod_app.page(pod)
    assert "--side-w" in html and "prefers-reduced-motion" in html and "function lookToggle" in html
    assert "purple" not in look.CSS and "lwc-data" in html
