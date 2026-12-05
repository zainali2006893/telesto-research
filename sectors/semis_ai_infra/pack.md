# Semis and AI infrastructure pack

For: chip designers, foundries, memory, equipment, networking and optics, servers, neoclouds (GPU
clouds), AI labs, and data-centre power and real estate. Read the core pack first; this adds to it.
No company facts here: those live in `names/<TICKER>/`.

## 1. The questions that matter in this sector

1. **Where in the stack?** Chips, memory, networking, servers, power, cloud capacity, or models? Money
   and bottlenecks move between layers; say which layer this name is in. (Zain's own bottleneck map,
   `desk/bottleneck_map.md`, is the reference; agents never edit it.)
2. **Cycle or structure?** Is demand rising because of a lasting shift or because customers are building
   inventory or capacity ahead of need? Check inventory days, book-to-bill and customers' capex guidance.
3. **Who is the real customer?** A handful of hyperscalers and labs buy most AI hardware. Concentration
   in the customer's 10-K is often clearer than in the supplier's.
4. **Live vs contracted (neoclouds).** MW or GPUs earning today vs signed for later. Revenue per live MW.
5. **Depreciation life (neoclouds, hyperscalers).** What life is assumed for GPUs and servers? A longer
   life flatters margins. Check the accounting policy note and any change in it.
6. **Financing.** GPU-backed loans, take-or-pay contracts, customer prepayments, vendor financing (a
   supplier funding its own customers). Who carries the risk if rental prices fall?
7. **Price of the output.** $ per GPU-hour, $ per million tokens. Falling prices can be good (more
   usage) or bad (lower returns on capital already spent); say which for this name.
8. **Supply bottlenecks.** Advanced packaging, HBM, power, transformers, optics. Who owns the bottleneck
   earns the margin until it loosens.

## 2. Metrics (use these names in metrics.csv and rules sheets)

book-to-bill · inventory days · data center revenue · live capacity MW · contracted capacity MW ·
revenue per MW · RPO · capex · GPU hourly price. Add more per name; keep names identical across files.

## 3. Free data (and which tracker collects it)

| What | Where (free) | Tracker |
|---|---|---|
| Model token usage share by lab and model | OpenRouter data API (free account key) | `openrouter_usage` |
| Price per million tokens by model | OpenRouter public model list (no key) | `openrouter_prices` |
| Open-model downloads by lab | Hugging Face public API (no key) | `huggingface` |
| GPU rental prices | Vast.ai marketplace (free account key); also SemiAnalysis and Silicon Data public index pages, logged by hand | `gpu_prices`, `add` |
| Hiring by AI labs and neoclouds | Greenhouse / Lever / Ashby job boards (no key) | `jobs` |
| Private lab valuations | funding announcements, tenders, Form D, fund marks | `private_marks`, `form_d` |
| Dated AI events (IPOs, model launches, policy) | Polymarket, Kalshi (no key) | `polymarket`, `kalshi` |
| TSMC monthly revenue | TSMC investor relations, around the 10th of each month | log by hand with `add` |
| Taiwan ODM monthly sales (Quanta, Wistron, Foxconn) | company IR pages, monthly | log by hand with `add` |
| Korea chip exports (first 10 and 20 days of each month) | Korea Customs Service / MOTIE releases | log by hand with `add` |
| Industry chip sales | SIA monthly press release (WSTS data) | log by hand with `add` |
| Hyperscaler capex | their 10-Qs and calls (Collector pulls the 10-Qs) | metrics.csv |
| Grid connection queues | ERCOT, PJM public queue reports | log by hand with `add` |

## 4. Base rates (outside view; background, not memo facts)

| Base rate | Number | Source (checked 2026-12-05) |
|---|---|---|
| Worldwide chip sales, 2023 vs 2022 | down 8.2% (a normal down-cycle year, not a crisis) | SIA press release, Feb 2024: https://www.semiconductors.org/?p=26359 |
| Core growth base rates also apply (section 3 of core) | about 1 in 100 companies grows sales above 45% a year for 5 years | core pack |

Add base rates here as you verify them (memory price peak-to-trough, equipment orders in a downturn,
GPU rental price falls after a new generation ships). Each needs a source link and the date checked.

## 5. Typical bear channels in this sector

- Customers' capex guidance cut or "digestion" (a pause after a build-out).
- Inventory building in the channel while the company reports record revenue.
- Rental or token prices falling faster than costs; assets financed at old prices.
- Customer concentration: one lab or hyperscaler pausing.
- New supply (a rival's chip, in-house chips at hyperscalers) breaking pricing power.
- Power or packaging bottleneck capping growth regardless of demand.
- Export controls and China exposure.

## 6. Valuation notes

`reverse_dcf.py` fits. For memory and equipment, use a mid-cycle target margin. For neoclouds, the target
margin depends on the GPU depreciation life: state the life you assume next to the margin.
