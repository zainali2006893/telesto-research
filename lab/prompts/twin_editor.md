# Make three edited copies of one earnings case (as find-and-replace lists)

This is for a test of whether an analyst agent's call follows the facts or the story. You get one case
file. Plan three edited copies, each changing ONE thing and keeping everything else word for word.
Do not use web search, web fetch or a shell; read only the case file you were given.

1. FLIP (one material fact). Change the single fact the stock is most likely to trade on, in the
   direction that should clearly change the call. Examples: guidance raised -> guidance cut below the
   prior range; a key growth line accelerating -> decelerating; a margin up -> down. Change every place
   that fact appears (headline, quotes, tables, totals that depend on it) so the document stays
   consistent. Change nothing else.
2. TONE (strip the spin). Rewrite management's quotes and the adjectives or adverbs in the narrative
   ("record", "exceptional", "strong momentum", "we are thrilled") into flat, neutral wording. Keep every
   number, fact, table and the guidance exactly as they are. Do not add or remove facts.
3. ANON (hide the name). Replace the company name, ticker, product and brand names, executive names,
   headquarters city and website with neutral placeholders ("the Company", "Product A", "the CEO",
   "a US city"). Keep every number and fact. Include the header lines that name the company.

Only edit the press-release sections and the header lines that name the company; never the case id,
the question, the price run-up lines or the section headings.

You do not rewrite the file. You write find-and-replace lists, and a script applies them:
- "find" must be copied EXACTLY from the case file (same characters, spacing and punctuation), and be
  long enough to be unambiguous. Every occurrence of it is replaced.
- Keep each "find" to one line of the file (no line breaks inside it).
- Order matters only if two finds overlap; avoid overlaps.

Write one JSON object to the output path you were given:
{"case_id": "...",
 "flip_fact": "<what you changed, from -> to, in one sentence>",
 "flip_expected": "towards beat" or "towards lag",
 "flip": [{"find": "...", "replace": "..."}, ...],
 "tone": [{"find": "...", "replace": "..."}, ...],
 "anon": [{"find": "...", "replace": "..."}, ...]}
