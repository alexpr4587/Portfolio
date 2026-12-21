| Field | Value |
|---|---|
| Model | Phase 3 risk engine |
| Phase | Phase 3 — Risk Management |
| Purpose | Estimate VaR/ES, stress-test, backtest risk methods, and decompose risk for a constant-weight hindsight book. |
| Inputs | Frozen snapshot `2026-12-19`; window 2005-01-04 to 2026-12-18 (5,525 days); target weights AAPL/MSFT/NVDA/JPM/XOM/JNJ/PG/HD = 18/18/12/12/10/10/10/10; benchmark SPY; risk-free `^IRX`/`^TNX`. |
| Outputs | Book annualised return 20.84%, vol 20.73%, MDD −48.36%; SPY return 10.55%, vol 18.93%, MDD −55.19%; beta 1.012, R² 0.854, alpha 9.14%. VaR/ES at 99%: historical 3.59%/5.13%, normal 2.95%/3.40%, Student-t 3.60%/5.86%, GARCH-t FHS 2.84%/3.98%, POT 1.92%/3.07%; Cornish-Fisher 1D 99% invalid (`|z_CF| = 4.96`). Liquidity-adjusted VaR 99% and ES reported from square-root impact model. |
| Formula | Historical/normal/Student-t/GARCH-t FHS/POT VaR-ES; rolling Kupiec/Christoffersen/conditional coverage; GPD `P(L > x) ≈ (N_u/n)(1 + ξ(x−u)/β)^{−1/ξ}`. |
| Location | `research/notebooks/Phases/03_risk_lab.ipynb` |
| Notebook cells | 1–14 |
| Tests | `tests/test_rf.py`; notebook backtest assertions |
| Data vintage | 2026-12-19 frozen snapshot |
| Status | Built |
| Limitations | Constant-weight hindsight book, no flows/costs; overlapping 21-day windows; rate curve has only `^IRX`/`^TNX`; liquidity uses snapshot bid/ask with conservative fallbacks. |
| Graduation decision | Risk diagnostics only; production VaR limits require point-in-time liquidity and more backtests. |
