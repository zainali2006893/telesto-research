# Changelog

Fixes are batched: each update arrives as one pull request. After you merge it, run `git pull` in ~/Documents/pod.

## Base functionality pass (2026-12-05)
- **Blank templates are "not started", not problems.** A rules sheet you haven't filled in yet no longer raises SHEET PROBLEM alerts. The Idea board says "Not started", and the name page shows one calm line instead of empty tables.
- **No fake "long".** The board only shows a direction once you've started the sheet. New sheets start with Direction blank. Old ones that say "long" from the template are treated as blank until you fill in something real (entry, size, target, a rule, or Status Long/Short).
- **Card summary shows your words or nothing.** It no longer shows a raw "## Causal chain" heading when "The call in one sentence" is still empty.
- **Safety net for real holdings.** If you hold a name in Alpaca but its sheet still says Watch, the Monitor now checks the house loser lines anyway (review at -10%, exit at -20% from Alpaca's average cost). The NO RULES SHEET alert is now amber instead of red, and says exactly that.
- **Quieter empty states.** The template's agents/README.md no longer shows as an "agent output". The drill box now tells "done for today" apart from "nothing to ask yet".

## Already in main
- Today: the rings graphic sits on the right and fades out, so it no longer covers the stat cards.
- Today, "Needs you": names stuck on the same step share one row with a list of tickers.
