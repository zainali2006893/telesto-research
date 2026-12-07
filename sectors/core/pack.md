# Core pack (every company, any sector)

Read this for every name. It holds no facts about any company. Facts about a company live only in
its `names/<TICKER>/` folder. A sector pack (if the name has one) adds to this; it never replaces it.

## 1. Questions every name gets, whatever it sells

1. **How does it make money?** One sentence: who pays, for what, how often.
2. **Unit economics.** What does one unit (a customer, a store, a wafer, a loan, a MW) earn, and what does it cost?
3. **Customers.** How concentrated? Who could leave, and what would it cost them to leave?
4. **Competition.** Who takes share or margin from whom? (A1's "who loses?" question runs both ways.)
5. **Capital.** How much money does growth need, and where does it come from (cash flow, debt, new shares)?
6. **Management.** Do they hit their own guidance? Did their key phrases change between calls?
7. **Share supply.** Lockups, converts, warrants, buybacks, index changes.
8. **What the price assumes.** The reverse DCF (or the valuation tool the sector pack names).

## 2. Is the company a grower, a cyclical, a compounder or a turnaround?

Say which before you argue. The same number means different things:
- **Grower**: the debate is how long growth lasts. Base rates below are the reality check.
- **Cyclical**: the debate is where we are in the cycle. Peak margins look cheap; trough margins look dear.
- **Compounder**: the debate is whether returns on capital hold. Small changes in margin matter most.
- **Turnaround / distressed**: the debate is the balance sheet and time. Covenants and maturities first.
- **Financials, REITs, pre-revenue biotech, commodity producers**: different valuation tools (section 4).

## 3. Base rates (outside view)

Use these to ask "how often does this actually happen?", never as a cited fact in a memo.

| Base rate | Number | Source (checked 2026-12-05) |
|---|---|---|
| Share of companies (all sizes) growing sales above 45% a year for 5 years | 1.3% | Mauboussin & Callahan, *The Base Rate Book* (Credit Suisse, 2016), Exhibit 2, p. 22 |
| Share growing sales 25% to 35% a year for 5 years | 2.9% (1.9% + 1.0%) | same, Exhibit 2 |
| Share growing sales 15% to 25% a year for 5 years | 9.1% (6.0% + 3.1%) | same, Exhibit 2 |
| Average 5-year sales growth, all companies | 6.9% a year (standard deviation 12.3%) | same, Exhibit 2 |
| Companies with $1.25bn to $2bn sales: share growing above 45% a year for 5 years | 0.7% | same, Exhibit 4, p. 24 |
| Companies with $1.25bn to $2bn sales: share growing 20% to 25% a year for 5 years | 3.4% | same, Exhibit 4 |
| Profitability persistence: 5-year correlation of gross profit / assets | 0.82 ("start with last year's profitability and seek reasons to move away from it") | same, p. 35 to 36 |

Source PDF: https://josephnoko.com/wp-content/uploads/2024/04/The-Base-Rate-Book-Michael-Mauboussin.pdf
How to use: if the reverse DCF says the price needs 30% a year for 5 years, the base rate says only
about 3 in 100 companies have done that. That alone is no reason to short. It sets the bar the thesis must clear.

## 4. Which valuation tool fits

| Business | Tool | Notes |
|---|---|---|
| Most operating companies | `tools/reverse_dcf.py` | revenue growth x margin; works for growers and compounders |
| Cyclicals | reverse DCF on mid-cycle margin | never plug peak or trough margin as the target |
| Banks, insurers | price / book vs return on equity | reverse DCF does not fit: debt is their raw material |
| REITs | price / FFO, price / NAV | |
| Pre-revenue biotech | risk-adjusted NPV per drug | probability of approval by phase |
| Commodity producers | NAV at the futures strip | the commodity price is the thesis |

## 5. Macro channels (for the macro bear and A9)

Which macro series hurts THIS kind of business most:
- Long-duration growers: real yields (FRED DGS10 minus inflation expectations), equity risk appetite.
- Borrowers and capital-hungry builders: high-yield spreads (FRED BAMLH0A0HYM2), financial conditions (NFCI).
- Cyclicals: new orders, inventories, the customers' own capital spending.
- Consumer names: real income, credit card delinquencies, sentiment.
- Financials: the yield curve (T10Y2Y), credit losses.

## 6. Free data every name can use

- SEC filings, Form 4 insider trades, Form D private raises (the Collector and `tools/trackers.py form_d`).
- FRED macro series (the Collector).
- Wikipedia page views and Google Trends: attention, consumer interest (`tools/trackers.py`).
- Company job boards (Greenhouse, Lever, Ashby): hiring speed and mix (`tools/trackers.py jobs`).
- Prediction markets (Polymarket, Kalshi): the crowd's probability on dated events (`tools/trackers.py`).
- Private company marks: funding rounds, tenders, fund marks (`desk/private_marks.csv`).
