# PHASE 3 — Correcciones de desempeño, causalidad y reproducibilidad

Fecha: 2026-12-28
Rama de trabajo: `audit/cleanup` (worktree `../Portfolio-audit`)
Base: `edb36d5` + commits de PHASE 0/1/2 (`a668917`, `54193b8`, `414eb46`)
Alcance: 7 defectos confirmados del prompt, más validaciones de hipótesis (metadata, leakage, covarianza, prior BL, reproducibilidad).

No se tocó el repo principal, el crontab, `.env`, `data/portfolio.db`, statements ni el snapshot original `research/data/snapshots/2026-12-19/`.

---

## 1. Resumen de correcciones

| # | Defecto confirmado | Corrección | Test |
|---|---|---|---|
| 1 | El gráfico de Performance graficaba `p.value` en vez de `p.index` | `frontend/js/components/series.js` (`cleanSeries`) prioriza `p.index ?? p.value`; `chart.js` lo importa; `risk.js` entrega `index` | `tests/test_frontend_chart.py` (Node real, sin framework) |
| 2 | MWR anualizado (XIRR) se mostraba sobre ventanas de pocos días | `performance.py`: `mwr` solo si hay flujos y ventana ≥ 365 días; `mwr_period` acumulado para ventanas cortas; sin flujos no se muestra MWR; notas explican el motivo; UI con label dinámico “MWR (ann.)” / “MWR (period)” | `tests/test_backend_performance.py` (3 casos) |
| 3 | Walk-forward de `portfolio_engine` usaba `Q` fijo, rf de hoy en todo el pasado y no descontaba costos: look-ahead | Covarianza de retornos simples; rf histórica aceptada como `Series`; vistas por defecto trailing 63d (`view_mode="trailing_momentum"`); `Q` fijo solo explícito (`view_mode="fixed"`); pesos derivan entre rebalanceos; costo 10 bps en entrada y rebalanceo | `tests/test_phase3_audit.py` (causalidad + costos + validaciones) |
| 4 | Walk-forward del dashboard: universo = holdings actuales sin aviso, cash a 0% con Sharpe que restaba rf, rf de hoy para todo el período, pesos constantes sin costo ni entrada, p-values unilaterales sin corrección múltiple | Universo explícito o disclosure `universe_basis="current_book"`; rf histórica causal `^IRX` → `^TNX` → 3%; cash devenga rf diaria; pesos derivan en el bloque; costo de entrada y rebalanceo; p-values bilaterales + Holm en las 3 comparaciones | `tests/test_phase3_audit.py` + smoke existentes de `test_backend_quant.py` |
| 5 | Sharpe inconsistente: `portfolio_engine` usaba `(CAGR − rf)/vol` y `quant._wf_stats` usaba media aritmética | Definición canónica única: media aritmética de excesos diarios / std de excesos diarios × √252 con rf diaria alineada; `historical_performance_summary`, `oos_performance_summary`, `_wf_stats` y notebooks alineados; `sharpe_ratio()` de MVO queda como ratio de frontera (media-varianza), distinto y documentado | `test_sharpe_uses_arithmetic_daily_excess_returns`, `test_wf_stats_sharpe_uses_historical_rf_and_holm_is_monotone` |
| 6 | rf inconsistente: FRED `GS10` con fallback 4% vs `^IRX` vs fallback 3% / clamp 8% | Convención compartida: preferir T-bill 3 meses (`^IRX` / FRED `DTB3`), fallback `^TNX`, clamp `0–8%`, constante `3%`; `portfolio_engine.get_risk_free_rate` actualizado; dashboard usa la misma familia y clamp; `risk.py` mantiene `sharpe_rf0` etiquetado explícitamente como rf = 0 | `test_risk_free_daily_aligns_series_causally_and_fills_gaps`, `test_dashboard_rf_history_is_causal_with_tnx_and_fallback` |
| 7 | Reproducibilidad: snapshot gitignored, clon no reproduce; notebooks usaban `datetime.today()` | End date fijado en `config/research_config.yaml` (`windows.notebook_backtest_end: 2026-12-18`); los 3 `Portfolio*.ipynb` leen esa fecha; se propone muestra sintética determinística (ver §3) | `test_notebooks_use_pinned_end_date_and_simple_covariance` |

## 2. Detalle de reproducir → causa → consecuencia → corrección

### 2.1 Performance chart (`p.value` vs `p.index`)
- **Reproducir:** los builders del backend devuelven `series` con `{date, index, value}` / `{date, value}` y el chart debía usar el índice normalizado; el código anterior tomaba `p.value` primero.
- **Causa:** dos componentes (`chart.js` y `risk.js`) asumían campos distintos.
- **Consecuencia:** el gráfico de Performance podía mostrar retornos acumulados en escala de índice o valores en porcentaje, según el endpoint, con quiebres/valores incorrectos.
- **Corrección:** `cleanSeries` centraliza la selección (`index ?? value`), filtra fechas/valores inválidos y ordena; `risk.js` envía `index`. Tests con Node validan precedencia, fallback y orden.

### 2.2 MWR en ventanas cortas
- **Reproducir:** con flujos en pocos días, `_mwr` resolvía XIRR anualizado y se mostraba como MWR junto a TWR acumulado.
- **Consecuencia:** un retorno de 2 días podía exhibirse como “15% MWR” anualizado sin ventana ni advertencia.
- **Corrección:** `MWR_MIN_DAYS = 365`; `mwr` anualizado solo si hay flujos en el período y duración ≥ 365 días; en ventanas cortas se reporta `mwr_period = (1+xirr)^(días/365)−1` y `mwr_basis="period"`; sin flujos ambos quedan `None` y la nota explica que MWR requiere flujos externos. `overview.js` muestra el label y la nota correctos.

### 2.3 Walk-forward de `portfolio_engine`
- **Reproducir:** `walk_forward_backtest` aplicaba el mismo `P, Q` fijo (incluidos views elegidos a mano), usaba un único `risk_free_rate` para todo el histórico y aplicaba pesos del bloque sin costo; la primera entrada no se cobraba.
- **Causa:** el motor estaba pensado para explicar BL estático, no para un test OOS causal; los views fijos contienen información del futuro si fueron elegidos con el dataset completo.
- **Consecuencia:** sesgo de look-ahead en las vistas y en la rf; resultados no presentables como OOS.
- **Corrección:**
  - Firma nueva: `risk_free_rate: float | pd.Series`, `P=None, Q=None`, `view_mode="trailing_momentum" | "fixed" | "none"`, `view_window=63`, `cost_bps=10.0`.
  - `fixed` exige `P,Q` y solo se usa de forma explícita; pasar `Q` con el modo trailing lanza error.
  - Covarianza de retornos simples; `simple_df = expm1(log_returns)`.
  - Vistas trailing: `P @ (media anualizada trailing) − (sum P) * rf_t`.
  - Pesos derivan día a día con precios y cash devenga rf diaria exacta; el turnover se calcula contra pesos derivados y cash, y el costo se carga el primer día del bloque; la entrada desde cash también paga costo.
  - Los notebooks actualizados usan `rf_annual_series`, `Q=None`, `view_mode="trailing_momentum"`, `cost_bps=10.0`.

### 2.4 Walk-forward del dashboard
- **Reproducir:** `build_walkforward` tomaba holdings actuales como universo histórico, `vol_target` dejaba cash a 0% mientras el Sharpe restaba rf, usaba `u["rf"]` actual para todo el OOS, extendía `seg @ w` constante sin costo/entrada, y calculaba p-values unilaterales sin Holm.
- **Corrección:**
  - `_universe(..., universe=None)`: si se pasa lista explícita usa esa lista y weights iguales para el payload; si no, mantiene holdings actuales y marca `universe_basis="current_book"` + nota de selection bias.
  - `_rf_history`: serie anual causal por fecha con `^IRX` (último dato ≤ fecha), fallback `^TNX`, fallback 3% arrastrado o inicial, clamp 0–8%, y descripción `rf_source`.
  - `_wf_stats(net, rf_daily)`: Sharpe canónico con excesos diarios; el cash de `vol_target` y de cualquier asignación suma `rf_daily` diaria.
  - Bloques con drift buy-and-hold; turnover de entrada/rebalanceo y costo neto; grid de costos reaplica los mismos caminos.
  - Bootstrap pareado circular bilateral (`_two_sided_bootstrap_p`) y Holm (`_holm_adjust`); campos `p_value`, `p_holm`; `quantlab.js` muestra `p_holm` y aclara “two-sided / Holm”.
  - Notas del payload y footer de UI declaran universo, rf histórica, drift, costos y selección.
- **Limitación residual:** un universo de holdings actuales sigue siendo selection-biased; no puede reconstruirse un universo point-in-time sin una fuente histórica. Ahora es explícito y configurable (`universe=`), y el texto de UI lo dice.

### 2.5 Sharpe canónico
- **Reproducir:** `historical_performance_summary`/`oos_performance_summary` calculaban `(CAGR − rf)/vol`, mientras `_wf_stats` usaba media aritmética; los valores podían diferir para la misma serie.
- **Corrección:** `sharpe_from_returns` / `risk_free_daily` en `portfolio_engine`; `_wf_stats` implementa la misma fórmula con rf diaria histórica. Se documenta que el `sharpe_ratio()` de optimización es el Sharpe media-varianza de frontera y que `risk.py` reporta `sharpe_rf0` (rf = 0) con nombre propio.

### 2.6 Risk-free compartida
- **Reproducir:** `get_risk_free_rate` usaba FRED `GS10` (10 años) y default 4%; `quant._rf_rate` usaba `^IRX`/`^TNX` con default 3% y clamp 0–8%; `phase_utils` usaba `^IRX`/`^TNX`.
- **Corrección:** convención documentada y aplicada en `portfolio_engine` (FRED `DTB3` o Yahoo `^IRX` → `^TNX` → 3%, clamp 0–8%) y `quant` (`_rf_history`); `phase_utils` ya usaba la misma familia. `quant._rf_rate` queda como helper legado sin uso en `_universe` pero conserva compatibilidad.

### 2.7 Reproducibilidad
- **Reproducir:** snapshot gitignored; `Portfolio*.ipynb` usaban `datetime.today()`; un clon limpio no tiene `research/data/snapshots/2026-12-19/`.
- **Corrección:** `windows.notebook_backtest_end: "2026-12-18"` en `config/research_config.yaml`; los 3 notebooks cargan el YAML y usan `END_DATE`; se añadió test estático. La covarianza de los notebooks y `prepare_returns` ahora es de retornos simples.
- **Términos de fuente:** los precios/metadata de Yahoo Finance (yfinance) no son redistribuibles como snapshot versionado en un repo público. Se propone, en lugar de commitear el snapshot real, un **generador sintético determinístico** (semilla fija) que produzca precios, metadata y statements ficticios con el mismo esquema, versionar solo el generador (y quizás un CSV/parquet pequeño sintético si se acepta), y permitir que los labs carguen `--synthetic`/ruta local. El snapshot real sigue gitignored.

## 3. Validaciones de hipótesis

| Hipótesis | Resultado | Evidencia |
|---|---|---|
| Market caps/fundamentals/metadata de hoy contaminan backtests históricos | Confirmado como riesgo; Phase 4/5 ya declaran metadata current-vintage y Phase 5 aclara que la sección BL es estática as-of snapshot, no backtesteada. No se usan para retornos históricos; queda explícito en `LIMITATIONS.md`. | `Phases/04_fundamentals_lab.ipynb`, `Phases/05_construction_lab.ipynb`, `docs/LIMITATIONS.md` |
| Covarianza log vs simple | Diferencia pequeña para retornos diarios, pero conceptualmente incorrecta al mezclar cov(log) con P&L simple. Corregido a retornos simples en `portfolio_pipeline.prepare_returns` y `portfolio_engine.walk_forward_backtest`; `log_returns` se conserva para diagnósticos/simulación. | `test_prepare_returns_covariance_matches_simple_returns` |
| Leakage Fase 6 (HMM/forecast) | HMM causal: `hmm_filtered_probabilities` es filtro forward; `regime_covariances_from_filtered` usa `train_probs` + retornos de train; `select_hmm_state_count` elige por `val_loglik`, reporta `test_loglik` solo como transparencia; `hmm_seed_stability` elige seed por `train_loglik`. Forecast: features con lag y embargo; `random_search_params` con `TimeSeriesSplit(gap=5)`. Test nuevo confirma que cambiar test no cambia `best_k` ni `val_loglik`. | `test_hmm_state_selection_does_not_use_test_data`; `test_phase5_causal.py` (requiere cvxpy) y `test_phase6_advanced.py` (entorno con statsmodels) ya existían |
| Prior BL del dashboard | Usa `book_weights` como prior de equilibrio (no market-cap); se aclaró en label/footer de `quantlab.js` y en `LIMITATIONS.md`. Phase 5 usa market-cap del snapshot para su sección estática, no para backtest. | `frontend/js/views/quantlab.js`, `backend/app/quant.py` |
| Dependencias del entorno | Env base carece de `cvxpy` y tiene statsmodels/numpy incompatibles; el venv temporal de PHASE 1 (`/tmp/portfolio-audit-venv`, Python 3.10) sí tiene todo. | comandos §4 |

## 4. Pruebas ejecutadas

Con `/tmp/portfolio-audit-venv/bin/python`:

- `pytest -q tests/test_phase3_audit.py tests/test_backend_performance.py tests/test_backend_quant.py tests/test_frontend_chart.py tests/test_rf.py` → **45 passed**.
- `pytest -q` (suite completa) → **202 passed, 1 failed**.
  - Único fallo: preexistente `tests/test_build_docs.py::test_companion_docs_have_no_blank_tables_or_none_tickers` por ruta absoluta `/home/alex/TRADING/Portfolio/research/data/factors` en `research/results/phase6_advanced_metrics.json` (ya anotado en PHASE 1/2; no relacionado con PHASE 3).
- `node --check` sobre `chart.js`, `series.js`, `overview.js`, `risk.js`, `quantlab.js` → OK.
- `python -m py_compile` sobre `portfolio_engine.py`, `portfolio_pipeline.py`, `quant.py`, `performance.py` → OK.

## 5. Archivos tocados en PHASE 3

- Backend: `backend/app/performance.py`, `backend/app/quant.py`.
- Frontend: `frontend/js/components/series.js` (nuevo), `chart.js`, `overview.js`, `risk.js`, `quantlab.js`, `data.js`.
- Research: `src/portfolio_engine.py`, `src/portfolio_pipeline.py`, `config/research_config.yaml`, `research/notebooks/Portfolio.ipynb`, `Portfolio-Research.ipynb`, `Portfolio-Copy1.ipynb`.
- Tests: `tests/test_backend_performance.py`, `tests/test_frontend_chart.py` (nuevo), `tests/test_phase3_audit.py` (nuevo).
- Docs: `docs/METHODS.md`, `docs/LIMITATIONS.md`, `docs/audit/PHASE3_FINDINGS.md` (este archivo), `docs/audit_progress.md`.

## 6. Residual / fuera de alcance

- `CAGR`/`Max DD` de `walk_forward` mostrados sin costos antes; ahora el headline es neto 10 bps y los notebooks lo declaran. Slippage, market impact e impuestos siguen fuera.
- Los outputs embebidos en los `Portfolio*.ipynb` son de la corrida previa; el markdown aclara que deben re-ejecutarse para ver números actuales.
- El fallo preexistente de `test_build_docs` (ruta absoluta en JSON de Fase 6) queda para la fase de limpieza/documentación.
- La muestra sintética redistribuible queda propuesta; no se agregó generador en esta fase.
