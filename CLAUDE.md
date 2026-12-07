# Bionic L/S pod: house rules

This folder is Zain's research pod. Zain is the PM: he owns the first read, the thesis,
the memo, the trade and the exit. Everything here only researches, checks and alerts.

## House rules (from the base spec; these always win)
1. **Zain's view is his; no first-read gate** (Zain, 2026-12-06: the gate bottlenecked agentic work; for unknown companies he needs AI starter work first). Agents may work on any name, but their output comes back as a DRAFT in the company page's Drafts tray and enters the report (`names/<TICKER>/report/`) only when Zain approves it. "Why we differ" and the idea label are his. A2 never reads notes/ and never adds a view.
2. **Cite or drop.** Every fact carries its exact quote and source. A fact without one is deleted, not softened.
3. **Check against raw.** Numbers are checked against the original files in `raw/`, never a summary.
4. **Agents never write Zain's words.** Notes, thesis, estimates, memo, rules sheet, earnings cards, reverse-DCF inputs, call log, bear-panel rebuttals and worldview are his alone. Never draft memo sentences for him.
5. **Rules are precise.** Every signpost and kill rule is: metric, comparison, value, deadline.
6. **One style per idea.** Each memo says directional or pair, and why.
7. **Point in time.** Everything is dated when it arrives. Reviews use only what was known on that date.
8. **Licensed data stays private.** Bloomberg and Capital IQ data is never shared publicly (not on X, not on Substack, not in a public repo).
9. **Position limits.** Max 10% of the book in one name.
10. **Let winners run, cut losers fast** (proposed defaults, Zain can change them per sheet). Winners: no profit cap and no trailing stop while the thesis holds; drawdown counts from entry, never from the high; once the main catalyst has passed and the idea is working, rewrite the thesis for 12 months (Horizon: trade -> investment). Losers: forced review at -10% from entry, hard exit at -20% or when any kill rule fires, whichever comes first (about 2% of the book at 10% size). A smaller position does not earn a wider stop. No averaging down without a written re-underwrite in `notes/` dated before the add.
11. **Shorts are first-class.** For every theme, ask "who loses to the winners?" and put short candidates on the radar on purpose.
12. **No trading, ever.** The system never places, times, sizes or suggests a trade or order. Zain trades himself in Alpaca. Do not add broker order code, order buttons or "buy/sell now" output.

## Folder rules
- `names/<TICKER>/raw/YYYY-MM-DD/` holds raw inputs, dated the day they arrived. **Never edit, rename or delete anything in raw/.** Corrections come in as a new file on a new date. Run `python tools/raw_guard.py lock names/<TICKER>` after adding files.
- `names/<TICKER>/memo.md` follows the 12-part template in `templates/name_folder/memo.md`, always in that order.
- `names/<TICKER>/rules_sheet.md` holds status (Radar/Watch/Long/Short/Avoid/Closed), entry, target, upgrade/kill triggers and the risk line.
- Agents write only inside `names/<TICKER>/agents/`, using the file names in `templates/name_folder/agents/README.md`.
- `calls/call_log.csv` is the single call log. Agents never write to it. Zain logs and closes calls (by hand or with the app's call logger, `tools/structured_forms.py`); the Scorer writes only the `brier` column.
- `data/prices/TICKER.csv` (date,close) and `names/<TICKER>/metrics.csv` (date,metric,value,source) feed the Monitor. Dates are the day the number became public.
- `examples/` is FAKE sample data for tests and practice. Never mix it with real names.
- `desk/` holds book-wide files: worldview.md, bottleneck_map.md, supply_chain_map.md, calendar.csv, x_log.csv, private_marks.csv (Zain's), sparring/ (A0), radar/ (A1), map_coach/ (A10), primers/. Agents never edit worldview.md, bottleneck_map.md or supply_chain_map.md: the maps are Zain's to build, word for word, and agents only read them.
- `sectors/` holds the sector packs: `core/` (every name) plus one folder per sector (e.g. `semis_ai_infra/`). A name's pack is the `sector` column of watchlist.csv. **Nothing sector-specific goes into skills, templates or tools: it goes into a pack.** Company facts never go into a pack: they live only in `names/<TICKER>/`.
- `data/trackers/` holds free alternative data from `tools/trackers.py` (one CSV per tracker: date,series,value,unit,tickers,source) and the weekly digest. What to track is in `trackers.json`.
- `skills/` holds the agent skills A0 to A14 (v0 drafts; A11 idea pitcher, A12 document helper, A13 limits-to-growth analyst, A14 investor lens: a thesis-debate chat on one company from a Pasquet-style rulebook in `skills/a14-investor-lens/principles.md`, quotes word for word only, never claims to be him). Install once with `mkdir -p .claude && ln -s ../skills .claude/skills`.

## Agent rules (every skill)
- Build the input bundle first: `python3 tools/agent_inputs.py <AGENT> names/<TICKER>`. If it prints BLOCKED, stop and say why.
- Read ONLY the bundle (`agents/inputs/<AGENT>.md`, or `desk/inputs/` for A0/A1). Never open other files in the name folder.
- Before saying done: `python3 tools/check_agent_output.py <AGENT> <output file>` must print PASS.
- Agents tag numbers `[src: file]`, `[calc]`, `[skip]`, `[macro: SERIES YYYY-MM-DD]`, `[tracker: SERIES YYYY-MM-DD]` or `[mark: COMPANY YYYY-MM-DD]`. Only Zain's own numbers carry `[mine]`.
- Every bundle carries the sector pack. It is background for asking questions, never a cited source.
- **Plain English, full reasoning (Zain's most important rule).** Write short, plain sentences; explain any technical term the first time. Show the whole chain of reasoning: every judgement gets `Reasoning:` and at least 3 numbered steps, ending with the weakest link. check_agent_output fails A1, A3, A4, A5, A6, A8 and A9 outputs without it (A2 is facts only).

## Tools (all plain Python, no AI, free and open source, run locally)
- `tools/new_name.py TICKER`: set up a name folder from the templates
- `tools/collector.py sec|xbrl|short|macro|prices|all`: read-only fetch of SEC filings incl. Form 144 and 8-K press-release exhibits (to inbox/), SEC XBRL facts, short data, FRED series, Alpaca market DATA. Never add order endpoints.
- `tools/guidance.py names/TICKER|all`: guidance ledger for A4 (press-release guidance word for word vs SEC XBRL actuals; cite-or-drop check of guidance.csv)
- `tools/short_panel.py fetch|show|all [--save]`: short interest, fails to deliver, implied borrow, insider sales, lock-ups, filing red flags -> packet/short_panel.md and data/trackers/short.csv
- `daily.sh`: Collector, Filer, Monitor in one go
- `tools/filer.py [--dry-run]`: label files in inbox/ and store them in the right dated raw folder (uses watchlist.csv)
- `tools/transcript.py split|compare`: prepared remarks vs Q&A by speaker; KPI terms that appeared or vanished
- `tools/raw_guard.py lock|verify names/TICKER`: fingerprint raw files and prove they were never edited
- `tools/check_memo.py names/TICKER/memo.md --save`: the Checker (must PASS before a memo counts)
- `tools/filing_diff.py OLD NEW [--risk-factors]`: only what changed between two filings
- `tools/reverse_dcf.py ...`: growth the current price already assumes
- `tools/score_calls.py calls/call_log.csv`: Brier score and calibration
- `tools/rules_sheet.py names/TICKER/rules_sheet.md`: read a rules sheet and flag rules too vague to check
- `tools/monitor.py [--as-of DATE] [--save]`: alerts when a rule fires (never trade advice)
- `tools/earnings.py card|guidance`: score a print vs the earnings card; guidance accuracy
- `tools/agent_inputs.py AGENT names/TICKER [--as-of DATE]`: gate check plus the only file an agent may read (`--list` shows all)
- `tools/check_agent_output.py AGENT FILE`: checks an agent's output (cite or drop, structure, no trade talk, no copied words)
- `tools/gatekeeper.py status|can STEP names/TICKER`: which steps may start. **Any agent must run `gatekeeper.py can <step>` first and stop if BLOCKED.**
- `tools/packet.py names/TICKER [--as-of DATE]`: one-stop packet (prices, numbers, calls, risk-factor diff, inventory)
- `tools/screener.py data/screen/<export>.csv --save`: weekly ranks and extremes (not a buy/sell list); also shows which names sit on Zain's bottleneck map and big alternative-data moves
- `tools/sector_pack.py list|show TICKER|check`: which sector briefing a name gets; check a new pack
- `tools/trackers.py run|digest|import-trends|add|add-mark|marks`: free alternative data (Wikipedia views, Google Trends imports, job postings, Hugging Face downloads, OpenRouter prices and token share, GPU rental prices, Polymarket, Kalshi, Form D, private company marks, Taiwan monthly revenue `twrev:<code>` from TWSE for the companies in a sector pack's `tw_revenue` list). Rules can use them as metric `tracker:<series>`.
- `tools/dashboard.py [--as-of DATE] [--demo]`: one read-only HTML page of the whole pod (idea board, name pages, bear panels, Monitor, calls, positions, desk, skill evals). No buttons or forms, ever.
- `./pod refresh` / `tools/market.py refresh`: Alpaca is the market data source (read-only): daily closes (SIP, IEX fallback), latest prices (IEX), positions, and options-implied moves (free indicative feed) for prints in the next 21 days. Every request goes through `market.get_json`, which allows only the read paths in READ_PATHS. The app runs it on open and every 15 minutes; daily.sh runs it too. Alpaca has no filings, transcripts or fundamentals.
- `tools/positions.py import|show`: READ-ONLY copy of Alpaca positions (GET /v2/account, /v2/positions and /v2/account/portfolio/history only) into data/positions/; the Monitor uses it for entry prices, NO RULES SHEET and OVER SIZE alerts. Never add any other endpoint.
- `tools/portfolio.py`: the Portfolio page (account value, time-weighted return vs SPY/QQQ/SMH from data/positions/history.csv, positions with P/L and loser lines, book shape). Information only. For held names Alpaca's average cost is the entry until Zain writes one; it is never written into his rules sheet.
- `tools/scorecard.py`: public track-record page (data/scorecard/DATE.html, PNG with matplotlib): return vs SPY/QQQ/SMH, positions as % of book, P/L %, calls and Brier. No dollar amounts, quantities or costs (it refuses to render one); no BBG/CIQ data.
- `pod_config.json` "legacy_pre_system": tickers opened before the pod (pre-system tag; their first read is a retro write-up; no entry-date gaps). Toggled from Book.
- `tools/xlog.py add|follow|list`: X watch list (desk/x_accounts.csv, tracked in git) and post log (desk/x_log.csv, Zain's words). Manual: nothing reads X.
- `pod_config.json` "held_exception" (default true): names held in Alpaca are left out of Today's Needs you and the NO RULES SHEET alert. Their loss alerts still show on Monitor and Portfolio.
- `tools/skill_eval.py list|prepare|grade|grade-all|mistake`: regression tests for the agent skills on FAKE cases in evals/cases/
- `tools/exhibits.py names/TICKER`: lays out a Substack draft (charts from metrics.csv and prices, Zain's memo text copied verbatim, placeholders for his words); licensed data is left out
- `tools/xthread.py names/TICKER`: X thread kit once agents/variant_note.md exists (app button "X thread + chart"): reported-vs-estimate chart, price vs SPY/QQQ/SMH, 5 EMPTY post slots, numbers tagged [SEC]/[Call]/[Feed]/[Est]. Writes no sentences; licensed data left out.
- `./pod` or `./pod app` (tools/pod_app.py): Telesto Research, the local app on 127.0.0.1 only, live-refreshing; reuses dashboard.py (brand theme lives there); 7 tabs: Morning, Companies (one research report per name: `tools/company_page.py`; sections, Drafts tray, prompt box; agent codes never shown), Book (portfolio, Monitor, calls), Calendar, Ideas, Documents (`tools/documents.py`: desk docs rendered with a prompt bar; A12 document helper writes drafts to desk/doc_drafts/, never into the docs; 'Use it' pastes the draft into Zain's editor and only his Save changes the doc), Workshop (runs, Add data, skill evals). `tools/drafts.py`: agent files in agents/ show as drafts until Zain approves (copied to names/T/report/<section>.md, guarded from agents like his files), edits (his text saved exactly) or sends feedback (agent re-runs with `Zain asks: ...`); prompt-box routing is plain keyword rules. `tools/app_board.py` (old badge board, no longer shown); `tools/alert_acks.py` keeps Acknowledge / Snooze 7d for alerts in alerts/acks.json (display only: the Monitor still checks and logs everything). Zain writes his own files in the app's side panel (`tools/editor.py`): it saves exactly the text he typed (auto date on first save, backup in runs/edits/, refuses on a conflict) and nothing else. No code path may put agent or generated text into his files. Never add trade, order or sizing controls.
- Supply chain (README section 24): `tools/supply_map.py show|links|check` reads Zain's desk/supply_chain_map.md (never writes it; `check` lists gaps). `tools/read_throughs.py build|show` logs FACTS (tagged `[src: OTHER:date/file]` or `[tracker: twrev:...]`) from linked companies' new raw files and Taiwan monthly revenue into names/<T>/agents/read_throughs.md plus data/read_throughs/ (index, digest, map_gaps); runs in daily.sh, on map save, on upload, and before A0/A1/A9/A10. A9 judges read-throughs after the first read. A10 map coach asks, never answers or writes the map. `tools/primer.py --layer N` (`./pod primer`) gathers one layer into desk/primers/ with empty slots for Zain's words.
- `tools/structured_forms.py` (app forms, 2026-12-07; Zain types, the form saves exactly that into his own files, with a backup in runs/edits/): estimates table (estimates.csv), rules & status builder (rules_sheet.md; keeps the risk line and comments), bear-panel rebuttal box (his `Rebuttal:` line in agents/bear_panel.md; an approved panel stays approved and report/risks.md gets the same line), interactive reverse DCF (inputs in reverse_dcf.json), call logger and closer (call_log.csv; process-vs-outcome tag and lesson go in notes), earnings card (earnings_cards/QUARTER.md). earnings_cards/** and reverse_dcf.json are guarded from agents like his other files.
- App extras (2026-12-07): compact source badges (`dashboard.md(..., compact_tags=True)`: `[8-K 2026-11-19]`, full tag on hover; files unchanged), sticky section bar, Cmd+K quick jump (whitelisted actions, no eval), number keys 1-7 switch tabs, live refresh swaps only the changed parts of the page and waits while a drawer or form is open, drawer sits beside the page on wide screens. Book adds contribution and loss-to-review/exit in bps, worst fall from a high, up days, volatility, a correlation matrix and 14-day catalyst exposure (weight x implied move). Morning adds big moves on radar/watch names and the next 7 days of catalysts. Company page adds read-through/new-file/thesis-drift banners, your numbers vs the Street, metrics, bear cards, earnings playbook.
- `tools/build_mac_app.py` (OPTIONAL, Mac only, untested in CI): builds `Telesto Research.app` (gitignored) from `assets/mac/TelestoApp.swift`, a WKWebView window that starts and stops the same local server. `./pod` and Pod.command use `.venv/bin/python` if a .venv exists, else python3.
- `tools/limits.py show|check`: limits to growth as KPIs. A13 drafts `## Limit N:` blocks (Metric, Now, Bites at, Lifts at, Applies to this company|whole sector, Why it matters, Watch for); once approved into report/limits.md the company page shows KPI cards with Hit/Near/Lifting/OK (latest metrics.csv value wins) and Morning lists hit/near/lifting ones. Information only.
- Redesign tabs (2026-12-06): Morning (`tools/morning.py`), Companies (`tools/company_page.py`, `tools/drafts.py`), Book (one-benchmark chart `portfolio.vs_chart_html`), Calendar (`tools/calendar_page.py`: desk/calendar.csv, rules-sheet catalysts, Taiwan sales by the 10th), Ideas (`tools/ideas.py`: free screens -> desk/ideas/candidates_DATE.md; A11 idea pitcher writes desk/ideas/DATE.md with 1-3 `## Pitch N: TICKER`; desk/ideas/log.csv with price_then from data/prices, Look closer/Pass/Later).
- Judgement tools (README section 21): book_risk.py, drills.py, review.py (weekly, drift, what-changed), variant_table.py, base_rates.py, journal.py, earnings.py playbook. All information only. journal.md is Zain's words: agents read it (A8), never write it.
- `./pod run|status|agent|file|daily` (tools/pod_cli.py): `run` walks the 12 steps (tools/pod_steps.py) and stops at every step that is Zain's.
- `tools/agent_runner.py AGENT [TICKER]`: gate -> `claude -p "/skill T"` with deny rules -> restore Zain's files if touched -> check_agent_output. Records runs/<id>/. A0, A7 and A10 (map coach) are conversations: `tools/agent_chat.py` (the app's Talk panel) runs each turn as `claude -p --resume` with the same gate, deny rules, file restore and checks.
- Token cuts: agent_runner fingerprints everything an agent would read (inputs, sector pack, its skill) and skips the run when it matches the last run that passed its check (`--force`, or "Run anyway" in the app, overrides). `tools/usage.py` keeps runs/usage.jsonl (tokens, turns, API-price estimate per run and chat turn; Workshop tab). Bundles are pre-parsed (whitespace and page furniture dropped, inline-XBRL header removed, duplicate filings included once). The bear panel (A6) writes its five personas in one pass. Every agent stays on Opus 5.5. One-shot runs get `headless` in the prompt (skills: never stop to ask, write once, check once) and `--max-turns`/`--max-budget-usd` caps (agent_runner.LIMITS). A2's bundle is lean (agent_inputs.a2_plan: skips insider forms and older copies, size cap, only files new since agents/inputs/A2_read.txt and the earlier fact base; `--full` or Run anyway rebuilds). A4 with fewer than 2 call transcripts: the runner writes a mechanical "not enough history" card instead of starting Claude. A4's bundle is capped too (agent_inputs.a4_plan: calls and press releases first, newest 10-Q/10-K only, no packet transcript copies, A4_MAX_CHARS). Dated CSVs are cut to the last 2 years for A5, A6, A9 (CSV_WINDOW_DAYS). One-shot runs disallow Agent/Task/TodoWrite/NotebookEdit and web (except A9); runs and chats exclude this CLAUDE.md (`--settings claudeMdExcludes`) and get `tools/agent_rules.md` via `--append-system-prompt-file` (keep the two in step when a house or agent rule changes). Chat replies are capped at agent_chat.TURN_CAP steps.
- Tests: `python3 -m pytest -q`

## Skill evals (after editing any SKILL.md)
- Run `python3 tools/skill_eval.py grade-all --golden` and the headless cases (`prepare`, then the run.sh it writes). A REGRESSION means the edit broke something that used to pass: fix the skill, not the check.
- Every new line in a skill's "Mistakes we've made" gets a check: `python3 tools/skill_eval.py mistake <case> --type ... --why "<date>: <what went wrong>"`.

## Secrets
- Alpaca keys live in `.env` (written by `./pod setup alpaca`, chmod 600, gitignored) or in environment variables. Never commit them, print them, or put them anywhere else; agents may not read `.env` (agent_runner denies it). The free OpenRouter (OPENROUTER_API_KEY), Vast.ai (VAST_API_KEY) and FRED (FRED_API_KEY) keys stay in environment variables.
- `pod_config.json` holds Zain's SEC contact; don't publish it.
- `data/positions/` is Zain's own account data: private, never published, never put in a public repo.

## Coding rules
- Python 3.9+, standard library first. Allowed extras: pytest, openpyxl, pypdf, matplotlib (charts only). No paid APIs.
- Mechanical tools give the same answer every time: no AI calls inside them.
- Every tool gets tests that use only made-up data, clearly labelled FAKE. Trackers are tested on FAKE fixtures shaped like the real replies (tests/fixtures/trackers/); never hit the network in a test.
- Free data only: no paid API, ever. A free account key is fine if it lives in an environment variable.
- Keep it simple and explain things in plain English: Zain directs the code but doesn't write it line by line.
