#!/bin/bash
# The pod's daily mechanical run: fetch new data, file it, collect free alternative data, then check every rules sheet.
# Read-only research and alerts. Nothing here places or suggests a trade.
# Run by hand with:  bash daily.sh
cd "$(dirname "$0")"
echo "== Collector =="
if python3 tools/collector.py sec-ready > /dev/null; then
  python3 tools/collector.py sec --days 30 || echo "(SEC fetch had a problem; carrying on)"
  python3 tools/collector.py xbrl || echo "(SEC XBRL fetch had a problem; carrying on)"
  python3 tools/capex_ledger.py fetch > /dev/null && echo "Capex ledger updated (big buyers' capex vs suppliers' revenue)" || echo "(capex ledger fetch had a problem; carrying on)"
else
  echo "**********************************************************************"
  echo "  SEC steps SKIPPED: the SEC contact isn't set."
  echo "  Run this once:  ./pod setup sec      (your name and email; sent only to sec.gov)"
  echo "**********************************************************************"
fi
python3 tools/collector.py macro || echo "(some macro series were skipped; their last saved copies are kept. A free FRED key fixes most: README 1b)"
echo "== Alpaca (read-only: prices, positions, implied moves) =="; python3 tools/market.py refresh || echo "(Alpaca not linked or had a problem: ./pod setup alpaca)"
echo "== Idea universe (daily closes for stocks you do not follow yet) =="; python3 tools/ideas.py fetch || echo "(universe prices skipped)"
echo "== Idea universe SEC numbers (weekly per company) =="; python3 tools/idea_screens.py fetch || echo "(SEC numbers for the idea universe skipped)"
echo "== Filer ==";     python3 tools/filer.py || echo "(some files left in inbox/; see reasons above)"
echo "== Short-side data (FINRA, SEC fails, implied borrow) =="; python3 tools/collector.py short || echo "(short data had a problem; carrying on)"
python3 tools/short_panel.py all --save > /dev/null && echo "Short panels saved in names/*/packet/"
echo "== Guidance ledgers =="; python3 tools/guidance.py all || echo "(a guidance.csv row failed its cite-or-drop check: see names/*/packet/guidance_check.md)"
echo "== What changed (calls, reports, footnotes, insiders) =="; python3 tools/changes.py all > /dev/null || echo "(what-changed lists: one name failed)"
echo "== Trackers (incl. Taiwan monthly revenue from the sector packs) =="
python3 tools/trackers.py run || echo "(a tracker had a problem; carrying on)"
python3 tools/trackers.py digest --save > /dev/null && echo "Tracker digest saved in data/trackers/"
echo "== Seeded metrics checked against raw/ =="; python3 tools/metrics_check.py all --save > /dev/null || echo "(metrics check had a problem; carrying on)"
echo "== Evidence ledger (facts checked word for word against raw/) =="; python3 tools/ledger.py build || echo "(ledger rebuild had a problem; carrying on)"
echo "== Connections (links between your themes, map and filings) =="; python3 tools/connections.py build || echo "(connections build had a problem; carrying on)"
echo "== Read-throughs (facts from companies linked on your supply-chain map) =="
python3 tools/read_throughs.py build || echo "(read-throughs had a problem; carrying on)"
echo "== Idea screens (free; the pitch writer runs from the Ideas tab) =="; python3 tools/ideas.py screen || echo "(idea screens had a problem; carrying on)"
echo "== Competition inside your themes (share, pricing power, capacity) =="; python3 tools/competition.py build || echo "(competition build had a problem; carrying on)"
echo "== Valuation logs (any change to your assumptions made outside the app) =="; python3 tools/valuation.py all --record > /dev/null || echo "(valuation log had a problem; carrying on)"
echo "== Monitor ==";   python3 tools/monitor.py --save
echo "== Weekly review (Sundays) =="; python3 tools/review.py weekly --if-sunday
echo "== Dashboard =="; python3 tools/dashboard.py
python3 tools/daily_run.py --mark   # the app sees today as done and won't run it again
