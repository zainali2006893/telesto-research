# Quick start: your first hand run on CBRS

This walks you through one full pass on Cerebras (CBRS), start to finish, in plain steps. You do the
thinking; the tools only fetch, file, check and alert. Nothing here ever places or suggests a trade.

Time: roughly a weekend for the first pass. Every step says what to type (in Terminal, inside the pod
folder) and what "done" looks like. If a command prints **BLOCKED**, it tells you which step comes first.

---

## Step 0. One-time setup (15 minutes)

1. Open Terminal and go to the pod folder: `cd path/to/pod`
2. Install the three free extras and check everything works:
   ```
   python3 -m pip install -r requirements.txt
   python3 -m pytest -q
   ```
   Done when the last line says `passed` with no failures.
3. Copy the two settings files and fill them in:
   ```
   cp templates/pod_config.json pod_config.json      # put your name and email in sec_user_agent
   cp templates/trackers.json trackers.json          # the free data you want to follow (examples inside)
   ```
4. (Optional, free) keys for prices and two trackers. Type these in Terminal, never into a file:
   ```
   export ALPACA_API_KEY_ID=...        ALPACA_API_SECRET_KEY=...   # prices (data only)
   export OPENROUTER_API_KEY=...       # token share by lab (free account at openrouter.ai)
   export VAST_API_KEY=...             # GPU rental prices (free account at vast.ai)
   ```
5. Install the agent skills so Claude Code can find them: `mkdir -p .claude && ln -s ../skills .claude/skills`

**Shortcut:** once set up, `./pod app` shows all of this in one live page, and `./pod run CBRS` walks the
steps below for you, stopping at every step that is yours. The steps still describe what happens.

## Step 1. Make the CBRS folder (1 minute)

```
python3 tools/new_name.py CBRS --sector semis_ai_infra
```
This makes `names/CBRS/`, adds CBRS to `watchlist.csv` with its sector, and fills `kpi_terms.txt` with the
semis/AI-infra terms. Open `watchlist.csv` and add the company name and aliases (e.g. `Cerebras Systems;Cerebras`)
so the Filer can recognise CBRS files.

## Step 2. YOUR first read, before anything else (1 to 2 hours)

Open `names/CBRS/notes/first_read.md`, put today's date on the `Date started:` line, and write the four
sections in your own words: what you think is going on, what the market thinks, what would make you wrong,
questions to answer. No agent can start on CBRS until this is dated and filled in (house rule 1).

Check: `python3 tools/gatekeeper.py status names/CBRS` shows `fact_base` as allowed.

## Step 3. Gather the raw files (30 minutes)

1. Fetch SEC filings automatically: `python3 tools/collector.py sec --days 400` (they land in `inbox/`).
2. Export from Bloomberg / Capital IQ by hand and drop into `inbox/`: consensus estimates (BBG EE),
   the last 2 or more call transcripts, holders and short interest. Put `CBRS` and the type in each file
   name (e.g. `CBRS BBG EE.xlsx`, `CBRS transcript Q3 2026.pdf`).
3. File and lock them: `python3 tools/filer.py`. Anything it can't place stays in `inbox/` with the reason.

Done when `names/CBRS/raw/<today>/` holds the 10-K, the latest 10-Qs, transcripts and consensus.
(Bloomberg and Capital IQ data stay private: never post them, house rule 8.)

## Step 4. Turn on the free data (20 minutes)

Edit `trackers.json` for CBRS. Ideas (all free): the Wikipedia article `Cerebras_Systems`; job boards of
CBRS and its rivals or customers; OpenRouter prices for models served on Cerebras vs on GPUs; GPU rental
prices (the thing fast inference competes with); a Polymarket or Kalshi market on a dated event that
matters to the thesis; Form D or funding marks for private rivals. Add `"tickers": ["CBRS"]` to each.

```
python3 tools/trackers.py run
python3 tools/trackers.py digest --save
```
Done when `data/trackers/digest_<today>.md` lists your series. This is the first live run of the trackers:
if one says FAILED, the reason is printed (often a missing free key or a misspelt board or slug).

## Step 5. The packet: everything on one page (1 minute)

```
python3 tools/packet.py names/CBRS
```
Read `names/CBRS/packet/packet.md`: price vs SPY, QQQ and SMH, reported numbers, call shape, KPI terms
that appeared or vanished, what changed in the risk factors. First real transcript? Check the speaker
list looks right; if not, tell Claude the format so a rule can be added.

## Step 6. Facts, credibility and links (agents A2, A4, A9)

In Claude Code, opened in the pod folder:
```
/a2-fact-builder CBRS        # every fact with its exact quote and file
/a4-credibility-analyst CBRS # does management hit its own guidance?
/a9-link-hunter CBRS         # early signals from other markets and the free data
```
Each one asks the Gatekeeper first, reads only its bundle (which includes the sector pack), and must
pass `check_agent_output.py` before it says done.

## Step 7. YOUR numbers and YOUR thesis (2 to 4 hours)

1. `names/CBRS/estimates.csv`: your own numbers for the next two years (metric,period,value,reasoning).
   No agent ever fills this in.
2. `names/CBRS/thesis.md`: the call in one sentence, a causal chain of 3 to 5 links, the catalyst and date.

## Step 8. Variant, expression, bear panel (agents A3, A5, A6)

```
/a3-variant-analyst CBRS     # your numbers vs the Street, the drivers, what the price assumes
/a5-expression-analyst CBRS  # directional or pair, and which other leg
/clear                       # fresh session: the bear panel must not see your notes
/a6-bear-panel CBRS          # five bears attack your thesis
```
Then write YOUR rebuttal (5+ words) under every bear point in `names/CBRS/agents/bear_panel.md`. A point
you can't rebut becomes a kill rule or ends the idea.

## Step 9. Write the memo, then coach and check it

1. `/a7-synthesis-coach CBRS` asks questions before you draft (it never writes your words).
2. Write `names/CBRS/memo.md` (12 parts, tag every number: `[src: file]`, `[mine]`, `[calc]`, `[skip]`).
3. `python3 tools/check_memo.py names/CBRS/memo.md --save` must print PASS.
4. Run `/a7-synthesis-coach CBRS` again for grades on the draft.

## Step 10. Rules sheet and the call log

1. Fill `names/CBRS/rules_sheet.md`: status (Watch/Long/Short/Avoid), entry, target, and rules as
   metric | comparison | value | deadline. A rule can use free data: metric `tracker:<series>`.
2. `python3 tools/rules_sheet.py names/CBRS/rules_sheet.md` flags any rule too vague to check.
3. `python3 tools/gatekeeper.py can log_call names/CBRS` must say allowed. Then add your row to
   `calls/call_log.csv` with your confidence %.

You place any trade yourself in Alpaca. From now on `bash daily.sh` fetches, files, collects the free
data and runs the Monitor every day; alerts land in `alerts/<date>.md`.

## Step 11. Afterwards: fix the skills

Each skill ends with an empty "Mistakes we've made" section. After this run, add one line per thing
that went wrong (date, what happened, the rule that now prevents it), or tell Claude and it will draft
the v1 skills from your notes.

---

**Your bottleneck map.** Any time, write `desk/bottleneck_map.md` in your own words (headings only for
now). Once it mentions tickers in CAPITALS, the weekly screen marks them and A0, A1 and A9 read it.
