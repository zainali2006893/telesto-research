# Learn a rulebook from the October earnings season

You are building a short rulebook that a buy-side analyst agent will use to call how stocks trade on
the day of their results. You are given the October 2026 cases: for each, the company, timing, how the
stock ran up into the print, what an analyst agent with no rules called and why, and what actually
happened (stock minus its sector ETF, e.g. SMH for chip stocks, on the reacting session, in percentage points).

Your job: find the patterns that would have improved those calls, and write them as rules.
This is the "learn a rulebook from the first half of the season, test it on the second half" method.
The rules will be tested on November cases you have not seen, so prefer rules that generalise over
rules that fit one company.

You may open any October case file listed (lab/cases/<ID>.md) to check the press release.
Do not open any other file, do not use web search or web fetch.

Rules for the rules:
- 10 to 20 rules, ids M1, M2, ... Each is one or two plain sentences: what to look at, and which way it
  pushes the call (beat or lag).
- Each rule must be checkable from a press release plus the price run-up (that is all the agent gets).
- After each rule, on the same line, give the evidence in brackets: how many October cases it applied
  to and how many of those it called right, e.g. [applies 9, right 7].
- Include rules that correct the agent's own mistakes (for example a lean towards one direction, moves
  sized too small, too much trust in management's words).

Write the rulebook as markdown to the output path you were given:

# Rules learned from October 2026
M1: ... [applies N, right K]
M2: ...
...
## How the no-rules agent went wrong in October
3 to 6 bullet points.
