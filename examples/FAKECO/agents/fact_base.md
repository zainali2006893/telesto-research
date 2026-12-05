# FAKECO fact base (A2, v0 worked example: FAKE SAMPLE, FakeCo is made up)

Built: 2026-11-06 · Point in time: raw files up to 2026-11-04 · Checked: `python tools/check_agent_output.py A2 examples/FAKECO/agents/fact_base.md` = PASS

## Facts

| # | Topic | Claim | Value | Unit | Period | Exact quote | Source | Location |
|---|---|---|---|---|---|---|---|---|
| F1 | revenue | Quarterly revenue roughly tripled year on year | 1,034.2 [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | $ million | Q3 2026 | "Revenue was $1,034.2 million for the three months ended September 30, 2026, compared to $341.7 million for the same period last year." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part I, Item 2 (MD&A) |
| F2 | margins | Gross margin fell from the prior quarter | 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | % | Q3 2026 | "Gross margin was 38.4%." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part I, Item 2 (MD&A) |
| F3 | margins | Prior-quarter gross margin, for comparison | 41.3% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] | % | Q2 2026 | "Gross margin was 41.3%." [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] | 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt | Part I, Item 2 (MD&A) |
| F4 | customers | Largest customer share of revenue | 47% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | % of revenue | Q3 2026 | "Our largest customer accounted for 47% of revenue." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part I, Item 2 (MD&A) |
| F5 | customers | Largest customer share a quarter earlier | 61% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] | % of revenue | Q2 2026 | "Our largest customer accounted for 61% of revenue." [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] | 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt | Part I, Item 2 (MD&A) |
| F6 | capacity | Contracted vs live capacity | 612 / 131 [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | MW | 30 Sep 2026 | "We had 612 MW of contracted capacity, of which 131 MW was live." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part I, Item 2 (MD&A) |
| F7 | capacity | Management target for live capacity | 300 [src: 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt] | MW | end of 2027 | "We expect to have more than 300 MW live by the end of next year." [src: 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt] | 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt | Prepared remarks, CEO |
| F8 | guidance | Management stopped guiding gross margin by quarter | none [skip] | n/a | Q3 2026 call | "We are not going to guide to gross margin by quarter." [src: 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt] | 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt | Q&A, CEO answer to first question |
| F9 | guidance | A quarter earlier they did guide gross margin | 40% [src: 2026-08-05/FAKECO_TRANSCRIPT_2026Q2.txt] | % | rest of 2026 | "We expect gross margin to stay above 40% for the rest of the year." [src: 2026-08-05/FAKECO_TRANSCRIPT_2026Q2.txt] | 2026-08-05/FAKECO_TRANSCRIPT_2026Q2.txt | Prepared remarks, CFO |
| F10 | funding | Build-out may now be funded with new equity or convertibles | n/a [skip] | n/a | Q3 2026 | "existing credit facilities and the issuance of additional equity or convertible notes" [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part II, Item 1A (Risk Factors) |
| F11 | debt | New GPU-backed financing with covenants | n/a [skip] | n/a | Q3 2026 | "We have entered into GPU-backed financing arrangements that contain covenants which, if breached, could require early repayment." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] | 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt | Part II, Item 1A (Risk Factors) |

## What changed since the last filing (Q2 10-Q to Q3 10-Q)

From `python tools/filing_diff.py ... --risk-factors` (mechanical), then each change quoted:

- ADDED risk factor: GPU-backed financing with covenants (F11).
- EDITED risk factor: capacity funding now includes "issuance of additional equity or convertible notes" (F10). It previously said operating cash flow and credit facilities only.
- Gross margin guidance: given on the Q2 call (F9), withdrawn on the Q3 call (F8).

## Not found (looked for, not in the files)

- Contract terms, prices per MW, contract length: not disclosed in these files.
- Customer names: not disclosed.
- Debt amounts and covenant levels for the GPU-backed financing: not disclosed. Look in the 10-Q exhibits or an 8-K.

## Dropped (could not quote word for word)

- None this run.
