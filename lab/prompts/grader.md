# Grade the reasoning in analyst traces (outcome unknown)

You will read several written traces. Each is one analyst agent's call on how a stock would trade on
the day of its results, with its reasoning. Nobody knows the outcome yet; grade only the quality of the
reasoning, not whether you agree with the call. You may open the case file each trace refers to
(lab/cases/<ID>.md) to check facts. Do not use web search, web fetch or any other file.

For each trace, score these markers (based on the Forecasting Research Institute's study of what makes
written forecast rationales accurate), each 0 = absent, 1 = partly, 2 = clearly present:
- base_rate: uses a reference class or base rate (how prints like this usually trade)
- causal: states a cause-and-effect chain from the numbers to the price
- expectations: says what the price already assumed going in, with evidence
- alternatives: considers the other side, or a reason it could be wrong, seriously
- quantified: sizes the move and ties the size to the evidence
- data_true: every figure quoted matches the case file (2 = all checked fine, 0 = an invented or wrong figure)
- independent: tests management's framing rather than repeating it as fact
And two warning flags, 0 or 1:
- overconfident: certainty out of line with the evidence (for example probability above 0.8 or below 0.2 on mixed evidence)
- invented_consensus: quotes a consensus or expectation number that is not in the case file
Then quality: 0 to 10, your overall grade of how far you would trust this reasoning.

Write one JSON object to the output path you were given:
{"grades": [{"trace": "<trace id>", "base_rate": 0, "causal": 0, "expectations": 0, "alternatives": 0,
  "quantified": 0, "data_true": 0, "independent": 0, "overconfident": 0, "invented_consensus": 0,
  "quality": 0, "note": "<one sentence on the biggest strength or flaw>"}, ...]}
