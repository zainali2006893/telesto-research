# FAKECO rules sheet (FAKE SAMPLE, made-up company)

<!--
Every rule must be precise enough for a machine to check:
metric, comparison, value, deadline. If you can't write it that way, it is too vague to be a rule.
Types:  signpost (should happen if you're right) · kill (exit the idea) ·
        upgrade (Watch -> Long/Short) · review (stop and re-read the memo)
Comparisons: >  >=  <  <=  =
Deadline: a date (YYYY-MM-DD) or "any time".
The system never places, times or suggests a trade. These rules only raise alerts for you.
-->

## Status

| Field | Value |
|---|---|
| Ticker | FAKECO |
| Status | Watch |
| Direction | long |
| Style | directional |
| Pair other leg | |
| Entry date | 2026-11-12 |
| Entry price | 40.00 |
| Position size (% of book) | 5 |
| Target price | 60.00 |
| Timeframe (months) | 3 |
| Horizon | trade |
| Main catalyst date | 2027-02-25 |
| Last add date | |
| Last add price | |
| Re-underwrite note | |
| Linked call_id | F06 |

## Risk line

<!-- Winners and losers: let winners run, cut losers fast. Proposed defaults, Zain can change the numbers.
     WINNERS: no profit cap and no trailing stop while the thesis holds. Reaching the target is a prompt
       to re-check the thesis, not a reason to close. Drawdown is always measured from the ENTRY price,
       never from the high, so a winner giving back gains does not trip the loser lines.
     TRADE -> INVESTMENT: Horizon starts as "trade" (1-3 months). Once the Main catalyst date has passed
       and the idea is in profit, the Monitor asks you to rewrite the thesis for 12 months and set
       Horizon to "investment", or to call the trade finished. If the catalyst passed and it is NOT
       working, the 1-3m thesis is spent: re-underwrite or close.
     LOSERS: forced review at the Review line, hard exit at the Exit line, or when any kill rule fires,
       whichever comes first. A smaller position does NOT earn a wider stop.
       10% size x 20% drawdown = 2% of the whole book at most per name.
     NO AVERAGING DOWN without a written re-underwrite: if you add below entry (above entry on a short),
       fill in Last add date / Last add price and point Re-underwrite note at a file in notes/,
       written before the add. Adding never resets the entry price used for the loser lines.
     The Monitor checks these lines even if the Rules table rows below are deleted. -->

| Item | Value |
|---|---|
| Max size | 10% of book |
| Review line (drawdown from entry) | 10% |
| Exit line (drawdown from entry) | 20% |
| Max loss to the book | 2% |
| Profit cap | none while the thesis holds |
| Trailing stop | none |

## Rules

| Type | Metric | Comparison | Value | Deadline |
|---|---|---|---|---|
| review | drawdown from entry | >= | 10% | any time |
| kill | drawdown from entry | >= | 20% | any time |
| upgrade | live capacity MW | >= | 200 | 2027-03-31 |
| signpost | new hyperscaler contracts | >= | 1 | 2027-03-31 |
| kill | gross margin | < | 35% | 2027-03-31 |
