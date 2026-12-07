"""Desk upgrades part 3 (2026-12-07): starter pack (A15), what-changed list for the management check, thesis
scorecard, Bloomberg / Capital IQ drop folders, idea finder universe and run state. FAKE data only, no network."""
import datetime as dt
import json

import agent_inputs
import agent_runner
import changes
import check_agent_output as cao
import filer
import ideas
import pod_app
import thesis_lights
from test_pod_app import pod  # noqa: F401

AS_OF = dt.date(2026, 12, 7)

FORM4 = ("<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>{who}</rptOwnerName></reportingOwnerId>"
         "<reportingOwnerRelationship><officerTitle>{role}</officerTitle></reportingOwnerRelationship>"
         "</reportingOwner>{plan}<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>{d}</value>"
         "</transactionDate><transactionCoding><transactionCode>S</transactionCode></transactionCoding>"
         "<transactionAmounts><transactionShares><value>{n}</value></transactionShares><transactionPricePerShare>"
         "<value>50</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>"
         "</nonDerivativeTable></ownershipDocument>")


def fake_name(tmp_path):
    """FAKE name folder with two 10-Qs, two calls and three Form 4s."""
    d = tmp_path / "names" / "FAKECO"
    a, b = d / "raw" / "2026-08-01", d / "raw" / "2026-11-01"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    (a / "FAKECO_SEC_10Q_q2.txt").write_text("Revenue 100 90\nBacklog units 55 40\n"
                                             "Servers have a useful life of four years.\n")
    (b / "FAKECO_SEC_10Q_q3.txt").write_text("Revenue 120 100\nCloud seats 12 10\n"
                                             "Servers have a useful life of six years.\n")
    (a / "FAKECO_TRANSCRIPT_CALL_q2.txt").write_text("CEO: backlog grew, backlog grew, backlog grew.\n")
    (b / "FAKECO_TRANSCRIPT_CALL_q3.txt").write_text("CEO: cloud seats, cloud seats, cloud seats.\n")
    (b / "FAKECO_SEC_FORM4_a.xml").write_text(FORM4.format(who="Jane FAKE", role="Chief Financial Officer", plan="",
                                                           d="2026-11-20", n=10000))
    (b / "FAKECO_SEC_FORM4_b.xml").write_text(FORM4.format(who="Bob FAKE", role="Chief Executive Officer",
                                                           plan="<aff10b5One>1</aff10b5One>", d="2026-11-21", n=99000))
    (b / "FAKECO_SEC_FORM4_c.xml").write_text(FORM4.format(who="Tiny FAKE", role="President", plan="",
                                                           d="2026-11-22", n=10))
    return d


def test_what_changed_lists_vanished_metrics_lives_and_insiders(tmp_path):
    d = fake_name(tmp_path)
    text = changes.build(d, tmp_path, AS_OF).read_text()
    gone = text.split("gone from the newer one")[1].split("####")[0]
    assert "backlog units" in gone and "cloud seats" in text.split("#### New table lines")[1]
    assert "useful life of four years" in text and "useful life of six years" in text
    assert "backlog grew (3)" in text and "cloud seats (3)" in text
    # A $500k discretionary sale by the CFO is flagged with reasoning; the CEO's planned sale is only counted;
    # a $500 sale is too small to flag.
    assert "First sale in a year by Jane FAKE" in text and "Weakest link" in text
    assert "Planned (10b5-1) sales counted but not flagged: 1" in text
    assert "Bob FAKE" not in text and "Tiny FAKE" not in text


def test_what_changed_with_one_call_says_so(tmp_path):
    d = tmp_path / "names" / "FAKEMART" / "raw" / "2026-11-01"
    d.mkdir(parents=True)
    (d / "FAKEMART_TRANSCRIPT_CALL.txt").write_text("CEO: hello.\n")
    text = changes.build(d.parent.parent, tmp_path, AS_OF).read_text()
    assert "Fewer than two call transcripts (1)" in text and "Fewer than two quarterly or annual reports (0)" in text


def test_a4_bundle_carries_what_changed(pod):  # noqa: F811
    ok, msg, path = agent_inputs.build("A4", pod / "names" / "FAKECO", pod)
    assert ok, msg
    assert (pod / "names" / "FAKECO" / "packet" / "changes.md").exists()
    assert "changes.md" in path.read_text()
    # the rebuilt list must not count as new input: raw/ already stands for it
    assert all(p.name != "changes.md" for p in agent_inputs.sources("A4", pod / "names" / "FAKECO", pod))


STARTER = """# Part 1: What the street thinks
The street expects fast growth [src: 2026-11-01/x.txt].

# Part 2: Valuation
Reasoning:
1. The price implies 30% growth [calc].
2. That is above the last year [src: 2026-11-01/x.txt].
3. Weakest link: one year of history.

# Part 3: Limits to growth
## Limit 1: Power
- Metric: megawatts online
- Now: 120 [src: 2026-11-01/x.txt]
- Bites at: below 100
- Applies to: whole sector
- Why it matters: no power, no revenue.

# Part 4: Bear case
The bear says margins fall [src: 2026-11-01/x.txt].
"""


def test_starter_pack_splits_into_four_drafts(tmp_path):
    d = tmp_path / "names" / "FAKECO" / "agents"
    d.mkdir(parents=True)
    (d / "starter_pack.md").write_text(STARTER)
    assert cao.check_starter(STARTER) == []
    assert agent_runner.split_starter(d / "starter_pack.md") == [f for _, f in agent_runner.STARTER_PARTS]
    assert "Limit 1: Power" in (d / "starter_limits.md").read_text()
    assert cao.check_starter(STARTER.replace("# Part 2", "# Part 5"))


def test_new_name_gets_one_starter_pack_once_a_filing_arrives(pod, monkeypatch):  # noqa: F811
    jobs = []

    class Q:
        def add(self, job):
            jobs.append(job)
            return 0
    monkeypatch.setattr(pod_app, "queue_for", lambda p: Q())
    monkeypatch.setattr(agent_runner, "claude_bin", lambda: "claude")
    (pod / "names" / "NEWCO").mkdir(parents=True)
    pod_app._set_starter_pending(pod, {"NEWCO"})
    assert pod_app.maybe_starters(pod) == []           # nothing filed yet: wait
    raw = pod / "names" / "NEWCO" / "raw" / "2026-12-07"
    raw.mkdir(parents=True)
    (raw / "NEWCO_SEC_10Q__x.txt").write_text("FAKE")
    assert pod_app.maybe_starters(pod) == ["NEWCO"] and jobs[0]["agent"] == "A15"
    assert pod_app.maybe_starters(pod) == []           # once only


RULES = """# FAKECO rules sheet

## Status

| Field | Value |
|---|---|
| Status | Watch |

## Rules

| Type | Metric | Comparison | Value | Deadline |
|---|---|---|---|---|
| signpost | seats | >= | 100 | 2027-06-30 |
| signpost | backlog | >= | 50 | 2027-06-30 |
| signpost | churn | <= | 2 | 2026-11-30 |
| kill | gross margin | < | 40 | any time |
| upgrade | orders | >= | 10 | any time |
| review | drawdown from entry | >= | 10 | any time |
"""


def test_thesis_scorecard_lights(tmp_path):
    d = tmp_path / "names" / "FAKECO"
    d.mkdir(parents=True)
    (d / "rules_sheet.md").write_text(RULES)
    (d / "metrics.csv").write_text("date,metric,value,source\n"
                                   "2026-08-01,seats,80,FAKE\n2026-11-01,seats,90,FAKE\n"
                                   "2026-11-01,backlog,60,FAKE\n2026-10-01,churn,3,FAKE\n"
                                   "2026-11-01,gross margin,43,FAKE\n")
    got = {x["rule"].split(":")[1].split()[0]: x for x in thesis_lights.score(d, tmp_path, AS_OF)}
    assert got["seats"]["light"] == "Moving toward"
    assert got["backlog"]["light"] == "Confirmed"
    assert got["churn"]["light"] == "Challenged"          # deadline passed, not met
    assert got["gross"]["light"] == "Near kill"           # 43 vs 40: inside 10%
    assert got["orders"]["light"] == "No data"
    assert "drawdown" not in got                           # loss lines live on Book
    assert all(x["steps"][-1].startswith("Weakest link") for x in got.values())
    html = thesis_lights.html_block(list(got.values()))
    assert "Thesis scorecard" in html and "Why this light?" in html


def test_drop_folder_files_bloomberg_consensus(pod):  # noqa: F811
    drop = pod / "inbox" / "bloomberg"
    drop.mkdir(parents=True)
    (drop / "export 7 dec.csv").write_text("FAKECO US Equity\nConsensus estimates\nmetric,FY2026\nRevenue,100\n")
    filed, rejected = filer.file_inbox(pod, AS_OF)
    assert not rejected and len(filed) == 1
    stored = filed[0][1]
    assert "FAKECO_BBG_EE" in stored and "/raw/2026-12-07/" in stored
    import models
    assert models.consensus_files(pod / "names" / "FAKECO")


def _px(folder, t, closes):
    folder.mkdir(parents=True, exist_ok=True)
    start = AS_OF - dt.timedelta(days=len(closes) - 1)
    (folder / f"{t}.csv").write_text("date,close\n" + "".join(
        f"{start + dt.timedelta(days=i)},{c}\n" for i, c in enumerate(closes)))


def test_idea_screens_reach_stocks_you_dont_follow(pod):  # noqa: F811
    _px(pod / "data" / "prices", "SMH", [100] * 40)
    _px(ideas.universe_dir(pod), "NEWSEMI", [100] * 10 + [100 + 2 * i for i in range(30)])   # up ~58% vs flat SMH
    cands = {c["ticker"]: c for c in ideas.screen(pod, AS_OF)}
    assert "split from semis" in cands["NEWSEMI"]["screens"]
    assert "data/universe/prices/NEWSEMI.csv" in " ".join(cands["NEWSEMI"]["why"])


def test_universe_fetch_uses_alpaca_bars_once_a_day(pod, monkeypatch):  # noqa: F811
    import sector_pack
    monkeypatch.setattr(sector_pack, "available", lambda p: ["semis_fake"])
    monkeypatch.setattr(sector_pack, "read_pack", lambda n, p: {"universe": ["NEWSEMI", "FAKECO", "SMH"]})
    assert ideas.universe(pod) == ["NEWSEMI"]                # your names and benchmarks are skipped
    calls = []

    def get(url, headers):
        calls.append(url)
        assert "/v2/stocks/bars" in url
        return json.dumps({"bars": {"NEWSEMI": [{"t": "2026-12-04T05:00:00Z", "c": 12.5}]}}).encode()
    keys = {"APCA_API_KEY_ID": "FAKE", "APCA_API_SECRET_KEY": "FAKE", "ALPACA_ACCOUNT": "paper"}
    monkeypatch.setattr("alpaca_keys.have", lambda k: True)
    monkeypatch.setattr("alpaca_keys.headers", lambda k: {})
    now = dt.datetime(2026, 12, 7, 18, 0).astimezone()
    assert "1 new bars" in ideas.refresh_universe(pod, keys, get, now)
    assert (ideas.universe_dir(pod) / "NEWSEMI.csv").read_text().strip().endswith("2026-12-04,12.5")
    assert ideas.refresh_universe(pod, keys, get, now) == "already fetched today" and len(calls) == 1


def test_ideas_tab_shows_failed_and_no_pitch_runs(pod):  # noqa: F811
    run = pod / "runs" / "20261207-090000_A11"
    run.mkdir(parents=True)
    rec = {"id": run.name, "agent": "A11", "status": "failed", "check": "", "message": "FAKE: usage cap hit",
           "started": "2026-12-07T09:00:00", "ended": "2026-12-07T09:03:00", "problems": []}
    (run / "run.json").write_text(json.dumps(rec))
    assert "did not finish" in ideas.run_state(pod) and "usage cap hit" in ideas.run_state(pod)
    rec.update(status="finished", check="PASS")
    (run / "run.json").write_text(json.dumps(rec))
    ideas.ideas_dir(pod).mkdir(parents=True, exist_ok=True)
    (ideas.ideas_dir(pod) / "2026-12-07.md").write_text("# Ideas\n\n## No pitch today\nReasoning:\n1. FAKE.\n")
    assert "Last run: no pitch" in ideas.run_state(pod)
    ideas.save_candidates(pod, AS_OF)
    page = ideas.render(pod, AS_OF, True)
    assert "Latest screen results" in page and "openFile('desk/ideas/candidates" not in page
