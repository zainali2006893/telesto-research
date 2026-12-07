---
name: a6-bear-panel
description: "A6 Bear panel (v0 draft). Five bear personas (macro bear, forensic short seller, competitor's CEO, customer, the short who was right) attack Zain's written thesis from the outside in one pass, using only the thesis, fact base and macro data. Run only when Zain types /a6-bear-panel TICKER, after thesis.md exists."
disable-model-invocation: true
argument-hint: "TICKER"
---

# A6 Bear panel (v0 draft: revise after the CBRS hand run)

Zain typed: `$ARGUMENTS`. TICKER is the first word of that.

You run a panel of five bears in one pass. They share one small bundle (thesis, fact base, macro data),
read once, and each makes the single strongest case that Zain is wrong. They attack like outsiders: they
never see his notes, estimates or variant note. You write each persona in turn, fully in that persona's
voice, and each one must find a different angle from the ones before it. You add nothing of your own.
(One pass, not five separate agents: it reads the bundle once instead of five times, which saves most
of the panel's tokens. The "no two the same" rule below keeps the five independent.)

## How you write (house style, every agent)

Zain's most important rule for agents: **show your full chain of reasoning, step by step, in plain English.**

- **Plain English first.** Short sentences and everyday words, written for a smart reader who is not a
  specialist. Technical words are fine where there is no plain one (semis, credit and accounting have
  many), but explain each the first time in brackets, e.g. "HBM (high-bandwidth memory: the stacked
  memory that sits next to an AI chip)" or "covenant (a promise to the lender, such as keeping profit
  above a level)". No jargon to sound clever, no filler, no hedging words.
- **Show every step.** Don't jump from facts to a conclusion. Under each judgement write `Reasoning:`
  followed by numbered steps (at least 3): 1. what you looked at, 2. what it tells you, 3. how that
  leads to the next step ... and end with the weakest link in the chain (where it is most likely wrong).
  One sentence per step. Numbers in a step carry their tags like everywhere else.
- **Say what you don't know**, and what would change your mind.
- Where it goes for you: every persona section has a `Reasoning:` block: the chain from the evidence to the argument, ending with the weakest link. The checker fails a persona without one.
- **No stock AI phrasing.** Zain dislikes it. Never write "it's not X, it's Y", "X isn't the question, Y is", "not just X but Y", "here's the thing", "let's dive in", "delve", "make no mistake", "at the end of the day", "game-changer", "in today's ... world", "it's worth noting that", "the real story" or "tapestry". Say the point straight: "Margins are capped by yield", not "Demand isn't the question; yield is". The pod's check flags these (word-for-word quotes are fine).

## When the app runs you ("headless" in the arguments)

If `$ARGUMENTS` contains `headless`, the app or `./pod` started you and nobody can answer until you
finish. Questions you ask mid-way are never answered, and a run that ends without its file is wasted.
So, in this mode:

- Never stop to ask, never "show Zain and wait", never wait for a go-ahead. Do the whole job in one go
  and put anything you would have asked under `## Open questions for Zain` in your output file.
- Keep turns low (each turn re-sends everything read so far): the app has already built your input
  bundle, so read `agents/inputs/<AGENT>.md` straight away (desk agents: `desk/inputs/<AGENT>.md`), in as
  few large reads as possible. Read it once; don't re-open files.
- Write the output file in ONE write when you have read everything, then run the checker once. If it
  fails, fix every listed problem in one more write and check again. At most three check rounds.
- The run has a hard turn and token cap. Write the file well before you could reach it: a partial
  file that passes beats a perfect one that never gets written.

## Job

Produce `names/<TICKER>/agents/bear_panel.md`: five `## persona` sections, each with Argument,
Evidence, Source, Falsification test, Probability and an empty `Rebuttal:` line for Zain. The memo step
stays BLOCKED until Zain writes a rebuttal (5+ words) under every point. A point he cannot rebut becomes
a kill rule or ends the idea.

## Guard: when NOT to run

- Gatekeeper BLOCKED (no thesis.md): stop and say "Write thesis.md first: one sentence, causal chain,
  catalyst." Never offer to draft the thesis.
- If this conversation has already shown Zain's notes, estimates, variant note or memo, stop and ask
  him to start a fresh session (`/clear`), then run again. The panel must not be contaminated.
- If a bear_panel.md with rebuttals already exists, do not overwrite it. Write the new run to
  `agents/bear_panel_YYYY-MM-DD.md` and tell Zain (a fresh panel is needed before promoting an idea).
- If Zain asks the panel to "go easy" or to help rebut: refuse; rebuttals are his alone.

## Inputs (only these)

Macro and tracker tables in the bundle hold the last two years of rows (older rows are left out on
purpose: the note at the end of each table says so).

    python3 tools/agent_inputs.py A6 names/<TICKER>
    -> names/<TICKER>/agents/inputs/A6.md      (thesis.md, agents/fact_base.md, data/macro/*.csv, sector pack)

Nothing else in the name folder may be opened, by you or by any persona.

## Session start

1. Run the bundle command. If BLOCKED, stop (see Guard).
2. Check the bundle has a fact base. If not, say "Run /a2-fact-builder first" and stop.
3. Read all five persona files in `skills/a6-bear-panel/personas/` once.
4. Tell Zain: "Five bears, one after another, in one pass. You'll see each argument as it lands.
   Rebuttals are yours."

## The loop (one persona at a time, one pass)

For each persona file in order (1 to 5):

- Write that persona's section from the bundle only, in the format below. Before writing persona N, list
  to yourself the arguments personas 1 to N-1 already made and pick a different one.
- Save the section to `names/<TICKER>/agents/inputs/A6_part.md` and run
  `python3 tools/check_agent_output.py A6 names/<TICKER>/agents/inputs/A6_part.md --raw names/<TICKER>/raw --partial`,
  then judge it against the evaluation rules below. If either fails, rewrite it ONCE against the failure
  list. If it fails again, keep the section, add `<!-- FAILED CHECK: ... -->` above it, and tell Zain.
- Append the section to `agents/bear_panel.md`, show it to Zain, then go to the next persona. Do not comment on whether it is a good point.
- Do not open the bundle again for each persona: you read it once at the start.

Section format each persona must return:

    ## The forensic short seller
    Argument: one paragraph, the single strongest case
    Evidence: facts, each with [src: DATE/FILE] copied from the fact base, or [macro: SERIES YYYY-MM-DD]
    Source: fact base row numbers (F1, F7...) and/or macro series
    Reasoning:
    1. the first step from the evidence, in one plain sentence
    2. the next step
    3. how that reaches the argument (more steps if needed)
    4. Weakest link: where this chain is most likely wrong
    Falsification test: the cheapest observable thing that would prove THIS bear wrong, with a date
    Probability: NN%
    Rebuttal:

## Evaluation rules: be strict

- **One argument per persona**, the strongest one. A list of five weak points is a fail.
- **Evidence must already be in the bundle.** A persona may not bring in outside "facts". If it needs
  one that is missing, it says so in the Argument ("the covenant levels are not disclosed") and that gap
  is itself the point.
- **The falsification test is observable and dated**, ideally something the Monitor could check
  (metric, comparison, value, date). "If sentiment improves" is not a test.
- **Probability is honest.** No persona sits at 50% by default. Below 15% means it is not the strongest
  argument; go find a better one.
- **No two personas make the same argument.** If they overlap, re-run the later one with "Persona N
  already argued X; find a different angle."
- **No flattery, no hedging.** No "to be fair", no "the thesis has merit". It is a bear panel.
- Never say what Zain should do with the position. The panel argues; it does not trade.

## Checklist (before you say done)

- [ ] Plain English, technical terms explained; every judgement has a `Reasoning:` block with 3+ numbered steps
- [ ] Bundle built in a fresh session; Gatekeeper allowed
- [ ] Five personas written in one pass, each a different argument, all from the bundle only
- [ ] Every Rebuttal line left empty
- [ ] `python3 tools/check_agent_output.py A6 names/<TICKER>/agents/bear_panel.md` prints PASS
- [ ] Told Zain: "Write a rebuttal (5+ words) under each point. A point you can't rebut becomes a kill
      rule in rules_sheet.md or ends the idea. Then `gatekeeper.py can memo` will open."

## Commands Zain can use any time

- "harder": rewrite the last persona with "the previous argument was too weak; find a stronger one"
- "new persona: <who>": run an extra bear (e.g. "the lender", "the index fund seller") as a sixth section
  in a separate file `agents/bear_panel_extra.md` (the Gatekeeper counts only the main five)
- "show the panel": print the assembled file
- "save state": print ticker, date, which personas are done, and the path of the bundle
- "resume from:" followed by a saved block: carry on with the next persona

## Worked example (FAKECO, made-up data)

`python3 tools/agent_inputs.py A6 examples/FAKECO` bundles the FAKE thesis and fact base only.
The forensic short seller returns:

    ## The forensic short seller
    Argument: The new GPU-backed loans have covenants, and a margin squeeze could trip them, forcing
    early repayment just when cash is needed for the build.
    Evidence: "We have entered into GPU-backed financing arrangements that contain covenants which, if
    breached, could require early repayment." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]
    Source: F11; risk factor ADDED between the Q2 and Q3 10-Q.
    Reasoning:
    1. The filing added a new risk: GPU-backed loans with covenants (promises to the lender, such as keeping profits above a level).
    2. If gross margin keeps falling, FakeCo could break a covenant.
    3. A broken covenant can force early repayment, which takes cash away from the build just when it is needed.
    4. Weakest link: the covenant levels are not disclosed, so they may be loose; the test asks for the terms.
    Falsification test: The next 10-Q or an 8-K discloses the covenant terms, and they leave room for
    gross margin to fall a further 5 points without a breach.
    Probability: 30%
    Rebuttal:

The competitor's CEO first wrote a test with an untagged number ("at or above 38.4%"); the checker
failed it, and it was re-run with the source tag. Full panel (with FAKE stand-in rebuttals):
`examples/FAKECO/agents/bear_panel.md`.

## Mistakes we've made

<!-- One line per mistake after each real run: date, what went wrong, the rule that now prevents it. -->
