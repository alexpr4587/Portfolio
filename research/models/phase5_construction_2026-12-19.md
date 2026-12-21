| Field | Value |
|---|---|
| Model | Phase 5 portfolio construction reference |
| Phase | Phase 5 — Portfolio Construction |
| Purpose | Compare covariance estimators, objectives, BL views, robust/tail portfolios, cardinality, and cost-aware backtests; choose a reference policy candidate. |
| Inputs | Frozen snapshot `2026-12-19`; returns 2015-01-05 to 2026-12-18; max weight 40%, min-variance cap 25%, leverage 1.3x, borrow spread 1.5%, ERP 5%, BL λ 2.5, τ 0.05, view confidence 35%, HCP clusters 3, cardinality 4, cost grid 10–100 bps. |
| Outputs | Reference Ledoit-Wolf HRP weights: JNJ 30.41%, PG 29.85%, HD 10.96%, JPM 9.85%, XOM 9.39%, MSFT 3.89%, AAPL 3.65%, NVDA 1.99%. BL score-view weights: AAPL 35.28%, MSFT 24.69%, NVDA 24.68%, JPM 4.71%, XOM 2.64%, JNJ 5.60%, PG 1.53%, HD 0.86%. Backtest equal-weight monthly Sharpe 1.09, 5pp band Sharpe 1.13; CVaR 99% threshold VaR 2.52%, CVaR 3.84%, 31 tail obs vs 31 expected; fractional Kelly 50% invests 65%, cash 35%, Sharpe 1.01. |
| Formula | `π = δΣw_mkt`; BL posterior; fractional Kelly log-growth; Rockafellar–Uryasev CVaR LP; cardinality `∑y = k`. |
| Location | `research/notebooks/Phases/05_construction_lab.ipynb`; `src/optimizers.py` |
| Notebook cells | 1–10 |
| Tests | `tests/test_optimizers.py` (constraints, BL posterior, CVaR LP, cardinality enumeration) |
| Data vintage | 2026-12-19 frozen snapshot |
| Status | Built |
| Limitations | Current-vintage market caps/scores have look-ahead caveat; no MIP solver (enumeration fallback); backtest results sample-specific. |
| Graduation decision | Reference policy candidate only; not wired to dashboard. |
