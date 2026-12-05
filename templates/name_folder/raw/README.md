# Raw inputs: never edit

Put every incoming file in a folder named for the day it arrived, e.g. raw/2026-12-05/.
Never change or delete a file once it's here. Corrections arrive as a NEW file on a new date.

After adding files run:  python tools/raw_guard.py lock names/TICKER
That fingerprints them and makes them read-only. The Checker fails any memo if a locked file changes.

Suggested file names: TICKER_SOURCE_TYPE_PERIOD.ext, e.g. CBRS_SEC_10Q_2026Q3.htm, CBRS_BBG_EE_consensus.csv
