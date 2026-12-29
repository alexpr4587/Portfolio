# Limitations

This research stack is exploratory and subject to the following limitations. These are not disclosed to make the results look better; they are disclosed so no number is mistaken for a production guarantee.

## Data
- The frozen snapshot is current-vintage yfinance data through 2026-12-18, not point-in-time. Metadata, market caps, statements, bid/ask, and average volume are current-vintage unless a config explicitly documents a fallback.
- Survivorship bias is present in the yfinance universe. Moving to a point-in-time, survivorship-free DATABANK extract is a stated prerequisite for production conclusions.
- Revenue geography is not available in the snapshot and is not fabricated.
- ETF holdings are top-10 excerpts/fixtures, not complete holdings.
- Statements lack SEC `filed` dates and accession numbers.
- The frozen snapshot is gitignored, so a clean clone cannot rerun the Phase 4–6 labs without copying or rebuilding it. Yahoo/yfinance data are not redistributed; the proposed redistribution-safe fix is a deterministic synthetic generator (fixed seed) rather than committing the downloaded snapshot. `Portfolio*.ipynb` pin their download end date to `config/research_config.yaml` instead of `datetime.today()`.

## Models
- Phase 3 risk book is constant-weight and hindsight: daily reset to fixed target weights, no flows, no costs. It is a diagnostic, not an investable strategy.
- VaR/ES are method-dependent. Cornish-Fisher 1D 99% is rejected when `|z_CF| > 4.0`; overlapping 21-day windows overstate effective sample size.
- ETF factor proxies are approximate and are not labeled official Fama-French factors.
- Phase 6 results are illustrative on an eight-name sample; a single train/test split is used.
- Neural/surrogate models are small and under-trained relative to production standards.
- Covariance is estimated from simple returns (`expm1(log returns)`), matching the simple-return P&L leg; log and simple covariance are no longer mixed.
- The research walk-forward uses 10 bps one-way costs on entry and rebalanced drift, but still omits slippage, market impact, commissions, and taxes.
- Sharpe is the canonical arithmetic daily-excess definition; the dashboard risk panel reports `sharpe_rf0` separately and labels it as rf = 0. Risk-free proxies prefer the 3-month bill (`^IRX`/FRED `DTB3`), fall back to `^TNX`, clamp 0–8%, and use a 3% constant only if all sources fail.

## Inference
- No strategy result is claimed to achieve a target Sharpe or return out of sample. In-sample max-Sharpe figures are explicitly labeled as such.
- “Built” means implemented and executed with tests, not production-grade or profitable.
- “Partial” means a foundation exists but a key piece (point-in-time data, costs, OOS validation, or fuller model) is missing.
- Phase 5 backtest “bands beat monthly” is sample-specific, not a universal rule.
- Dashboard walk-forward p-values are two-sided paired block-bootstrap values Holm-adjusted across three comparisons; a non-significant result is not evidence of no edge. The default universe is the current book held over history, which is selection-biased; pass an explicit universe for a cleaner test.
- Market-cap/fundamental metadata are current-vintage snapshot values, not point-in-time; they are suitable for static construction/description but not for historical backtest phases. The dashboard Black-Litterman prior is the current book weights, not market-cap weights.

## Scope
- Not a trading system: no order endpoints; nothing is wired to IBKR or a brokerage account.
- Not a buy list or price target: Phase 4 implied-growth figures are expectations embedded in prices under stated assumptions.
- The dashboard's Phase 2–6 pipeline runs on the book of record and local price data: it computes what the data supports and shows explicit coverage warnings otherwise (e.g. no fundamentals source yet, short NAV history). The research notebooks are separate and not wired into the app.

## Dashboard (backend/app)
- Returns are snapshot-to-snapshot: TWR assumes cash flows occur at the end of their date and chains across missing days. With sparse snapshots this approximates true time-weighted return.
- MWR is annualised XIRR only for windows of at least 365 days with external cash flows; shorter windows report cumulative period MWR, and no-flow windows omit MWR because it is undefined without flows.
- Annualised return/volatility use elapsed calendar time and the observed snapshot frequency; VaR/ES are per snapshot interval, not necessarily one day.
- No FX conversion is performed. Positions and cash flows in non-base currencies are summed with an explicit warning, not converted.
- Construction weights and turnover cover only symbols with local price history; they are renormalised over that subset and `book_coverage` reports how much of the book is included.
- Component risk, correlations and benchmark-relative statistics use local price sources (position history, benchmark cache, DATABANK) and are unavailable when those are missing.
- The account shown is the one with the newest snapshot; there is no account switcher.
