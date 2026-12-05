# FAKECO bear panel (A6, v0 worked example: FAKE SAMPLE, FakeCo is made up)

<!-- Built 2026-11-09 from agents/inputs/A6.md only (thesis + fact base + macro).
     Each persona was run on its own, in a fresh context, and never saw the first read, estimates,
     variant note or the other personas. The Rebuttal lines are left for you. -->

## The macro bear
Argument: FakeCo is a long-duration, cash-hungry growth stock, and if funding gets tighter the market will stop paying for capacity that is not live yet.
Evidence: The build-out now leans on outside money: the filing added "the issuance of additional equity or convertible notes" as a funding source [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]. Only 131 MW of 612 MW contracted is live [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt].
Source: F6, F10 in the fact base.
Falsification test: High-yield credit spreads (FRED series BAMLH0A0HYM2) tighten over the next 3 months while FakeCo funds the build without new equity.
Probability: 25%
Rebuttal: (FAKE stand-in for your words) Funding risk is real; I add a kill rule on any new equity issue before 2027-03-31.

## The forensic short seller
Argument: The new GPU-backed loans have covenants, and a margin squeeze could trip them, forcing early repayment just when cash is needed for the build.
Evidence: "We have entered into GPU-backed financing arrangements that contain covenants which, if breached, could require early repayment." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] The covenant levels and loan size are not disclosed (fact base: Not found).
Source: F11; risk factor ADDED between the Q2 and Q3 10-Q.
Falsification test: The next 10-Q or an 8-K discloses the covenant terms, and they leave room for gross margin to fall a further 5 points without a breach.
Probability: 30%
Rebuttal: (FAKE stand-in for your words) I can't rebut this without the covenant terms, so it becomes a review trigger until they are disclosed.

## The competitor's CEO
Argument: We will match FakeCo's speed and price below them; their margin is already slipping, which tells me their premium is not holding.
Evidence: Gross margin went from 41.3% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] to 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] in one quarter, and management stopped guiding it: "We are not going to guide to gross margin by quarter." [src: 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt]
Source: F2, F3, F8.
Falsification test: Gross margin is at or above the Q3 level of 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] in the Q4 print on 2027-02-25 while revenue per live MW holds.
Probability: 35%
Rebuttal: (FAKE stand-in for your words) The margin dip is start-up cost on new halls; the gross margin kill rule in the rules sheet tests exactly this.

## The customer
Argument: As the largest customer I am cutting my share with FakeCo and spreading work across several suppliers, and I will use that to renegotiate price.
Evidence: The largest customer's share fell from 61% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] to 47% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] of revenue in one quarter.
Source: F4, F5.
Falsification test: The largest customer's dollar revenue (share times revenue) is flat or up in Q4, which would mean the share fell only because others grew.
Probability: 20%
Rebuttal: (FAKE stand-in for your words) The share fell because new customers were added; I will check the dollar figure at the Q4 print.

## The short who was right
Argument: Written 12 months from now, after the trade lost 30% [skip]: the capacity arrived late, the margin kept sliding, and the company sold new shares to fund the gap.
Evidence: The gap between contracted and live capacity was already wide: "We had 612 MW of contracted capacity, of which 131 MW was live." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] The funding language had already shifted to equity and convertibles (F10).
Source: F6, F10.
Falsification test: Live capacity reaches at least 200 MW [skip] by 2027-03-31 with no new share issuance (test threshold, not data).
Probability: 25%
Rebuttal: (FAKE stand-in for your words) Late capacity is the main risk; the upgrade trigger needs live capacity first, so I don't act before it shows.
