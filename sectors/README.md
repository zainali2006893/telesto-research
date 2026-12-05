# Sector packs

The pod itself knows nothing about any sector. Everything sector-specific lives here, so the same
skills and tools work for a chip maker, a bank, a retailer or a drug company.

A **sector pack** is a short briefing that every agent reads alongside a name's files. It says which
numbers matter in that kind of business, where to find free data on them, which valuation tool fits,
and what usually happens (base rates). It never holds facts about one company: those live only in
`names/<TICKER>/`.

| Pack | Use for |
|---|---|
| `core/` | every name, always (loaded first, whatever the sector) |
| `semis_ai_infra/` | chips, memory, networking, neoclouds / GPU clouds, AI labs, data-centre suppliers |
| `_template/` | copy this to start a new sector |

Each pack has two files:
- `pack.md`: the briefing agents read (plain English).
- `pack.json`: the machine-readable bits tools use: benchmark ETFs, default KPI terms for call
  transcripts, metric names for `metrics.csv`, which free trackers are relevant, and the valuation tool.

## How a name gets its pack

Set the `sector` column for the name in `watchlist.csv` (for example `semis_ai_infra`). Blank means
core only. `python3 tools/new_name.py CBRS --sector semis_ai_infra` does this for you and seeds
`kpi_terms.txt` from the pack.

Then:
- `tools/agent_inputs.py` adds core + the name's pack to every agent's input bundle.
- `tools/packet.py` compares the price with SPY, QQQ and the pack's benchmark ETFs (SMH only for semis).
- `tools/collector.py prices` also fetches those benchmark ETFs.

Check what a name gets: `python3 tools/sector_pack.py show CBRS`. List packs: `python3 tools/sector_pack.py list`.
Check a pack you wrote: `python3 tools/sector_pack.py check`.

## Starting a new sector (e.g. banks)

1. `cp -r sectors/_template sectors/banks`
2. Fill in `pack.md` (the questions that matter, the data, the base rates with sources).
3. Fill in `pack.json` (keep the keys; lists can be short).
4. `python3 tools/sector_pack.py check` must print PASS.

Rules for packs: base rates carry a source link and the date you checked it. A number without a
source is deleted, same as everywhere else in the pod. Agents treat pack base rates as background
for asking questions, never as a cited fact in a memo (cite the original source file from `raw/` instead).
