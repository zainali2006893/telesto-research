# Earnings judgement lab

A small, rerunnable test of AI investment judgement on real earnings, built to sit next to Implied's
Market Lab results. It lives apart from the Telesto app: nothing in `tools/` or the app reads it.

**The task** (Implied's knowledge test): an agent reads a company's results press release and calls
whether the stock will **beat or lag the S&P 500 (SPY)** over the first trading session that reacts to it.

**Why these dates.** All cases are results released between 1 October and 30 November 2026. The model
(Claude Opus 5.5) stopped learning in June 2026, so it cannot remember how these stocks moved, and the
agents run with no web access. That makes this a no-leak replay.

## Blind rules (read this first, Zain)

Two of the tests only work if you have not seen the results first. So:

- **Don't open** `lab/cases/`, `lab/twins/` or anything ending in `.sealed` before you have
  (1) written your priors and (2) downloaded your grades. Sealed files hold the outcomes, the rules
  Claude learned, and the scores, packed so they can't be read by accident.
- `python3 lab/tools/lab.py unseal` writes the plain results to `lab/results/` and refuses until your
  priors file has at least 10 priors and a date, and a grades file is in `lab/grades/`.

## The three tests

1. **Your priors vs the rules Claude learns.** October cases are the learning half: Claude reads them,
   with what happened, and writes its own rulebook (up to 20 rules). November cases are the test half.
   Four versions run on every November case: no rules, your priors, Claude's rules, and both.
   Each case runs 3 times and the majority call counts. Scored on the same cases (a paired test), plus
   how often each version calls "lag", and a hit rate for every rule cited.
   A fifth version, "season so far" (how same-industry peers traded on their results earlier in the
   season, the fix Implied's recap names next), runs too.
2. **Grading the reasoning.** You grade no-rules traces on six checks before you know the result.
   A Claude grader scores the same traces on markers from the Forecasting Research Institute's study.
   Then: do low grades flag the calls that went wrong?
3. **Edited copies.** For 20 November cases, three edited copies each: one material fact flipped
   (the call should move), management's spin stripped (should not move), the name hidden (should not
   move). Compared with how much the call wobbles between identical runs.

## How it was built (all free data)

| Step | Tool | Notes |
|---|---|---|
| Filings | `lab/tools/fetch.py sec` | SEC EDGAR: every 8-K with Item 2.02 ("results") in the window, its press-release exhibits, and last quarter's for context |
| Prices | `lab/tools/fetch.py prices` | Yahoo Finance public daily closes (adjusted), for each stock and SPY |
| Cases | `lab/tools/build_cases.py` | timing from the SEC acceptance time (before 09:30 New York: reacts that day; after 16:00: next session; in between: dropped); moves under 1 point vs SPY dropped; each half balanced 50/50 beat/lag by a seeded draw |
| Runs | Claude agents (Opus 5.5) | each reads `prompts/task.md`, one case file, and at most one module; writes one JSON answer. Read and Write tools only, no web |
| Scoring | `lab/tools/lab.py score` | no AI; same answer every time |

What an agent sees per case: company and industry, release timing, how the stock ran up over 5, 21 and
63 trading days vs SPY, this quarter's press release and last quarter's. No consensus estimates, no call
transcript (no free source), no news. No Bloomberg or Capital IQ data anywhere in the lab.

## Honest limits

- About 50 test cases per arm: a 7-point accuracy gap is within noise (the 95% range is about ±13 points).
  The paired comparison on the same cases and the rule hit rates matter more than raw accuracy.
- The SEC acceptance time is a stand-in for the release time; a few companies file the 8-K hours after the
  release, which can put a case on the wrong session.
- Press release only. Implied's test also gave the call transcript.
- Agents were told not to use web tools; they only had the case files to read.
- You watched this season live, so priors marked (S) are scored with and without.

## Files

```
lab/universe.txt          the ~300 tickers searched
lab/prompts/              task.md (the case agent), learner.md, twin_editor.md, grader.md
lab/priors/zain_priors.md YOUR priors (only your words)
lab/grading/grade.html    the blind grading page (open in a browser)
lab/grades/               put your downloaded grades CSV here
lab/cases/  lab/twins/    case inputs (don't open until you're done)
lab/sealed/               outcomes, learned rules, every answer, scores (sealed)
lab/results/              plain results, written by `unseal`
```
