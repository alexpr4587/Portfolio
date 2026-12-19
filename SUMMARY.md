# Quant Research Stack — Master Reference & Execution Audit

This document is the single source of truth for the six-phase quantitative research pipeline. It records the architecture, the full mathematical foundations, the execution audit with empirical results, and the complete file inventory. Every number below was produced by executing the notebooks end-to-end against the cached yfinance universe (`research/data/phase_universe_prices.parquet`) as of **2026-12-17**.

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
                    │ live verification harness       │
                    └─────────────────────────────────┘
```

### 1.2 Universe & dataset coverage

- **Research portfolio (8 names):** AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD.
- **Benchmark:** SPY.
- **Factor ETF proxies:** SPY (market), IWM (size), IWD / IWF (value / growth), QUAL (profitability/quality), USMV (conservative/low-vol).
- **Additional series:** QQQ, `^TNX` (10-year Treasury yield), `^IRX` (13-week T-bill yield).
- **Price cache:** 5,525 rows × 17 symbols, `2005-01-03 → 2026-12-17`, total-return adjusted close (`auto_adjust=True`).
- **Coverage limits:** QUAL starts 2013-07-18 (3,376 obs); USMV starts 2011-10-20 (3,812 obs); `^TNX` and `^IRX` have 5 missing rows each (forward-filled).
- **Dynamic risk-free rate:** computed directly from the live yield curve. `phase_utils.risk_free_annual_series` prefers `^IRX` (13-week T-bill) and falls back to `^TNX` (10-year). Values are percent quotes divided by 100, forward-filled. The latest observation on 2026-12-17 is **4.280%** annualised (`^IRX`), giving a daily exact-compounded rate of `(1 + 0.04280)^(1/252) - 1`. No fixed 2% proxy remains anywhere in the pipeline.

### 1.3 Operational constraints

- `phase_utils.py` is the shared data layer; it caches downloads under `research/data/` and performs incremental symbol fetches when a new ticker is added.
- `src/portfolio_engine.py` and `src/portfolio_pipeline.py` hold reusable mechanics; `get_risk_free_rate` now tries FRED GS10 → `^IRX` → `^TNX` → last-resort constant with explicit warnings.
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

The root is found by Brent's method on `(-0.9999, 10)`. TWR removes contribution-timing effects; MWR reflects the actual dollar-weighted investor experience. Return attribution splits the flow-adjusted daily return into asset and sector arithmetic contributions (`w_i ΔP_i / NAV_{t-1}`), proportional log contributions (`r_t^log · c_i / r_t`), and geometric contributions (`exp(∑ log contribution) - 1`). Arithmetic contributions sum linearly to cumulative simple return; geometric contributions compound to the TWR wealth ratio.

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

BL starts from an equilibrium prior on excess returns implied by market-cap weights `w_mkt` and risk aversion `λ`:

```
Π = λ Σ w_mkt
```

With `K` views expressed as `P μ = Q + ε`, `ε ~ N(0, Ω)`, where `Ω = τ Σ ∘ confidence-scaling` (or diagonal view variances), the posterior mean and covariance are:

```
μ_BL = [ (τ Σ)^{-1} + Pᵀ Ω^{-1} P ]^{-1} [ (τ Σ)^{-1} Π + Pᵀ Ω^{-1} Q ]
Σ_BL = Σ + [ (τ Σ)^{-1} + Pᵀ Ω^{-1} P ]^{-1}
```

`τ` scales uncertainty in the prior (set to 0.05), `λ = 2.5`, and the Phase 05 implementation supplies three explicit views (`AAPL/MSFT/NVDA` equal-weight view, `JPM`, `XOM`) with confidences `[0.60, 0.50, 0.50]`. The implementation is reused from `src/portfolio_engine.black_litterman_expected_returns` and returns both posterior and prior excess means (risk-free added back).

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
| `01_portfolio_overview_lab.ipynb` | 7 | 10 | 0 | Yes |
| `02_analytics_lab.ipynb` | 8 | 12 | 0 | Yes |
| `03_risk_lab.ipynb` | 10 | 14 | 0 | Yes |
| `04_fundamentals_lab.ipynb` | 7 | 11 | 0 | Yes |
| `05_construction_lab.ipynb` | 10 | 14 | 0 | Yes |
| `06_advanced_lab.ipynb` | 12 | 16 | 0 | Yes |
| `Quant-Research-Stack.ipynb` | 5 | 12 | 0 | Yes |

### 3.2 Phase 01 — Accounting & Attribution (2019-01-02 → 2026-12-17, 2,002 days)

| Metric | Research book | SPY |
|---|---:|---:|
| Annualised return | 30.71% | 15.81% |
| Annualised volatility | 29.60% | 19.35% |
| Sharpe (dynamic `rf = 4.28%`, daily excess series) | 0.96 | 0.72 |
| Maximum drawdown | -35.69% | -33.72% |
| TWR over window | 739.57% | — |
| MWR / XIRR | 30.63% | — |
| Ending NAV (from 100,000; net flows +7,000) | 885,626.54 | — |

- Reconciliation assertions all passed (weights sum to 1, positive shares, NAV = holdings + cash, toy TWR = -3.9507%).
- **Attribution:** NVDA dominates arithmetic contribution (137.98%, geometric 220.87%), then AAPL (46.09% / 50.33%), MSFT (31.88% / 32.01%). Technology sector arithmetic contribution is 215.95% (geometric 536.74%), far above every other sector.
- **Max-drawdown decomposition:** 2026-10-06 → 2026-12-15, -35.69%. NVDA accounts for 92.0% of the log loss; MSFT 5.0%, JPM 1.6%, AAPL 1.4%.

### 3.3 Phase 02 — Exposures & Covariance (2019 onward)

- **Exposure:** all 8 holdings classify as Mega-cap (≥ $200B); sector HHI = 0.28, effective N = 3.51, Technology = 48%; company HHI = 0.13, effective N = 7.49, top-5 weight = 70%.
- **Factor proxies (portfolio):** value -0.072, quality +0.109, growth +0.011, momentum -0.005, size -0.224 (large-cap tilt).
- **Covariance estimators (8 assets):**

| Estimator | Condition number | Avg abs correlation | Shrinkage |
|---|---:|---:|---:|
| Factor-implied | 18.9 | 0.359 | — |
| Ledoit–Wolf | 21.2 | 0.346 | 0.0156 |
| OAS | 22.6 | 0.351 | 0.003 |
| Sample | 23.0 | 0.353 | — |

- **ETF-proxy factor-implied covariance R²:** AAPL 0.59, MSFT 0.67, NVDA 0.68, JPM 0.68, XOM 0.44, JNJ 0.43, PG 0.48, HD 0.51.
- **ETF overlap fixture:** QQQ top-10 sleeve = 54.00% of NAV; SPY top-10 = 35.10%; minimum shared top-10 overlap = 30.50%. The sample portfolio holds 48.00% in QQQ top-10 names, with 26.00% minimum-weight overlap.

### 3.4 Phase 03 — Risk Engineering & Tail Modeling (2005-01-04 → 2026-12-17, 5,524 days)

| Metric | Research book | SPY |
|---|---:|---:|
| Annualised return | 20.7% | 10.5% |
| Annualised volatility (sample) | 20.73% | 18.93% |
| EWMA vol (λ = 0.94) | 24.24% | 25.61% |
| Latest 21-day realised vol | 26.95% | 29.29% |
| Skew / excess kurtosis | 0.083 / 11.533 | -0.003 / 15.181 |
| Max drawdown | -48.36% (2007-12-26 → 2009-03-09) | -55.19% (2007-10-09 → 2009-03-09) |
| Peak-to-trough / recovery days | 439 / 289 | 517 / 1,256 |
| Beta vs SPY / R² / annualised alpha | 1.012 / 0.854 / 9.10% | — |
| Downside deviation (MAR = 0) | 14.20% | — |

**Tail risk (daily):**

| Method | 95% VaR | 95% CVaR | 99% VaR | 99% CVaR |
|---|---:|---:|---:|---:|
| Historical | 1.94% | 3.06% | 3.59% | 5.13% |
| Parametric normal | 2.06% | 2.61% | 2.95% | 3.40% |
| Cornish–Fisher | 1.73% | — | 6.39% | — |
| POT (GPD, 90% threshold) | 1.92% | 3.07% | 3.71% | 5.13% |

- **POT fit:** 553 exceedances, GPD shape `ξ = 0.127`, scale `β = 0.0092`. The positive shape confirms a fat right tail of losses.
- **Moving-block bootstrap (block = 20, 500 draws, 90% CI):** historical VaR 99% = 3.27% / 3.56% / 4.23% (p05 / median / p95); historical CVaR 99% = 4.29% / 5.05% / 5.96%.
- **Tail dependence (5% lower tail vs Gaussian copula):** largest excess conditional co-exceedance is MSFT–NVDA (+18.8 pp), JPM–SPY (+15.9 pp), NVDA–JPM (+15.5 pp), MSFT–HD (+15.4 pp), MSFT–JPM (+15.4 pp).
- **Risk contributions (component share):** AAPL 20.99%, NVDA 20.37%, MSFT 18.61%, JPM 14.45%, HD 8.72%, XOM 7.53%, PG 4.84%, JNJ 4.49%. Market factor explains 86.6% of total model variance.
- **Historical stress replays:** GFC book -22.21% (MDD -37.37%) vs SPY -36.95%; COVID -31.28% (-32.16%) vs -33.40%; 2022 -13.36% (-24.10%) vs -18.18%; Taper tantrum -4.88% (-5.62%) vs -5.55%; EM/China devaluation -5.25% (-11.82%) vs -6.49%.
- **Hypothetical shocks:** equity -20% via beta → -20.24%; rates +200 bp → +11.74% (book's positive rate beta); combined equity/rates → -8.50%; Technology -30% → -14.40%; 300 bp liquidity freeze → -3.00%. Liquidity-adjusted 99% VaR rises from 3.59% (0 bps) to 4.59% (100 bps) and 5.59% (200 bps).

### 3.5 Phase 04 — Fundamentals & Factor Engineering

- **Coverage:** all 8 tickers returned 4–5 annual statement periods; latest Apple FY ended 2026-09-30. Manual ROIC recomputation for AAPL (EBIT 158.063B, tax 17.0%, invested capital 192.204B) = 68.2568%, matching the table exactly.
- **Quality scores (0–100 cross-sectional percentile, composite):**

| Ticker | Score | Missing metrics |
|---|---:|---:|
| NVDA | 83.0 | 0 |
| AAPL | 66.6 | 0 |
| MSFT | 66.1 | 0 |
| JNJ | 52.5 | 0 |
| HD | 46.4 | 0 |
| PG | 41.0 | 0 |
| JPM | 39.4 | 3 |
| XOM | 35.0 | 0 |

- **Reverse DCF (dynamic):** latest `rf = 4.28%`, WACC = `rf + 5% ERP = 9.28%`, terminal growth = 4.28%, explicit horizon = 5 years. Implied 5-year FCF growth: MSFT 25.9%, AAPL 17.4%, NVDA 16.7%, JNJ 14.2%, PG 10.0%, XOM 10.0%, HD 9.6%. JPM is `NaN` because reported FCF is negative (-147.78B).
- **FCF yields:** 1.99% (MSFT), 2.77% (AAPL), 2.85% (NVDA), 3.16% (JNJ), 3.75% (PG), 3.75% (XOM), 3.81% (HD), -18.29% (JPM).
- **Artifact:** `research/data/fundamental_features_latest.parquet`, shape `(8, 12)`, columns profitability, quality, value, investment, size, composite, sector, period, market_cap, fcf, pe, ev_ebitda.

### 3.6 Phase 05 — Portfolio Construction (2015-01-05 → 2026-12-17, 3,007 days)

- **Covariance conditioning:** Sample 21.62, EWMA 129.31, Ledoit–Wolf 20.52 (shrinkage 0.01). OAS comparison: 21.4 (shrinkage 0.002).
- **Selected weights:** Min-variance concentrates in JNJ 34.4%, PG 33.2%, XOM 13.3%; HRP spreads across JNJ 23.2%, PG 22.8%, HD 12.9%, JPM 11.3%, XOM 10.8%, MSFT 8.1%, AAPL 7.6%, NVDA 3.2%; constrained Max-Sharpe hits the NVDA 40% cap with AAPL 17.6% and JNJ 32.5%.
- **Efficient frontier:** feasible target range 13.13% → 38.96% return; volatility 15.09% at the min-variance end to 30.99% at the top; effective N falls from 4.5 to 2.8 as return targets rise.
- **Expected-return sensitivity (max Sharpe):** full-sample mean return 34.09% / vol 25.48% / Sharpe 1.17; half-sample 17.64% / 26.58% / 0.50; 50/50 shrunk 22.14% / 17.41% / 1.03.
- **Constrained min-variance example:** turnover exactly 25.00%, Technology 28.35%, expected return 20.00%, volatility 16.77%, solver optimal.
- **Rebalancing simulation (10 bps one-way cost):**

| Strategy | CAGR | Vol | Sharpe | Max DD | Total one-way turnover | Rebalances |
|---|---:|---:|---:|---:|---:|---:|
| Equal weight — monthly | 24.77% | 19.75% | 1.04 | -32.74% | 233.53% | 97 |
| Equal weight — 5pp band | 25.44% | 19.83% | 1.07 | -32.59% | 87.91% | 12 |
| Min variance — monthly | 13.19% | 16.33% | 0.55 | -30.11% | 169.40% | 97 |
| Risk parity — monthly | 21.20% | 17.97% | 0.94 | -32.07% | 216.33% | 97 |

- **Alternative portfolios (expected return / volatility):** Black–Litterman 22.42% / 18.54%; Resampled max-Sharpe 30.37% / 22.84% (weight dispersion 11.30% avg std); HCP 17.94% / 16.73%; Min correlation 25.02% / 19.71%; Max diversification 19.24% / 16.57%; Fractional Kelly 34.90% / 26.21%; Empirical CVaR 99% 12.02% / 15.39%. All are 100% invested.
- **Black–Litterman posterior means** pull extreme sample means toward equilibrium: AAPL 14.16% vs 25.98% sample, NVDA 20.34% vs 59.40%, JPM 12.67% vs 19.36%, JNJ 8.57% vs 11.84%.
- **Cardinality (exact 4-of-8 min-variance):** MSFT 11.87%, XOM 15.37%, JNJ 36.49%, PG 36.27%; portfolio volatility 15.20%.
- **Turnover penalty grid:** increasing penalty from 0 to 0.005 cuts one-way turnover from 51.0% to 35.8% (NVDA 0.8% → 0%, JNJ 34.4% → 29.0%) with ex-ante volatility moving only 15.09% → 15.31%.
- **Cost sensitivity (10 → 100 bps all-in):** equal-weight monthly CAGR 24.77% → 24.44%; 5pp band 25.44% → 25.32%.

### 3.7 Phase 06 — Advanced Research (train 2015-01-05 → 2021-12-31, 1,762 days; test 2022-01-03 → 2026-12-17, 1,245 days)

- **PCA:** PC1 explains 52.25% train vs 35.69% test; PC2 12.64% → 20.34%; PC3 10.50% → 11.61%. PC1 loading correlation train vs test = 0.503 (moderate stability only).
- **Factor models (excess returns vs dynamic `rf` from `^TNX`):**

| Model | Avg train R² | Avg OOS R² | Avg abs annual alpha |
|---|---:|---:|---:|
| CAPM | 0.482 | 0.196 | 12.91% |
| FF3 proxy | 0.591 | 0.299 | 9.93% |
| FF5 proxy | 0.621 | 0.350 | 9.85% |
| FF5 + RATE | 0.623 | 0.345 | — |

- **ICA / NMF:** ICA IC1 loading correlation with PC1 = 0.138 (rotationally distinct); NMF produces sparse non-negative loadings.
- **HMM regimes (2-state Gaussian):** test high-vol state 524 days (mean daily return 0.0009%, mean 20-day vol 1.41%); low-vol state 721 days (0.0758%, 0.70%). Transition matrix (ordered low/high): `[[0.990, 0.010], [0.020, 0.980]]`. Refit on the test window recovers state mean vols 0.73% / 1.49%, consistent with the train-fit ordering.
- **Regime-conditioned covariance:** low-vol 1,201 days, average vol 19.71%, average |corr| 0.195, condition number 14.3; high-vol 542 days, average vol 39.21%, average |corr| 0.587, condition number 39.9 (vol spread 19.50 pp).
- **Bayesian estimators (monthly):** hierarchical means shrink NVDA 68.62% → 56.57%, AAPL 32.37% → 33.32%; inverse-Wishart covariance reduces average off-diagonal |corr| from 0.349 to 0.271.
- **Volatility forecasting (variance MSE / vol MAE):** GARCH(1,1)-t 15.78 / 0.611; naive 21-day 16.18 / 0.603; EWMA 0.94 15.43 / 0.603. GARCH beats naive 21-day variance MSE but not EWMA.
- **Return forecasting scorecard (test RMSE / MAE):**

| Model | RMSE | MAE |
|---|---:|---:|
| ARIMA(1,0,0) | 0.01109 | 0.00778 |
| Local level state-space | 0.01110 | 0.00778 |
| Naive train mean | 0.01109 | 0.00778 |
| Random walk (0) | 0.01110 | 0.00780 |
| Random Forest | 0.01117 | 0.00781 |
| XGBoost | 0.01167 | 0.00820 |
| LightGBM | 0.01182 | 0.00831 |
| VAR(5) static SPY | 0.01109 | 0.00778 |
| GRU(16) 20-day sequence | 0.01510 | 0.01205 |

- **Clustering:** K-Means and Spectral separate the cyclical/value cluster (JPM, XOM, JNJ, PG) from the growth/tech cluster (AAPL, MSFT, NVDA, HD), while DBSCAN at `eps = 0.55` labels all 8 points as one cluster (no density-separated outliers).
- **GMM regimes:** test high-vol 188 days (mean return -0.2715%, mean vol20 1.83%); low-vol 1,057 days (0.1005%, 0.85%).
- **Anomaly detection:** Isolation Forest flagged 80 days; Mahalanobis distance (Ledoit–Wolf inverse covariance, χ² threshold 5.11) flagged 70 days. Mean daily return on flagged days: 0.0384% (IF) and 0.3370% (Mahalanobis). Top joint flags include 2026-11-23, 2025-04-09, 2023-05-25, 2022-11-10, 2026-07-30.

### 3.8 Empirical conclusions & data limitations

1. **Return forecasting fails out-of-sample.** Every flexible model (tree ensembles, VAR, ARIMA, state-space, GRU) lands at or worse than the naive train-mean / random-walk baseline on RMSE (`≈ 0.01109`) and MAE (`≈ 0.00778`). Daily equity returns are close to a martingale difference; added model capacity only adds variance. This is why Phase 05 relies on covariance estimation, shrinkage, and allocation constraints rather than aggressive return forecasts.
2. **Volatility is forecastable; returns are not.** GARCH and EWMA exploit volatility clustering and beat the naive 21-day variance baseline on MSE (EWMA best at 15.43 vs 16.18). This supports volatility targeting and risk budgeting over directional timing.
3. **Shrinkage matters most for conditioning.** Ledoit–Wolf and OAS reduce condition numbers modestly in an 8-asset universe (23.0 → 21.2 / 22.6) and become essential when scaling to larger universes; EWMA covariance is poorly conditioned (129.3) because of near-singular recent-window estimation.
4. **The dominant risk is concentration.** NVDA drives 92% of the worst drawdown in Phase 01, Technology is 48% of capital, and the market factor explains 86.6% of model variance. Position and sector caps bind in the constrained optimizers.
5. **Tail risk is fat and asymmetric.** Excess kurtosis is 11.5 (book) / 15.2 (SPY); GPD shape `ξ = 0.127`; empirical lower-tail co-exceedance exceeds the Gaussian copula by 14–19 pp for the most correlated pairs. Normal VaR understates 99% losses; EVT/POT and bootstrap intervals are more honest.
6. **Rebalancing bands cut turnover by ~62% with no CAGR loss.** A 5pp drift band drops rebalances from 97 to 12 and turnover from 233.5% to 87.9% while slightly improving CAGR (25.44% vs 24.77%) and Sharpe (1.07 vs 1.04).
7. **Fundamental data caveats.** yfinance statement coverage is annual-only, not point-in-time, and banks (JPM) lack comparable EV/EBITDA, margins, and FCF fields (3 missing metrics). Reverse-DCF outputs are sensitivities to dynamic WACC/terminal-growth assumptions, not price targets.
8. **Survivorship & overlap caveats.** The 8-name universe is a current-constituent sample (survivorship-biased); ETF overlap uses a curated top-10 fixture because yfinance does not expose complete holdings.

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
| `research/notebooks/Quant-Research-Stack.ipynb` | Master map + live verification (data coverage, execution audit, dynamic-rf scorecard, plots) | Executed, 0 errors |

### 4.2 Supporting modules & helpers

| Path | Purpose | Changes in this pass |
|---|---|---|
| `research/notebooks/Phases/phase_utils.py` | Shared data loading, metadata, caching, theme, return helpers | Added `^IRX` to universe, incremental cache fill, `risk_free_annual_series`, `risk_free_daily_series`, `latest_risk_free_rate` |
| `src/portfolio_engine.py` | Reusable risk/optimization mechanics, BL, risk-free loader | `get_risk_free_rate` now falls back FRED GS10 → `^IRX` → `^TNX` → explicit warning before constant |
| `src/portfolio_pipeline.py` | End-to-end pipeline orchestration | Consumes dynamic risk-free rate from engine; no hardcoded rf |
| `backend/app/*` | FastAPI service, ingestion, performance, DB, IBKR integration | Unchanged |
| `research/notebooks/Phases/0*_lab.md` | Written companion guides for each phase | Available alongside notebooks |

### 4.3 Generated artifacts & data

| Path | Description |
|---|---|
| `research/data/phase_universe_prices.parquet` | Cached adjusted-close prices, 5,525 × 17, 2005-01-03 → 2026-12-17 |
| `research/data/phase_metadata.json` | Cached yfinance metadata for the 8-name sample |
| `research/data/fundamental_features_latest.parquet` | Phase 04 factor features snapshot, shape `(8, 12)` |
| `data/portfolio.db` | Application book-of-record database (backend) |
| `SUMMARY.md` | This master reference document |

### 4.4 Dynamic risk-free verification

- Latest `^IRX` (13-week T-bill) close: **4.280%** on 2026-12-17; `^TNX` (10-year) fallback available and populated.
- Annual rate → daily: `(1 + r_annual)^(1/252) - 1 ≈ 0.000166` (1.66 bps/day).
- Applied dynamically in Phase 01 Sharpe, Phase 04 reverse-DCF WACC/terminal growth, Phase 05 max-Sharpe/BL/Kelly/rebalancing Sharpe, Phase 06 factor excess returns, and the master stack scorecard.
- No literal `rf = 0.02` or flat 2% risk-free assumption remains in any phase notebook.

### 4.5 Verification protocol result

1. All 7 notebooks execute sequentially with `exit status 0` and **zero error outputs**.
2. Plots render with titles, axis labels, and legends; tables use formatted Stylers.
3. Dynamic risk-free rate is sourced from the yield curve everywhere; no hardcoded flat rate remains.
4. `SUMMARY.md` contains the complete architecture, mathematics, empirical audit, and inventory.
