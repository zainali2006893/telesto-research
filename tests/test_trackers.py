"""Free alternative-data trackers. FAKE fixtures only: no network is ever touched."""
import csv
import datetime as dt
import json

import pytest

import monitor
import screener
import trackers
from conftest import POD

FIX = POD / "tests" / "fixtures" / "trackers"
TODAY = dt.date(2026, 12, 4)
ROUTES = [  # (substring of the URL, fixture file)
    ("wikimedia.org", "wikipedia.json"), ("boards-api.greenhouse.io", "greenhouse.json"),
    ("api.lever.co", "lever.json"), ("huggingface.co/api/models?author", "hf_author.json"),
    ("openrouter.ai/api/v1/models", "openrouter_models.json"),
    ("rankings-daily", "openrouter_rankings.json"), ("console.vast.ai", "vast.json"),
    ("gamma-api.polymarket.com", "polymarket.json"), ("trade-api/v2/markets", "kalshi.json"),
    ("data.sec.gov/submissions", "sec_submissions.json"), ("primary_doc.xml", "form_d.xml"),
]
CONFIG = {
    "wikipedia": {"days": 10, "articles": [{"article": "FakeCo_Systems", "tickers": ["FAKECO"]},
                                           {"_example": "notes are skipped"}]},
    "jobs": [{"company": "Fake Lab", "ats": "greenhouse", "board": "fakelab", "keywords": ["sales", "GPU"],
              "tickers": ["FAKECO"]},
             {"company": "Fake Retail", "ats": "lever", "board": "fakeretail", "keywords": ["sales"]}],
    "huggingface": {"top_n": 2, "authors": [{"author": "fakelab", "tickers": []}]},
    "openrouter_prices": {"authors": [{"author": "fakelab"}], "models": [{"model": "otherlab/cheap"},
                                                                         {"model": "nope/missing"}]},
    "openrouter_usage": {"days": 3, "authors": [{"author": "fakelab", "tickers": ["FAKECO"]}]},
    "gpu_prices": {"gpus": [{"gpu": "FAKE GPU"}]},
    "polymarket": [{"slug": "fake-ipo-by-june", "tickers": ["FAKECO"]}, {"slug": "replace-with-a-market-slug"}],
    "kalshi": [{"ticker": "FAKE-IPO-27"}],
    "form_d": {"days": 365, "companies": [{"company": "Fake Private Lab", "cik": 1}]},
}
ENV = {"OPENROUTER_API_KEY": "FAKE", "VAST_API_KEY": "FAKE", "SEC_USER_AGENT": "Fake Person fake@example.com"}


def fake_fetch(calls):
    def fetch(url, headers, body=None):
        calls.append((url, headers, body))
        for key, name in ROUTES:
            if key in url:
                return (FIX / name).read_bytes()
        raise AssertionError(f"unexpected URL {url}")
    return fetch


def make_pod(tmp_path, cfg=CONFIG):
    pod = tmp_path / "pod"
    pod.mkdir()
    (pod / "trackers.json").write_text(json.dumps(cfg))
    return pod


def rows(pod, name):
    with open(pod / "data" / "trackers" / f"{name}.csv", newline="") as f:
        return {r["series"] + "@" + r["date"]: r for r in csv.DictReader(f)}


def test_every_tracker_parses_its_fixture(tmp_path):
    pod, calls = make_pod(tmp_path), []
    report = trackers.run(pod, fetch=fake_fetch(calls), today=TODAY, env=ENV)
    assert all("FAILED" not in r for r in report), report
    w = rows(pod, "wikipedia")
    assert w["wiki:fakeco_systems@2026-12-03"]["value"] == "3200" and w["wiki:fakeco_systems@2026-12-03"]["tickers"] == "FAKECO"
    j = rows(pod, "jobs")
    assert j["jobs:fake_lab:total@2026-12-04"]["value"] == "4"
    assert j["jobs:fake_lab:kw:sales@2026-12-04"]["value"] == "2"      # "Wholesale" does not count as sales
    assert j["jobs:fake_lab:kw:gpu@2026-12-04"]["value"] == "1"
    assert j["jobs:fake_retail:total@2026-12-04"]["value"] == "2"
    h = rows(pod, "huggingface")
    assert h["hf:fakelab:downloads_30d_top2@2026-12-04"]["value"] == "150000"
    p = rows(pod, "openrouter_prices")
    assert float(p["or_price:otherlab/cheap:output_per_m@2026-12-04"]["value"]) == pytest.approx(0.4)
    assert float(p["or_price:fakelab:median_output_per_m@2026-12-04"]["value"]) == pytest.approx(9.5)
    assert "or_price:nope/missing:missing@2026-12-04" in p
    u = rows(pod, "openrouter_usage")
    assert float(u["or_share:fakelab@2026-12-01"]["value"]) == pytest.approx(60)
    assert float(u["or_share:fakelab@2026-12-02"]["value"]) == pytest.approx(50)
    assert "CC BY 4.0" in u["or_share:fakelab@2026-12-01"]["source"]
    g = rows(pod, "gpu_prices")
    assert float(g["gpu:vast:fake gpu:median_usd_hr@2026-12-04"]["value"]) == pytest.approx(2.5)
    assert float(g["gpu:vast:fake gpu:min_usd_hr@2026-12-04"]["value"]) == pytest.approx(2.0)
    assert float(rows(pod, "polymarket")["pm:fake-ipo-by-june@2026-12-04"]["value"]) == pytest.approx(0.62)
    assert float(rows(pod, "kalshi")["kalshi:fake-ipo-27@2026-12-04"]["value"]) == pytest.approx(0.43)
    f = rows(pod, "form_d")
    assert f["formd:fake_private_lab:amount_sold_usd@2026-06-01"]["value"] == "4e+09"   # dated the filing day
    assert "formd:fake_private_lab:amount_sold_usd@2026-09-15" in f                     # amendments too
    assert (pod / "data" / "trackers" / "raw" / "polymarket" / "2026-12-04.json").exists()
    assert not any("replace-with" in c[0] for c in calls)           # placeholders are never fetched
    assert any(c[2] is not None for c in calls if "vast" in c[0])   # Vast search is a POST


def test_keys_and_user_agent_come_from_env_and_one_failure_does_not_stop_others(tmp_path):
    pod = make_pod(tmp_path)
    report = trackers.run(pod, fetch=fake_fetch([]), today=TODAY, env={})
    failed = {r.split(":")[0] for r in report if "FAILED" in r}
    assert failed == {"openrouter_usage", "gpu_prices", "form_d"}
    assert any("FREE OpenRouter key" in r for r in report)
    assert (pod / "data" / "trackers" / "polymarket.csv").exists()


def test_rerun_same_day_replaces_not_duplicates(tmp_path):
    pod = make_pod(tmp_path, {"kalshi": CONFIG["kalshi"]})
    for _ in range(2):
        trackers.run(pod, fetch=fake_fetch([]), today=TODAY, env=ENV)
    lines = (pod / "data" / "trackers" / "kalshi.csv").read_text().strip().splitlines()
    assert len(lines) == 3  # header + probability + volume


def test_google_trends_import(tmp_path):
    pod = make_pod(tmp_path, {})
    n = trackers.import_trends(pod, FIX / "trends.csv", tickers="FAKECO")
    assert n == 8
    r = rows(pod, "google_trends")
    assert r["gtrends:fakeco@2026-11-22"]["value"] == "100.0" or float(r["gtrends:fakeco@2026-11-22"]["value"]) == 100
    assert float(r["gtrends:fake chips@2026-11-01"]["value"]) == 0.5     # "<1" is stored as 0.5
    # a new download replaces the old numbers for the same term (Trends rescales each download)
    trackers.import_trends(pod, FIX / "trends.csv")
    assert len((pod / "data" / "trackers" / "google_trends.csv").read_text().strip().splitlines()) == 9


def test_manual_add_and_marks_need_a_source(tmp_path):
    pod = make_pod(tmp_path, {})
    with pytest.raises(SystemExit):
        trackers.add_manual(pod, "fake:index", 1.0, "usd", "  ")
    with pytest.raises(SystemExit):
        trackers.add_mark(pod, "FakeLab", "secondary", "")
    with pytest.raises(SystemExit):
        trackers.add_mark(pod, "FakeLab", "rumour", "http://fake")
    trackers.add_manual(pod, "FAKE:Index", 2.5, "usd_per_gpu_hr", "https://example.com/fake", "2026-12-01")
    assert "fake:index@2026-12-01" in rows(pod, "manual")


def test_marks_report_flags_gap_and_stale(tmp_path):
    pod = make_pod(tmp_path, {})
    trackers.add_mark(pod, "FakeLab", "primary_round", "https://example.com/round", "2026-03-01", valuation_usd_bn="300")
    trackers.add_mark(pod, "FakeLab", "secondary", "https://example.com/sec", "2026-11-01", valuation_usd_bn="200")
    trackers.add_mark(pod, "OldCo", "primary_round", "https://example.com/old", "2025-01-01", valuation_usd_bn="10")
    text = "\n".join(trackers.marks_report(pod, TODAY))
    assert "| FakeLab | 200 | secondary | 2026-11-01 | 300 (2026-03-01) | -33% |" in text
    assert "GAP: latest secondary is -33% vs latest round" in text
    assert "OldCo" in text and "STALE" in text


def test_digest_moves_by_ticker_and_point_in_time(tmp_path):
    pod = make_pod(tmp_path, {})
    for d, v in (("2026-11-01", 0.30), ("2026-11-20", 0.35), ("2026-11-27", 0.36), ("2026-12-04", 0.52)):
        trackers.upsert(pod / "data" / "trackers" / "polymarket.csv",
                        [trackers._row(d, "pm:fake-ipo", v, "prob", "FAKECO", "FAKE")])
    text = trackers.digest(pod, TODAY)
    assert "pm:fake-ipo: +16.0 pts since 2026-11-27" in text
    assert "**FAKECO**: pm:fake-ipo" in text
    early = trackers.digest(pod, dt.date(2026, 11, 21))
    assert "0.35" in early and "0.52" not in early   # nothing from after the as-of date


def test_monitor_reads_tracker_series(tmp_path):
    pod = make_pod(tmp_path, {})
    trackers.upsert(pod / "data" / "trackers" / "wikipedia.csv",
                    [trackers._row("2026-12-01", "wiki:fakemart", 1500.0, "views", "FAKEMART", "FAKE")])
    import shutil
    shutil.copytree(POD / "examples" / "FAKEMART", pod / "names" / "FAKEMART")
    alerts, gaps, checked = monitor.run(pod, TODAY)
    kinds = {(a.ticker, a.kind) for a in alerts}
    assert ("FAKEMART", "UPGRADE") in kinds          # same-store sales -2.1% <= -2%
    assert ("FAKEMART", "SIGNPOST HIT") in kinds     # tracker:wiki:fakemart 1500 >= 1000
    assert not any("tracker:" in g for g in gaps)


def test_screener_marks_bottleneck_map_and_tracker_moves(tmp_path):
    pod = make_pod(tmp_path, {})
    (pod / "desk").mkdir()
    (pod / "desk" / "bottleneck_map.md").write_text(
        "# Map\n<!-- FAKEB in a comment does not count -->\n## Advanced packaging\nFAKECO owns it.\n## Power\nnothing\n")
    trackers.upsert(pod / "data" / "trackers" / "jobs.csv",
                    [trackers._row("2026-11-20", "jobs:fakeco:total", 100.0, "postings", "FAKECO", "FAKE"),
                     trackers._row("2026-12-04", "jobs:fakeco:total", 150.0, "postings", "FAKECO", "FAKE")])
    rows_ = [{"ticker": t, **{k: "" for k in screener.FIELDS if k != "ticker"}} for t in ("FAKECO", "FAKEB")]
    text = screener.render(screener.screen(rows_, pod, TODAY), "fake.csv", TODAY, pod)
    assert "- FAKECO: Advanced packaging" in text and "FAKEB: " not in text.split("## On your bottleneck map")[1].split("##")[0]
    assert "jobs:fakeco:total: +50.0% since 2026-11-20" in text


def test_no_trade_or_order_code():
    src = (POD / "tools" / "trackers.py").read_text().lower()
    for bad in ("place_order", "/orders", "submit_order", "api.alpaca"):
        assert bad not in src


def test_taiwan_monthly_revenue_dated_when_public(tmp_path):
    """FAKE TWSE summary: ROC dates convert, the date is when it was public, the OTC feed is only tried if needed."""
    seen = []

    def fetch(url, headers, body=None):
        seen.append(url)
        if "twse" in url:
            return (FIX / "twse_revenue.json").read_bytes()
        raise OSError("FAKE: should not be called")
    rows, raw = trackers.t_tw_revenue({"companies": [{"code": "9990", "name": "FAKE Foundry", "tickers": ["FAKECO"]}]},
                                      fetch, dt.date(2026, 12, 6), {})
    by = {r["series"]: r for r in rows}
    assert by["twrev:9990"]["value"] == "120000" and by["twrev:9990"]["unit"] == "twd_thousand"
    assert float(by["twrev:9990:yoy_pct"]["value"]) == 50.0 and float(by["twrev:9990:mom_pct"]["value"]) == 20.0
    assert by["twrev:9990"]["date"] == "2026-11-10"          # the 10th deadline came before the 17 Nov summary
    assert "2026-10" in by["twrev:9990"]["source"] and by["twrev:9990"]["tickers"] == "FAKECO"
    assert len(seen) == 1                                     # everything found on the listed feed


def test_taiwan_revenue_comes_from_the_sector_pack(tmp_path):
    import shutil
    pod = tmp_path / "pod"
    shutil.copytree(POD / "sectors", pod / "sectors")
    (pod / "watchlist.csv").write_text("ticker,company,aliases,sector\nFAKECO,FakeCo,,semis_ai_infra\n")
    calls = []

    def fetch(url, headers, body=None):
        calls.append(url)
        return b"[]"
    report = trackers.run(pod, fetch=fetch, today=dt.date(2026, 12, 6), env={})
    assert any(u.startswith("https://openapi.twse.com.tw/") for u in calls)
    assert any(line.startswith("tw_revenue") for line in report)
