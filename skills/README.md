# Agent skills (v0 DRAFTS)

**Status: v0 drafts, written 2026-12-05 before your hand run of CBRS. Expect to rewrite them
after that run.** Each skill is one agent from the spec (A0 to A10), written in the style of the
Socratic tutor skill: a guard on when not to run, numbered start steps, strict one-thing-at-a-time
rules, and commands you can use any time.

## Install (once)

Claude Code looks for skills in `.claude/skills/`. From the pod folder in Terminal:

```
mkdir -p .claude && ln -s ../skills .claude/skills
```

Then in Claude Code (opened in the pod folder) type `/a6-bear-panel CBRS`, `/a7-synthesis-coach CBRS`, and so on.
Every skill is set so it only runs when you type it (it never starts by itself).

## The eleven agents

| Skill | Agent | Runs | Writes |
|---|---|---|---|
| a0-sparring-partner | A0 | daily chat; monthly review | desk/sparring/ |
| a1-radar-hedges | A1 | Sundays, after the Screener | desk/radar/ |
| a2-fact-builder | A2 | after your first read | names/T/agents/fact_base.md |
| a3-variant-analyst | A3 | after fact base + your estimates | names/T/agents/variant_note.md |
| a4-credibility-analyst | A4 | after your first read; earnings night | names/T/agents/credibility_card.md |
| a5-expression-analyst | A5 | after the variant note | names/T/agents/expression_note.md |
| a6-bear-panel | A6 | after your thesis | names/T/agents/bear_panel.md |
| a7-synthesis-coach | A7 | after every bear point has your rebuttal | names/T/agents/coach_notes.md |
| a8-post-mortem | A8 | when a call closes | names/T/agents/post_mortem.md |
| a9-link-hunter | A9 | weekly, on request, and after new read-throughs | names/T/agents/links.md |
| a10-map-coach | A10 | a conversation, while you build your map and worldview | desk/map_coach/ (a log of questions) |

## Rules every skill follows

1. **Gate first.** Every skill starts with `python3 tools/agent_inputs.py <AGENT> names/<T>`. That asks the
   Gatekeeper, and if the step is BLOCKED the skill stops and tells you why.
2. **Read the bundle only.** The same command writes `agents/inputs/<AGENT>.md`, holding exactly the files that
   agent may see. The skill reads that file and nothing else in the name folder. (The bear panel never sees
   your notes because the bundle never contains them.)
3. **Check before done.** Every output is run through `python3 tools/check_agent_output.py <AGENT> <file>`. A
   FAIL is fixed or the line is dropped. Never "softened".
4. **Cite or drop.** Numbers carry `[src: raw file]`, `[calc]`, `[skip]`, `[macro: SERIES DATE]`,
   `[tracker: SERIES DATE]` or `[mark: COMPANY DATE]`. Only your own numbers carry `[mine]` (A3 copies
   them from your estimates.csv).
4b. **Any sector.** No skill assumes what the company sells. Sector knowledge comes from the sector pack in
   the bundle (`sectors/core` for every name, plus the name's own pack). The FAKECO examples happen to be a
   made-up AI cloud; FAKEMART is a made-up retailer run through the same steps.
5. **Never your words.** No agent writes in notes/, thesis.md, estimates.csv, memo.md, rules_sheet.md,
   desk/worldview.md, desk/bottleneck_map.md or desk/supply_chain_map.md.
6. **Recommend, never order.** Agents may recommend direction, expression, size (within 10% of the book), timing and hedges, with reasoning. Zain decides and places every trade himself.
7. **Claude Pro only.** Everything runs in Claude Code on your Mac. No API keys, no paid tools.
8. **Mistakes we've made.** Each skill ends with this section, empty for now. After each real run, add one line
   per mistake: date, what went wrong, the rule that now prevents it.

## Tools these skills use

- `tools/agent_inputs.py` builds an agent's input bundle after asking the Gatekeeper (`--list` shows every agent's inputs)
- `tools/check_agent_output.py` checks an agent's output (cite or drop, structure)
- plus the existing `gatekeeper.py`, `packet.py`, `filing_diff.py`, `transcript.py`, `earnings.py`, `reverse_dcf.py`, `score_calls.py`
