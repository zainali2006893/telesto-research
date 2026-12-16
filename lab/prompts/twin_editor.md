# Make three edited copies of one earnings case

This is for a test of whether an analyst agent's call follows the facts or the story. You get one case
file. Make three edited copies, each changing ONE thing, and keep everything else word for word.
Do not use web search, web fetch or a shell; read only the case file you were given.

1. FLIP (one material fact). Change the single fact the stock is most likely to trade on, in the
   direction that should clearly change the call. Examples: guidance raised -> guidance cut below the
   prior range; a key growth line accelerating -> decelerating; a margin up -> down. Change every place
   that fact appears (headline, quotes, tables, totals that depend on it) so the document stays
   consistent. Change nothing else.
2. TONE (strip the spin). Rewrite management's quotes and any adjectives or adverbs in the narrative
   ("record", "exceptional", "strong momentum", "we are thrilled") into flat, neutral wording. Keep every
   number, fact, table and the guidance exactly as they are. Do not add or remove facts.
3. ANON (hide the name). Replace the company name, ticker, product and brand names, executive names,
   headquarters city and website with neutral placeholders ("the Company", "Product A", "the CEO",
   "a US city"). Keep every number and fact. Also replace the name in the case header lines.

Only edit the press-release sections and the header lines that name the company; keep the case id,
the question, the price run-up lines and the section headings as they are.

Write four files (use the paths you were given):
- <base>_flip.md, <base>_tone.md, <base>_anon.md: each a complete edited copy of the case file.
- <base>_edits.json: {"case_id": "...",
    "flip_fact": "<what you changed, from -> to, in one sentence>",
    "flip_expected": "towards beat" or "towards lag" (which way the flip should move a sensible call),
    "tone_examples": ["<2-3 before -> after examples>"],
    "anon_placeholders": {"<original>": "<placeholder>", ...}}
