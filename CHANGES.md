# Changelog

Fixes are batched: each update arrives as one pull request. After you merge it, run `git pull` in ~/Documents/pod.

## Company pages, drafts and a prompt box (2026-12-06)
- **Names is now Companies: one research report per company.** Each page reads like a fund report: Where we stand (position, profit or loss from entry, alert, your label, one next step), then Thesis, What the street thinks, Why we differ, Facts, Valuation, Management track record, Sentiment and positioning, Signals and read-throughs, Risks and bear case, How to express it, Signposts and exit rules, and a Log. Each section says who wrote it and when. An empty one says in plain words what fills it, with a button. The agent badges, the 12-step strip and the A-codes are gone from the screen.
- **Drafts tray.** Everything an agent writes now lands as a draft on the company's page (this is where your ANT and GOOG output is). For each draft: **Approve** (it goes into the report, in the section you pick), **Edit** (change the text, then approve your version: saved exactly as you typed it), **Send feedback** (the agent revises it and it comes back), or **Not useful**. Nothing goes into the report without your approval. Approved text lives in `names/TICKER/report/`, which agents can't touch.
- **Ask for something.** A box on every company page: type what you want; the app picks the right helper (or pick one yourself) and the answer comes back as a draft. Under each draft: 2 or 3 next steps, the first marked "Logical next step", plus "Talk it through" when the result could change the thesis or how you see the position.
- **No first-read gate.** Agents can start on any company straight away (you said it held up the work on new names). A few still need their inputs: the street-vs-us analyst needs a fact base and your numbers in estimates.csv; the bear panel needs a thesis to attack; ways-to-express-it needs the street view.
- **Book: a clearer "am I beating the market?" chart.** Your book is one bold line against ONE benchmark you pick (SPY, QQQ or SMH), with the gap shaded green when you're ahead and red when you're behind. The headline says it in words, e.g. "You're 1.0% behind SPY since start". Pick 1 month, 3 months or since start (both lines restart at zero). Hover for the date and both numbers. Dates are readable and the legend sits under the chart, not over the lines. The app remembers your choice.
- **Today is now Morning, with no clutter.** At the top: how the S&P 500 and Nasdaq 100 are trading (SPY and QQQ's last trade against the last close: real futures aren't in the free data) and your book's day. Then one to-do list: big moves (3% or more) in names you hold (click one to see what the pod already knows, with a "Find out why" button that sends the signal hunter to find the news), new idea pitches, alerts, and one quiet line of drafts waiting. On the right, an optional "Overnight in Asia" card with Taiwan monthly sales and other Asian companies on your map. Catalysts move to the Calendar, the weekly review to Book, supply-chain signals to Desk.
- **Your label** (Variant, Thematic or Tactical) is a dropdown in Where we stand. It's yours, and you can change it any time.

## Much cheaper agent runs, and A4 says "not enough history" (2026-12-06)
- **The fact builder (A2) reads far less.** It skips insider and ownership forms (Form 4, 144 and similar: the short panel covers those) and older copies (it reads the newest 10-K, the last two 10-Qs, the last four 8-Ks and press releases, the last two call transcripts), with a size cap on the whole bundle. On a rerun it reads only the files that are new since its last fact base and keeps the old rows. On a realistic made-up company the first-run input went from about 284k tokens to 80k, and a rerun after one new filing from about 287k to 7k. If only insider forms arrived, it doesn't run at all. "Run anyway" rebuilds from scratch.
- **Agents no longer stop to ask when the app runs them.** Nobody can answer mid-run, so they now do the whole job, write their file once, check it once, and put questions under "Open questions for Zain".
- **Hard caps per run:** A2 at most 30 turns and about $2.50 of API-price estimate, the others 25 turns and $1.50, so one run can't eat your 5-hour limit.
- **A4 with too little call history.** A4 needs at least two earnings call transcripts. With fewer, the pod now writes a short "not enough history" note itself (no agent, no tokens) saying what to add; the step counts as done until transcripts arrive, then A4 becomes ready again. For a new listing like ANT you can still "Run anyway" for a card from the prospectus.
- **"No output" now says why** in plain words: whether the run hit its turn or token cap, and the agent's last words.
- **A4 (credibility) reads far less.** It used to get every call, every 10-Q and 10-K and every press release, which on a name with two years of history came to about 460k tokens, more than fits. Now it gets the newest calls and press releases first (up to 8 each), only the newest 10-Q and 10-K (the reported numbers come from the SEC table in the packet), and a size cap of about 100k tokens. The speaker-split copy of each call is no longer sent twice. Anything left out is listed in its input file.
- **Macro and alternative-data tables: last two years only** for the bear panel (A6), the link hunter (A9) and A5. Before, a long FRED series was cut after its first 60,000 characters, so these agents were seeing interest rates from the 1960s instead of today's, and paying for it (around 95k tokens for A6 and 108k for A9 on a realistic made-up pod). Now about 16k and 20k, with today's numbers in.
- **Agents get a short rules file instead of CLAUDE.md.** CLAUDE.md (about 16k characters) is mostly rules for building the pod's code and was loaded on every agent step. Agents now get `tools/agent_rules.md` (about 3k): the house rules and the agent rules, nothing else.
- **No sub-agents, no to-do lists, no web for one-shot runs** (A9 keeps web search to find free sources). A sub-agent starts with an empty memory and re-reads everything.
- **A cut file now says "do not open the rest"** instead of inviting the agent to read the original file, which cost extra steps.
- **Chats:** each reply is capped at 12 steps (if it hits the cap, the app says so: send "go on"). Every reply re-reads the whole conversation, so after about 24 messages the app suggests starting a new one for a new topic.

## Supply chain: your map, read-throughs and the map coach (2026-12-06)
- **Supply-chain map, written by you.** Desk has a new file, `desk/supply_chain_map.md` (✎). It opens with five layer headings (labs and hyperscalers, neoclouds, semis and ASICs, memory, networking/power/cooling) and an empty block for each of your names. Per company you write suppliers, customers, peers, shared bottlenecks and unit-economics hooks. A Taiwanese company is `TW:2382`, so its monthly revenue reaches the names you link it to. Nothing fills it in; agents can't edit it.
- **Gaps in the map.** Desk lists, mechanically, what's missing: names not on the map, links written on one side only, bottlenecks only one company depends on, empty layers, companies whose filings can't reach you (no names/ folder).
- **Read-throughs, facts only.** When a company on your map gets new filings or a transcript, or prints Taiwan monthly revenue, every name you linked to it gets an entry in its `agents/read_throughs.md`: the link, the file types and the numbers, each with its source tag. It runs in daily.sh, when you save the map, when you drop in files, and before the agents that read it. No AI, and it can run before your first read.
- **Judging them waits for your first read.** A9 link hunter now reads the read-through log and adds a section per new entry: the fact (tag checked), how it could reach the name, where it would show up in the next 1 to 3 months, and which thesis line or consensus belief it tests, as a question. It only re-runs when something new arrives.
- **Supply-chain signals on Today** (the 5 newest reaching names you hold or follow) and **a banner on each name page** when a linked company filed or printed since you last looked. The X thread kit lists the newest read-through numbers too; the post slots stay empty.
- **A10 map coach.** A new conversation on Desk: *Talk to A10 Map coach*, *Coach my worldview* or *Walk the newest read-throughs*. It asks one question at a time, like a PM with an analyst: gaps, links you haven't made, read-throughs that clash with a thesis, where the money goes, who loses, what would loosen a bottleneck, and what would change your mind. Say `fact: ...` and it looks something up and gives you the link. It never gives the answer or writes your map, and the app warns you if its words end up in your map or worldview.
- **State of the stack packet.** Desk (pick a layer) or `./pod primer --layer 2`: one layer's companies, your links, latest sourced numbers, your estimates, tracker hooks and recent read-throughs, with three empty slots for your write-up. Saved in desk/primers/.

## Plain English, a clearer app, and agents that show their reasoning (2026-12-06)
- **Agents show their full chain of reasoning.** Every agent that forms a view (A1, A3, A4, A5, A6, A8, A9) now writes `Reasoning:` under each judgement, with at least 3 numbered steps from the evidence to the point, ending with the weakest link. The output check fails a run that skips it, so the agent has to fix it. A0 and the A7 coach show their steps in the conversation; A2 stays facts only.
- **Agents write plain English.** Short sentences and everyday words; a technical term is fine where there is no plain one, but it gets explained in brackets the first time.
- **Every part of the app says what it's for.** Each tab and each section starts with one plain line. Each name page now opens with a "Next step" box (where you are in the 12 steps, what that step is for, the one thing to do), and is laid out in order: how it's doing, research, the numbers, add files, decision journal. The 12 steps have plainer names and a one-line purpose each. Hover an agent badge or an alert label to see what it means; "What each agent does" on Names lists all ten.
- **Calibration drill is now optional and off the main path.** It moved from Today to the bottom of Book, folded, with a line on what it's for: practice at giving honest % so that your "70% sure" really means 7 times in 10. Skip it if it isn't useful. "Brier" is now called the accuracy score, with a plain explanation.
- Desk no longer repeats the weekly review (it's on Today), and Workshop folds the agent tests away.

## Fewer tokens per run (2026-12-06)
- **No re-runs on the same inputs.** Before an agent starts, the pod checks whether anything it would read has changed (its files, the sector pack, its skill) since the last run that passed its check. If nothing has, it doesn't start Claude and says "nothing new since ...". In the app you can still click "Run anyway"; in Terminal add `--force` (`./pod agent A4 CBRS --force`).
- **Token log.** Workshop now has a Tokens table: per agent, runs, chat turns, skipped runs, new tokens, cache reads, tokens out and the API-price estimate Claude Code reports. On Pro you pay nothing extra: read the $ as a share of your weekly limit. Each past run shows its own numbers too. Also `python3 tools/usage.py`.
- **Slimmer input bundles.** Filings are pre-parsed in Python before an agent sees them: runs of spaces and blank lines collapsed, "Table of Contents" and "Page N of M" lines dropped, the hidden inline-XBRL block removed, and the same filing filed twice included once. Same words, so quotes still match raw/.
- **Bear panel in one pass.** A6 now writes its five bears one after another in one go instead of five separate agents that each re-read the bundle. Each bear must still find a different argument. Coach (A7), post-mortem (A8) and sparring (A0) stay separate. All agents stay on Opus 5.5.

## Taiwan monthly revenue, X thread kit (2026-12-06)
- **Taiwan monthly revenue in the daily run.** TSMC, Hon Hai, Quanta, Wistron, Wiwynn, Accton and ASE report revenue every month, weeks before US prints. The tracker pulls them from the free TWSE open data (no key) into data/trackers/: revenue in thousand NTD, year on year %, month on month % and year to date %. Each row is dated the day it became public. The list lives in the semis/AI infra sector pack, so you edit it there. Rules can use it, e.g. `tracker:twrev:2382:yoy_pct`. daily.sh runs the trackers every time now.
- **X thread + chart** on a name page, once the variant step is done: a chart of your estimate vs what was reported, the price vs SPY/QQQ/SMH, 5 empty post slots and the numbers you can use, each tagged [SEC], [Call], [Feed] (market price) or [Est] (your estimate). The words are yours; it writes none. Licensed data stays out.

## Alpaca entries, pre-system tag, SMH, public scorecard (2026-12-06)
- **Alpaca is the source of truth for what you hold.** For a held name with no entry in its rules sheet, Alpaca's average cost is the entry: the loser lines, the price chart and the name page use it (shown as "Entry (Alpaca average cost)"). It no longer shows up as a data gap. Your rules sheet is never written for you: when you type an entry, yours wins, and ENTRY CHECK still flags a big difference.
- **Pre-system positions.** On Book, "Mark" tags a position you opened before the pod (late October to mid November). It shows a "pre-system" tag, step 2 asks for a retro write-up in your first read (why you bought, what would make you sell), and the Monitor stops asking for an entry date it can't have. Saved in pod_config.json as "legacy_pre_system".
- **SMH on the return chart**, next to SPY and QQQ, so you can see return above semis beta. The Alpaca refresh now always pulls SMH.
- **Export public scorecard** (Book, or `python3 tools/scorecard.py`): one page with your return vs SPY, QQQ and SMH, open positions as % of book with P/L %, and your calls with hit rate and Brier. No dollar amounts, share counts or costs: it refuses to build if one slips in. Saved in data/scorecard/ (plus a PNG for X if matplotlib is installed). Read it before you post it.

## A simpler app: 5 tabs, agent badges, quieter alerts (2026-12-06)
- **11 tabs became 5.** Today (what needs you), Names (the board and one page per name), Book (Portfolio, Monitor alerts, calls and Brier), Desk (worldview, radar, A0, X accounts, weekly review) and Workshop (agent runs, Add data, skill evals). Old links like #positions or #monitor land on the right tab.
- **The agent grid is gone.** Each name's card on Names shows a badge per agent: Locked (hover to see why), Ready, Queued, Running, Done or Fix (output failed its check). Click a Ready badge to run it, use "Run N ready" on a card, or "Run all ready across the desk" at the top.
- **The fact builder (A2) can run before your first read.** It's facts only, with a quote and source for each, and it never sees your notes, so the numbers are waiting when you sit down to read. Everything that forms a view (A3, A4, A5, A6, A7, A9) stays locked until your dated first read. House rule 1 now says this.
- **Acknowledge or snooze an alert.** Each alert on Today and Book has Acknowledge (hidden while it keeps firing; it comes back if it stops and fires again) and Snooze 7d. "Undo" brings it back. This only changes what you see: the Monitor still checks every rule and logs every alert.
- **New filings are one short line.** "New since you last looked" says "new raw files: 3x SEC 8K, 2x Form 4, 1x TRANSCRIPT", and the file names are folded underneath.
- **Each name page is one place:** your files, what's new, agent badges, the 12 steps (folded), the bear panel, a drop zone for that name's files, and your decision journal.
- Data gaps on Book are folded into one line until you open them.

## Write and talk inside the app (2026-12-06)
- **Write your files in the app.** Pencil buttons (✎) on Today and each name page open your first read, thesis, memo, rules sheet, estimates and notes in a side panel. Type, then Save or Cmd+S. The app saves exactly what you typed, nothing else. "Open in my editor" is still there.
- **First reads date themselves.** The `Date started: YYYY-MM-DD` line becomes today's date the first time you save real words. After that it never changes, so the date still proves you read first. The panel tells you how many more words the Gatekeeper wants before agents can start.
- **Safe saves.** The old version is backed up in `runs/edits/`. If the file changed in another editor since you opened it, the app refuses and offers Reload instead of overwriting. After a save you see rules too vague to monitor, coach words copied into your memo, and which steps are open now.
- **Talk to A0 and A7 in the app.** The Terminal hand-off is gone: "Talk" opens a chat in the side panel. Each message is one Claude Code turn on your Pro plan, and every turn keeps the house rules (Gatekeeper first, your files put back if touched, replies scanned for trade talk). Past conversations are on the Agents tab.
- New names open their first read straight away.

## Checker accepts CSV lines as quotes, quieter agent runs (2026-12-06)
- **CSV quotes match now.** The Checker reads a CSV as a table ("Gross margin (%) | 39.1 | 40.2"), so a quote copied straight from the file's line ("Gross margin (%),39.1,40.2") used to fail even though it was word for word. Both forms count now; a wrong number still fails. (The "(%)" wasn't the problem, the commas were.)
- **No connector warnings in agent runs.** Agent runs (practice `run.sh`, the app and `./pod`) now start Claude Code without your claude.ai connectors, so the `[mcp-sdk] SEP-2352` lines are gone. Agents never used connectors. Your normal Claude Code sessions are unchanged.

## Practice agent runs explain themselves (2026-12-06)
- **Signed-out Claude Code gets a plain hint.** If Claude Code isn't signed in, practice runs (`run.sh`) and app/`./pod` agent runs now stop with: type `claude`, then `/login`, pick your Pro plan, and run again. Before, the practice run went on to the grader and crashed with a traceback.
- **No output, no crash.** If an agent writes nothing, the grader says "NO OUTPUT" and saves nothing to the eval history.
- **`./pod run FAKECO`** now explains that FAKECO is a practice company in examples/ and prints the sandbox command to use instead.
- **Practice sandboxes are ignored by git.** `evals/runs/` no longer shows up in `git status`.

## FRED no longer stalls daily.sh, tidier file names (2026-12-06)
- **Fails fast.** Each FRED series gets one try with a 15-second limit. If FRED doesn't answer the first series, the rest are skipped at once, so a blocked network (eduroam, for example) costs about 15 seconds instead of minutes. A later one-off failure only skips that series.
- **Treasury yields without FRED.** When FRED is out, the 3-month, 2-year and 10-year yields and the 10y-2y curve come from the US Treasury's own daily yield file instead (no key; it's where FRED gets them). Older history you already saved is kept.
- **Optional free FRED key.** FRED now prefers scripts to use its official API with a free key. Get one at fredaccount.stlouisfed.org (Account, then API Keys), then `export FRED_API_KEY=yourkey` in Terminal before `bash daily.sh`. With it, the credit spreads, financial conditions and Fed balance sheet come back too. Like the other free keys, it stays in an environment variable, never in a file in the pod.
- **Shorter file names for SEC filings.** The Filer no longer repeats the whole description after "__": a Form 4 is now saved as `RDDT_SEC_FORM4_2026-11-03__filed_2026-11-05_<accession>.xml`. Files already in raw/ keep their names (raw/ is never renamed), and every tool reads both forms.
- **ANT's guidance hint makes sense now.** For a fresh listing with only its IPO filings, the guidance ledger says it fills itself after the first earnings release, instead of telling you to fetch history again.

## First live run fixes (2026-12-05)
- **`./pod setup sec`**: a one-time question for your name and email, which the SEC requires on every request. It's saved in pod_config.json, which git ignores. Until it's set, `daily.sh` prints one clear banner and skips the SEC steps instead of failing quietly. The template's placeholder email no longer counts as set.
- **FRED is more patient.** Each series gets 3 tries (waiting 3s, then 6s). A series that still fails keeps its last saved copy, and the other series still update.
- **History in one go**: `python3 tools/collector.py sec --days 800 --forms 8-K,6-K,10-Q,10-K,20-F` fetches about 8 quarters of results and press releases for the guidance ledger, without pulling years of insider forms.
- The guidance ledger now tells you which of these steps is missing.

## Portfolio page, quieter Today, X accounts (2026-12-05)
- **Portfolio page** (the old Positions tab): account value, today's change, return since the account opened, open P/L, cash and how much is invested. It has a chart of your book against SPY and QQQ over the same days, where money you add or take out doesn't count as return. Below that is every position with P/L and its review/exit prices, and the book shape (themes, beta, pairs that move together), moved here from Today.
- Today's header shows the book's move today; click it to open Portfolio.
- **Needs you is clear for names you already hold.** Step reminders and alerts for those 6 are left out of Today for now. Their alerts still show on Monitor and Portfolio. To bring them back, set `"held_exception": false` in pod_config.json.
- When a name is past the exit line, the Monitor no longer also shows the review alert for it.
- **X accounts:** your 31 accounts are in `desk/x_accounts.csv` and listed on the Desk page. `python3 tools/xlog.py add URL "summary" TICKERS` logs a post; `follow HANDLE` adds an account. A1 reads both.
- The refresh also pulls your account's daily value history (read-only) for the chart.

## Alpaca as the data source (2026-12-05)
- **One-time setup:** `./pod setup alpaca` saves your keys in `.env`, which only you can read and git ignores. Agents can't read it.
- **Prices come from Alpaca:** daily closes for your names, holdings, SPY and QQQ, plus today's latest price. This happens when the app opens, every 15 minutes while it's open, with the Refresh now button on Today, in `./pod refresh`, and in daily.sh. The Monitor's loser lines, charts, book risk, beta and correlation now use today's price.
- **Positions refresh automatically** from the account you chose (paper or live). Read-only, as before.
- **Implied move filled in for you:** for prints in the next 21 days, the earnings playbook shows the options-implied move from Alpaca's free options feed (approximate). A number you type on the card always wins.
- **Still read-only:** every request goes through one door that allows only price, quote and option reads, plus your account and positions. Tests check that no order code exists.
- Not tried against live Alpaca yet (this machine has no keys). The first `./pod refresh` will show what worked.

## Edge sources (2026-12-05)
- **The SEC collector no longer misses filings.** It now matches the SEC's new "SCHEDULE 13G" spelling, and adds Form 144 (insider sale notices, filed before the sale), S-8, prospectuses, late-filing notices and amendments. For earnings 8-Ks and 6-Ks it now saves the press release (exhibit 99.1), not just the cover page. New: `collector.py xbrl` saves the SEC's reported numbers for each name.
- **Guidance ledger for the credibility agent.** `python3 tools/guidance.py names/CBRS` finds management's guidance in every press release, word for word, sets it against what the SEC says they then reported, and checks your guidance.csv (cite or drop). Adjusted ("core", "non-GAAP") guidance waits for the next release, since the SEC only has GAAP numbers.
- **Short-side panel.** Short interest and days to cover (FINRA), fails to deliver (SEC), a rough borrow cost from Alpaca option prices, insider sales and planned sales, lock-ups, and filing red flags, per name in `packet/short_panel.md`. The numbers also work in rules sheets as `tracker:short:TICKER:days_to_cover` etc. The bear panel reads it.
- `daily.sh` runs all three. See README section 23. Your `pod_config.json` needs no change.

## Base functionality pass (2026-12-05)
- **Blank templates are "not started", not problems.** A rules sheet you haven't filled in yet no longer raises SHEET PROBLEM alerts. The Idea board says "Not started", and the name page shows one calm line instead of empty tables.
- **No fake "long".** The board only shows a direction once you've started the sheet. New sheets start with Direction blank. Old ones that say "long" from the template are treated as blank until you fill in something real (entry, size, target, a rule, or Status Long/Short).
- **Card summary shows your words or nothing.** It no longer shows a raw "## Causal chain" heading when "The call in one sentence" is still empty.
- **Safety net for real holdings.** If you hold a name in Alpaca but its sheet still says Watch, the Monitor now checks the house loser lines anyway (review at -10%, exit at -20% from Alpaca's average cost). The NO RULES SHEET alert is now amber instead of red, and says exactly that.
- **Quieter empty states.** The template's agents/README.md no longer shows as an "agent output". The drill box now tells "done for today" apart from "nothing to ask yet".

## Already in main
- Today: the rings graphic sits on the right and fades out, so it no longer covers the stat cards.
- Today, "Needs you": names stuck on the same step share one row with a list of tickers.
