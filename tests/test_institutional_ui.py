"""Tests for the institutional UI, restored Company Page tools, structured forms, PM book risk/attribution,
and Morning radar upgrades. FAKE data only, no network."""
import datetime as dt
import json
import re

import book_risk
import dashboard
import morning
import pod_app
import portfolio
import rules_sheet as rs
import structured_forms as sf
from test_pod_app import pod  # noqa: F401
from test_portfolio import fake_book, pod as port_pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)


def test_compact_citations_and_rich_markdown():
    raw = (
        "> \"Revenue grew 42%\" [src: 2026-12-05/FAKECO_SEC_8K_2026-11-19__long_accession.htm]\n\n"
        "Margin was *expanded* [calc] vs **target** [mine].\n\n---\n\n"
        "[SEC](https://www.sec.gov) [bad](javascript:alert(1))\n"
    )
    plain = dashboard.md(raw, compact_tags=False)
    assert "[src: 2026-12-05/FAKECO_SEC_8K_2026-11-19__long_accession.htm]" in plain
    compact = dashboard.md(raw, compact_tags=True)
    assert "<blockquote>" in compact and "<em>expanded</em>" in compact and "<hr>" in compact
    assert "[8-K 2026-11-19]" in compact
    assert "title=\"[src: 2026-12-05/FAKECO_SEC_8K_2026-11-19__long_accession.htm]\"" in compact
    assert 'href="https://www.sec.gov"' in compact and "javascript:" not in compact


def test_company_page_restores_variant_earnings_metrics_bears_rdcf_and_hides_codes(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    (d / "estimates.csv").write_text("metric,period,value,reasoning\nrevenue $m,FY2027,4900,FAKE\n")
    (d / "consensus.csv").write_text("metric,period,value\nrevenue $m,FY2027,4000\n")
    html = pod_app.page(pod, main_only=True)
    names_html = html.split('id="names"')[1].split("<section")[0]
    for want in (
        "Your numbers vs the Street",
        "Earnings playbook",
        "Reported metrics",
        "Interactive Reverse DCF",
        "Bear panel &amp; your rebuttals",
        "Write rebuttal",
        "Edit my estimates",
        "Edit rules &amp; status",
        "class='secnav'",
        "Log call",
    ):
        assert want in names_html, want
    chrome = [re.sub(r"<[^>]+>", "", b) for b in re.findall(r"<(?:button|option|h3|summary)[^>]*>(.*?)</(?:button|option|h3|summary)>", names_html, re.S)]
    chrome += re.findall(r"class='(?:by|lbl|k)'>([^<]*)<", names_html)
    assert chrome and not [c for c in chrome if re.search(r"\bA[0-9]{1,2}\b", c)]


def test_structured_estimates_rules_rebuttal_rdcf_calls_and_card(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"

    # Estimates
    res = sf.save_estimates(pod, d, [
        {"metric": "revenue $m", "period": "FY2027", "value": "5100", "reasoning": "FAKE higher utilization"},
        {"metric": "gross margin", "period": "FY2027", "value": "41%", "reasoning": "FAKE mix shift"},
    ])
    assert res["ok"]
    loaded = sf.load_estimates(d)
    assert len(loaded["rows"]) == 2 and loaded["rows"][0]["value"] == "5100"

    # Rules
    r_res = sf.save_rules(pod, d, {"Status": "Long", "Direction": "long", "Entry price": "50", "Target price": "75"}, [
        {"type": "kill", "metric": "gross margin", "comparison": "<", "value": "35%", "deadline": "2027-06-30"},
    ])
    assert r_res["ok"] and not r_res["problems"]
    parsed = rs.parse(d / "rules_sheet.md")
    assert parsed.get("status") == "Long" and parsed.risk_number("exit line") == 20.0
    assert any(r.metric == "gross margin" and r.value == 35.0 for r in parsed.rules)

    # Bear rebuttal
    b_res = sf.save_bear_rebuttal(pod, d, "The Skeptical Accountant", "FAKE rebuttal: cash conversion lags only due to prepaid capacity deposits.")
    assert b_res["ok"]
    bears = dashboard.bear_points((d / "agents" / "bear_panel.md").read_text())
    acct = next(b for b in bears if "Accountant" in b["persona"])
    assert acct["rebutted"] and "prepaid capacity" in acct["rebuttal"]

    # Reverse DCF
    rd = sf.run_reverse_dcf(pod, d, {
        "price": 50, "shares": 300, "net_debt": -2000, "revenue": 1500,
        "margin_now": 0.05, "margin_target": 0.25, "years": 5, "discount": 0.10, "terminal_growth": 0.03,
        "your_growth": 0.30,
    }, save=True)
    assert rd["ok"] and (d / "reverse_dcf.json").exists() and rd["your"]["per_share"] > 0

    # Call logger & closer
    c_add = sf.add_call(pod, {
        "ticker": "FAKECO", "direction": "long", "style": "directional",
        "confidence_pct": "70", "horizon_months": "6", "thesis": "FAKE GPU cluster ramp",
    }, today=AS_OF)
    assert c_add["ok"]
    c_close = sf.close_call(pod, c_add["call_id"], "right", "2026-12-07", "good_right", "Tracked supply chain early")
    assert c_close["ok"]
    rows = sf.load_calls(pod, "FAKECO")
    closed = next(r for r in rows if r["call_id"] == c_add["call_id"])
    assert closed["outcome"] == "right" and "Good process" in closed["notes"]

    # Earnings card
    ec = sf.save_earnings_card(pod, d, "2027Q1", {
        "print_date": "2027-02-05", "implied_move": "±9%", "kill_trigger": "gross margin < 35%",
        "if_beats": "Hold", "if_misses": "Review",
    }, [{"line": "revenue $m", "expects": "1200", "need": "1250", "op": ">="}])
    assert ec["ok"] and (d / "earnings_cards" / "2027Q1.md").exists()


def test_book_institutional_risk_metrics_and_attribution(port_pod):  # noqa: F811
    fake_book(port_pod)
    # Add 14-day options implied move + price history for correlation matrix
    opt = port_pod / "data" / "options" / "implied_moves.csv"
    opt.parent.mkdir(parents=True, exist_ok=True)
    opt.write_text("fetched,ticker,event,print_date,expiry,implied_move_pct\n2026-12-05,FAKEA,Earnings,2026-12-10,2026-12-12,8.5\n")
    start = dt.date(2026, 9, 1)
    for t, mult in (("FAKEA", 1.0), ("FAKEB", 1.2)):
        (port_pod / "data" / "prices" / f"{t}.csv").write_text(
            "date,close\n" + "".join(
                f"{(start + dt.timedelta(days=i)).isoformat()},{100 + mult * ((i % 5) - 2):.2f}\n" for i in range(40)
            )
        )
    html = portfolio.render(port_pod, dt.date(2026, 12, 5), app=True)
    for want in ("Contrib", "Risk to exit", "Total risk to -20% exit lines", "Max drawdown",
                 "60-day correlation matrix", "14-day catalyst exposure"):
        assert want in html, want
    stats = book_risk.perf_stats(portfolio.history(port_pod))
    assert stats["max_dd_pct"] < 0 and stats["win_day_pct"] is not None


def test_morning_watchlist_moves_and_command_palette(pod):  # noqa: F811
    p = pod / "data" / "prices" / "latest.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"fetched": "2026-12-07T08:00:00", "prices": {
        "FAKECO": {"price": 90, "prev_close": 100, "time": "2026-12-07T08:00:00Z"},
        "FAKEMART": {"price": 106, "prev_close": 100, "time": "2026-12-07T08:00:00Z"},
    }}))
    g = pod_app.dashboard.gather(pod, AS_OF)
    todo = morning.todo_html(pod, g, ["FAKECO"], morning.day_moves(pod), AS_OF)
    assert "Big moves in your book" in todo
    assert "Big moves on your radar &amp; watchlist" in todo and "FAKEMART" in todo
    full = pod_app.page(pod)
    assert "id='pod-cmd-data'" in full and "id='cmdk'" in full and "closeDrawerClean" in full
