"""Desk memory, conflicts, draft history, verdict lines, smart cut of long filings. FAKE data only."""
import datetime as dt

import agent_inputs
import agent_runner
import conflicts
import desk_memory
import drafts


def _name(tmp_path):
    n = tmp_path / "names" / "FAKECO"
    (n / "agents").mkdir(parents=True)
    (tmp_path / "desk").mkdir()
    return n


def test_three_test_drive_slips_are_flagged(tmp_path):
    n = _name(tmp_path)
    (n / "agents" / "bear_panel.md").write_text(
        "# FAKECO bear panel\n\n**Verdict:** No, the short is not a lock.\n\n"
        "Early lock-up release slices are up to 1.8% of FAKE class A shares outstanding [src: FAKE 424B4].\n"
        "Releases: 15 Dec, 5 Jan, 19 Jan and 2 Feb 2027 for the lock-up [src: FAKE 424B4].\n"
        "Implied borrow of -15% shows the stock is costly to borrow [tracker: short:fakeco:borrow_implied_pct 2026-12-07].\n")
    h = n / "agents" / "history"
    h.mkdir()
    (h / "bear_panel__20261207-235800_A6_FAKECO.md").write_text(
        "Early lock-up release slices are only 6% of FAKE class A shares outstanding [src: FAKE 424B4].\n")
    (tmp_path / "desk" / "calendar.csv").write_text(
        "date,ticker,event,what_it_tests,source\n2027-02-26,FAKECO,Lock-up expiry (FAKE),supply,FAKE\n")
    cs = conflicts.find(n, tmp_path, dt.date(2026, 12, 8))
    kinds = {c["kind"] for c in cs}
    assert kinds == {"number", "date", "sign"}, cs
    date = next(c for c in cs if c["kind"] == "date")["say"]
    assert "26 Feb 2027" in date and "2 Feb" in date and "yours to change" in date
    num = next(c for c in cs if c["kind"] == "number")["say"]
    assert "1.8%" in num and "6%" in num
    # the calendar file is never changed
    assert "2027-02-26" in (tmp_path / "desk" / "calendar.csv").read_text()


def test_desk_memory_lists_other_helpers_as_leads_not_sources(tmp_path):
    n = _name(tmp_path)
    (n / "agents" / "bear_panel.md").write_text("**Verdict:** No.\n\nMargin fell on $5bn of one-off compute [src: FAKE S-1/A].\n")
    (n / "agents" / "links.md").write_text("A9 says nothing here [src: FAKE].\n")
    text = desk_memory.render(n, tmp_path, exclude_agent="A9")
    assert "Bear panel" in text and "Verdict it gave: No." in text and "$5bn" in text
    assert "never as evidence" in text.lower() or "never as" in text
    assert "Signal hunter" not in text            # its own earlier work isn't repeated back to it


def test_verdict_line_and_history_are_kept(tmp_path):
    assert drafts.verdict_line("# X\n\n**Verdict:** Unclear: the filing is silent on it.\n") == \
        "Unclear: the filing is silent on it."
    n = _name(tmp_path)
    (n / "agents" / "links.md").write_text("first answer\n")
    before = agent_runner.draft_versions("A9", n)
    (n / "agents" / "links.md").write_text("second answer\n")
    kept = agent_runner.keep_history(n, before, "20261208-010000_A9_FAKECO")
    assert kept == ["agents/history/links__20261208-010000_A9_FAKECO.md"]
    assert (n / kept[0]).read_text() == "first answer\n"
    assert drafts.history_when(drafts.history(n, "links.md")[0]) == "Tue 8 Dec 01:00"


def test_long_filing_keeps_the_income_statement(tmp_path):
    filler = ("Risk factor boilerplate that goes on and on without numbers.\n\n" * 6000)
    stmt = "CONSOLIDATED STATEMENTS OF OPERATIONS\nTotal revenue 4,100 3,000\nLoss from operations (900) (700)\n\n"
    text = "FAKE prospectus summary\n\n" + filler + stmt + filler
    out, gone = agent_inputs.smart_cut(text, 150_000, ["revenue"])
    assert "STATEMENTS OF OPERATIONS" in out and "Loss from operations (900)" in out
    assert gone > 0 and "characters skipped" in out and len(out) < 160_000


def test_web_agents_are_allowed_web_tools():
    cmd = agent_runner.command("A9", "FAKECO")
    allowed = cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")]
    assert "WebSearch" in allowed and "WebFetch" in allowed


def test_theme_workspace_works_for_tickers_you_dont_follow(tmp_path):
    import ideas
    import idea_screens
    import themes
    (tmp_path / "desk" / "themes").mkdir(parents=True)
    (tmp_path / "desk" / "themes" / "hbm.md").write_text(
        "# Is FAKE memory cyclical?\nQuestion: steady or cycle?\nTickers: FAKEMU, fakehx\nSeries: tracker:fake:dram\n\n"
        "## Notes\nFAKE notes in Zain's words.\n")
    pxd = tmp_path / "data" / "universe" / "prices"
    pxd.mkdir(parents=True)
    rows = "\n".join(f"{(dt.date(2026, 8, 1) + dt.timedelta(days=i)).isoformat()},{100 + i}" for i in range(100))
    (pxd / "FAKEMU.csv").write_text("date,close\n" + rows + "\n")
    assert themes.tickers(tmp_path) == ["FAKEMU", "FAKEHX"]
    assert "FAKEMU" in ideas.universe(tmp_path)            # fetched like the idea finder's universe
    assert "FAKEMU" in idea_screens.excluded(tmp_path)     # never pitched back to you as a new idea
    html = themes.render(tmp_path, dt.date(2026, 11, 8))
    assert "Is FAKE memory cyclical?" in html and "FAKEMU" in html and "data/universe/prices/FAKEMU.csv" in html
    assert "no data yet" in html                           # the series has no tracker rows yet
    import editor
    assert editor.editable("desk/themes/hbm.md")
    assert "desk/themes/**" in agent_runner.YOURS_DESK
    assert "desk/themes/*.md" in agent_inputs.SPECS["A0"].pod_reads
