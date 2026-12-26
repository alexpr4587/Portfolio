# Limitations

This research stack is exploratory and subject to the following limitations. These are not disclosed to make the results look better; they are disclosed so no number is mistaken for a production guarantee.

## Data
- The frozen snapshot is current-vintage yfinance data through 2026-12-18, not point-in-time. Metadata, market caps, statements, bid/ask, and average volume are current-vintage unless a config explicitly documents a fallback.
- Survivorship bias is present in the yfinance universe. Moving to a point-in-time, survivorship-free DATABANK extract is a stated prerequisite for production conclusions.
- Revenue geography is not available in the snapshot and is not fabricated.
- ETF holdings are top-10 excerpts/fixtures, not complete holdings.
- Statements lack SEC `filed` dates and accession numbers.

## Models
- Phase 3 risk book is constant-weight and hindsight: daily reset to fixed target weights, no flows, no costs. It is a diagnostic, not an investable strategy.
- VaR/ES are method-dependent. Cornish-Fisher 1D 99% is rejected when `|z_CF| > 4.0`; overlapping 21-day windows overstate effective sample size.
- ETF factor proxies are approximate and are not labeled official Fama-French factors.
- Phase 6 results are illustrative on an eight-name sample; a single train/test split is used.
- Neural/surrogate models are small and under-trained relative to production standards.

## Inference
- No strategy result is claimed to achieve a target Sharpe or return out of sample. In-sample max-Sharpe figures are explicitly labeled as such.
- “Built” means implemented and executed with tests, not production-grade or profitable.
- “Partial” means a foundation exists but a key piece (point-in-time data, costs, OOS validation, or fuller model) is missing.
- Phase 5 backtest “bands beat monthly” is sample-specific, not a universal rule.

## Scope
- Not a trading system: no order endpoints; nothing is wired to IBKR or a brokerage account.
- Not a buy list or price target: Phase 4 implied-growth figures are expectations embedded in prices under stated assumptions.
- The dashboard's Phase 2–6 pipeline runs on the book of record and local price data: it computes what the data supports and shows explicit coverage warnings otherwise (e.g. no fundamentals source yet, short NAV history). The research notebooks are separate and not wired into the app.

## Dashboard (backend/app)
- Returns are snapshot-to-snapshot: TWR assumes cash flows occur at the end of their date and chains across missing days. With sparse snapshots this approximates true time-weighted return.
- Annualised return/volatility use elapsed calendar time and the observed snapshot frequency; VaR/ES are per snapshot interval, not necessarily one day.
- No FX conversion is performed. Positions and cash flows in non-base currencies are summed with an explicit warning, not converted.
- Construction weights and turnover cover only symbols with local price history; they are renormalised over that subset and `book_coverage` reports how much of the book is included.
- Component risk, correlations and benchmark-relative statistics use local price sources (position history, benchmark cache, DATABANK) and are unavailable when those are missing.
- The account shown is the one with the newest snapshot; there is no account switcher.
