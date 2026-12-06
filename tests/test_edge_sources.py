"""Tests for the three edge sources: the SEC collector fix, the guidance ledger and the short-side panel.
All data is FAKE (made up). No network: every reply comes from a stand-in function."""
import csv
import datetime as dt
import io
import json
import math
import shutil
import urllib.error
import zipfile

import pytest

import agent_inputs
import check_agent_output
import collector
import filer
import guidance
import short_panel
from conftest import POD

TODAY = dt.date(2026, 12, 5)
UA = {"sec_user_agent": "Fake Tester fake.tester@fakemail.test"}


@pytest.fixture
def pod(tmp_path):
    shutil.copy(POD / "examples" / "watchlist_FAKE.csv", tmp_path / "watchlist.csv")
    for t in ("FAKECO", "FAKEB"):
        (tmp_path / "names" / t / "raw").mkdir(parents=True)
    return tmp_path


# ---------------------------------------------------------------- 1. collector

def test_form_family_matches_old_and_new_sec_spellings():
    assert collector.form_family("SCHEDULE 13G/A") == "SC 13G"
    assert collector.form_family("SC 13G") == "SC 13G"
    assert collector.form_family("10-K/A") == "10-K"
    assert collector.form_family("424B4") == "424B"
    assert collector.form_family("144") == "144"
    # an old pod_config.json list still gets the new forms
    wanted = collector.wanted_forms({"sec_forms": ["10-Q", "SC 13G"]})
    assert {"144", "SC 13G", "424B", "NT 10-Q", "S-8"} <= wanted


INDEX_HTML = """<table class="tableFile"><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
<tr><td scope="row">1</td><td scope="row">8-K</td><td scope="row"><a href="/Archives/edgar/data/9999999/000999999926000010/fakeco-8k.htm">fakeco-8k.htm</a></td><td scope="row">8-K</td><td>100</td></tr>
<tr><td scope="row">2</td><td scope="row">PRESS RELEASE</td><td scope="row"><a href="/Archives/edgar/data/9999999/000999999926000010/fakeco-pr.htm">fakeco-pr.htm</a></td><td scope="row">EX-99.1</td><td>200</td></tr>
<tr><td scope="row">3</td><td scope="row">LOGO</td><td scope="row"><a href="/Archives/edgar/data/9999999/000999999926000010/logo.jpg">logo.jpg</a></td><td scope="row">GRAPHIC</td><td>9</td></tr>
</table>"""


def fake_sec(calls):
    def get(url, headers):
        calls.append(url)
        assert "@" in headers["User-Agent"]
        if url.endswith("company_tickers.json"):
            return json.dumps({"0": {"cik_str": 9999999, "ticker": "FAKECO", "title": "FakeCo Inc."}}).encode()
        if "submissions" in url:
            return json.dumps({"filings": {"recent": {
                "accessionNumber": ["0009999999-26-000010", "0009999999-26-000011", "0009999999-26-000012",
                                    "0009999999-26-000013", "0009999999-26-000014"],
                "form": ["8-K", "SCHEDULE 13G/A", "144", "4", "424B4"],
                "filingDate": ["2026-11-12", "2026-11-16", "2026-11-18", "2026-11-20", "2026-11-19"],
                "reportDate": ["2026-11-12", "", "", "2026-11-19", ""],
                "primaryDocument": ["fakeco-8k.htm", "xslSCHEDULE_13G_X02/primary_doc.xml",
                                    "xsl144X01/primary_doc.xml", "xslF345X05/wk-form4.xml", "fakeco-424b4.htm"]}}}).encode()
        if url.endswith("-index.htm"):
            return INDEX_HTML.encode()
        return b"<html>FAKE document FakeCo Inc.</html>"
    return get


def test_collector_gets_new_forms_raw_xml_and_press_release_exhibit(pod):
    calls = []
    saved = collector.sec_filings(pod, {**collector.DEFAULTS, **UA}, get=fake_sec(calls), today=TODAY, pause=0)
    names = " ".join(saved)
    assert "SCHEDULE 13G-A" in names            # the new spelling, '/' made file-safe
    assert "FORM 144" in names and "FORM 4" in names and "424B4" in names
    assert any(n.endswith("EX-99.1.htm") for n in saved)        # the press release, not just the cover
    assert not any("logo" in n for n in saved)
    # Form 4 and 144 fetched as raw XML (no xsl folder); 13G keeps the web view
    assert any(u.endswith("/000999999926000012/primary_doc.xml") for u in calls)
    assert any(u.endswith("/000999999926000013/wk-form4.xml") for u in calls)
    # the Filer understands every name
    filed, rejected = filer.file_inbox(pod, TODAY)
    assert not rejected, rejected
    types = {lab.type for _, _, lab in filed}
    assert {"8K", "EX99", "13G", "FORM144", "FORM4", "424B"} <= types


def test_filer_labels_late_filing_notice_and_s8():
    assert filer._from_name("FAKECO SEC NT 10-Q period 2026-09-30 filed 2026-11-16 x.htm") == ("SEC", "NT10Q")
    assert filer._from_name("FAKECO SEC 10-Q period 2026-09-30 filed 2026-11-16 x.htm") == ("SEC", "10Q")
    assert filer._from_name("FAKECO SEC S-8 period 2026-11-01 filed 2026-11-01 x.htm") == ("SEC", "S8")


def test_xbrl_saved_only_when_changed(pod):
    body = {"v": 1}

    def get(url, headers):
        if url.endswith("company_tickers.json"):
            return json.dumps({"0": {"cik_str": 9999999, "ticker": "FAKECO", "title": "FakeCo"}}).encode()
        assert "companyfacts/CIK0009999999.json" in url
        return json.dumps(body).encode()

    cfg = {**collector.DEFAULTS, **UA}
    assert collector.sec_xbrl(pod, cfg, get=get, today=TODAY, pause=0)["FAKECO"] == "saved"
    assert collector.sec_xbrl(pod, cfg, get=get, today=TODAY + dt.timedelta(days=1), pause=0)["FAKECO"] == "unchanged"
    body["v"] = 2
    assert collector.sec_xbrl(pod, cfg, get=get, today=TODAY + dt.timedelta(days=2), pause=0)["FAKECO"] == "saved"
    assert len(list((pod / "data" / "sec" / "xbrl" / "FAKECO").glob("*.json"))) == 2


# ---------------------------------------------------------------- 2. guidance ledger

RELEASE = """<html><p>FakeCo Announces Third Quarter 2026 Results (FAKE)</p>
<p>Total revenue was $210.8 million, up 55% compared to the third quarter of 2025.</p>
<p>Fourth Quarter 2026 Outlook (Core, non-GAAP):</p>
<ul><li>Core revenue of approximately $310 to $330 million</li>
<li>Core operating margins in the range of (1%) to 1%</li></ul>
<p>Full Year 2026 Outlook (GAAP):</p><ul><li>Revenue of $940 to $960 million</li></ul>
<p>For the first quarter of fiscal 2027, FakeCo expects revenue to be $65.0 billion, plus or minus 2%.</p></html>"""


def _q(s, e, v, fy, fp, filed, form="10-Q"):
    return {"start": s, "end": e, "val": v, "fy": fy, "fp": fp, "filed": filed, "form": form, "accn": "FAKE-" + filed}


@pytest.fixture
def gpod(pod):
    rel = pod / "names" / "FAKECO" / "raw" / "2026-11-12"
    rel.mkdir(parents=True)
    (rel / "FAKECO_SEC_EX99__FAKECO SEC 8-K period 2026-11-12 filed 2026-11-12 X EX-99.1.htm").write_text(RELEASE)
    rev = [_q("2026-01-01", "2026-03-31", 100e6, 2026, "Q1", "2026-05-01"),
           _q("2026-04-01", "2026-06-30", 150e6, 2026, "Q2", "2026-08-01"),
           _q("2026-07-01", "2026-09-30", 210.8e6, 2026, "Q3", "2026-11-12"),
           _q("2026-07-01", "2026-09-30", 210.8e6, 2027, "Q3", "2027-11-12"),   # later comparative: ignored
           _q("2026-01-01", "2026-12-31", 950e6, 2026, "FY", "2027-02-20", "10-K")]
    folder = pod / "data" / "sec" / "xbrl" / "FAKECO"
    folder.mkdir(parents=True)
    (folder / "2027-02-21.json").write_text(json.dumps({"facts": {"us-gaap": {"Revenues": {"units": {"USD": rev}}}}}))
    return pod


def test_read_range_cases():
    assert guidance.read_range("Core revenue of approximately $310 to $330 million") == (310, 330, "$m")
    assert guidance.read_range("operating margins in the range of (1%) to 1%") == (-1, 1, "%")
    lo, hi, unit = guidance.read_range("revenue to be $65.0 billion, plus or minus 2%")
    assert (round(lo), round(hi), unit) == (63700, 66300, "$m")
    assert guidance.read_period("first quarter of fiscal 2027") == "FY2027 Q1"
    assert guidance.read_period("Fourth Quarter 2026 Outlook") == "FY2026 Q4"
    assert guidance.read_basis("Core revenue (non-GAAP)") == "adjusted"


def test_actuals_first_filed_and_derived_q4(gpod):
    acts = guidance.actuals(guidance.latest_facts(gpod, "FAKECO"), gpod)
    q3 = [a for a in acts if a["fiscal"] == "FY2026 Q3"]
    assert len(q3) == 1 and q3[0]["date"] == "2026-11-12"      # point in time: first filing
    q4 = next(a for a in acts if a["fiscal"] == "FY2026 Q4")
    assert q4["value"] == pytest.approx(489.2e6) and "derived" in q4["how"]
    assert any(a["fiscal"] == "FY2026" and a["value"] == 950e6 for a in acts)


def test_build_finds_guidance_skips_results_and_fills_gaap_actual(gpod):
    d = gpod / "names" / "FAKECO"
    text = guidance.build(d, gpod)
    found = list(csv.DictReader(open(d / "packet" / "guidance_found.csv")))
    quotes = [f["quote"] for f in found]
    assert "Core revenue of approximately $310 to $330 million" in quotes
    assert not any("was $210.8 million" in q for q in quotes)     # a reported result is not guidance
    rows = {(r["period"], r["metric"]): r for r in csv.DictReader(open(d / "packet" / "guidance_draft.csv"))}
    assert rows[("FY2026", "revenue $m")]["actual"] == "950"
    assert rows[("FY2026 Q4", "revenue $m")]["actual"] == ""        # adjusted: XBRL can't answer it
    assert rows[("FY2026 Q4", "revenue $m")]["basis"] == "adjusted"
    assert "No guidance.csv yet" in text


def test_check_ledger_cite_or_drop(gpod):
    d = gpod / "names" / "FAKECO"
    guidance.build(d, gpod)
    shutil.copy(d / "packet" / "guidance_draft.csv", d / "guidance.csv")
    acts = guidance.actuals(guidance.latest_facts(gpod, "FAKECO"), gpod)
    assert guidance.check_ledger(d / "guidance.csv", d, acts) == []
    rows = list(csv.DictReader(open(d / "guidance.csv")))
    rows[0]["quote"] = "Core revenue of approximately $300 to $330 million"   # not what they said
    rows[1]["quote"] = ""
    fy = next(r for r in rows if r["period"] == "FY2026")
    fy["actual"] = "900"                                                         # disagrees with the SEC
    with open(d / "guidance.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    probs = " ".join(guidance.check_ledger(d / "guidance.csv", d, acts))
    assert "not found word for word" in probs and "no quote" in probs and "XBRL says 950" in probs


def test_a4_bundle_gets_ledger_not_insider_xml(gpod):
    d = gpod / "names" / "FAKECO"
    (d / "raw" / "2026-11-20").mkdir()
    (d / "raw" / "2026-11-20" / "FAKECO_SEC_FORM4__x.xml").write_text("<ownershipDocument/>")
    guidance.build(d, gpod)
    files = [p.name for p in agent_inputs.collect(d, agent_inputs.SPECS["A4"].reads, None)]
    assert "guidance_check.md" in files and any("EX99" in f for f in files)
    assert not any("FORM4" in f for f in files)
    assert "packet/short_panel.md" in agent_inputs.SPECS["A6"].reads


# ---------------------------------------------------------------- 3. short-side panel

FINRA_FILE = ("accountingYearMonthNumber|symbolCode|issueName|currentShortPositionQuantity|previousShortPositionQuantity|"
              "averageDailyVolumeQuantity|daysToCoverQuantity|changePercent|settlementDate\n"
              "20261113|FAKECO|FakeCo Inc FAKE|1200000|1000000|300000|4.0|20.0|2026-11-13\n"
              "20261113|ZZZZ|Other FAKE|5|5|1|5|0|2026-11-13\n")


def test_settlement_candidates_are_published_dates_only():
    c = short_panel.settlement_candidates(TODAY)
    assert c == sorted(c, reverse=True) and all(d <= TODAY - dt.timedelta(days=9) for d in c)
    assert dt.date(2026, 11, 13) in c and all(d.weekday() < 5 for d in c)


def test_fetch_finra_and_ftd_write_tracker_rows(pod):
    seen = []
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("cnsfails202611a.txt", "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n"
                   "20261103|000000000|FAKECO|5000|FAKECO INC FAKE|40.1\n20261104|000000000|FAKECO|9000|FAKECO INC FAKE|41\n")

    def get(url, headers):
        seen.append(url)
        if url.endswith("shrt20261113.csv"):
            return FINRA_FILE.encode()
        if url.endswith("cnsfails202611a.zip"):
            return zbuf.getvalue()
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)

    msgs = short_panel.fetch(pod, {**collector.DEFAULTS, **UA}, get=get, today=TODAY, keys={}, pause=0)
    assert any("settlement 2026-11-13, 1 of 2" in m for m in msgs), msgs
    assert any("Alpaca not linked" in m for m in msgs)
    assert all(u.startswith(("https://cdn.finra.org/", "https://www.sec.gov/")) for u in seen)
    rows = {r["series"]: r for r in csv.DictReader(open(pod / "data" / "trackers" / "short.csv"))}
    assert rows["short:fakeco:short_interest"]["value"] == "1.2e+06"
    assert rows["short:fakeco:days_to_cover"]["value"] == "4"
    assert rows["short:fakeco:ftd_max_shares"]["value"] == "9000"
    # second run: files already saved, nothing fetched again
    seen.clear()
    short_panel.fetch(pod, {**collector.DEFAULTS, **UA}, get=get, today=TODAY, keys={}, pause=0)
    assert not any(u.endswith("shrt20261113.csv") for u in seen)


def test_implied_borrow_recovers_a_known_rate():
    s, r, b, t = 100.0, 0.04, 0.12, 0.25          # FAKE: a 12% borrow priced into the options
    pairs = []
    for k in (95.0, 100.0, 105.0):
        put = 5.0
        call = put + s * math.exp(-b * t) - k * math.exp(-r * t)
        pairs.append((k, call, put))
    assert short_panel.implied_borrow(s, pairs, t, r) == pytest.approx(12.0, abs=0.01)


FORM4 = """<?xml version="1.0"?><ownershipDocument><aff10b5One>1</aff10b5One>
<reportingOwner><reportingOwnerId><rptOwnerName>Fake Person</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>Chief Fake Officer</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-11-19</value></transactionDate>
<transactionCoding><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>10000</value></transactionShares><transactionPricePerShare><value>41.50</value></transactionPricePerShare></transactionAmounts>
</nonDerivativeTransaction><nonDerivativeTransaction><transactionDate><value>2026-11-19</value></transactionDate>
<transactionCoding><transactionCode>M</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>500</value></transactionShares></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>"""
FORM144 = """<?xml version="1.0"?><edgarSubmission xmlns="http://www.sec.gov/edgar/ownership"><formData>
<issuerInfo><nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>Fake Founder</nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>
<relationshipsToIssuer>Director</relationshipsToIssuer></issuerInfo>
<securitiesInformation><noOfUnitsSold>250000</noOfUnitsSold><aggregateMarketValue>10250000</aggregateMarketValue>
<approxSaleDate>11/20/2026</approxSaleDate></securitiesInformation>
<noticeSignature><planAdoptionDates><planAdoptionDate>08/01/2026</planAdoptionDate></planAdoptionDates></noticeSignature>
</formData></edgarSubmission>"""


def test_panel_insiders_lockups_red_flags_and_citable_numbers(pod):
    d = pod / "names" / "FAKECO"
    day = d / "raw" / "2026-11-20"
    day.mkdir()
    (day / "FAKECO_SEC_FORM4__FAKECO SEC FORM 4 period 2026-11-19 filed 2026-11-20 A.xml").write_text(FORM4)
    (day / "FAKECO_SEC_FORM144__FAKECO SEC FORM 144 period 2026-11-18 filed 2026-11-18 B.xml").write_text(FORM144)
    (day / "FAKECO_SEC_NT10Q__FAKECO SEC NT 10-Q period 2026-09-30 filed 2026-11-16 C.htm").write_text("<p>FAKE</p>")
    (day / "FAKECO_SEC_8K__FAKECO SEC 8-K filed 2026-11-20 D.htm").write_text("<p>Item 4.01 Changes in Registrant's Certifying Accountant (FAKE)</p>")
    (day / "FAKECO_SEC_424B__FAKECO SEC 424B4 filed 2026-11-19 E.htm").write_text(
        "<p>Our officers and directors have agreed to a lock-up of 180 days after the date of this prospectus (FAKE).</p>")
    (pod / "desk").mkdir()
    (pod / "desk" / "calendar.csv").write_text("date,ticker,event,what_it_tests,source\n"
                                               "2027-05-18,FAKECO,IPO lock-up ends (180 days),,FAKE prospectus\n")
    short_panel.trackers.upsert(pod / "data" / "trackers" / "short.csv", [
        {"date": "2026-12-05", "series": "short:fakeco:days_to_cover", "value": "4", "unit": "days",
         "tickers": "FAKECO", "source": "FAKE"}])
    text = short_panel.render(d, pod, TODAY)
    assert "10,000 shares in 1 trade(s)" in text and "Chief Fake Officer" in text and "| yes |" in text
    assert "1 notice(s), 250,000 shares" in text and "Fake Founder" in text and "adopted 08/01/2026" in text
    assert "2027-05-18: IPO lock-up ends" in text and "lock-up of 180 days" in text
    assert "Late-filing notice (NT10Q)" in text and "Auditor change" in text
    assert "[tracker: short:fakeco:days_to_cover 2026-12-05]" in text
    # an agent that copies the line passes the tracker-tag check
    line = next(x for x in text.splitlines() if "days_to_cover" in x)
    _, probs = check_agent_output.check_tracker_tags(line, pod)
    assert probs == []
    assert "buy" not in text.lower() and "sell now" not in text.lower()


# ---------------------------------------------------------------- first-run fixes: SEC setup, FRED retries

def test_sec_contact_rejects_missing_and_template_placeholder():
    assert collector.sec_contact({}) is None
    assert collector.sec_contact({"sec_user_agent": "Your Name your@email.com"}) is None
    assert collector.sec_contact({"sec_user_agent": "Fake Tester fake.tester@fakemail.test"})
    with pytest.raises(SystemExit, match="./pod setup sec"):
        collector.sec_headers({})


def test_setup_sec_writes_config_and_keeps_other_keys(tmp_path):
    (tmp_path / "pod_config.json").write_text(json.dumps({"alpaca_feed": "iex", "held_exception": ["FAKECO"]}))
    answers = iter(["Fake Tester", "fake.tester@fakemail.test"])
    assert collector.setup_sec(tmp_path, ask=lambda _: next(answers), out=lambda *_: None) == 0
    cfg = json.loads((tmp_path / "pod_config.json").read_text())
    assert cfg["sec_user_agent"] == "Fake Tester fake.tester@fakemail.test"
    assert cfg["held_exception"] == ["FAKECO"] and cfg["alpaca_feed"] == "iex"
    bad = iter(["Fake Tester", "not-an-email"])
    assert collector.setup_sec(tmp_path, ask=lambda _: next(bad), out=lambda *_: None) == 1


def test_sec_ready_exit_code(tmp_path):
    assert collector.main(["sec-ready", "--pod", str(tmp_path)]) == 1
    (tmp_path / "pod_config.json").write_text(json.dumps({"sec_user_agent": "Fake Tester fake.tester@fakemail.test"}))
    assert collector.main(["sec-ready", "--pod", str(tmp_path)]) == 0


FAKE_TREASURY = (b'Date,"1 Mo","3 Mo","2 Yr","10 Yr","30 Yr"\n'
                 b"12/04/2026,4.30,4.25,3.95,4.15,4.70\n12/03/2026,4.29,4.24,3.90,4.12,4.66\n")


def test_fred_fails_fast_then_uses_treasury_for_yields(tmp_path):
    """FAKE: FRED times out on the first series -> one try only, the rest skipped, yields from the Treasury."""
    calls = []

    def get(url, headers):
        calls.append(url)
        if "treasury.gov" in url:
            return FAKE_TREASURY if "/2026/" in url else b'Date,"3 Mo","2 Yr","10 Yr"\n'
        raise TimeoutError("FAKE blocked network")

    macro = tmp_path / "data" / "macro"
    macro.mkdir(parents=True)
    (macro / "DGS10.csv").write_text("date,value\n2020-01-02,1.88\n")
    (macro / "NFCI.csv").write_text("date,value\n2026-11-27,-0.5\n")
    cfg = {**collector.DEFAULTS, "fred_series": ["DGS10", "DGS2", "T10Y2Y", "NFCI"]}
    counts = collector.fred_series(tmp_path, cfg, get=get, key="", today=collector.dt.date(2026, 12, 5))
    fred_calls = [u for u in calls if "stlouisfed" in u]
    assert len(fred_calls) == 1                      # fail fast: no retries, no waiting on the other series
    assert counts == {"DGS10": 2, "DGS2": 2, "T10Y2Y": 2, "NFCI": -1}
    dgs10 = (macro / "DGS10.csv").read_text()
    assert "2020-01-02,1.88" in dgs10 and "2026-12-04,4.15" in dgs10   # older history kept, new rows merged
    assert "2026-12-04,0.20" in (macro / "T10Y2Y.csv").read_text()     # 4.15 - 3.95
    assert "-0.5" in (macro / "NFCI.csv").read_text()                 # no source: last copy kept


def test_fred_api_key_uses_official_api(tmp_path):
    seen = []

    def get(url, headers):
        seen.append(url)
        assert "api.stlouisfed.org" in url and "api_key=FAKEKEY" in url
        return b'{"observations":[{"date":"2026-12-01","value":"3.10"},{"date":"2026-12-02","value":"."}]}'

    cfg = {**collector.DEFAULTS, "fred_series": ["BAMLH0A0HYM2", "NFCI"]}
    counts = collector.fred_series(tmp_path, cfg, get=get, key="FAKEKEY")
    assert counts == {"BAMLH0A0HYM2": 1, "NFCI": 1} and len(seen) == 2
    assert (tmp_path / "data" / "macro" / "NFCI.csv").read_text().splitlines() == ["date,value", "2026-12-01,3.10"]


def test_fred_one_later_failure_does_not_skip_the_rest(tmp_path):
    def get(url, headers):
        if "DGS2" in url:
            raise TimeoutError("FAKE one slow reply")
        if "treasury.gov" in url:
            raise TimeoutError("FAKE treasury down too")
        return b"observation_date,X\n2026-12-01,4.10\n"

    cfg = {**collector.DEFAULTS, "fred_series": ["DGS10", "DGS2", "NFCI"]}
    counts = collector.fred_series(tmp_path, cfg, get=get, key="")
    assert counts == {"DGS10": 1, "DGS2": -1, "NFCI": 1}


def test_forms_backfill_takes_exactly_the_forms_asked():
    assert collector.wanted_forms({"sec_forms": ["8-K", "10-Q"], "_only": True}) == {"8-K", "10-Q"}


def test_filer_keeps_short_tail_for_collector_names_and_still_spots_duplicates(tmp_path):
    lab = filer.Label("FAKECO", "SEC", "FORM4", "2026-11-03")
    long = "FAKECO SEC FORM 4 period 2026-11-03 filed 2026-11-05 0000000000-26-000009.xml"
    assert lab.filename(long) == "FAKECO_SEC_FORM4_2026-11-03__filed_2026-11-05_0000000000-26-000009.xml"
    assert lab.filename("FAKE notes.pdf").endswith("__FAKE notes.pdf")       # other files unchanged
    ex = filer.Label("FAKECO", "SEC", "EX99", "2026-11-03")
    assert ex.filename("FAKECO SEC 8-K period 2026-11-03 filed 2026-11-05 X EX-99.1.htm").endswith(
        "__filed_2026-11-05_X_EX-99.1.htm")
    # tools that read the filed date from the name accept both the old and the new form
    for n in ["FAKECO_SEC_FORM4__FAKECO SEC FORM 4 filed 2026-11-05 A.xml", "FAKECO_SEC_FORM4__filed_2026-11-05_A.xml"]:
        assert short_panel._filed(tmp_path / "2026-12-06" / n) == "2026-11-05"


def test_no_release_hint_says_new_listing_instead_of_refetch(tmp_path):
    name = tmp_path / "FAKEIPO"
    (name / "raw" / "2026-12-05").mkdir(parents=True)
    (name / "raw" / "2026-12-05" / "FAKEIPO_SEC_424B__filed_2026-11-18_A.htm").write_text("FAKE")
    assert "new listing" in guidance._no_releases_hint(name)
    (name / "raw" / "2026-12-05" / "FAKEIPO_SEC_10Q__filed_2026-12-01_B.htm").write_text("FAKE")
    assert "--days 800" in guidance._no_releases_hint(name)
    assert "--days 800" in guidance._no_releases_hint(tmp_path / "EMPTY")
