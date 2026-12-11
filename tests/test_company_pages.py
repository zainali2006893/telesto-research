"""Company pages, the Drafts tray and the prompt box (tools/drafts.py, tools/company_page.py). FAKE data only;
a fake `claude` program stands in for Claude Code."""
import datetime as dt
import re
import json

import agent_runner
import drafts
import company_page
import pod_app
from test_pod_app import pod  # noqa: F401  (the FAKE pod fixture)

NOW = dt.datetime(2026, 12, 6, 21, 0)


def test_route_is_plain_keyword_rules():
    assert drafts.route("What could go wrong with this?")[0] == "A6"
    assert drafts.route("does the street price in platform revenue")[0] == "A3"
    assert drafts.route("did management hit its guidance")[0] == "A4"
    assert drafts.route("any early signals from suppliers")[0] == "A9"
    assert drafts.route("how should I express this, pair or options")[0] == "A5"
    agent, why = drafts.route("hmm")
    assert agent == "A9" and "no clear match" in why


def test_agent_output_is_a_draft_until_approved(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    waiting = drafts.pending(pod, d)
    files = {x["file"] for x in waiting}
    assert {"fact_base.md", "bear_panel.md"} <= files and "coach_notes.md" not in files   # coach is a chat
    assert drafts.approved(d, "facts") is None
    r = drafts.approve(pod, d, "fact_base.md", now=NOW)
    assert r["ok"] and "Facts" in r["message"]
    a = drafts.approved(d, "facts")
    assert a["by"] == "AI draft (Fact builder), approved by you" and a["text"] == (d / "agents" / "fact_base.md").read_text()
    assert "fact_base.md" not in {x["file"] for x in drafts.pending(pod, d)}
    # the agent writes a new version: it comes back as a revised draft; the report keeps the approved one
    (d / "agents" / "fact_base.md").write_text("FAKE new fact base\n")
    again = [x for x in drafts.pending(pod, d) if x["file"] == "fact_base.md"]
    assert again and again[0]["revision"]
    assert drafts.approved(d, "facts")["text"] != "FAKE new fact base\n"
    assert "Approved the fact builder draft into Facts" in drafts.log_entries(d)[0]["what"]


def test_edit_then_approve_saves_zains_text_exactly(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    before = (d / "agents" / "bear_panel.md").read_text()
    mine = "FAKE: my trimmed version.\n\n  keep   spacing  \n"
    drafts.approve(pod, d, "bear_panel.md", "risks", text=mine, now=NOW)
    a = drafts.approved(d, "risks")
    assert a["text"] == mine and "edited and approved by you" in a["by"]
    assert (d / "agents" / "bear_panel.md").read_text() == before        # the agent's file is untouched
    assert "bear_panel.md" not in {x["file"] for x in drafts.pending(pod, d)}


def test_dismiss_and_refusals(pod):  # noqa: F811
    d = pod / "names" / "FAKECO"
    drafts.dismiss(pod, d, "bear_panel.md")
    assert "bear_panel.md" not in {x["file"] for x in drafts.pending(pod, d)}
    for bad in ("../thesis.md", "coach_notes.md", "README.md"):
        try:
            drafts.approve(pod, d, bad)
            assert False, bad
        except drafts.Refused:
            pass
    try:
        drafts.approve(pod, d, "fact_base.md", section="thesis")    # Zain's sections never take AI text
        assert False
    except drafts.Refused:
        pass
    assert drafts.set_label(pod, d, "Variant")["ok"] and drafts.load_state(d)["label"] == "Variant"


def test_report_is_guarded_from_agents():
    rules = agent_runner.disallowed("A6", "FAKECO")
    assert "Edit(./names/*/report/**)" in rules


def test_prompt_box_routes_and_passes_the_request(pod):  # noqa: F811
    r = pod_app.ask(pod, "FAKECO", "What did management promise last year?")
    assert r["ok"] and "management check" in r["message"]
    q = pod_app.queue_for(pod)
    for _ in range(100):
        cur, pend = q.snapshot()
        if not cur and not pend and not (q.thread and q.thread.is_alive()):
            break
        __import__("time").sleep(0.05)
    args = json.loads((pod / "fake_claude_args.json").read_text())
    prompt = args[args.index("-p") + 1]
    assert prompt.startswith("/a4-credibility-analyst FAKECO headless Zain asks: What did management promise")
    run = drafts.last_run_for(pod, "FAKECO", "A4")
    assert run["request"].startswith("What did management")
    d = [x for x in drafts.pending(pod, pod / "names" / "FAKECO") if x["file"] == "credibility_card.md"][0]
    assert d["request"].startswith("What did management") and d["section"] == "management"


def test_ask_refuses_unknowns(pod):  # noqa: F811
    assert not pod_app.ask(pod, "NOPE", "x")["ok"]
    assert not pod_app.ask(pod, "FAKECO", "")["ok"]
    assert not pod_app.ask(pod, "FAKECO", "x", agent="A0")["ok"]          # conversations aren't one-shot asks
    r = pod_app.ask(pod, "FAKEMART", "", agent="A5")      # needs the Street-vs-us note: that helper is queued first
    assert r["ok"] and "street-vs-us analyst go first" in r["message"], r


def test_blocked_helpers_say_why_in_plain_words(pod):  # noqa: F811
    (pod / "names" / "FAKEMART" / "estimates.csv").write_text("metric,period,value\n")   # FAKE: no numbers of Zain's
    r = pod_app.ask(pod, "FAKEMART", "", agent="A5")
    assert not r["ok"] and "your own estimates first" in r["message"]
    assert not re.search(r"\bA\d+\b|/|\.md|\.csv", r["message"]), r["message"]
    # typed, not picked: a blocked match falls back to a helper that can start instead of erroring out
    r = pod_app.ask(pod, "FAKEMART", "how would you hedge this with options")
    assert r["ok"] and "signal hunter" in r["message"].lower(), r
    for why in ("A5 needs agents/variant_note.md (run A3 first)", "raw/ is empty: add filings or transcripts first",
                "write thesis.md first (one sentence, causal chain, catalyst)"):
        assert not re.search(r"\bA\d+\b|\.md", pod_app.plain_wait(why))


def test_how_to_questions_get_a_plain_answer_not_a_helper(pod):  # noqa: F811
    r = pod_app.ask(pod, "FAKECO", "how do you recommend working through the sections? Or structuring my process")
    assert not r["ok"] and "Update the research" in r["guide"]
    assert pod_app.is_how_to("where do I start on this page")
    assert not pod_app.is_how_to("how should I value the backlog")
    assert pod_app.is_how_to("Do you have any reccomendations for how to structure my process/finish the report asap?")
    assert not pod_app.is_how_to("what does the 10-Q say about backlog")


def test_running_card_shows_plain_progress_not_paths():  # FAKE log lines
    lines = ["  [Read] /Users/fake/pod/names/FAKECO/agents/inputs/A2.md", "  [Read] /Users/fake/pod/names/FAKECO/agents/inputs/A2.md (from line 400)",
             "  [Grep] backlog", "Some thinking text"]
    out = company_page.plain_progress(lines)
    assert out == "Now searching the filings (2 reads, 1 search so far)."
    assert "/" not in out and "A2" not in out
    assert drafts.route("structuring my process")[0] != "A5"


def test_company_page_reads_like_a_report(pod):  # noqa: F811
    html = pod_app.page(pod, main_only=True)
    page = html.split('id="names"')[1].split("<section")[0]
    for title in ("Next:", "Thesis", "What the street thinks", "Why we differ", "Facts", "Valuation",
                  "Sentiment and positioning", "Risks and bear case", "Signposts and exit rules", "Activity",
                  "Ask for something", "Drafts", "On this page"):
        assert title in page, title
    assert "Debate my thesis" not in page   # one chat: the dock on the right (Zain, 2026-12-09)
    assert "Only you write this" in page and "Approve" in page and "Comment" in page and "Review side by side" in page
    assert "Write your rebuttals" in page and "Talk it through" in page     # bear panel draft: could change the thesis
    import re
    chrome = [re.sub(r"<[^>]+>", "", b) for b in re.findall(r"<(?:button|option|h3|summary)[^>]*>(.*?)</(?:button|option|h3|summary)>", page, re.S)]
    chrome += re.findall(r"class='(?:by|lbl|k)'>([^<]*)<", page)
    assert chrome and not [c for c in chrome if re.search(r"\bA[0-9]{1,2}\b", c)]   # no agent codes in the app's own words


def test_companies_split_into_book_and_working_FAKE():
    """FAKE names: held or Long/Short go under 'In the book', the rest under 'Working on'."""

    g = {"names": [{"ticker": "FAKEA", "status": "Watch"}, {"ticker": "FAKEB", "status": "Long"},
                   {"ticker": "FAKEC", "status": "Radar"}],
         "pos": (None, None, [{"ticker": "FAKEC"}])}
    book, working = pod_app.split_book(g)
    assert [n["ticker"] for n in book] == ["FAKEB", "FAKEC"]
    assert [n["ticker"] for n in working] == ["FAKEA"]
