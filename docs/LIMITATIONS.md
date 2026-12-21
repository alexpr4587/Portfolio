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
- Phases 2–6 in `backend/app/` are placeholders; research notebooks are not connected to the UI/backend.
