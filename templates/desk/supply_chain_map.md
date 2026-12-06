# Supply-chain map (YOURS ALONE: you write every word; agents and tools only read it)

<!--
Who sells to whom across the stack, which bottlenecks names share, and which unit-economics numbers
tell you the link is moving. You fill it in. Nothing here is filled in for you on purpose.

How the pod uses it (it only reads it):
- tools/read_throughs.py: when a company on this map files, reports or prints Taiwan monthly revenue,
  it logs the facts for every name you linked to it (names/TICKER/agents/read_throughs.md). Facts only.
- A9 (link hunter) judges what a read-through might mean for the next 1 to 3 months, after your first read.
- The map coach (A10) asks you questions about it: gaps, links you haven't made, who loses. It never fills it in.
- tools/primer.py packs one layer into a "State of the stack" packet for your own write-up.
- tools/supply_map.py check lists gaps (names not on the map, one-sided links). It never edits this file.

Format (the parser reads only this; everything else is free text for you):
  ## <layer heading>                 any of your five layers, in your own words
  ### TICKER                         one block per company, CAPITALS
  Suppliers: TICKER, TICKER          who it buys from
  Customers: TICKER, TICKER          who buys from it
  Peers: TICKER                      who it competes with
  Shared bottlenecks: thing, thing   the scarce inputs it depends on (free words)
  Unit-economics hooks: thing        numbers that show the link moving (e.g. tracker:<series>, a metric name)
  Why: ...                           your reasoning, in your words (optional)

Tickers: US tickers in CAPITALS. A Taiwanese company is TW:<code> (e.g. TW:2330), so its monthly
revenue print reaches the names you link it to. A company without a ticker: write its name in
CAPITALS with no spaces (e.g. PRIVATELAB). A company only reaches you if it has a names/ folder or a
TW: code; add names you care about as Radar names.

A made-up example (FAKE):
  ### FAKECO
  Suppliers: FAKECHIP, TW:9999
  Customers: FAKELAB
  Peers: FAKEB
  Shared bottlenecks: grid power, accelerator supply
  Unit-economics hooks: revenue per MW, tracker:gpu:fake-h100
-->

Date: YYYY-MM-DD

## 1. AI labs and hyperscalers

## 2. Neoclouds and compute

## 3. Semis and custom ASICs

## 4. Memory and storage

## 5. Networking, power and cooling

## Not placed yet

## Change log
