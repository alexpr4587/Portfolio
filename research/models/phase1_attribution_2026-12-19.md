| Field | Value |
|---|---|
| Model | Phase 1 portfolio accounting & attribution |
| Phase | Phase 1 — Portfolio Overview |
| Purpose | Track positions, values, external flows, TWR/MWR/XIRR, benchmark comparison, attribution, and drawdown for a canonical research book. |
| Inputs | Frozen yfinance snapshot `2026-12-19`; prices through 2026-12-18; universe AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD; benchmark SPY; initial capital 100,000; flows +10,000/+5,000/−8,000. |
| Outputs | TWR 790.67%, MWR/XIRR 31.60%, annualised return 31.67%, volatility 29.78%, dynamic-rf Sharpe 0.98, max drawdown −35.54%; SPY 16.07%, Sharpe 0.73, MDD −33.72%; Carino asset/sector attribution; Brinson–Fachler monthly summary. |
| Formula | `r_t = (NAV_t - F_t)/NAV_{t-1} - 1`; TWR `∏(1+r_t) - 1`; XIRR Brent root; Carino `k_t = ln(1+R_t)/R_t`. |
| Location | `research/notebooks/Phases/01_portfolio_overview_lab.ipynb`; `research/notebooks/Phases/phase_utils.py` |
| Notebook cells | 1–9 |
| Tests | `tests/test_rf.py`; reconciliation assertions in notebook cells 5–8 |
| Data vintage | 2026-12-19 frozen snapshot |
| Status | Built |
| Limitations | Illustrative research book, not the user’s account; current-vintage snapshot, not point-in-time; sector benchmark is a documented proxy. |
| Graduation decision | Dashboard performance mechanics only; not a live trading signal. |
