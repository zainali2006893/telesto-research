# Bionic L/S pod: mechanical toolkit

These are the pod's "mechanical jobs": small Python tools with one right answer each.
No AI runs inside them, so the same files always give the same result. Nothing here
places, times or suggests a trade.

Everything in `examples/FAKECO/` is **made-up data** for testing and practice. FakeCo is not a real company.

## How this maps to the spec's eight mechanical jobs

| Spec job | Tool | Status |
|---|---|---|
| Collector | `tools/collector.py` (SEC, FRED, Alpaca prices) and `daily.sh` | built; not yet tried on live servers |
| Filer | `tools/filer.py` + `tools/raw_guard.py` | built |
| Packet builder | `tools/packet.py` (uses `transcript.py`, `filing_diff.py`, `earnings.py`) | built |
| Screener | `tools/screener.py` | built; needs your export's column names mapped once |
| Checker | `tools/check_memo.py` | built |
| Monitor | `tools/monitor.py` + `tools/rules_sheet.py` | built |
| Scorer | `tools/score_calls.py` | built |
| Gatekeeper | `tools/gatekeeper.py` | built |

Also: `tools/reverse_dcf.py` (for A3's "what the price assumes") and `tools/new_name.py`.
Agent skills A0 to A10 exist as **v0 drafts** in `skills/` (see `skills/README.md`), to be revised after your manual CBRS run.
New on 2026-12-05 (later): a **read-only dashboard** (section 16), **Alpaca positions import** (17),
**skill evals** (18) and a **Substack exhibit helper** (19).
New on 2026-12-05: **sector packs** (`sectors/`, section 13), **free alternative-data trackers** (`tools/trackers.py`,
section 14) and an empty **bottleneck map** for you to write (`desk/bottleneck_map.md`, section 15).
New on 2026-12-05 (evening): **Telesto Research, the pod app** (section 20): one local, live-refreshing app with agent runs and drag-in
files, plus the single `./pod` command (`./pod app`, `./pod run TICKER`).
**First time? Read `QUICKSTART_CBRS.md`**: a step-by-step guide for your CBRS hand run.

## One-time setup (Mac)

Open Terminal in this folder and run:

```
python3 -m pip install -r requirements.txt
python3 -m pytest -q          # should say "passed" for every test
```

## Folder layout

```
pod/
  CLAUDE.md            house rules (Claude Code reads this automatically)
  QUICKSTART_CBRS.md   step-by-step guide for your first hand run
  watchlist.csv        your names: ticker, company, aliases, theme, core, sector
  trackers.json        which free alternative data to collect (copy from templates/)
  sectors/             sector packs: core (every name), semis_ai_infra, _template for new sectors
  inbox/               drop new files here for the Filer
  filer_log.csv        what the Filer stored, and where
  calls/call_log.csv   your one call log
  pod_config.json      your settings for the Collector (copy from templates/)
  daily.sh             one command for the daily run
  data/prices/         daily prices, one CSV per ticker (date,close)
  data/macro/          FRED series, one CSV each (date,value)
  data/screen/         weekly screen exports and digests
  data/trackers/       free alternative data, one CSV per tracker, raw snapshots, weekly digest
  alerts/              Monitor results, one file per day
  names/TICKER/        one folder per name
     notes/first_read.md   your first read, written before any agent runs
     raw/YYYY-MM-DD/       raw files, dated the day they arrived, never edited
     raw_manifest.json     fingerprints that prove raw files weren't changed
     thesis.md             one sentence, causal chain, catalyst (yours)
     estimates.csv         your own numbers (metric,period,value,reasoning)
     agents/               agent outputs only (fact base, bear panel...); see agents/README.md
     earnings_cards/       one card per print
     kpi_terms.txt         terms to count in every call
     packet/               built by packet.py
     memo.md               12-part memo
     rules_sheet.md        status, entry, target, triggers, kill rules, risk line
     metrics.csv           reported numbers the Monitor checks rules against
     check_reports/        Checker results
  templates/           blank memo, rules sheet, notes, call log
  tools/               the scripts
  examples/FAKECO/     fake sample data
  desk/                book-wide: worldview, bottleneck map (yours), private marks, calendar, X log, A0/A1 output
  skills/              agent skills A0-A9 (v0 drafts)
  tests/               tests (fake data only)
```

## The tools, in the order you'd use them

**1. Start a name.** `python3 tools/new_name.py CBRS --sector semis_ai_infra` makes `names/CBRS/` from the
templates, writes the sector into `watchlist.csv` and fills `kpi_terms.txt` from the sector pack. Leave off
`--sector` for a name that only needs the core pack (any company works: see section 13).

**1b. Fetch new data (Collector).** `python3 tools/collector.py all` pulls three free feeds:
new SEC filings for every watchlist ticker (saved into `inbox/` for the Filer), FRED macro series
(10y and 2y yields, the curve, high-yield and investment-grade credit spreads, financial conditions,
Fed balance sheet) into `data/macro/` (one try per series, 15s limit; if FRED doesn't answer at all the
rest are skipped, and the Treasury yields come from the US Treasury's daily file instead; for all series,
get a free FRED key at fredaccount.stlouisfed.org and `export FRED_API_KEY=...` in Terminal), and daily prices from Alpaca's market data service into
`data/prices/`. Setup: copy `templates/pod_config.json` to `pod_config.json` and put your name and email
in `sec_user_agent` (the SEC asks every script to identify itself). For prices, link Alpaca once with
`./pod setup alpaca` (see section 22). The Collector only
reads data; it contains no order code (a test checks this). It hasn't been tried against the live
servers yet (the build machine couldn't reach them), so watch the first run.

**Daily run.** `bash daily.sh` runs Collector, then Filer, then the Trackers (if `trackers.json` exists, plus
the tracker digest), then Monitor, in one go.

**2. File what comes in.** List your names in `watchlist.csv` (columns `ticker,company,aliases,theme,core`;
aliases separated by `;`). Drop new files into `inbox/` and run `python3 tools/filer.py`. For each file it
works out the ticker, the source (SEC, TRANSCRIPT, BBG, CIQ, RELEASE, XLOG), the type (10Q, EE, CALL...) and the
period, then moves it to `names/TICKER/raw/<today>/TICKER_SOURCE_TYPE_PERIOD__<original name>` and locks it.
Anything it can't identify stays in `inbox/` with the reason. Putting the ticker and type in the file name
(e.g. `CBRS BBG EE.xlsx`, `CBRS transcript Q3 2026.pdf`) makes it certain. `--dry-run` shows what it would do.
Everything filed is listed in `filer_log.csv`.

**2b. Lock raw files by hand** (the Filer does this for you). Drop exports, filings and transcripts into `names/CBRS/raw/<today's date>/`, then
`python3 tools/raw_guard.py lock names/CBRS`. This takes a fingerprint of each file and makes it read-only.
If anyone (you, or an agent) later edits a raw file, the guard and the Checker both catch it.

**3. See what changed in a filing.** `python3 tools/filing_diff.py OLD.htm NEW.htm --risk-factors`
prints only the sentences that were added, removed or edited, with edits marked `[-old-]{+new+}`.
Leave off `--risk-factors` to compare the whole filing, or use `--start "Liquidity" --end "Item 4"` for any section.

**3b. Split and compare earnings calls.** `python3 tools/transcript.py split FILE --out names/CBRS/packet/2026Q3_turns.csv`
splits a call into prepared remarks and Q&A, turn by turn, with each Q&A turn marked as an analyst question
or a management answer. `python3 tools/transcript.py compare Q2.txt Q3.txt --terms names/CBRS/kpi_terms.txt`
counts your KPI terms in each call and flags ones that are NEW or VANISHED, plus phrases management said
3+ times in one call and never in the other. Transcript exports vary, so check the speaker list on your
first real Bloomberg or Capital IQ transcript; if it's wrong, the format needs a rule added.

**4. What does the price assume?** The reverse DCF works back from the share price to the yearly revenue
growth the market is already paying for:

```
python3 tools/reverse_dcf.py --price 50 --shares 300 --net-debt -2000 --revenue 1500 \
    --margin-now 0.05 --margin-target 0.25 --years 5 --discount 0.10 --terminal-growth 0.03 \
    --base-year 2026 --your-growth 0.40
```

Money in $ millions, shares in millions, rates as decimals. It prints the implied growth, the revenue
that means in the final year, how much of the value sits in the far future, a table of how the answer moves
with the discount rate and margin, and (with `--your-growth`) what your own growth rate would be worth.
You can keep the inputs in a JSON file and use `--config names/CBRS/reverse_dcf.json`.

**5. Check the memo.** `python3 tools/check_memo.py names/CBRS/memo.md --save`. Tag each sentence:

| Tag | Means | Checked? |
|---|---|---|
| `[src: 2026-11-04/CBRS_10Q.txt]` | numbers and quotes here come from that raw file | Yes, exact text |
| `[mine]` | your own estimate or target | Listed, not checked |
| `[calc]` | worked out from sourced numbers | Listed, not checked |
| `[skip]` | a number that isn't data, like a product name | Listed, not checked |

A tag covers its sentence (or its table cell). Quotes of 3+ words in "double quotes" must appear word
for word in the raw files ("..." is allowed for gaps). Any number in a sentence with no tag fails the
memo: cite or drop. Dates, years, Q3, FY27, H100, 10-K and small counts under 10 are ignored.
Exact means exact: write "38.4%" if the filing says 38.4%, not "about 38%". The Checker can't tell $m
from $bn, so watch units yourself.

**6. Score your calls.** Add a row to `calls/call_log.csv` when you make a call (confidence % = how sure you are
the call is right). When it closes, fill in `close_date` and `outcome` (right or wrong), then run
`python3 tools/score_calls.py calls/call_log.csv`. Add `--write` to save the Brier score into the file
(a `.bak` copy is kept). It shows your average Brier score (0 is perfect, 0.25 is coin-flip level),
whether you're over- or under-confident at each confidence level, longs vs shorts, and any open call
that is past its horizon with no outcome.

**7. Monitor every open idea.** `python3 tools/monitor.py --save` reads every `names/*/rules_sheet.md` with
status Watch, Long or Short and checks each rule against the latest data. It only prints alerts when
something fires: KILL, REVIEW, UPGRADE, SIGNPOST HIT or MISSED, TARGET reached, a deadline within 14 days,
or a Watch idea whose upgrade deadline passed (Watch is never open-ended). It also lists rules it couldn't
check for lack of data. It never says buy or sell.

It needs two kinds of data:
- `data/prices/TICKER.csv` with columns `date,close` (export from Alpaca or anywhere; a Collector can fill this later)
- `names/TICKER/metrics.csv` with columns `date,metric,value,source`, one row per reported number, dated the
  day it became public. The metric name must match the Rules table (e.g. `gross margin`).

It works out `price`, `drawdown from entry`, `gain from entry` and `days held` itself (for a short, a price
rise counts as drawdown). `--as-of 2027-01-15` shows what it would have said on that date, using only numbers
public by then.

**Winners and losers.** The Monitor also enforces the Risk line in each rules sheet, even if you delete
the drawdown rows from the Rules table:
- `REVIEW` at a 10% drawdown from entry: re-read the memo and write a re-underwrite in `notes/`, or close it. No adding until then.
- `EXIT LINE` at a 20% drawdown from entry (or `KILL` if any kill rule fires first): the house rule says the position is closed.
- `AVERAGED DOWN` if `Last add price` is below entry (above, on a short) and `Re-underwrite note` doesn't point to a note dated before the add.
- No profit cap, no trailing stop: drawdown counts from entry, never from the high. `TARGET` only asks you to re-check the thesis.
- `INVESTMENT CHECK` when a `trade` is in profit and its `Main catalyst date` (or timeframe) has passed: rewrite the thesis for 12 months and set `Horizon` to `investment`, or call it finished.
- `TRADE SPENT` when the catalyst or timeframe has passed and it isn't working.

To check a rules sheet is precise enough: `python3 tools/rules_sheet.py names/CBRS/rules_sheet.md`.

**8. Earnings night.** Before a print, copy `templates/earnings_card.md` to `names/CBRS/earnings_cards/2027Q1.md`
and fill in what the market expects and what you need to see for each line. After the print, add the reported
numbers to `metrics.csv` (dated the print date) and run `python3 tools/earnings.py card names/CBRS/earnings_cards/2027Q1.md --save`.
It marks each line beat or miss against the market, and MET or NOT MET against your own line.
`python3 tools/earnings.py guidance names/CBRS/guidance.csv` shows how often management landed below,
inside or above its own guided range (columns `period,metric,given_on,low,high,actual,source`).

**9. Gatekeeper.** `python3 tools/gatekeeper.py status names/CBRS` shows which steps the name may start and
why the others are blocked: no agent work before your dated first read, no variant note without your own
`estimates.csv`, no bear panel without `thesis.md`, no memo coaching until every bear point has your
rebuttal, and no call logged until the memo passes the Checker and the rules sheet has a kill rule (and an
upgrade trigger if it's Watch). `gatekeeper.py can variant names/CBRS` answers yes or no for one step, so
the agents can be made to ask before they start.

**10. Packet.** `python3 tools/packet.py names/CBRS` builds `names/CBRS/packet/packet.md`: status and
Gatekeeper table, price and returns vs SPY, QQQ and the sector pack's ETFs (SMH for semis), reported numbers over time with sources, your estimates,
guidance accuracy, earnings card scores, the shape of each earnings call, KPI terms by call (put your terms in
`names/CBRS/kpi_terms.txt`, one per line), what changed in the risk factors between the two latest 10-Q/10-K
filings, and an inventory of every raw file. `--as-of DATE` builds it using only what was known then.

**11. Weekly screen.** Export your radar list weekly to `data/screen/` as CSV (one row per ticker) and run
`python3 tools/screener.py data/screen/<file>.csv --save`. It ranks each name 0-100 on estimate revisions,
valuation against its own 5-year history, insider buying, and 12-1 month momentum, shows short interest and
days to cover, and lists the extremes. If your export's column names differ, map them once in
`pod_config.json` under `screen_columns`. It ranks what stands out; it is not a buy or sell list.

## 12. Agent skills (v0 drafts)

`skills/` has one folder per agent (A0 to A10), each with a SKILL.md: job, guard (when not to run),
inputs, start steps, one-at-a-time loop, strict rules, checklist, commands, a FAKECO worked example
and an empty "Mistakes we've made" section. Install once: `mkdir -p .claude && ln -s ../skills .claude/skills`,
then type e.g. `/a6-bear-panel CBRS` in Claude Code. Two tools hold them to the house rules:

- `python3 tools/agent_inputs.py A6 names/CBRS` asks the Gatekeeper, then writes the only file the agent may
  read (`agents/inputs/A6.md`). The bear panel's bundle never contains your notes, estimates or variant note.
  `--as-of DATE` for point in time; `--list` shows every agent's inputs.
- `python3 tools/check_agent_output.py A6 names/CBRS/agents/bear_panel.md` checks the output: cite or drop
  (via the Checker), the required structure, no trade instructions, and for A7 that no 10-word run of the
  coach's notes ended up in your memo.

FAKE examples that pass: `examples/FAKECO/agents/fact_base.md`, `bear_panel.md`, `coach_notes.md`.
Book-wide files (worldview, event calendar, X log, A0 and A1 output) live in `desk/`.

## Try it on the fake data

```
python3 tools/check_memo.py examples/FAKECO/memo.md
python3 tools/filing_diff.py examples/FAKECO/raw/2026-08-05/FAKECO_SEC_10Q_2026Q2.txt examples/FAKECO/raw/2026-11-04/FAKECO_SEC_10Q_2026Q3.txt --risk-factors
python3 tools/score_calls.py examples/FAKECO/call_log_FAKE.csv
python3 tools/rules_sheet.py examples/FAKECO/rules_sheet.md
python3 tools/earnings.py guidance examples/FAKECO/guidance_FAKE.csv
python3 tools/transcript.py compare examples/FAKECO/raw/2026-08-05/FAKECO_TRANSCRIPT_2026Q2.txt examples/FAKECO/raw/2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt --terms examples/FAKECO/kpi_terms.txt
python3 tools/agent_inputs.py A6 examples/FAKECO
python3 tools/check_agent_output.py A6 examples/FAKECO/agents/bear_panel.md
```

## Defaults you may want to change

The rules-sheet risk line uses: max size 10% of the book, review at a 10% drawdown, hard exit at 20%,
so at most 2% of the book lost per name; no profit cap and no trailing stop on winners. These are proposed
defaults: change them in `templates/name_folder/rules_sheet.md` (for new names) or in one name's Risk line.

## 13. Sector packs (any company, any sector)

Nothing in the skills, templates or tools assumes what a company sells. Sector knowledge lives in
`sectors/`, and company facts live only in `names/<TICKER>/`.

- `sectors/core/` goes to every name: the questions every company gets, base rates (how often companies
  really grow 25%+ a year for 5 years, from Mauboussin's *Base Rate Book*, with page numbers), which
  valuation tool fits which kind of business, and macro channels.
- `sectors/semis_ai_infra/` adds chips, memory, networking, neoclouds and labs: the metrics that matter,
  free data sources and which tracker collects each, bear channels, valuation notes.
- `sectors/_template/` is the blank to copy for a new sector (e.g. banks, retail, biotech).

A name's pack is the `sector` column of `watchlist.csv` (blank = core only). Every agent bundle then
carries core + that pack; the packet compares the price with SPY, QQQ and the pack's ETFs; the Collector
fetches those ETFs. `examples/FAKEMART/` is a made-up retailer that runs through the same tools with the
core pack only, to prove nothing is tied to AI. Commands:

```
python3 tools/sector_pack.py list          # packs on disk
python3 tools/sector_pack.py show CBRS     # what CBRS gets
python3 tools/sector_pack.py check         # a pack you wrote is well formed (base rates need a source)
```

## 14. Free alternative data (trackers)

`tools/trackers.py` collects free data into `data/trackers/<tracker>.csv` (date,series,value,unit,tickers,source)
and keeps what each source sent in `data/trackers/raw/<tracker>/<date>.json` as evidence. Set up once:
`cp templates/trackers.json trackers.json`, then replace the EXAMPLE entries with what you want to follow.
The `tickers` field links a series to your names.

| Tracker | What | Source | Key? |
|---|---|---|---|
| `wikipedia` | daily page views per article (attention) | Wikimedia pageviews API | none |
| `google_trends` | search interest | your CSV download from trends.google.com (`import-trends FILE`) | none |
| `jobs` | open postings, total and by title keyword | Greenhouse, Lever, Ashby public job boards | none |
| `huggingface` | 30-day downloads of open models by lab and model | Hugging Face public API | none |
| `openrouter_prices` | $ per million tokens by model; median per lab | OpenRouter public model list | none |
| `openrouter_usage` | daily tokens of the top 50 models; each lab's share | OpenRouter data API (CC BY 4.0) | free account key |
| `gpu_prices` | median and cheapest $ per GPU-hour, number of offers | Vast.ai marketplace | free account key |
| `polymarket` | probability on chosen markets | Polymarket public API | none |
| `kalshi` | probability on chosen markets | Kalshi public market data | none |
| `form_d` | private raises: amount offered and sold, dated the filing day | SEC EDGAR | none (uses your sec_user_agent) |
| `add` | any number by hand (TSMC monthly sales, Korea chip exports, a GPU price index page) | anywhere free; `--source` required | n/a |
| `add-mark` | a private company valuation (round, secondary, tender, fund mark...) | anywhere free; `--source` required | n/a |

Checked 2026-12-05: Google has no free Trends API (its official API is a closed alpha and pytrends was
archived in 2025), so Trends is a manual download. OpenRouter's usage data needs a key but no credit, and
asks you to cite "Source: OpenRouter (openrouter.ai/rankings), as of <date>" and not to re-serve it as an
API. Vast.ai needs a free key to search offers. Polymarket, Kalshi, Wikipedia, Hugging Face, the job
boards and EDGAR need no key.

```
python3 tools/trackers.py run                    # everything in trackers.json (one failure never stops the rest)
python3 tools/trackers.py run --only polymarket  # one tracker
python3 tools/trackers.py import-trends ~/Downloads/multiTimeline.csv --tickers CBRS
python3 tools/trackers.py add --series "tsmc:monthly_revenue_twd_bn" --value 300 --unit twd_bn --source https://...
python3 tools/trackers.py add-mark --company "SomeLab" --type secondary --valuation-bn 150 --source https://...
python3 tools/trackers.py digest --save          # big moves, by ticker, stale series, private marks
```

Keys: `export OPENROUTER_API_KEY=...` and `export VAST_API_KEY=...` in Terminal (never in a file).

**How the rest of the pod uses it.** The Monitor can check a rule on any series: write the metric as
`tracker:<series>` (e.g. `| kill | tracker:pm:some-market | < | 0.3 | 2027-03-31 |`). The screener digest
lists big moves for screened names. A0, A1 and A9 get the latest digest and the private marks in their
bundles, and may cite them with `[tracker: SERIES DATE]` or `[mark: COMPANY DATE]` (the output checker
looks the number up). The private-marks report flags marks older than 180 days and a gap of 25%+ between
the latest secondary or fund mark and the latest priced round.

**Not yet tried live.** The build machine can't reach these sites, so every tracker is tested on FAKE
replies shaped like the real ones (field names checked against the live APIs or their docs). Watch the
first `run` on your Mac: if a tracker says FAILED, the reason is printed and the raw reply is saved.
GPU names must match Vast's own spelling (check the first raw file).

## 15. Your bottleneck map

`desk/bottleneck_map.md` is yours to build. It holds only suggested headings (rename or delete them).
Agents never edit it. The pod reads it in three places: the screener marks every screened ticker you
mention (and under which heading), A0, A1 and A9 get it in their bundles (A1 starts its loser hunt
from it), and your worldview beliefs can point at a heading. Write tickers in CAPITALS so the screener
can spot them.

## 16. Dashboard (read-only)

`python3 tools/dashboard.py` writes `dashboard/index.html`: one page with tabs like the mockup. Open it in
your browser (`open dashboard/index.html`). Nothing is sent anywhere and the page has no buttons, forms or
order controls (a test checks this). `daily.sh` rebuilds it at the end of every run.

| Tab | What it shows | From |
|---|---|---|
| Idea board | every name by status, your one-line call, confidence, alert count; tiles for open calls, alerts, memos failing the Checker, Brier score, next catalyst | rules sheets, thesis.md, call log, Monitor |
| Name pages | price chart with entry, review, exit and target lines; rules with the latest value; Gatekeeper; latest numbers; earnings cards; your thesis | names/TICKER/, data/prices/ |
| Bear panels | each persona's argument, probability and test; whether you have rebutted it | agents/bear_panel.md |
| Monitor | today's alerts, data gaps, past alert files | tools/monitor.py |
| Calls | Brier score, calibration chart, by direction and style, every call | calls/call_log.csv |
| Positions | the read-only Alpaca copy next to each rules sheet, with review and exit prices | data/positions/ |
| Desk | next 60 days of catalysts, latest A1 radar, A0 sparring log, tracker digest | desk/, data/trackers/ |
| Skill evals | the latest skill eval summary | evals/results/ |

`--as-of 2027-01-15` shows what it would have shown that day. `python3 tools/dashboard.py --demo` builds
`dashboard/demo.html` from the FAKE examples only, so you can see every screen filled in.

## 17. Alpaca positions (read-only)

`python3 tools/positions.py import` reads your **paper** account (`--live` for the live one) and saves
`data/positions/<today>.csv`: ticker, side, quantity, average entry price, last price, % of the book. It
sends exactly two GET requests (`/v2/account`, `/v2/positions`) and nothing else; a test proves there is no
other request and no order code. Keys come from the same environment variables as the Collector. This file
is your own account data: keep it private.

`python3 tools/positions.py show` (and the Monitor, every day) then flags:
- **NO RULES SHEET**: you hold it, but no rules sheet with status Long/Short watches it (your NVDA lesson)
- **OVER SIZE**: above the sheet's max size (house rule 9: 10% of the book)
- **ENTRY CHECK**: Alpaca's average cost is 2%+ away from the sheet's entry, which usually means you added.
  The sheet's entry stays the reference for the loser lines; fill in Last add date / Last add price.
- **STATUS CHECK**: the sheet says Long but Alpaca shows short, or the other way round.
If a sheet has no Entry price, the Monitor uses Alpaca's average cost for the -10% review / -20% exit lines
and says so in the data gaps. It also uses the imported price when it is newer than `data/prices/`.
`daily.sh` imports automatically when your Alpaca keys are set.

## 18. Skill evals (regression tests for the agents)

When you change a SKILL.md, you want proof it didn't break what used to work. `evals/cases/` holds saved
cases on the FAKE examples (A2 and A6 on FAKECO and FAKEMART, A7 on FAKECO), each with fixed checks:
the output checker must PASS, five personas, rebuttals left blank for you, no words copied from your first
read, no AI words leaking into the retailer, and so on. Each check says why it exists.

```
python3 tools/skill_eval.py list                      # the cases
python3 tools/skill_eval.py grade-all --golden        # the known-good outputs still pass (quick sanity check)
python3 tools/skill_eval.py prepare a6_fakeco         # sandbox pod + run.sh
bash evals/runs/<date>/a6_fakeco/run.sh               # Claude Code runs the skill (Pro login), then grades it
python3 tools/skill_eval.py grade-all --save          # summary in evals/results/<date>.md (shows on the dashboard)
```

`run.sh` uses `claude -p "/a6-bear-panel FAKECO" --permission-mode acceptEdits --allowedTools "Bash(python3 tools/*)"`.
Claude Code's docs (checked 2026-12-05) say user-invoked skills work in `-p` mode; this hasn't been tried on
your Mac yet. Interactive skills (A0, A7 and the other Socratic ones) can't run headless: play them in the
sandbox yourself, then `grade`. Each saved grade is compared with the last one: **REGRESSION** = passed
before, fails now; **FIXED** = the other way; it also notes when the SKILL.md changed in between.

**Mistakes loop.** When a real run goes wrong, add the line to the skill's "Mistakes we've made" section and
turn it into a check so it is tested forever after:
`python3 tools/skill_eval.py mistake a6_fakeco --type not_contains --pattern "(?i)as you noted" --why "2026-12-10: a persona quoted my notes"`.
Check types: `agent_check`, `contains`, `not_contains`, `count`, `no_copy_from`, `max_words`.

## 19. Substack exhibits

`python3 tools/exhibits.py names/CBRS` lays out a post draft in `names/CBRS/substack/<date>/`, exhibit first:
a price exhibit against SPY, QQQ and the sector pack's ETFs (indexed to 100), one exhibit per reported metric
in `metrics.csv` (bar chart plus table, each with its source line), then the memo sections you pick, copied
word for word. `[src: ...]` tags become numbered source notes; `[mine]`, `[calc]` and `[skip]` are dropped.
It writes no sentences of its own: every takeaway, the title, the bridge and the disclaimer are
`[placeholders]` for you.

**Licensed data guard (house rule 8).** Any metric or memo line sourced from Bloomberg or Capital IQ (BBG,
CIQ, consensus exports) is left out, and `publish_check.md` lists what was removed and anything that still
mentions a licensed source. Read it before you publish.

Options: `--sections 2,8,12` (memo parts), `--metrics "gross margin,revenue"`, `--as-of DATE`. Charts need
matplotlib (`python3 -m pip install matplotlib`); without it you still get the tables.

### X thread kit

Once a name's variant step is done (agents/variant_note.md), its page has **X thread + chart** (or run
`python3 tools/xthread.py names/CBRS`). It saves `names/CBRS/substack/x/<date>/`: a chart of your estimate
against what the company reported, the price against SPY, QQQ and SMH, a 5-post thread with empty
`[your words]` slots, and a list of numbers you can use, each with a tag that says what kind it is:
`[SEC: 10-Q 2026Q3]` reported, `[Feed: Alpaca 2026-12-05]` a market price, `[Est: your estimate FY2027]` yours.
It writes no sentences. Bloomberg and Capital IQ numbers are left out and listed in publish_check.md.

## 20. Telesto Research: the pod app and the `pod` command

One command starts everything: **`./pod`** in Terminal (inside the pod folder), or double-click **`pod`** or
**`Pod.command`** in Finder. Your browser opens at http://127.0.0.1:8765. The app only runs on your Mac
(127.0.0.1 means "this computer"); close the Terminal window to stop it. It needs nothing beyond Python 3.9+.

It wears the Telesto Research look (the rings mark, the navy-to-red gradient, a serif wordmark; your logo
files are in `assets/brand/`). Every screen is **live**: when any pod file changes (you save a note, an agent
finishes, `daily.sh` runs) the page updates by itself within a few seconds.

| Tab | What it's for |
|---|---|
| **Today** (opens first) | Your daily start: alerts to look at (each with Acknowledge and Snooze 7d), every step waiting on you (pencil buttons open the right file in the side panel), how many agent runs can go now with one "Run all ready" button, catalysts in the next 14 days and the weekly review |
| **Names** | The board: one card per name by status, with progress through steps 1 to 8 and a badge per agent (Locked with the reason on hover, Ready, Queued, Running, Done, Fix), "Run N ready" per card and "Run all ready across the desk". Below it, one page per name (chips to switch): your files, what's new since you last looked (new filings as one line, e.g. "3x SEC 8K, 1x Form 4"), agent badges, the 12 steps (folded), the bear panel, a drop zone for that name's files, and your decision journal. "Start a new name" sits under the board |
| **Book** | Portfolio (value, return vs SPY/QQQ, positions with loser lines, book shape), every Monitor alert with Acknowledge / Snooze 7d, data gaps (folded), your track record (accuracy score, calibration), and the optional calibration drill (folded) |
| **Desk** | Run A1, talk to A0 (and its monthly review), recent conversations, your worldview and bottleneck map, the calendar, weekly review, radar, sparring log, tracker digest, X accounts |
| **Workshop** | The machinery: the queue, the run in progress with a live log, Add data (drag files in; the Filer labels them and stores them in `names/TICKER/raw/<today>/`; raw_guard locks them), the Tokens table (what each agent used this week, and runs skipped because nothing changed), every past run with its output check and token numbers, skill evals |

**Acknowledge and snooze** (`tools/alert_acks.py`). Acknowledge hides an alert while it keeps firing; if it
stops firing and later fires again, it comes back. Snooze 7d hides it for a week. Undo brings it back at once.
This only changes what the app shows: the Monitor still checks every rule and logs every alert in alerts/.

**Facts before your first read.** The A2 fact builder may run as soon as raw/ has files (Gatekeeper step
`facts`): it writes only quoted, sourced facts and never sees notes/. Every agent that forms a view waits for
your dated first read.

**The queue.** Every run goes through one queue, one at a time. "Run all ready" (per name, or for every name
on Today and Names) works like `./pod run TICKER --yes`: it walks the 12 steps and runs each agent that may
start (A2 as soon as raw/ has files, A4 and A9 after your first read, then A3, A5, then A6 once your thesis
exists). It stops when only your steps are left, or at any output that fails its check. At most 6 agents per name per go. On a Mac you get a notification when each job
finishes, so you can work elsewhere. "Clear the queue" drops waiting jobs (a run already going finishes).

**Write your files in the app** (`tools/editor.py`). A pencil button opens a file in a side panel: type, then
Save (or Cmd+S). It saves exactly what you typed and nothing else. On a first read or thesis, the
`Date: YYYY-MM-DD` placeholder becomes today's date the first time you save real words, and a date that is
already set never moves (house rule 7). The version you replaced is backed up in `runs/edits/<date>/`. If the
file changed since you opened it (say, in your own editor), it refuses and offers Reload, so nothing is lost.
After saving it shows rules too vague to monitor, any coach words copied into your memo, and which agents may
start now. "Open in my editor" is still there if you prefer TextEdit or VS Code. The journal keeps its own
append-only form. Agents still can never write these files: only you, typing.

**Talk to A0 and A7 in the app** (`tools/agent_chat.py`). "Talk" opens a conversation in the side panel. Each
message is one Claude Code turn with your Pro login (`claude -p ... --resume <session>`), so the agent
remembers the conversation, and every turn gets the same guards as a run: the Gatekeeper first, the same deny
rules, your files put back if touched, raw/ watched, the reply scanned for trade talk, the agent's log checked.
Conversations are saved in `runs/chats/` (private). A7 can start in "before" (questions) or "after" (grades)
mode; A0 has a monthly review button.
"Start a new name" runs `new_name.py` (templates only) and adds the company name to watchlist.csv so the Filer
recognises its files.

**How an agent run works** (`tools/agent_runner.py`, used by both the app and the command line):
1. `agent_inputs.py` asks the Gatekeeper and builds the agent's input bundle. BLOCKED = Claude is never started.
2. Claude Code runs headless with your normal Pro login: `claude -p "/a2-fact-builder CBRS"`, allowed to run
   only `python3 tools/*`, and **refused** (Claude Code permission rules) any edit of your files and any read of
   files that agent must not see. Example: the bear panel can't read notes/, estimates.csv, memo.md or the
   variant note; every agent is refused edits to notes/, thesis.md, estimates.csv, memo.md, rules_sheet.md,
   raw/, desk/worldview.md, desk/bottleneck_map.md and the call log.
3. Belt and braces: your files are fingerprinted before the run. If anything changed them anyway, they are put
   back exactly, the agent's version goes to `runs/<id>/quarantine/`, and the run is flagged in red.
4. `check_agent_output.py` checks the output; the result is saved in `runs/<id>/run.json` with the log.

Each run uses your Claude Pro weekly limit, the same as typing the skill in Claude Code yourself.
`runs/` holds your research history: keep it private like the rest of the pod.

**The `pod` command:**

```
./pod                     # the app (same as ./pod app)
./pod app                 # the app
./pod run CBRS            # walk the 12 steps: runs what may run (asks first), stops at each step that is yours
./pod run CBRS --yes      # same, without asking before each agent
./pod status CBRS         # where CBRS stands
./pod agent A6 CBRS       # one agent: gate, run, guard, check
./pod file                # file inbox/ into raw/
./pod daily               # bash daily.sh
```

`./pod run` stops with **STOP: this step is yours** at your first read, raw files, estimates, thesis, rebuttals,
memo, a failing Checker, the rules sheet and your call; fix that, then run it again. It never writes your words,
and step 8 is always you: anything you do in the market, you do yourself in Alpaca.

Things to check on your Mac the first time: `claude` is on PATH and signed in with Pro; `claude -p
"/a2-fact-builder FAKECO"` style skill runs work in your Claude Code version (the docs say user skills work
in `-p`); the "Open in Terminal" buttons may ask once for permission to control Terminal (System Settings >
Privacy & Security > Automation).


### Forms, quick jump and the optional Mac app (2026-12-07)

**Forms that save into your own files.** On each company page: *Edit my estimates* (a table that writes
estimates.csv), *Edit rules & status* (dropdowns for type and comparison, so every rule has a metric,
comparison, value and deadline; your risk line is kept), *Write rebuttal* on each bear card, an
*Interactive Reverse DCF* in Valuation (what growth today's price assumes; *Save assumptions* keeps your
inputs in reverse_dcf.json), *New earnings card* (earnings_cards/QUARTER.md) and *Log call / Close call*
(calls/call_log.csv; closing scores the call and records "good process or lucky" plus a one-line lesson in
the notes). Every form saves exactly what you typed, keeps a backup in runs/edits/, and agents can't touch
these files.

**Moving around.** Press Cmd+K (or the "Jump" button) and type a company, tab or action. Number keys 1 to 7
switch tabs. The page refreshes only the parts that changed, keeps your scroll position, and waits while
you're typing or have a panel open ("updated · sync" at the bottom left shows a refresh is waiting).

**Optional: Telesto Research as a Mac app.** `python3 tools/build_mac_app.py` builds `Telesto Research.app`
in the pod folder (needs Apple's free Command Line Tools: `xcode-select --install`). It opens the same app
in its own window, starts the server for you and stops it when you quit. Nothing else changes, and you
never need it: `./pod` does the same in your browser.

### Saving tokens

An agent only re-runs when something it reads has changed: a new filing, an edited thesis, a new fact
base, a changed sector pack or skill. Otherwise the app says "nothing new since ..." and offers "Run
anyway" (Terminal: `./pod agent A4 CBRS --force`). The Tokens table on Workshop shows what each agent
used over the last 7 days (`python3 tools/usage.py --days 30` for longer). Input bundles are pre-parsed in
Python (padding and page furniture dropped, duplicate filings once), and the bear panel writes its five
bears in one pass. Every agent stays on Opus 5.5.

The fact builder reads only the newest filings that matter (no insider forms, no old copies) and, on a
rerun, only what is new. App runs are capped (A2: 30 turns, others 25) and agents never stop mid-run to ask.
A4 needs two call transcripts; with fewer, the pod writes a short "not enough history" note instead.
A4 reads the newest calls and press releases first, with a size cap; A5, A6 and A9 get the last two years
of macro and alternative-data tables. Agents get the short `tools/agent_rules.md` instead of this
project's CLAUDE.md, no sub-agents, and web search only for A9. Chat replies are capped at 12 steps; long
conversations get a hint to start a new one.

### How the app explains itself

Every tab and every part of a page starts with one plain line: what it is for and what to do with it.
Each name page opens with a **Next step** box (which of the 12 steps you're on, what it is for, and the one
thing to do now), then How it's doing (price, loss lines, rules), Research (agents, the 12 steps, the bear
panel), The numbers, Add files and the Decision journal. Hover an agent badge for what that agent does,
or open "What each agent does" on Names; hover an alert label for what it means.

## 21. Judgement tools (built into Today and each name page, no new tabs)

Everything here is information only. None of it says what to buy, sell or size.

| What | Where you see it | Where it lives | Tool |
|---|---|---|---|
| Book risk: gross/net, themes, beta to SPY, pairs that move together | Today (only when you hold something) | Alpaca copy in data/positions/, else rules sheets with Long/Short and a size | tools/book_risk.py |
| Calibration drill (optional practice, folded): 3 past events a day, you give a %, it scores how honest your % are | Book, under your track record | answers in desk/drills.csv; questions from data/prices (60+ days old) and data/drills/bank.csv | tools/drills.py (`fetch` adds resolved Polymarket questions) |
| Weekly review | Today | desk/weekly/DATE.md, built Sundays by daily.sh or the button | tools/review.py weekly |
| Thesis drift: thesis older than the latest print | Today "Needs you" and the name page | add `Last reviewed: YYYY-MM-DD` to thesis.md once you've re-read it | tools/review.py drift |
| What changed since you last looked | top of each name page | data/app_state.json (a visit = 30+ minutes after the last) | tools/review.py |
| Stale data faded with its age | name page | metrics older than 120 days, prices older than 7 days | dashboard.py |
| Your numbers vs the Street, widest gap, who was closer after the print | name page | estimates.csv vs consensus.csv (metric,period,value) or a BBG EE / CIQ estimates export in raw/ | tools/variant_table.py |
| Base-rate check on your revenue path | name page, under the table above | sectors/core/pack.json base_rates (Base Rate Book, Mauboussin & Callahan 2016) | tools/base_rates.py |
| Earnings-day playbook: implied move, kill trigger, your plan if it beats/misses; scored after the print | earnings card | rows in names/T/earnings_cards/*.md (see templates/earnings_card.md); implied move you type in | tools/earnings.py |
| Decision journal + 3-reason pre-mortem | name page form; step 8 waits for it once a call is logged | names/T/notes/journal.md (append-only, your words); the A8 post-mortem reads it | tools/journal.py |

What to tune (all at the top of each tool): THEME_MAX 30% and CORR_HIGH 0.8 (book_risk.py); PER_DAY 3 drills
(drills.py); STALE_METRIC_DAYS 120 and STALE_PRICE_DAYS 7 (dashboard.py). Base rates cover sales growth only so far;
margin base rates are not in yet.

## 22. Alpaca: prices, positions and implied moves (read-only)

Alpaca is the pod's one source for market data. Link it once:

```
./pod setup alpaca
```

It asks for your API key ID, the secret (hidden while you type) and which account the positions copy should read
(paper or live). The keys go in `.env` in the pod folder, readable only by you. Git ignores that file, the app
never opens it, and agents are blocked from reading it.

**Where to get the keys:** log in at alpaca.markets. For paper, open the Paper Trading dashboard; for live, open
the live dashboard. On the right there's an "API Keys" box: press Generate (or Regenerate). The secret is shown
once, so paste it straight into `./pod setup alpaca`. Either kind of key reads market data. The pod only ever
reads: prices, quotes, option prices and your positions. There is no order code anywhere (tests check this).

**What it pulls** (`./pod refresh`, and the app does it when it opens and every 15 minutes; daily.sh too):
- daily closes for every watchlist name, everything you hold, SPY and QQQ -> `data/prices/`
- the latest price -> today's row in those files, so the Monitor's loser lines, charts and book risk use today's price
- your positions -> `data/positions/`
- for prints in the next 21 days: the options-implied move (at-the-money straddle on the first expiry after the
  print, as a % of the share price) -> `data/options/implied_moves.csv`. Your earnings card uses it when you
  haven't typed your own; yours always wins.

**What the free plan can't do:**
- Real-time stock prices come only from the IEX exchange (a small slice of US volume), so an intraday price can
  lag a little. Daily closes come from the full consolidated feed except the latest 15 minutes.
- Options use the free "indicative" feed (delayed, adjusted quotes), so the implied move is a rough guide.
- 200 requests a minute (a refresh uses a handful).
- No filings, transcripts, estimates or fundamentals. Those still come from SEC (`collector.py sec`) and your
  Bloomberg / Capital IQ exports.

The Today page shows when prices were last pulled, with a Refresh now button.

## 23. Edge sources: fuller SEC filings, the guidance ledger, the short-side panel

All free, all mechanical (no AI), all information only. `daily.sh` runs them.

**SEC collector, fuller.** `collector.py sec` now also brings in Form 144 (an insider's notice of a planned
sale, filed *before* the sale), S-8, prospectuses (424B), late-filing notices (NT 10-Q / NT 10-K), proxies and
amendments. It matches the SEC's newer spelling "SCHEDULE 13G" (the old list asked for "SC 13G" and missed them).
For every 8-K and 6-K it also saves the press-release exhibits (EX-99.x): the 8-K itself is only a cover
page, and the numbers and guidance live in the exhibit. Form 4 and 144 come as the SEC's raw XML. An older
`pod_config.json` list can't switch these off: the built-in list is always added.
`collector.py xbrl` saves each name's SEC XBRL "company facts" (every number tagged in its 10-Q/10-K) into
`data/sec/xbrl/TICKER/DATE.json`, only when it changed. Foreign filers on 6-K/20-F (e.g. NBIS) have little there.

**Guidance ledger (for A4).** `python3 tools/guidance.py names/CBRS` writes into `names/CBRS/packet/`:
`actuals_xbrl.csv` (reported quarters, dated the day filed; Q4 = full year minus Q1-Q3), `guidance_found.csv`
(every guidance line in the press releases, word for word, with the range, period, metric and GAAP/adjusted
basis read from it), `guidance_draft.csv` (the same in guidance.csv format, GAAP actuals filled in) and
`guidance_check.md`. Copy the rows you accept into `guidance.csv`; it now takes three more columns
`basis,quote,actual_source`. The check is cite-or-drop: every row's quote must be word for word in the raw file
it names, low/high must appear in the quote, and a GAAP actual must match the SEC's number. Adjusted guidance
("non-GAAP", "core") stays pending until the next release, because XBRL only has GAAP numbers. Two guesses it
says it makes: a period without "fiscal" is read as that calendar year, and a line counts as guidance when it
sits under an Outlook/Guidance heading or uses words like "expects".

**Short-side panel.** `collector.py short` (or `short_panel.py fetch`) downloads FINRA short interest (twice a
month, ~7 business days after settlement) and SEC fails-to-deliver (twice a month) into `data/short/`, and
works out a rough implied borrow cost from Alpaca option prices (put-call parity; includes any dividend yield).
Each number becomes a row in `data/trackers/short.csv`, dated the day it arrived, so rules can use it
(`| review | tracker:short:CBRS:days_to_cover | > | 5 | 2027-03-31 |`) and agents can cite it.
`python3 tools/short_panel.py all --save` writes `names/*/packet/short_panel.md`: positioning, Form 4 sales
and Form 144 planned sales (with 10b5-1 plan dates), lock-up dates from `desk/calendar.csv` and lock-up
sentences from the prospectus, and filing red flags (late filings, 8-K Item 4.01 auditor change, 4.02
restatement). The bear panel (A6) reads it; `packet.py` builds both.

**First time:** `./pod setup sec` (your name and email for the SEC, once), then
`python3 tools/collector.py sec --days 800 --forms 8-K,6-K,10-Q,10-K,20-F` (about 8 quarters of results and
press releases), `./pod file`, then `bash daily.sh`. After that, daily.sh keeps it up to date.

Not yet tried live (the build machine can't reach SEC or FINRA). Watch the first run on your Mac: the FINRA
file layout and the Form 144 XML tags are read leniently, and anything unreadable is said out loud, not guessed.

## 24. Supply chain: your map, read-throughs and the map coach

The idea: when one company in the stack reports, every name you've linked to it should hear about it the same
day, with the numbers and their sources. You draw the links; the pod carries the facts along them; you (and A9,
after your first read) judge what they mean. A coach asks the questions that make the map better. Nothing
fills the map in for you.

**Your map: `desk/supply_chain_map.md`.** Open it from Desk (✎). The first time, it starts with five layer
headings and an empty block for each of your names (headings only). Per company you write `Suppliers:`,
`Customers:`, `Peers:`, `Shared bottlenecks:`, `Unit-economics hooks:` and, if you like, `Why:`. Tickers in
CAPITALS; a Taiwanese company is `TW:<code>` (e.g. `TW:2382`), so its monthly revenue reaches the names you link
it to. A link written on one side counts for both. Agents never edit it (the runner puts it back if touched), and
the app warns you on save if 10 words in a row from a map coach log ended up in it.
`python3 tools/supply_map.py show | links NVDA | check` reads it back; `check` lists the gaps (names not on the
map, links written on one side only, bottlenecks only one company depends on, empty layers) and never edits.

**Read-throughs (facts only, no AI).** `python3 tools/read_throughs.py build` (daily.sh, every save of the map,
every file you drop in, and before A0, A1, A9 and A10 start) looks at each company on your map that has a
`names/` folder or a `TW:` code. When it gets new raw files (a 10-Q, an 8-K, a transcript) or prints Taiwan
monthly revenue, every name you linked to it gets an entry in `names/<T>/agents/read_throughs.md`: the date,
the link ("NVDA is a supplier of NBIS"), the file types, and the numbers: that company's metrics.csv rows for the
day (with the previous value), its fact base rows from those files (A2's quotes), or the revenue, year-on-year and
month-on-month change from TWSE. Every number keeps its tag (`[src: NVDA:2026-11-20/file]` or
`[tracker: twrev:2382:yoy_pct DATE]`), and the Checker can verify a `[src: OTHER:...]` tag against the other
name's raw/ files. Bloomberg and Capital IQ numbers are never copied. A company with no names/ folder can't
reach you: add it as a Radar name if you want its filings. `./pod readthroughs NBIS` rebuilds and shows one.

**Judging them (A9, after your first read).** A9 link hunter now reads the read-through log and your map. For
each new entry it writes a `## Read-through N: SOURCE -> TICKER` section in links.md: Signal (the logged fact,
tag included, checked), Mechanism, Direction, Horizon (where it would show up in the next 1 to 3 months),
Assumption tested (a line of your thesis or a consensus belief, as a question), Strength, Status and a Test.
Hypotheses for you to weigh; the call stays yours. A9 only re-runs when something it reads changed.

**In the app.** Today has *Supply-chain signals*: the 5 newest read-throughs reaching names you hold or follow.
A name page shows a banner when a linked company filed or printed since you last looked. The X thread kit now
lists the newest read-through numbers, re-tagged [SEC] / [Call] / [Tracker]; its post slots stay empty.

**A10 map coach (a conversation).** Desk: *Talk to A10 Map coach* (your map), *Coach my worldview* or *Walk the
newest read-throughs*. Like a senior PM with an analyst, it asks one question at a time: a gap from the list,
two names that share a bottleneck ("who gets served first?"), a read-through that sits badly with a thesis
("which one is wrong, and which number would tell you?"), where a dollar of spend ends up, who loses, what
would loosen the constraint and when, and which number would make you redraw a link. Say `fact: ...` and it
looks it up and gives the fact with a link. It never gives you the answer, never drafts a line for your map or
worldview, doesn't log your answers, and keeps a log of its questions in `desk/map_coach/`. Same guards as A0
and A7: your files are put back if touched, every reply is scanned for trade talk, and the log is checked
(`check_agent_output.py A10`).

**State of the stack packet.** Desk (pick a layer, *Build packet*) or `./pod primer --layer 2`: one file in
`desk/primers/` with that layer's companies and your links, where their customers and suppliers sit, the latest
sourced numbers and your estimates ([mine]), your tracker hooks with 30/90-day change, the last 90 days of
read-throughs, and three empty slots (dollar-flow map, unit-economics comparison, 90-day bottleneck matrix)
for your own write-up. Licensed data is left out and listed.
