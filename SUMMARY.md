# Quant Research Stack — Master Reference & Execution Audit

This document is the single source of truth for the six-phase quantitative research pipeline. It records the architecture, the full mathematical foundations, the execution audit with empirical results, and the complete file inventory. Every number below was produced by executing the notebooks end-to-end against the frozen yfinance snapshot `research/data/snapshots/2026-12-19/` with prices through **2026-12-18**. Phase 1 and Phase 3 notebooks also consume the canonical `research/data/book_*.parquet` exports; financial-statement tables come from the same frozen snapshot.

---

## 1. Executive Overview & Architecture

### 1.1 Pipeline topology

```
                    ┌──────────────────────────────────────────────┐
                    │  Data layer (phase_utils.py / yfinance)      │
                    │  prices · metadata · yield curve · financials│
                    └───────────────┬──────────────────────────────┘
                                    │
         ┌──────────────────────────┼──────────────────────────┐
         ▼                          ▼                          ▼
 ┌───────────────┐        ┌──────────────────┐        ┌──────────────────┐
 │ Phase 01      │        │ Phase 02         │        │ Phase 03         │
 │ Accounting &  │───▶    │ Exposures &      │───▶    │ Risk, Tails &    │
 │ Attribution   │        │ Covariance       │        │ Stress Testing   │
 └───────────────┘        └──────────────────┘        └──────────────────┘
         │                          │                          │
         └──────────────────────────┼──────────────────────────┘
                                    ▼
                    ┌─────────────────────────────────┐
                    │ Phase 04 — Fundamentals & Factor│
                    │ features → parquet artifact     │
                    └───────────────┬─────────────────┘
                                    ▼
                    ┌─────────────────────────────────┐
                    │ Phase 05 — Portfolio            │
                    │ Construction & Optimization     │
                    └───────────────┬─────────────────┘
                                    ▼
                    ┌─────────────────────────────────┐
                    │ Phase 06 — Regimes, Factors,    │
                    │ Anomaly Detection, Forecasting  │
                    └───────────────┬─────────────────┘
                                    ▼
                    ┌─────────────────────────────────┐
                    │ Quant-Research-Stack.ipynb      │
                    │ master map + static execution audit │
                    └─────────────────────────────────┘
```

### 1.2 Universe & dataset coverage

- **Research portfolio (8 names):** AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD.
- **Benchmark:** SPY.
- **Factor ETF proxies:** SPY (market), IWM (size), IWD / IWF (value / growth), QUAL (profitability/quality), USMV (conservative/low-vol).
- **Additional series:** QQQ, `^TNX` (10-year Treasury yield), `^IRX` (13-week T-bill yield).
- **Frozen price snapshot:** 5,526 rows × 17 symbols, `2005-01-03 → 2026-12-18`, total-return adjusted close (`auto_adjust=True`), stored under `research/data/snapshots/2026-12-19/prices.parquet` with a manifest of file hashes, row counts, and metadata.
- **Coverage limits:** QUAL starts 2013-07-18 (3,377 obs); USMV starts 2011-10-20 (3,813 obs); `^TNX` and `^IRX` have 5 missing rows each (forward-filled in the snapshot).
- **Dynamic risk-free rate:** computed from the frozen yield-curve snapshot. `phase_utils.rf_annual_series` prefers `^IRX` (13-week T-bill) and falls back to `^TNX` (10-year) where `^IRX` is missing. Values are percent quotes divided by 100, forward-filled, then converted to a daily exact-compounded series by `rf_daily_series`. The latest observation on 2026-12-18 is **4.290%** annualised (`^IRX`). No fixed 2% proxy or `latest_risk_free_rate` helper remains in the phase pipeline.

### 1.3 Operational constraints

- `phase_utils.py` is the shared snapshot/data layer: notebooks load the frozen snapshot only during execution, with no network calls. A separate snapshot-builder path can download and write a new dated snapshot when explicitly requested.
- `src/portfolio_engine.py` and `src/portfolio_pipeline.py` are separate backend mechanics; `get_risk_free_rate` in the engine still tries FRED GS10 → `^IRX` → `^TNX` → an explicit warning fallback and is not part of the frozen phase-notebook data path.
- All notebooks use `cvxpy` / `scipy` / `scikit-learn` / `arch` / `hmmlearn` / `xgboost` / `lightgbm` / `torch` as available; every solve is guarded against non-PSD inputs (`cp.psd_wrap`, pinv where needed) and every ratio guards division by zero.
- Every table is rendered through a formatted Pandas Styler with the shared warm theme.

---

## 2. Theoretical & Mathematical Foundations

### 2.1 TWR, MWR / XIRR, and external-flow reconciliation

Let `NAV_t` be the end-of-period net asset value, `F_t` the external net flow on date `t` (deposit positive, withdrawal negative), and `r_t` the flow-adjusted sub-period return. Time-weighted return chains sub-period returns without the timing effect of flows:

```
r_t = (NAV_t - F_t) / NAV_{t-1} - 1
TWR = ∏_t (1 + r_t) - 1
```

The TWR index is `I_t = ∏_{s≤t}(1 + r_s)`. The flow-adjusted return identity `NAV_t = NAV_{t-1}(1 + r_t) + F_t` is asserted daily in Phase 01.

Money-weighted return solves for the internal rate of return of the investor's dated cash-flow schedule. With `CF_0 = -NAV_0`, signed external flows `CF_k`, and terminal value `CF_T = NAV_T`:

```
XIRR:  ∑_k CF_k / (1 + r)^{(d_k - d_0)/365.25} = 0
```

The root is found by Brent's method on `(-0.9999, 10)`. TWR removes contribution-timing effects; MWR reflects the actual dollar-weighted investor experience. Return attribution splits the flow-adjusted daily return into asset and sector arithmetic contributions (`w_i ΔP_i / NAV_{t-1}`), proportional log contributions (`r_t^log · c_i / r_t`), and geometric contributions (`exp(∑ log contribution) - 1`). Arithmetic contributions sum across assets within a **single period**; summing daily arithmetic contributions does not equal cumulative TWR (253.90% versus 790.67% here). Geometric contributions compound to the TWR wealth ratio.

### 2.2 Covariance shrinkage — Ledoit–Wolf and OAS

For an `n × T` demeaned return matrix with sample covariance `S`, shrinkage estimators take the convex form:

```
Σ̂ = (1 - δ) S + δ F
```

**Ledoit–Wolf (2004)** shrinks toward a scaled identity `F = μ I` with `μ = tr(S)/n`, choosing the intensity `δ ∈ [0,1]` to minimise expected Frobenius loss:

```
δ_LW = min( b² / d² , 1 )
b² = (1/T²) ∑_t || x_t x_tᵀ - S ||_F²
d² = || S - μ I ||_F²
```

**Oracle Approximating Shrinkage (Chen–Wiesel–Hero, 2010)** improves the small-sample risk of LW by shrinking toward `μ I` with an optimal coefficient calibrated to Gaussian samples:

```
Σ̂_OAS = (1 - ρ̂) S + ρ̂ μ I
ρ̂ = min( (1 - 2/n) tr(S²) + tr²(S) , 1 ) /
    ( (T + 1 - 2/n) ( tr(S²) - tr²(S)/n ) )
```

Both are implemented via `sklearn.covariance.LedoitWolf` and `OAS`. Conditioning is monitored with `κ(Σ) = λ_max / λ_min`; lower is better. A factor-implied covariance is also estimated from ETF-proxy exposures `β` and factor covariance `Σ_F`:

```
Σ_factor = β Σ_F βᵀ + Ψ
```

where `Ψ` is the diagonal specific-variance matrix, and per-asset explanatory power is `R²_i`.

### 2.3 Extreme Value Theory — Peak-Over-Threshold (GPD)

For losses `L = -r` above a threshold `u`, Pickands–Balkema–de Haan theory states the excess distribution converges as `u → ∞` to a Generalised Pareto Distribution:

```
G_ξ,β(y) = 1 - (1 + ξ y / β)^{-1/ξ},   y = L - u > 0,  ξ ≠ 0
```

With `N_u` exceedances out of `n` observations, the tail probability for `x > u` is:

```
P(L > x) ≈ (N_u / n) · (1 + ξ (x - u) / β)^{-1/ξ}
```

Inverting at confidence `α` and `p = 1 - α` gives the POT VaR and CVaR:

```
VaR_α = u + (β / ξ) [ (N_u / (n p))^ξ - 1 ]
CVaR_α = VaR_α + (β + ξ (VaR_α - u)) / (1 - ξ),   ξ < 1
```

The shape `ξ` measures tail heaviness. A 20-day moving-block bootstrap (500 draws) preserves volatility clustering and produces 5th/50th/95th percentile confidence intervals for historical VaR and CVaR. Lower-tail dependence is measured by empirical joint exceedance at the 5% quantile versus the Gaussian-copula conditional benchmark:

```
P(L_a > q, L_b > q) / P(L_b > q)  vs.  Φ_2(z_q, z_q; ρ) / q
```

### 2.4 Black–Litterman posterior

BL can start from an equilibrium prior on excess returns implied by market-cap weights `w_mkt` and risk aversion `λ`:

```
Π = λ Σ w_mkt
```

For the Phase 05 implementation, however, `w_mkt` is set to equal weights `1/N`, so `Π = λ Σ (1/N)` is an equal-weight equilibrium illustration rather than a market-cap-implied prior.

With `K` views expressed as `P μ = Q + ε`, `ε ~ N(0, Ω)`, where `Ω = τ Σ ∘ confidence-scaling` (or diagonal view variances), the posterior mean and covariance are:

```
μ_BL = [ (τ Σ)^{-1} + Pᵀ Ω^{-1} P ]^{-1} [ (τ Σ)^{-1} Π + Pᵀ Ω^{-1} Q ]
Σ_BL = Σ + [ (τ Σ)^{-1} + Pᵀ Ω^{-1} P ]^{-1}
```

`τ` scales uncertainty in the prior (set to 0.05), `λ = 2.5`, and Phase 05 supplies three explicit views (`AAPL/MSFT/NVDA`, `JPM`, `XOM`) with confidences `[0.60, 0.50, 0.50]`. The implementation is reused from `src/portfolio_engine.black_litterman_expected_returns`; `market_weights` is not derived from market caps in Phase 05, and `Portfolio-Research.ipynb` was not audited here.

### 2.5 Hierarchical Risk Parity (HRP) and Hierarchical Clustering Portfolio (HCP)

HRP (López de Prado) avoids inverting the covariance matrix:

1. **Tree clustering:** convert correlations to distances `d_ij = sqrt(0.5 (1 - ρ_ij))`, cluster with single linkage, and obtain quasi-diagonal leaf ordering.
2. **Recursive bisection:** for left/right clusters `L, R`, compute inverse-variance weights `w = (1/σ²) / ∑(1/σ²)` and cluster variance `V = wᵀ Σ_cluster w`. Allocate:

```
α = 1 - V_L / (V_L + V_R)
w_L ← α w_L,   w_R ← (1 - α) w_R
```

The reference implementation computes HRP in Phase 05 and validates weights sum to 1. HCP uses average-linkage clustering into `k` clusters, allocates equal capital across clusters, and uses inverse-volatility weights inside each cluster:

```
w_i = (1 / k) · (1/σ_i) / ∑_{j∈cluster} (1/σ_j)
```

### 2.6 HMM and GMM regime models

A `K`-state Gaussian Hidden Markov Model has latent states `z_t ∈ {1..K}` with initial distribution `π`, transition matrix `A` (`A_ij = P(z_t = j | z_{t-1} = i)`), and state-conditional emissions:

```
p(x_t | z_t = k) = N(x_t; μ_k, Σ_k)
```

The joint likelihood is:

```
p(x_{1:T}) = ∑_z π_{z_1} p(x_1 | z_1) ∏_{t=2}^T A_{z_{t-1}, z_t} p(x_t | z_t)
```

Parameters are fit by Baum–Welch (EM); states are ordered by mean realised volatility and labelled low-vol / high-vol. Regime-conditioned covariances are computed from the training-period returns assigned to each decoded state. The Gaussian Mixture Model is the i.i.d. special case (`A` rows equal `π`), with likelihood:

```
p(x_t) = ∑_k π_k N(x_t; μ_k, Σ_k)
```

and responsibilities `γ_{tk} = π_k N(x_t; μ_k, Σ_k) / ∑_j π_j N(x_t; μ_j, Σ_j)`.

---

## 3. Complete Execution Audit & Empirical Results

All six phase notebooks and `Quant-Research-Stack.ipynb` were executed with `jupyter nbconvert --execute`. **Every code cell executed with zero error outputs; every notebook produced formatted tables and Matplotlib figures.**

### 3.1 Execution audit

| Notebook | Code cells | Markdown cells | Error outputs | All executed |
|---|---:|---:|---:|---|
| `01_portfolio_overview_lab.ipynb` | 8 | 11 | 0 | Yes |
| `02_analytics_lab.ipynb` | 8 | 12 | 0 | Yes |
| `03_risk_lab.ipynb` | 10 | 14 | 0 | Yes |
| `04_fundamentals_lab.ipynb` | 7 | 11 | 0 | Yes |
| `05_construction_lab.ipynb` | 10 | 14 | 0 | Yes |
| `06_advanced_lab.ipynb` | 12 | 16 | 0 | Yes |
| `Quant-Research-Stack.ipynb` | 6 | 13 | 0 | Yes |

### 3.2 Phase 01 — Accounting & Attribution (2019-01-02 → 2026-12-18, 2,003 days)

Phase 1 exports canonical research books for `buy_and_hold`, `rebalanced_daily`, and `rebalanced_monthly`. The table below is the flow-bearing `buy_and_hold` reporting book; `rebalanced_daily` is the reference risk book used by Phase 3 and the master scorecard.

| Metric | Buy-and-hold book | SPY |
|---|---:|---:|
| Annualised return | 31.67% | 16.07% |
| Annualised volatility | 29.78% | 19.36% |
| Sharpe (dynamic `rf`, daily excess series) | 0.98 | 0.73 |
| Maximum drawdown | -35.54% | -33.72% |
| TWR over window | 790.67% | — |
| MWR / XIRR | 31.60% | — |
| Ending NAV (from 100,000; net flows +7,000) | 939,657.95 | — |

- Latest drifted buy-and-hold weights: NVDA 54.96%, AAPL 17.87%, MSFT 9.73%, JPM 5.31%, XOM 3.87%, JNJ 2.88%, PG 2.69%, HD 2.69%.
- Reconciliation assertions all passed (weights sum to 1, positive shares, NAV = holdings + cash, toy TWR = -3.9510%).
- **Attribution:** NVDA leads arithmetic/log/geometric contribution (140.78% / 119.29% / 229.67%), then AAPL (46.92% / 41.48% / 51.41%) and MSFT (32.83% / 28.59% / 33.10%). Portfolio arithmetic contributions sum to 253.90%; geometric contributions compound to 790.67% TWR. Technology arithmetic/geometric contribution is 220.52% / 564.38%.
- **Max-drawdown decomposition:** 2026-10-06 → 2026-12-15, -35.54%. NVDA accounts for 91.7% of the log loss; MSFT 5.1%, JPM 1.7%, AAPL 1.4%.
- **Canonical book comparison (2019+):** buy-and-hold 31.67% CAGR / 29.78% vol / 0.98 Sharpe / -35.54% MDD; rebalanced_daily 26.83% / 20.84% / 1.12 / -32.16%; full-history (2005+) rebalanced_daily 20.83% / 20.73% / 0.93 / -48.36% and rebalanced_monthly 20.53% / 20.61% / 0.92 / -49.54%.

### 3.3 Phase 02 — Exposures & Covariance (2019 onward)

- **Exposure:** weights are the latest drifted buy-and-hold book. Technology is 82.56%, Financial Services 5.31%, Energy 3.87%, Healthcare 2.88%, Consumer Cyclical 2.69%, Consumer Defensive 2.69%; all holdings are Mega-cap (≥ $200B) and US-domiciled. Company HHI = 0.35, effective N = 2.86, top-5 weight = 91.74%; sector HHI = 0.69, effective N = 1.45.
- **Factor proxies (portfolio):** value -0.032, quality +0.939, growth +0.981, momentum -0.757, size -0.873.
- **Covariance estimators (8 assets):**

| Estimator | Condition number | Avg abs correlation | Shrinkage |
|---|---:|---:|---:|
| Factor-implied | 18.9 | 0.359 | — |
| Ledoit–Wolf | 21.2 | 0.346 | 0.016 |
| OAS | 22.6 | 0.352 | 0.003 |
| Sample | 23.0 | 0.353 | — |

- **ETF-proxy factor-implied covariance R²:** AAPL 0.59, MSFT 0.67, NVDA 0.68, JPM 0.68, XOM 0.44, JNJ 0.43, PG 0.48, HD 0.51.
- **ETF overlap fixture:** QQQ top-10 sleeve = 54.00% of NAV; SPY top-10 = 35.10%; minimum shared top-10 overlap = 30.50%. The sample portfolio holds 82.56% in QQQ top-10 names, with 26.00% minimum-weight overlap.

### 3.4 Phase 03 — Risk Engineering & Tail Modeling (2005-01-04 → 2026-12-18, 5,525 days)

Risk summary uses the canonical `rebalanced_daily` book; holdings-level risk contributions and stress shocks use the target sample weights.

| Metric | Research book | SPY |
|---|---:|---:|
| Annualised return | 20.8% | 10.5% |
| Annualised volatility (sample) | 20.73% | 18.93% |
| EWMA vol (λ = 0.94) | 25.02% | 26.08% |
| Latest 21-day realised vol | 28.18% | 30.22% |
| Skew / excess kurtosis | 0.083 / 11.523 | -0.002 / 15.169 |
| Max drawdown | -48.36% (2007-12-26 → 2009-03-09) | -55.19% (2007-10-09 → 2009-03-09) |
| Peak-to-trough / recovery days | 439 / 289 | 517 / 1,256 |
| Beta vs SPY / R² / annualised alpha | 1.012 / 0.854 / 9.11% | — |
| Downside deviation (MAR = 0) | 14.19% | — |

**Tail risk (daily):**

| Method | 95% VaR | 95% CVaR | 99% VaR | 99% CVaR |
|---|---:|---:|---:|---:|
| Historical | 1.94% | 3.06% | 3.59% | 5.13% |
| Parametric normal | 2.06% | 2.61% | 2.95% | 3.40% |
| Cornish–Fisher | 1.73% | — | 6.39% | — |
| POT (GPD, 90% threshold) | 1.92% | 3.07% | 3.71% | 5.13% |

- **POT fit:** 553 exceedances, GPD shape `ξ = 0.126`, scale `β = 0.0092`. The positive shape confirms a fat right tail of losses.
- **Cornish–Fisher scaling:** daily skew is scaled by `1/sqrt(horizon)` and daily excess kurtosis by `1/horizon`; 21-day 95%/99% Cornish–Fisher VaR is 7.99% / 12.85%.
- **Moving-block bootstrap (block = 20, 500 draws, 90% CI):** historical VaR 99% = 3.25% / 3.56% / 4.22% (p05 / median / p95); historical CVaR 99% = 4.29% / 5.07% / 6.00%.
- **Tail dependence (5% lower tail vs Gaussian copula):** largest excess conditional co-exceedance is MSFT–NVDA (+18.8 pp), JPM–SPY (+15.9 pp), NVDA–JPM (+15.5 pp), MSFT–JPM (+15.4 pp), MSFT–HD (+15.4 pp).
- **Risk contributions (component share):** AAPL 20.99%, NVDA 20.37%, MSFT 18.61%, JPM 14.45%, HD 8.72%, XOM 7.54%, PG 4.84%, JNJ 4.49%. Annualised factor volatility 17.54%, specific volatility 6.92%, total model volatility 18.86%; the market factor explains 86.6% of total model variance.
- **Historical stress replays:** GFC book -22.21% (MDD -37.37%) vs SPY -36.95%; COVID -31.28% (-32.16%) vs -33.40%; 2022 -13.36% (-24.10%) vs -18.18%; Taper tantrum -4.88% (-5.62%) vs -5.55%; EM/China devaluation -5.25% (-11.82%) vs -6.49%.
- **Hypothetical shocks:** equity -20% via beta → -20.24%; rates +200 bp → +11.75% (positive full-sample rate beta); Technology -30% → -14.40%; equity -10% via beta → -10.12%; 300 bp liquidity freeze → -3.00%. Liquidity-adjusted 99% VaR/CVaR rises from 3.59%/5.13% at 0 bps to 4.59%/6.13% at 100 bps and 5.59%/7.13% at 200 bps. The combined rate+equity scenario was removed because its linear additivity was misleading.

### 3.5 Phase 04 — Fundamentals & Factor Engineering

- **Coverage:** all 8 tickers returned 4–5 annual statement periods; latest Apple FY ended 2026-09-30. Manual ROIC recomputation for AAPL (EBIT 158.063B, tax 17.0%, invested capital 192.204B) = 68.2568%, matching the table exactly.
- **Quality scores (0–100 cross-sectional percentile, composite):**

| Ticker | Score | Missing metrics |
|---|---:|---:|
| NVDA | 82.3 | 0 |
| AAPL | 65.3 | 0 |
| MSFT | 63.8 | 0 |
| JPM | 54.4 | 8 |
| JNJ | 49.8 | 0 |
| HD | 43.9 | 0 |
| PG | 38.1 | 0 |
| XOM | 32.3 | 0 |

- **Bank template:** JPM is flagged `bank_template=True`; bank-sensitive score metrics and EV/EBITDA, EV/FCF, and FCF-yield features are masked as missing rather than treated as comparable industrial values.
- **P/E:** Phase 4 computes P/E as current market capitalisation divided by latest fiscal-year net income rather than mixing yfinance trailing P/E vintages.
- **Factor feature universe:** JPM is excluded from the cross-sectional factor z-score universe; its feature row is `NaN` and the exported artifact remains shape `(8, 12)`.
- **Reverse DCF (frozen snapshot):** as-of risk-free rate `rf = 4.290%`, WACC = `rf + 5% ERP = 9.29%`, terminal growth = 4.29%, explicit horizon = 5 years. Implied 5-year FCF growth: MSFT 25.9%, AAPL 17.4%, NVDA 16.7%, JNJ 14.2%, PG 10.0%, XOM 10.0%, HD 9.6%. JPM is `NaN` because reported FCF is negative (-147.78B).
- **FCF yields:** 1.99% (MSFT), 2.77% (AAPL), 2.85% (NVDA), 3.16% (JNJ), 3.75% (PG), 3.75% (XOM), 3.81% (HD), -18.29% (JPM).
- **Artifact:** `research/data/fundamental_features_latest.parquet`, shape `(8, 12)`, columns profitability, quality, value, investment, size, composite, sector, period, market_cap, fcf, pe, ev_ebitda.

### 3.6 Phase 05 — Portfolio Construction (2015-01-05 → 2026-12-18, 3,008 days)

- **Current book:** the optimizer compares against the latest drifted `buy_and_hold` weights and also reports the initial target weights. Covariance conditioning: Sample 21.63, EWMA 119.15, Ledoit–Wolf 20.53 (shrinkage 0.01); OAS comparison: 21.4 (shrinkage 0.002).
- **Selected weights:** Min-variance concentrates in JNJ 34.45%, PG 33.23%, XOM 13.28%; HRP spreads across JNJ 23.20%, PG 22.77%, HD 12.93%, JPM 11.31%, XOM 10.79%, MSFT 8.13%, AAPL 7.64%, NVDA 3.23%; constrained Max-Sharpe hits the NVDA 40% cap with JNJ 32.36% and AAPL 17.94%.
- **Efficient frontier:** feasible target range 13.25% → 39.18% return; volatility 15.09% at the min-variance end to 31.00% at the top; effective N falls from 3.9 to 2.8 as return targets rise.
- **Expected-return sensitivity (max Sharpe):** full-sample mean return 34.29% / vol 25.52% / Sharpe 1.18; half-sample 17.75% / 26.63% / 0.51; 50/50 shrunk 22.26% / 17.38% / 1.03.
- **Constrained min-variance example:** with drifted weights, the Technology cap (82.56% vs 30%) makes a 25% turnover limit infeasible — at least 52.56% one-way turnover is required. The notebook reports that infeasibility and relaxes the limit to 60%: one-way turnover vs drifted current 54.63%, vs initial target 27.13%, Technology 27.94%, expected return 20.00%, volatility 16.72%.
- **Rebalancing simulation (trailing 252-day estimation, 10 bps one-way cost, initial turnover charged):**

| Strategy | CAGR | Vol | Sharpe | Max DD | Total one-way turnover | Rebalances |
|---|---:|---:|---:|---:|---:|---:|
| Equal weight — monthly | 25.06% | 19.76% | 1.09 | -32.74% | 333.53% | 97 |
| Equal weight — 5pp band | 25.73% | 19.84% | 1.11 | -32.59% | 187.91% | 12 |
| Min variance — monthly | 12.70% | 15.98% | 0.66 | -30.84% | 555.08% | 97 |
| Risk parity — monthly | 20.52% | 17.71% | 0.99 | -31.78% | 340.37% | 97 |

Reference canonical `rebalanced_daily` export (2019+): CAGR 26.83%, vol 20.84%, Sharpe 1.12, max drawdown -32.16%.

- **Alternative portfolios (expected return / volatility):** Black–Litterman 22.58% / 18.55%; Resampled max-Sharpe 30.74% / 23.11% (weight dispersion 11.97% average cross-asset std); HCP 18.10% / 16.74%; Min correlation 25.20% / 19.71%; Max diversification 19.39% / 16.57%; Fractional Kelly 35.14% / 26.28%; Empirical CVaR 99% 12.14% / 15.39%. All are 100% invested.
- **Black–Litterman posterior means** pull extreme sample means toward an equal-weight prior (not a market-cap prior): AAPL 14.17% vs 26.19% sample, MSFT 13.94% vs 24.25%, NVDA 20.36% vs 59.63%, JPM 12.68% vs 19.45%, XOM 10.78% vs 12.21%, JNJ 8.58% vs 11.90%, PG 8.81% vs 10.06%, HD 12.10% vs 15.20%. The "fractional Kelly" portfolio is a mean-variance utility at γ = 4, not a log-growth Kelly optimizer.
- **Cardinality (exact 4-of-8 min-variance):** MSFT 11.84%, XOM 15.34%, JNJ 36.55%, PG 36.27%; portfolio volatility 15.20%.
- **Turnover penalty grid:** increasing penalty from 0 to 0.005 cuts one-way turnover vs current from 75.8% to 64.1% (vs target 51.0% to 43.6%) and moves ex-ante volatility from 15.09% to 15.24%; NVDA falls below 1% and JNJ 34.4% → 32.2%.
- **Cost sensitivity (10 → 100 bps all-in):** equal-weight monthly CAGR 25.06% → 24.59%; 5pp band 25.73% → 25.46%. Turnover is 333.5% vs 187.9%, with 97 vs 12 rebalances.

### 3.7 Phase 06 — Advanced Research (train 2015-01-05 → 2021-12-31, 1,762 days; test 2022-01-03 → 2026-12-18, 1,246 days)

- **PCA:** PC1 explains 52.25% train vs 35.74% test; PC2 12.64% → 20.30%; PC3 10.50% → 11.61%. PC1 loading correlation train vs test = 0.503 (moderate stability only).
- **Factor models (excess returns vs dynamic `rf`):**

| Model | Avg train R² | Avg OOS R² | Avg abs annual alpha |
|---|---:|---:|---:|
| CAPM | 0.482 | 0.197 | 12.84% |
| FF3 proxy | 0.591 | 0.299 | 9.88% |
| FF5 proxy | 0.621 | 0.350 | 9.79% |
| FF5 + RATE | 0.623 | 0.345 | — |

- **Scorecard:** computed verdicts cover six experiments: PCA (failed loading-stability threshold), factor models (descriptive contemporaneous fit, not a forecast test), HMM regimes (descriptive separation only), Bayesian estimators (estimator sanity passed), GARCH volatility (failed to beat EWMA), and ARIMA/state-space returns (failed to beat naive by >1%).
- **ICA / NMF:** FastICA IC1 loading correlation with PC1 = 0.138; NMF produces sparse non-negative loadings (NVDA on NF2, AAPL/MSFT on NF1, JPM/XOM on NF3).
- **HMM regimes (2-state Gaussian):** test high-vol state 525 days (mean daily return 0.0043%, mean 20-day vol 1.41%); low-vol state 721 days (0.0758%, 0.70%). Transition matrix (ordered low/high): `[[0.990, 0.010], [0.020, 0.980]]`. Refit on the test window recovers state mean vols 0.73% / 1.49%.
- **Regime-conditioned covariance:** low-vol 1,201 days, average vol 19.71%, average |corr| 0.195, condition number 14.3; high-vol 542 days, average vol 39.21%, average |corr| 0.587, condition number 39.9 (vol spread 19.50 pp).
- **Bayesian estimators (monthly):** hierarchical means shrink NVDA 68.62% → 56.57%, AAPL 32.37% → 33.32%; inverse-Wishart covariance reduces average off-diagonal |corr| from 0.349 to 0.271.
- **Volatility forecasting (variance MSE / vol MAE / avg annualised vol):** GARCH(1,1)-t 15.79 / 0.611 / 16.3%; naive 21-day 16.19 / 0.603 / 15.9%; EWMA 0.94 15.45 / 0.603 / 16.1%. GARCH beats naive variance MSE but not EWMA.
- **Return forecasting scorecard (test RMSE / MAE):**

| Model | RMSE | MAE |
|---|---:|---:|
| ARIMA(1,0,0) | 0.01110 | 0.00779 |
| Local level state-space | 0.01111 | 0.00779 |
| Naive train mean | 0.01110 | 0.00779 |
| Random walk (0) | 0.01111 | 0.00781 |
| Random Forest | 0.01118 | 0.00782 |
| XGBoost | 0.01170 | 0.00822 |
| LightGBM | 0.01185 | 0.00833 |
| VAR(5) static SPY | 0.01110 | 0.00779 |
| GRU(16) 20-day sequence | 0.01509 | 0.01204 |

- **Clustering:** K-Means groups growth/tech-like names {AAPL, MSFT, NVDA, HD}, {JNJ, PG}, and {JPM, XOM}; Spectral assigns the same three groups. DBSCAN isolates {JNJ, PG} and puts the other six names in one cluster.
- **GMM regimes:** test high-vol 189 days (mean return -0.2605%, mean vol20 1.83%); low-vol 1,057 days (0.1005%, 0.85%).
- **Anomaly detection:** Isolation Forest flagged 80 days; Mahalanobis distance (Ledoit–Wolf inverse covariance, χ² threshold 5.11) flagged 70 days. Mean daily return on flagged days: 0.0414% (IF) and 0.3405% (Mahalanobis). Top joint flags include 2026-11-23, 2025-04-09, 2023-05-25, 2022-11-10, 2026-07-30.
- **ML/sequence notes:** the MLP volatility variance-MSE output is near zero alongside a near-zero naive baseline; the GRU is not better than naive baselines. See the scorecard for the computed verdicts.

### 3.8 Empirical conclusions & data limitations

1. **Return forecasting fails out-of-sample.** Every flexible model (tree ensembles, VAR, ARIMA, state-space, GRU) lands at or worse than the naive train-mean / random-walk baseline on RMSE (`≈ 0.01110`) and MAE (`≈ 0.00779`). Daily equity returns are close to a martingale difference; added model capacity only adds variance. This is why Phase 05 relies on covariance estimation, shrinkage, and allocation constraints rather than aggressive return forecasts.
2. **Volatility is forecastable; returns are not.** GARCH and EWMA exploit volatility clustering and beat the naive 21-day variance baseline on MSE (EWMA best at 15.45 vs naive 16.19; GARCH 15.79). This supports volatility targeting and risk budgeting over directional timing.
3. **Shrinkage matters most for conditioning.** Ledoit–Wolf and OAS reduce condition numbers modestly in an 8-asset universe (23.0 → 21.2 / 22.6) and become essential when scaling to larger universes; EWMA covariance is poorly conditioned (119.2) because of near-singular recent-window estimation.
4. **The dominant risk is concentration.** NVDA drives 91.7% of the log loss in the worst drawdown in Phase 01, Technology is 82.56% of the drifted book, and the market factor explains 86.6% of model variance. Position and sector caps bind in the constrained optimizers.
5. **Tail risk is fat and asymmetric.** Excess kurtosis is 11.5 (book) / 15.2 (SPY); GPD shape `ξ = 0.126`; empirical lower-tail co-exceedance exceeds the Gaussian copula by 14–19 pp for the most correlated pairs. Normal VaR understates 99% losses; EVT/POT and bootstrap intervals are more honest.
6. **Rebalancing bands cut turnover by ~44% with slightly higher CAGR in this sample.** A 5pp drift band drops rebalances from 97 to 12 and turnover from 333.5% to 187.9% while moving CAGR from 25.06% to 25.73% and Sharpe from 1.09 to 1.11 after the initial-turnover cost convention.
7. **Fundamental data caveats.** yfinance statement coverage is annual-only, not point-in-time, and banks (JPM) lack comparable EV/EBITDA, margins, FCF, and bank-sensitive score fields (`bank_template=True`, 8 missing metrics). Reverse-DCF outputs are sensitivities to explicit WACC/terminal-growth assumptions, not price targets.
8. **Survivorship & overlap caveats.** The 8-name universe is a current-constituent sample (survivorship-biased); ETF overlap uses a curated top-10 fixture because yfinance does not expose complete holdings.
9. **Scorecard discipline.** The Phase 6 scorecard computes verdicts for six experiments with explicit thresholds; it is not a guarantee that every method survived. Most advanced methods are descriptive or in-sample diagnostics, and only the simple rebalancing backtest is treated as a time-series test with costs.

---

## 4. Master Inventory & File Mapping

### 4.1 Executed notebooks

| Path | Role | Status |
|---|---|---|
| `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` | TWR/MWR reconciliation, attribution, drawdown decomposition, dynamic-rf Sharpe | Executed, 0 errors |
| `research/notebooks/Phases/02_analytics_lab.ipynb` | Exposures, factor proxies, sample/LW/OAS/factor-implied covariance, concentration, ETF overlap | Executed, 0 errors |
| `research/notebooks/Phases/03_risk_lab.ipynb` | Vol/drawdown, VaR/CVaR, MCTR/component risk, beta/factor attribution, EVT/POT, bootstrap, tail dependence, stress & liquidity | Executed, 0 errors |
| `research/notebooks/Phases/04_fundamentals_lab.ipynb` | Statement extraction, fundamentals, 0–100 score, reverse DCF, factor features export | Executed, 0 errors |
| `research/notebooks/Phases/05_construction_lab.ipynb` | Covariance comparison, frontier, Black–Litterman, resampled, HCP/HRP, Kelly, CVaR LP, cardinality, rebalancing/costs | Executed, 0 errors |
| `research/notebooks/Phases/06_advanced_lab.ipynb` | PCA/ICA/NMF, factor models, HMM/GMM, regime covariance, clustering, anomaly detection, GARCH/ARIMA/VAR/ML/GRU | Executed, 0 errors |
| `research/notebooks/Quant-Research-Stack.ipynb` | Master map + static execution audit (snapshot coverage, notebook execution audit, canonical-book dynamic-rf scorecard, plots) | Executed, 0 errors |

### 4.2 Supporting modules & helpers

| Path | Purpose | Changes in this pass |
|---|---|---|
| `research/notebooks/Phases/phase_utils.py` | Shared frozen-snapshot loading, metadata, yield-curve rf series, theme, return helpers | Snapshot API with manifest/hashes, `load_snapshot`, `rf_annual_series`, `rf_daily_series`; snapshot-only notebook path |
| `research/notebooks/Phases/book.py` | Canonical research-book simulator and exporter/loader | `build_book`, `book_performance`, canonical `buy_and_hold` / `rebalanced_daily` / `rebalanced_monthly` exports and loaders |
| `src/portfolio_engine.py` | Reusable risk/optimization mechanics, BL, risk-free loader | Audited as separate backend code; `get_risk_free_rate` remains a FRED/^IRX/^TNX fallback path and is not consumed by the frozen phase notebooks |
| `src/portfolio_pipeline.py` | End-to-end pipeline orchestration | Not used by phase notebooks in this pass |
| `backend/app/*` | FastAPI service, ingestion, performance, DB, IBKR integration | Unchanged |
| `research/notebooks/Phases/0*_lab.md` | Written companion guides for each phase | Updated to match the frozen snapshot and current outputs |

### 4.3 Generated artifacts & data

| Path | Description |
|---|---|
| `research/data/snapshots/2026-12-19/` | Frozen snapshot: prices (`5,526 × 17`), metadata, market caps, statements, per-file `info/`, and `manifest.json` with hashes and row counts |
| `research/data/book_*.parquet` | Canonical Phase 1 book exports for all three modes (`nav`, `flows`, `weights_over_time`, `returns_daily`) |
| `research/data/fundamental_features_latest.parquet` | Phase 04 factor features snapshot, shape `(8, 12)` |
| `research/results/verification_stage*.json` | Stage evidence and PASS/FAIL verification records |
| `data/portfolio.db` | Application book-of-record database (backend) |
| `SUMMARY.md` | This master reference document |

### 4.4 Dynamic risk-free verification

- Latest `^IRX` close in the frozen snapshot: **4.290%** on 2026-12-18; `^TNX` fallback is populated where `^IRX` is missing.
- Annual rate → daily: `(1 + r_annual)^(1/252) - 1`; latest daily rate is approximately 0.0166% (1.66 bps/day).
- Applied as a historical daily series in Phase 01 Sharpe, Phase 05 optimization/rebalancing Sharpe, Phase 06 factor excess returns, and the master scorecard. Phase 04 uses the latest as-of point on the same curve for WACC/terminal growth. Phase 03 risk summary does not rely on a scalar rf; stress and risk decompositions are return-based.
- No literal `rf = 0.02` or flat 2% risk-free assumption remains in the phase notebooks.

### 4.5 Verification protocol result

1. All 7 notebooks execute sequentially with `exit status 0` and **zero error outputs**.
2. Plots render with titles, axis labels, and legends; tables use formatted Stylers.
3. Phase notebooks load the frozen snapshot with no network access; no fixed flat risk-free proxy remains.
4. Deterministic re-runs of Phases 2–6 and the master notebook produce no differing normalized outputs.
5. `pytest -q` passes the risk-free tests (`4 passed`).
6. `SUMMARY.md` contains the architecture, mathematics, current empirical audit, and inventory.
