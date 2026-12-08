"""Chart finder: overnight patterns with guardrails. FAKE data only."""
import datetime as dt
import math

import chart_finder as cf
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 8)


def months(n, end=(2026, 11)):
    y, m = end
    out = []
    for _ in range(n):
        out.append(dt.date(y, m, 15))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def write_tracker(pod, name, vals, tickers="FAKEX"):
    d = pod / "data" / "trackers"
    d.mkdir(parents=True, exist_ok=True)
    rows = "".join(f"{day},{name},{v},usd,{tickers},FAKE source\n" for day, v in zip(months(len(vals)), vals))
    (d / f"{name.replace(':', '_')}.csv").write_text("date,series,value,unit,tickers,source\n" + rows)


def write_prices(pod, t, vals):
    d = pod / "data" / "prices"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{t}.csv").write_text("date,close\n" + "".join(f"{day},{v}\n" for day, v in zip(months(len(vals)), vals)))


def theme(pod, series, tickers="FAKEX"):
    (pod / "desk" / "themes").mkdir(parents=True, exist_ok=True)
    (pod / "desk" / "themes" / "fake.md").write_text(
        f"# FAKE theme\nQuestion: ?\nTickers: {tickers}\n\n## Indicators\n- {series} | up | FAKE reason\n")


def test_turn_needs_a_run_and_a_big_reversal():
    up = [100 + i for i in range(14)]
    assert cf.turn(up + [70]) is not None
    assert cf.turn(up + [113.5]) is None          # small dip: not 3 standard deviations


def test_outlier_bar_is_three_sd():
    vals = [100, 101, 100, 102, 101, 100, 101, 102, 101, 100, 101]
    assert cf.outlier(vals + [101.5]) is None
    assert cf.outlier(vals + [140]) is not None


def test_lead_found_old_and_rechecked_new():
    import random
    rnd = random.Random(7)
    x = [rnd.gauss(0, 5) for _ in range(40)]
    a, b = [100.0], [100.0]
    for i in range(40):
        a.append(a[-1] * (1 + x[i] / 100))
        b.append(b[-1] * (1 + (x[i - 1] if i else 0) / 100 + rnd.gauss(0, 0.5) / 100))
    keys = [f"{d:%Y-%m}" for d in months(41)]
    r = cf.lead(list(zip(keys, a)), list(zip(keys, b)))
    assert r is not None and r["z"] >= cf.Z_BAR and r["r_new"] > 0
    noise = [100 + rnd.gauss(0, 3) for _ in range(41)]
    assert cf.lead(list(zip(keys, noise)), list(zip(keys, b))) is None


def test_stands_out_among_peers():
    group = {f"twrev:{i}": [100, 101 + i * 0.1] for i in range(6)}
    group["twrev:odd"] = [100, 160]
    hits = dict(cf.stands_out(group))
    assert "twrev:odd" in hits and len(hits) == 1


def test_mechanism_first_and_counted(pod):  # noqa: F811
    vals = [100 + i for i in range(14)] + [60]
    write_tracker(pod, "fake:ind", vals)
    write_tracker(pod, "fake:unrelated", vals, tickers="NOBODY")
    theme(pod, "fake:ind")
    write_prices(pod, "FAKEX", [50 + math.sin(i) for i in range(15)])
    res = cf.find(pod, AS_OF)
    hit = [x for x in res["found"] if x["series"] == ["fake:ind"]]
    assert hit and "indicator on your theme" in hit[0]["relevance"]
    assert not any(x["series"] == ["fake:unrelated"] for x in res["found"])   # nothing links it to you
    assert res["tests"] >= 2


def test_strip_and_feedback(pod):  # noqa: F811
    write_tracker(pod, "fake:ind", [100 + i for i in range(14)] + [60])
    theme(pod, "fake:ind")
    res = cf.find(pod, AS_OF)
    cf.save(pod, res)
    html = cf.strip_html(pod)
    assert "Overnight" in html and "Pattern, not proof" in html and "Weakest link" in html
    assert "buy" not in html.lower() and "sell" not in html.lower()
    x = res["found"][0]
    assert cf.record(pod, x["kind"], cf.key_of(x), "dismiss")["ok"]
    assert cf.feedback_weights(pod)[x["kind"]] < 1
    assert cf.strip_html(pod) == ""
    assert not cf.record(pod, "bogus", "k", "pin")["ok"]
