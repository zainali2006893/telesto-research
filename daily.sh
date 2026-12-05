#!/bin/bash
# The pod's daily mechanical run: fetch new data, file it, collect free alternative data, then check every rules sheet.
# Read-only research and alerts. Nothing here places or suggests a trade.
# Run by hand with:  bash daily.sh
cd "$(dirname "$0")"
echo "== Collector =="; python3 tools/collector.py sec --days 30 || echo "(SEC fetch had a problem; carrying on)"
python3 tools/collector.py macro || echo "(FRED fetch had a problem; carrying on)"
echo "== Alpaca (read-only: prices, positions, implied moves) =="; python3 tools/market.py refresh || echo "(Alpaca not linked or had a problem: ./pod setup alpaca)"
echo "== Filer ==";     python3 tools/filer.py || echo "(some files left in inbox/; see reasons above)"
if [ -f trackers.json ]; then
  echo "== Trackers =="; python3 tools/trackers.py run || echo "(a tracker had a problem; carrying on)"
  python3 tools/trackers.py digest --save > /dev/null && echo "Tracker digest saved in data/trackers/"
fi
echo "== Monitor ==";   python3 tools/monitor.py --save
echo "== Weekly review (Sundays) =="; python3 tools/review.py weekly --if-sunday
echo "== Dashboard =="; python3 tools/dashboard.py
