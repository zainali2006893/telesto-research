# Agent outputs for TICKER

Each agent writes only its own file here. None of them may write in notes/, thesis.md,
estimates.csv, memo.md or rules_sheet.md. Every agent writes in plain English, explains technical
terms the first time, and shows its reasoning: every judgement has a `Reasoning:` line followed by
at least 3 numbered steps (A2, facts only, is the exception). The Gatekeeper reads these names:

| File | Agent | Must contain |
|---|---|---|
| fact_base.md | A2 | one fact per line: claim, value, unit, period, exact quote, source and location |
| credibility_card.md | A4 | guidance hits/misses, evasion rate, dodged questions with quotes, KPIs added/dropped, capital allocation, three sub-scores out of 10 |
| links.md | A9 | each link: mechanism, evidence and source, direction, strength, series to track; proven vs hypothesis; plus one `## Read-through N` section per new read-through (Signal with its tag, Mechanism, Direction, Horizon, Assumption tested, Strength, Status, Test) |
| variant_note.md | A3 | your estimates vs consensus for 2 years, 3 to 5 drivers per gap, reverse DCF |
| expression_note.md | A5 | directional or pair, stock or options, other leg, crowding |
| bear_panel.md | A6, then you | one `## persona` section each with Argument, Evidence, Source, Reasoning (numbered steps), Falsification test, Probability, and `Rebuttal:` (yours) |
| coach_notes.md | A7 | questions before drafting; six grades with one fix each after |
| post_mortem.md | A8 | what happened vs the memo; cause tag |
| read_throughs.md | tools/read_throughs.py (no AI) | facts from companies linked to this name on your supply-chain map, newest first, each tagged; rebuilt, never edited |

Bear panel section format (the Gatekeeper counts a point as answered when Rebuttal has 5+ words):

    ## The forensic short seller
    Argument: ...
    Evidence: ...
    Source: ...
    Reasoning:
    1. ...
    2. ...
    3. ...
    Falsification test: ...
    Probability: 30%
    Rebuttal: (you write this)
