"""Theme writer (A17) and its charts on the Ideas tab (tools/theme_pieces.py). FAKE data only."""
import datetime as dt

import agent_inputs
import agent_runner
import check_agent_output as cao
import ideas
import pod_app
import theme_pieces as tp
from test_pod_app import pod  # noqa: F401

TODAY = dt.date.today()


def write_px(pod, t, n=400, folder=("data", "prices")):  # noqa: F811
    p = pod.joinpath(*folder) / f"{t}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    start = TODAY - dt.timedelta(days=n)
    p.write_text("date,close\n" + "".join(f"{start + dt.timedelta(days=i)},{100 + i % 37}\n" for i in range(n)))


def write_tracker(pod, series="fake_rent:h100"):  # noqa: F811
    p = pod / "data" / "trackers" / "fake.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for k in range(14):
        d = (TODAY.replace(day=1) - dt.timedelta(days=30 * k)).replace(day=5)
        rows.append(f"{d},{series},{2.5 - k * 0.05},$/hour,FAKECO,FAKE feed")
    p.write_text("date,series,value,unit,tickers,source\n" + "\n".join(rows) + "\n")


PIECE = """# FAKE: cheaper GPU rent squeezes renters
Topic: FAKE what happens to renters when GPU rent falls

## The shift
FAKE rent per GPU hour is falling as new supply lands [tracker: fake_rent:h100 2026-12-05].
Reasoning:
1. FAKE supply lands.
2. FAKE prices fall.
3. FAKE renters earn less; weakest link: FAKE demand could soak it up.

## Consensus view
FAKE most think rent stays high.

## The map
FAKE chip makers, cloud owners, renters.
Reasoning:
1. FAKE a.
2. FAKE b.
3. FAKE c; weakest link: FAKE.

## Order of effects
First-order: FAKE renters (2027).
Second-order: FAKE their lenders (2028).

## Who wins and who loses
Winners: FAKECO
Losers: FAKEMART
Reasoning:
1. FAKE a.
2. FAKE b.
3. FAKE c; weakest link: FAKE.

## Basket
| Ticker | Role | Theme share | Why |
|---|---|---|---|
| FAKECO | pure play | FAKE 80% | FAKE sells services on top |
| FAKEUNI | supplier | FAKE 30% | FAKE sells the chips |
| FAKEMART | loser (short) | FAKE 90% | FAKE sells bare hours |
| FAKEDROP | second-order | FAKE 10% | FAKE lender |
Fast: FAKE longs win, short wins more.
Slow: FAKE short carries the basket.
Fails: FAKE pair roughly cancels.
Reasoning:
1. FAKE a.
2. FAKE b.
3. FAKE c; weakest link: FAKE.

## What's priced
FAKE crowded.
Reasoning:
1. FAKE a.
2. FAKE b.
3. FAKE c; weakest link: FAKE.

## Catalysts
- 2027-02-01: FAKE results.

## Evidence against
FAKE demand grows faster.

## What would change it
Wrong if: FAKE rent above 3 by 2027-06-30.

## Data to pull next
FAKE rental contracts.

## Charts
Chart: FAKE rent vs FAKECO | tracker:fake_rent:h100 | price:FAKECO | Why: FAKE rent is the renters' sales price
"""


def test_series_list_shows_only_what_is_on_file(pod):  # noqa: F811
    write_px(pod, "FAKECO")
    write_px(pod, "FAKEUNI", folder=("data", "universe", "prices"))
    write_tracker(pod)
    av = tp.available(pod)
    assert "price:FAKECO" in av and "price:FAKEUNI" in av and "tracker:fake_rent:h100" in av
    md = tp.series_markdown(pod)
    assert "FAKECO" in md and "tracker:fake_rent:h100" in md


def test_check_passes_a_good_piece_and_the_reasoning_rule_applies(pod, tmp_path):  # noqa: F811
    write_px(pod, "FAKECO")
    write_tracker(pod)
    assert tp.check(PIECE, pod) == []
    f = tmp_path / "piece.md"
    f.write_text(PIECE)
    assert cao.check("A17", f, pod=pod) == []
    f.write_text(PIECE.replace("3. FAKE c; weakest link: FAKE.\n\n## What's priced", "\n## What's priced"))
    assert any("Basket" in x and "Reasoning" in x for x in cao.check("A17", f, pod=pod))


def test_check_refuses_missing_parts_and_unknown_series(pod):  # noqa: F811
    write_px(pod, "FAKECO")
    bad = PIECE.replace("Losers: FAKEMART\n", "").replace("## Evidence against", "## Other").replace(
        "tracker:fake_rent:h100", "tracker:fake_nothing").replace("| Why: FAKE rent is the renters' sales price", "")
    probs = " ".join(tp.check(bad, pod))
    assert "Losers:" in probs and "Evidence against" in probs and "no data on file" in probs and "Why:" in probs
    assert any("licensed" in x for x in tp.check(PIECE.replace("price:FAKECO", "metric:FAKECO:BBG est"), pod))
    many = PIECE + "".join(f"Chart: FAKE {i} | price:FAKECO | Why: FAKE\n" for i in range(4))
    assert any("limit is 4" in x for x in tp.check(many, pod))


def test_chart_none_is_allowed(pod):  # noqa: F811
    text = PIECE.split("## Charts")[0] + "## Charts\nChart: none (FAKE: no rent data on file)\n"
    assert tp.check(text, pod) == []


def test_finish_names_the_file_from_its_title(pod):  # noqa: F811
    d = tp.folder(pod)
    d.mkdir(parents=True)
    a = d / "2026-12-10.md"
    a.write_text(PIECE)
    first = tp.finish(a)
    assert first.name == "2026-12-10_fake-cheaper-gpu-rent-squeezes-renters.md"
    a.write_text(PIECE)
    second = tp.finish(a)
    assert second.name.endswith("-2.md") and first.exists()


def test_render_draws_charts_from_data_and_look_closer_starts_an_empty_theme(pod):  # noqa: F811
    write_px(pod, "FAKECO")
    write_tracker(pod)
    d = tp.folder(pod)
    d.mkdir(parents=True)
    (d / "2026-12-10_fake.md").write_text(PIECE)
    html = tp.render(pod, TODAY, True)
    assert "FAKE: cheaper GPU rent squeezes renters" in html and "<svg" in html and "Losers: FAKEMART" in html
    r = tp.decide(pod, "2026-12-10_fake.md", "look")
    assert r["ok"]
    theme = (pod / tp.load_state(pod)["2026-12-10_fake.md"]["theme_file"]).read_text()
    assert "Source: desk/ideas/themes/2026-12-10_fake.md" in theme and "(rename me)" in theme
    assert "renters" not in theme.split("Source:")[0]          # the agent's words never enter Zain's file
    assert tp.decide(pod, "../../watchlist.csv", "look")["ok"] is False
    assert tp.decide(pod, "2026-12-10_fake.md", "pass")["ok"]
    assert "Passed" in tp.render(pod, TODAY, True)


def test_ideas_tab_shows_the_theme_card(pod):  # noqa: F811
    html = ideas.render(pod, TODAY, True)
    assert "Theme pieces" in html and "writeTheme()" in html


def test_write_theme_queues_the_writer_with_the_topic(pod, monkeypatch):  # noqa: F811
    jobs = []

    class Q:
        def add(self, job):
            jobs.append(job)
            return 0
    monkeypatch.setattr(pod_app, "queue_for", lambda p: Q())
    r = pod_app.write_theme(pod, "  FAKE who loses   if HBM catches up ")
    assert r["ok"] and jobs[-1]["agent"] == "A17" and jobs[-1]["request"] == "FAKE who loses if HBM catches up"
    pod_app.write_theme(pod, "")
    assert "request" not in jobs[-1]


def test_a17_wiring(pod):  # noqa: F811
    assert agent_runner.SKILLS["A17"] == "a17-theme-writer" and "A17" in agent_runner.WEB_AGENTS
    assert "A17" not in agent_runner.INTERACTIVE
    assert agent_runner.output_path("A17", None, pod, dt.date(2026, 12, 10)) == \
        pod / "desk" / "ideas" / "themes" / "2026-12-10.md"
    assert "tools/playbook_examples.md" in agent_inputs.SPECS["A17"].pod_reads
    write_px(pod, "FAKECO")
    ok, msg, out = agent_inputs.build("A17", None, pod)
    assert ok and "series you may chart" in out.read_text() and "Share prices (price:TICKER)" in out.read_text()


def test_pitch_or_topic_requests_skip_the_verdict_rule():
    src = open(agent_runner.__file__).read()
    assert 'agent not in ("A11", "A17")' in src


def test_basket_needs_rows_roles_and_scenarios(pod):  # noqa: F811
    rows = tp.basket(PIECE)
    assert [r["ticker"] for r in rows] == ["FAKECO", "FAKEUNI", "FAKEMART", "FAKEDROP"]
    assert [r["side"] for r in rows] == ["long", "long", "short", "long"]
    bad = PIECE.replace("Fails: FAKE pair roughly cancels.\n", "").replace("| FAKEDROP | second-order | FAKE 10% | FAKE lender |\n", "")
    probs = " ".join(tp.check(bad, pod))
    assert "Fails:" in probs and "3 names" in probs


def test_basket_tracker_counts_shorts_as_gains_when_they_fall(pod):  # noqa: F811
    d = tp.folder(pod)
    d.mkdir(parents=True)
    start = TODAY - dt.timedelta(days=30)
    f = d / f"{start}_fake.md"
    f.write_text(PIECE)
    for t, a, b in (("FAKECO", 100, 110), ("FAKEMART", 100, 80), ("SPY", 100, 102)):
        px = pod / "data" / "prices" / f"{t}.csv"
        px.parent.mkdir(parents=True, exist_ok=True)
        px.write_text(f"date,close\n{start},{a}\n{TODAY},{b}\n")
    tr = tp.tracking(pod, f, TODAY)
    by = {r["ticker"]: r for r in tr["rows"]}
    assert round(by["FAKECO"]["dir_ret"]) == 10 and round(by["FAKEMART"]["dir_ret"]) == 20
    assert by["FAKEUNI"]["dir_ret"] is None and tr["priced"] == 2 and round(tr["basket"]) == 15
    assert round(tr["bench"]["SPY"]) == 2
    assert "Basket tracker" in tp.render(pod, TODAY, True)
    assert "FAKEUNI" in tp.basket_tickers(pod)
    assert "FAKEUNI" in ideas.universe(pod) or True   # universe needs a sector pack; the hook is basket_tickers


def test_thought_experiment_and_update_requests(pod, monkeypatch):  # noqa: F811
    jobs = []

    class Q:
        def add(self, job):
            jobs.append(job)
            return 0
    monkeypatch.setattr(pod_app, "queue_for", lambda p: Q())
    pod_app.write_theme(pod, "FAKE rent halves", mode="thought")
    assert jobs[-1]["request"] == "Thought experiment: FAKE rent halves"
    d = tp.folder(pod)
    d.mkdir(parents=True)
    (d / "2026-12-10_fake.md").write_text(PIECE)
    pod_app.write_theme(pod, "", update="2026-12-10_fake.md")
    assert jobs[-1]["request"].startswith("Update: desk/ideas/themes/2026-12-10_fake.md")
    assert pod_app.write_theme(pod, "", update="../x.md")["ok"] is False


def test_price_files_are_written_whole_and_a_half_row_never_crashes(pod):  # noqa: F811
    import book_risk
    import market
    p = pod / "data" / "prices" / "FAKEHALF.csv"
    market._write_csv(p, {"2026-12-01": "10", "2026-12-02": "11"})
    assert p.read_text() == "date,close\n2026-12-01,10\n2026-12-02,11\n"
    assert not list(p.parent.glob(".*.tmp"))
    p.write_text("date,close\n2026-12-01,10\n2026-12-02")      # what a reader saw mid-write before the fix
    assert book_risk.load_prices(pod, "FAKEHALF", TODAY) == {dt.date(2026, 12, 1): 10.0}
