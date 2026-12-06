# FAKECO bear panel (A6, v0 worked example: FAKE SAMPLE, FakeCo is made up)

<!-- Built 2026-11-09 from agents/inputs/A6.md only (thesis + fact base + macro).
     All five personas were written in one pass, each with a different argument; none saw the first read,
     estimates or variant note. The Rebuttal lines are left for you. -->

## The macro bear
Argument: FakeCo is a long-duration, cash-hungry growth stock, and if funding gets tighter the market will stop paying for capacity that is not live yet.
Evidence: The build-out now leans on outside money: the filing added "the issuance of additional equity or convertible notes" as a funding source [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt]. Only 131 MW of 612 MW contracted is live [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt].
Source: F6, F10 in the fact base.
Reasoning:
1. The thesis needs FakeCo to keep building capacity before that capacity earns money.
2. The filing now names new shares or convertible notes as a way to pay for the build, so the build depends on outside money.
3. Most of the contracted capacity is not live yet, so investors are paying today for revenue that arrives later.
4. When funding gets tighter, the market pays less for profits that are far away, and companies that need new money get hit first.
5. Weakest link: funding may stay easy; that is what the falsification test checks.
Falsification test: High-yield credit spreads (FRED series BAMLH0A0HYM2) tighten over the next 3 months while FakeCo funds the build without new equity.
Probability: 25%
Rebuttal: (FAKE stand-in for your words) Funding risk is real; I add a kill rule on any new equity issue before 2027-03-31.

## The forensic short seller
Argument: The new GPU-backed loans have covenants, and a margin squeeze could trip them, forcing early repayment just when cash is needed for the build.
Evidence: "We have entered into GPU-backed financing arrangements that contain covenants which, if breached, could require early repayment." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] The covenant levels and loan size are not disclosed (fact base: Not found).
Source: F11; risk factor ADDED between the Q2 and Q3 10-Q.
Reasoning:
1. The filing added a new risk: GPU-backed loans with covenants (promises to the lender, such as keeping profits above a level).
2. If gross margin keeps falling, FakeCo could break a covenant.
3. A broken covenant can force early repayment, which takes cash away from the build just when it is needed.
4. The covenant levels are not disclosed, so nobody outside can tell how close the edge is.
5. Weakest link: the covenants may be loose; the test asks for the terms.
Falsification test: The next 10-Q or an 8-K discloses the covenant terms, and they leave room for gross margin to fall a further 5 points without a breach.
Probability: 30%
Rebuttal: (FAKE stand-in for your words) I can't rebut this without the covenant terms, so it becomes a review trigger until they are disclosed.

## The competitor's CEO
Argument: We will match FakeCo's speed and price below them; their margin is already slipping, which tells me their premium is not holding.
Evidence: Gross margin went from 41.3% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] to 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] in one quarter, and management stopped guiding it: "We are not going to guide to gross margin by quarter." [src: 2026-11-04/FAKECO_TRANSCRIPT_2026Q3.txt]
Source: F2, F3, F8.
Reasoning:
1. A premium price lasts only while nobody else can match the product.
2. Gross margin fell in one quarter, which is what you would see if the premium is being competed away.
3. Management stopped guiding gross margin by quarter, which usually happens when they expect it to move around.
4. So a rival matching speed at a lower price is the simplest story that fits both facts.
5. Weakest link: the dip could be start-up cost on new halls rather than price pressure.
Falsification test: Gross margin is at or above the Q3 level of 38.4% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] in the Q4 print on 2027-02-25 while revenue per live MW holds.
Probability: 35%
Rebuttal: (FAKE stand-in for your words) The margin dip is start-up cost on new halls; the gross margin kill rule in the rules sheet tests exactly this.

## The customer
Argument: As the largest customer I am cutting my share with FakeCo and spreading work across several suppliers, and I will use that to renegotiate price.
Evidence: The largest customer's share fell from 61% [src: 2026-08-05/FAKECO_SEC_10Q_2026Q2.txt] to 47% [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] of revenue in one quarter.
Source: F4, F5.
Reasoning:
1. One customer was most of FakeCo's revenue, so that customer has a lot of pricing power.
2. Its share of revenue fell sharply in one quarter.
3. A big buyer that spreads work across suppliers usually does it to push prices down.
4. Lower prices from the biggest customer would hit the premium the thesis depends on.
5. Weakest link: the share may have fallen only because new customers were added; the test checks the dollar figure.
Falsification test: The largest customer's dollar revenue (share times revenue) is flat or up in Q4, which would mean the share fell only because others grew.
Probability: 20%
Rebuttal: (FAKE stand-in for your words) The share fell because new customers were added; I will check the dollar figure at the Q4 print.

## The short who was right
Argument: Written 12 months from now, after the trade lost 30% [skip]: the capacity arrived late, the margin kept sliding, and the company sold new shares to fund the gap.
Evidence: The gap between contracted and live capacity was already wide: "We had 612 MW of contracted capacity, of which 131 MW was live." [src: 2026-11-04/FAKECO_SEC_10Q_2026Q3.txt] The funding language had already shifted to equity and convertibles (F10).
Source: F6, F10.
Reasoning:
1. Looking back from a loss, the most likely path is the one where the three risks above happen together.
2. Capacity arrives late, so revenue misses the Street's timing.
3. Margin keeps sliding while the build costs keep coming, so cash runs short.
4. The company sells new shares to fill the gap, and existing holders are diluted.
5. Weakest link: any one of these can fail to happen; the test needs capacity on time and no new shares.
Falsification test: Live capacity reaches at least 200 MW [skip] by 2027-03-31 with no new share issuance (test threshold, not data).
Probability: 25%
Rebuttal: (FAKE stand-in for your words) Late capacity is the main risk; the upgrade trigger needs live capacity first, so I don't act before it shows.
