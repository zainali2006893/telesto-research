# Desk: files for the whole book (not one name)

| File | Who writes it | What |
|---|---|---|
| worldview.md | you | your beliefs, each tied to live ideas (A0 challenges it; only you edit it) |
| bottleneck_map.md | you | your map of constraints: who owns them, who pays, what loosens them (agents and the screener read it; only you edit it) |
| supply_chain_map.md | you | who sells to whom, shared bottlenecks and unit-economics hooks, one ### TICKER block per company (read-throughs follow these links; only you edit it) |
| private_marks.csv | you (via `tools/trackers.py add-mark`) | private company valuation marks, each with a source |
| calendar.csv | you | dated events: date,ticker,event,what_it_tests,source |
| x_log.csv | you (or `python3 tools/xlog.py add URL "summary" TICKERS`) | posts worth keeping from X: date,account,url,summary,tickers |
| x_accounts.csv | you | the X accounts you follow for the pod: handle,url,added,note (A1 reads it; the Desk page links them) |
| sparring/ | A0 | daily sparring logs and the monthly worldview review |
| radar/ | A1 | weekly radar cards and the hedge note |
| map_coach/ | A10 | the map coach's log: questions asked, facts fetched (with links), questions left open |
| primers/ | tools/primer.py | State of the stack packets, one layer each |
| inputs/ | agent_inputs.py | input bundles for A0, A1 and A10 (rebuilt every run) |
