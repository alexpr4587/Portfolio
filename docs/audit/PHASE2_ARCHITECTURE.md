# PHASE 2 — Auditoría de arquitectura

Fecha: 2026-12-28
Rama de trabajo: `audit/cleanup` (worktree `../Portfolio-audit`)
Base: `edb36d5` (main) + commits de PHASE 0/1
Alcance: mapa de imports y flujo de datos, duplicación de métodos cuantitativos con tests cruzados, propuesta de división de `quant.py` / `quantlab.js`, dependencias no declaradas y conflicto de nombre "Phase 6".

No se unificó ninguna implementación ni se cambió ningún cálculo. Los únicos cambios de código son tests nuevos y la declaración de dependencias.

---

## 1. Mapa de imports y flujo de datos real

### 1.1 Los tres sistemas y sus fronteras

| Sistema | Entrada | Núcleo | Salida / persistencia |
|---|---|---|---|
| **Portfolio OS (app)** | `frontend/` (ES modules sin build), `backend/app/` (FastAPI), IBKR read-only, CSV de statements | `main.py` arma rutas y llama módulos de dominio | SQLite `data/portfolio.db`, JSON `/api/*`, CSV exports, PNGs de UI |
| **Librería de research** | `src/` (NumPy/Pandas/SciPy/sklearn/cvxpy/statsmodels/torch) | `portfolio_engine.py`, `optimizers.py`, `estimators.py`, `advanced.py`, `factors.py`, `forecast_eval.py`, `portfolio_pipeline.py` | funciones reutilizables y tablas/figuras para notebooks |
| **Labs y scripts** | `research/notebooks/` + `phase_utils.py` + `book.py` + `viz_linkedin.py`; `scripts/`; `docs/build_*.py` | notebooks Phases 01–06, master `Quant-Research-Stack.ipynb`; runner `scripts/run_all.py` | snapshot congelado, parquets de book, `research/results/*.json`, companions `.md`, docs generadas |

Fronteras verificadas:

- `Dockerfile` copia solo `backend/` y `frontend/` (más `requirements.txt`). El backend **no puede importar `src/`**; de hecho ningún archivo de `backend/app/` importa `src`.
- `src/` no importa `backend/app/`. La única dependencia cruzada research→app es `src/estimators.py` importando `min_variance_weights` de `src/optimizers.py` de forma diferida dentro de una función (evita el ciclo al importar).
- Los labs `05_construction_lab` y `06_advanced_lab` (y los notebooks `Portfolio*`) importan `src`; los labs 01–04 usan `phase_utils`/`book`/`viz_linkedin`. `scripts/check_consistency.py` importa `phase_utils`. `scripts/seed_instrument_meta.py` importa `app.*` asumiendo `PYTHONPATH=backend`.
- `hands-on data`: `frontend/js/views/*.js` importan componentes y datos; `frontend/js/views/quantlab.js` es además una librería de paneles compartida por `overview`, `analytics`, `risk`, `construction` y `journal`.

### 1.2 Grafo de imports del backend (`backend/app/`)

```text
main.py
 ├─ config.py (leaf)          db.py -> config.py          classify.py (leaf)
 ├─ ibkr.py -> classify, config
 ├─ ingest.py -> config, db, ibkr
 ├─ importers.py -> classify, config, db
 ├─ queries.py -> db
 ├─ benchmarks.py -> db, duckdb, yfinance
 ├─ performance.py -> benchmarks, config, queries
 ├─ analytics.py -> config, queries, benchmarks, duckdb, yfinance
 ├─ fundamentals.py -> analytics, config, queries, pyarrow
 ├─ risk.py -> analytics, benchmarks, config, performance, queries
 ├─ optimizer.py -> analytics, config, queries
 ├─ advanced.py -> analytics, config, queries
 ├─ quant.py -> analytics, advanced, config, optimizer, queries, risk
 │              (y también benchmarks/advanced/optimizer de forma diferida)
 ├─ journal.py -> db
 └─ main.py -> todos los anteriores, fastapi
```

Puntos reales del backend:

- `config.py` carga `.env` y define `Settings`/`SETTINGS`; `db.py` define el esquema SQLite (10 tablas: `accounts`, `account_snapshots`, `positions`, `transactions`, `cash_flows`, `sync_runs`, `instrument_meta`, `benchmark_prices`, `journal_entries` y migraciones).
- Rutas API en `backend/app/main.py:112-633`: `/api/health`, `/api/status`, `/api/meta`, `/api/sync`, `/api/overview`, `/api/positions`, `/api/transactions`, `/api/cashflows`, `/api/performance`, `/api/analytics`, `/api/risk`, `/api/fundamentals`, `/api/construction`, `/api/quant/{montecarlo,black-litterman,frontier,factors,riskcharts,stress,covariance,tail,walkforward}`, `/api/advanced`, `/api/journal`, `/api/import/statement`, `/api/export/{dataset}.csv`, `/api/benchmarks/status`, `/api/databank/status`.
- `quant.py` importa las piezas de optimización de `backend/app/optimizer.py` (OAS, min var, risk parity, HRP, diagnóstico) y reutiliza `risk.py` para VaR/ES/kurtosis. No usa sklearn ni cvxpy: el backend es NumPy puro.

### 1.3 Grafo de imports de `src/`

```text
portfolio_engine.py -> numpy, pandas, scipy, yfinance (try), fredapi (try)
estimators.py -> numpy, pandas, scipy.linalg, sklearn.covariance.LedoitWolf, src.optimizers (diferido)
optimizers.py -> cvxpy, numpy, pandas, scipy.cluster/optimize, sklearn.covariance (OAS/LedoitWolf),
                 src.estimators.james_stein_expected_returns, src.portfolio_engine.black_litterman_expected_returns
advanced.py -> numpy, pandas, scipy, sklearn, hmmlearn, arch, torch (sin imports de src)
factors.py -> numpy, pandas, statsmodels, src.forecast_eval
forecast_eval.py -> numpy, pandas, scipy, sklearn, statsmodels, xgboost, lightgbm, torch
portfolio_pipeline.py -> matplotlib, seaborn, numpy, pandas, scipy, src.portfolio_engine
```

No hay imports de `backend/` desde `src/`. `portfolio_engine.get_risk_free_rate` usa `fredapi` si existe `FRED_API_KEY` y degrada a yfinance (`^IRX`/`^TNX`) o a una constante; `fredapi` es opcional en import-time (`try/except ImportError`).

### 1.4 Labs, notebooks y scripts

- `scripts/run_all.py` ejecuta en orden: `01 → 02 → 04 → 06 → 03 → 05 → master` (reescribe `research/results/run_manifest.json`).
- `research/notebooks/Phases/phase_utils.py` contiene `load_snapshot()` (lee `research/data/snapshots/<fecha>/manifest.json` y parquets), `load_prices()`, `rf_daily_series()`, tema de gráficos; importa `yaml` y `matplotlib`.
- `book.py` construye/exporta los libros de research (`book_*.parquet`) a `research/data/` y `phase_utils.cache_dir()`.
- Los labs 05/06 consumen resultados de fases previas: por ejemplo, 05 lee `phase6_hierarchical_bayes_means.json`, `phase6_bayes_means/cov.parquet`, `phase6_regime_cov.parquet` y `phase6_advanced_metrics.json`; 03 lee `phase6_regime_cov.parquet`.
- `docs/build_docs.py`, `scripts/check_doc_numbers.py`, `scripts/render_features.py`, `scripts/check_consistency.py` y `phase_utils.py` importan `yaml` (PyYAML).
- `research/notebooks/02_analytics_lab.ipynb`, `Portfolio.ipynb`, `Portfolio-Copy1.ipynb`, `Untitled.ipynb` importan `seaborn`; `Portfolio*` también importan `fredapi` (sólo `Untitled` lo hace directo) y `yfinance`.

### 1.5 Flujo de datos real (de punta a punta)

```text
IBKR Gateway (read-only) ──ibkr.fetch_snapshot──> ingest.sync_from_ibkr
                                                        │
CSV statement ──importers.parse_statement──> importers.apply_import
                                                        ▼
                                             SQLite data/portfolio.db
                                       (accounts, snapshots, positions,
                                        transactions, cash_flows, ...)
                                                        │
               ┌────────────────────────────────────────┴─────────────────────────┐
               ▼                                                                  ▼
   queries.py / performance.py                                   analytics.py price_histories
   (overview, positions, TWR/MWR,                                 ├─ DATABANK silver parquet (DuckDB)
    benchmarks.py cache→lake→yfinance)                           ├─ SQLite benchmark_prices cache
               │                                                  └─ position marks / yfinance backfill
               ▼                                                                  │
   backend modules: analytics, risk, fundamentals, optimizer, quant, advanced      │
               │                                                                  │
               ▼                                                                  ▼
        FastAPI /api/* JSON  ──> frontend data.js loaders ──> store.js ──> views/*.js
               │
               └─ export CSV y vistas: overview/portfolio/analytics/risk/research/
                  construction/journal/quantlab/data/settings

Research (paralelo, no conectado a la app):
  snapshot congelado 2026-12-19 ──> phase_utils.load_snapshot
  book.py exports (research/data/book_*.parquet) ──> labs 01–06 ──> research/results/*.json + .md
  src/*.py ──> notebooks 05/06 y Portfolio*; scripts/check_consistency valida docs/resultados
```

Flujo de ejecución del frontend:

1. `main.js` inicializa `state`, rutas, `startRouter`, renderiza topbar y vista, dispara `loadTopbar()` y `loadRoute(route)`.
2. `data.js` carga cada endpoint con flags `loading/error` en `store.js`; `loadQuantAll` dispara los 9 endpoints quant en lotes de a 2.
3. Cada vista (`views/*.js`) lee slices de `state` y delega en `components/*` y en `views/quantlab.js` para paneles compartidos.
4. `actions.js` maneja sync/import/refresh; `api.js` centraliza fetch y errores.

Observaciones de arquitectura para fases siguientes (sin acción en esta fase):

- `ARCHITECTURE.md` está desactualizado: describe la app como "Phase 1 tracker" y dice que el dashboard no hace modelos, pero hoy existen módulos live 2–6 y Quant Lab. Lo dejo anotado para PHASE 5.
- `phase_utils.project_root()` exige `PLAN.md` en la raíz (dependencia para PHASE 4, ya listada en el prompt).
- `research/data/` y el snapshot están gitignored; un clon limpio no reproduce los labs sin copiar/descargar datos (tema de PHASE 3/6).

---

## 2. Implementaciones duplicadas y tests cruzados

### 2.1 Métodos duplicados encontrados

| Método | `src/portfolio_engine.py` | `src/optimizers.py` | `backend/app/optimizer.py` | `backend/app/quant.py` |
|---|---|---|---|---|
| Min variance | `min_variance_portfolio_weights` (`:307`, SLSQP, cap 0.40) | `min_variance_weights` (`:92`, cvxpy CLARABEL, cap 1.0) | `min_variance_weights` (`:91`, gradiente proyectado, cap 1.0) | reutiliza `optimizer.min_variance_weights` (`:667`) |
| Risk parity | no hay RP real; `inverse_volatility_weights` (`:337`) es 1/vol | `risk_parity_weights` (`:110`, SLSQP, cap opcional) | `risk_parity_weights` (`:134`, CCD, sin cap) | reutiliza `optimizer.risk_parity_weights` |
| HRP | no | `hrp_weights` (`:322`, scipy linkage + bisection tree por defecto, también `halves`) | `hrp_weights` (`:206`, single-linkage propio + halves recursivo) | reutiliza `optimizer.hrp_weights` |
| Black-Litterman | `black_litterman_expected_returns` (`:202`) | `black_litterman_score_weights` (`:623`) envuelve engine | no | `black_litterman_posterior` (`:174`, misma fórmula) |
| Max Sharpe | `max_sharpe_weights` (`:265`, SLSQP, cap 0.40) | `max_sharpe_weights` (`:198`, SLSQP, cap 0.40) | no | `max_sharpe_weights_grad` (`:211`, gradiente proyectado, cap 0.35) |
| OAS | no | `estimate_covariance(..., "oas")`/`covariance_shrinkage` (`:35`, sklearn `OAS`) | `oas_shrinkage` (`:45`, fórmula NumPy) | reutiliza `optimizer.oas_shrinkage`; además `ledoit_wolf_covariance` (`:1607`, NumPy) |
| Ledoit-Wolf | no | `estimate_covariance(..., "ledoit_wolf")` (sklearn) | no | `ledoit_wolf_covariance` (`:1607`, NumPy) |

### 2.2 Resultados de los tests cruzados

Archivo nuevo: `tests/test_cross_implementations.py` (mismos inputs para cada copia). Corrida:

```text
$ /tmp/portfolio-audit-venv/bin/python -m pytest -q tests/test_cross_implementations.py
........                                                                 [100%]
8 passed in 1.49s
```

Diferencias medidas con covarianza de 4 activos (`TOY_COV` del test), tope común:

| Comparación | Diferencia máxima (pesos) | Veredicto |
|---|---:|---|
| Min variance backend vs `src.optimizers` (cap 1.0) | `1.33e-6` | Acuerdan; difieren solver y tolerancia |
| Min variance backend vs `portfolio_engine` (cap 1.0) | `5.33e-7` | Acuerdan |
| Min variance con cap 0.40 (3 copias) | `2.93e-8` | Acuerdan |
| Risk parity backend (CCD) vs `src.optimizers` (SLSQP) | `9.34e-9` | Acuerdan; contribuciones iguales (`<1e-5`) |
| `portfolio_engine.inverse_volatility_weights` vs risk parity real | `2.62e-2` | **No es risk parity** salvo covarianza diagonal |
| HRP backend vs `src.optimizers` (tree, default) | `7.99e-2` | **Difieren por metodología** |
| HRP backend vs `src.optimizers` (`halves`) | `7.31e-2` | **Difieren por orden de hojas y partición** |
| OAS backend NumPy vs `src.optimizers` sklearn OAS | `4.2e-22` (delta idéntico) | Acuerdan exactamente |
| Ledoit-Wolf `quant.py` NumPy vs sklearn LedoitWolf | `1.0e-17` | Acuerdan exactamente |
| Black-Litterman `portfolio_engine` vs `quant` | `0.0` | Fórmula idéntica |
| Max Sharpe `portfolio_engine` vs `src.optimizers` | `0.0` | SLSQP idéntico |
| Max Sharpe engine/src vs `quant.max_sharpe_weights_grad` | `1.97e-6` (Sharpe `≤1e-7`) | Acuerdan dentro de tolerancia; distinto solver |

Detalle de las diferencias relevantes:

1. **Min variance**: misma solución dentro de tolerancia. Los defaults y restricciones no son iguales: `portfolio_engine` usa `MAX_WEIGHT=0.40`; `src.optimizers` y `backend.app.optimizer` usan 1.0 por defecto; `backend.app.optimizer` además ignora el tope si `max_weight * n < 1`. El backend calcula con gradiente proyectado (NumPy puro, sin cvxpy, a propósito por la imagen Docker); `src` usa CLARABEL; engine usa SLSQP.
2. **Risk parity**: backend (CCD) y `src` (SLSQP) coinciden. El nombre `inverse_volatility_weights` del engine es correcto como baseline 1/vol, pero no debe presentarse como risk parity: con correlaciones positivas da pesos distintos. Backend no acepta tope máximo en RP; `src` sí.
3. **HRP**: dos variantes legítimas pero distintas. Backend ordena con single-linkage propio (orden de hojas determinado por el orden de la lista, no por orientación del dendrograma) y divide en mitades recursivamente; `src` usa scipy `linkage` + `to_tree` (o `halves`). El resultado cambia hasta ~`0.08` en pesos. Cualquier comparación numérica entre dashboard y notebooks debe fijar la misma variante.
4. **OAS / Ledoit-Wolf**: la OAS manual del backend reproduce sklearn (y `src`) al nivel de máquina; además el backend duplica Ledoit-Wolf, que también coincide con sklearn. La duplicación NumPy del backend es intencional por no agregar sklearn a la imagen Docker; la de `src` no tiene sentido mantener a largo plazo si se acepta sklearn (ya está en `requirements-research.txt`).
5. **Black-Litterman**: `portfolio_engine` y `quant` coinciden exactamente (`0.0`), incluyendo el prior `rf + δΣw`. `src.optimizers.black_litterman_score_weights` reutiliza engine; no hay divergencia numérica. Recordar (PHASE 3) que el dashboard usa los pesos actuales del libro como prior, no pesos de mercado.
6. **Max Sharpe**: engine y `src.optimizers` dan pesos idénticos; el gradiente proyectado de `quant` queda a ~`2e-6` (Sharpe casi idéntico). Los defaults de tope difieren (0.40 en engine/src, 0.35 explícito en `_schemes`/frontier/BL). No hay evidencia para unificar ahora; conviene fijar un test de paridad y una convención de tope.

### 2.3 Propuesta (no ejecutada)

- No unificar a ciegas. Mantener `backend/app/optimizer.py` como implementación NumPy pura del dashboard (restricción de imagen Docker) y `src/optimizers.py` como implementación de research.
- Agregar a futuro un contrato/matriz de paridad (ya cubierto en parte por `tests/test_cross_implementations.py`) y una nota en `docs/METHODS.md` por método con: variante usada, solver, cap por defecto, diferencias conocidas (HRP y RP/inverse-vol).
- Decidir antes de tocar números: (a) qué variante de HRP es la canónica; (b) si `inverse_volatility_weights` se renombra/etiqueta como baseline y no como RP; (c) si `src.optimizers` debería reutilizar `estimators`/un único estimador de covarianza.
- Cualquier unificación o cambio de defaults va a PHASE 3/4 con antes/después y aprobación, no en esta fase.

---

## 3. Propuesta de división por dominio

### 3.1 `backend/app/quant.py` (2.340 líneas)

Hoy mezcla helpers puros, armado del universo y 9 builders de endpoints. Se puede partir en un paquete `backend/app/quant/` manteniendo **idéntica API y números**:

| Módulo propuesto | Contenido actual (Funciones / secciones) | Endpoint que sirve |
|---|---|---|
| `quant/common.py` | `MIN_MATRIX_OBS`, `SEED`, `RF_FALLBACK`, `_rf_rate`, `_universe`, `_schemes`, `_scheme_rows`, imports compartidos de `risk`/`optimizer` | base para todos |
| `quant/montecarlo.py` | `regularized_cholesky`, `simulate_cholesky_wealth`, `simulate_bootstrap_wealth`, `_var_es_np`, `_path_stats`, `build_montecarlo` | `/api/quant/montecarlo` |
| `quant/black_litterman.py` | `black_litterman_posterior`, `build_black_litterman` | `/api/quant/black-litterman` |
| `quant/frontier.py` | `max_sharpe_weights_grad`, `_project_capped_fast`, `sample_frontier`, `build_frontier` | `/api/quant/frontier` |
| `quant/factors.py` | `gmm_regime_series`, `_rolling_beta_vol_corr`, `_ewma_vol_series`, `_asset_betas`, `_asset_betas_masked`, `_rolling_beta_series_masked`, `_ewma_avg_corr_series`, `_pca_split_stability`, `_cluster_stability_series`, helpers HMM/Mahalanobis/ARI (`_hmm_forward`, `_hmm_backward`, `hmm_filter_pass`, `fit_hmm_2state`, `rolling_mahalanobis`, `adjusted_rand`), `build_factors` | `/api/quant/factors` |
| `quant/riskcharts.py` | `build_riskcharts` (distribución, QQ, underwater, VaR backtest) | `/api/quant/riskcharts` |
| `quant/stress.py` | `STRESS_BENCH_SHOCKS`, `HISTORICAL_WINDOWS`, `build_stress` | `/api/quant/stress` |
| `quant/covariance.py` | `ledoit_wolf_covariance`, `factor_implied_covariance`, `eb_shrunk_means`, `best_subset_minvar`, `build_covariance` | `/api/quant/covariance` |
| `quant/tail.py` | `gpd_mom`, `pot_var_es`, `hill_tail_index`, `build_tail` | `/api/quant/tail` |
| `quant/walkforward.py` | `_wf_stats`, `build_walkforward` | `/api/quant/walkforward` |
| `quant/__init__.py` | re-exporta los 9 `build_*` y los helpers que hoy usan `main.py`/tests (`quant._path_stats`, `quant.black_litterman_posterior`, `quant.max_sharpe_weights_grad`, etc.) | conserva `from .quant import ...` |

Condiciones para que no cambie nada: mover código casi textualmente, mantener nombres y firmas, no tocar seeds ni parámetros, y conservar los imports diferidos dentro de `build_factors`/`build_stress`/`build_covariance` (o pasarlos a imports de módulo del nuevo submódulo). `main.py` y los tests no cambian si `quant/__init__.py` mantiene los exports actuales. Hacerlo en un commit separado, con la suite y los tests cruzados verdes.

### 3.2 `frontend/js/views/quantlab.js` (1.641 líneas)

Hoy es vista + librería de paneles para otras 5 vistas. Se propone `frontend/js/views/quantlab/` con un `index.js` que re-exporte los mismos nombres (así los imports existentes de `overview/analytics/risk/construction/journal` pueden quedar o apuntar al nuevo index):

| Módulo propuesto | Paneles/funciones actuales |
|---|---|
| `quantlab/shared.js` | formateadores `pct1/pct1s/pct0f`, `sliceState`, `QUANT_KEYS`, `unavailablePanel` |
| `quantlab/montecarlo.js` | `mcEngineData`, `monteCarloPanel`, `mcStatsPanel`, `mcTerminalPanel` |
| `quantlab/blackLitterman.js` | `BL_FIELDS`, `blControls`, `blackLittermanPanel`, `blWeightsPanel` |
| `quantlab/frontier.js` | `frontierPanel`, `resampledPanel` |
| `quantlab/factors.js` | `screePanel`, `loadingsPanel`, `rollingPanel`, `regimePanel`, `clusterPanel`, `factorExposurePanel`, `rollingFactorPanel`, `rollingCorrPanel`, `pcaStabilityPanel`, `hmmPanel`, `mahalanobisPanel`, `clusterStabilityPanel` |
| `quantlab/diagnostics.js` | `distributionPanel`, `qqPanel`, `underwaterPanel`, `monthlyHeatPanel`, `cumExceedPanel`, `decompPanel`, `periodContribPanel`, `acfPanel`, `seasonalityPanel`, `rollingMomentsPanel`, `buyHoldPanel` |
| `quantlab/stress.js` | `stressPanel`, `stressContributionsPanel` |
| `quantlab/covariance.js` | `covariancePanel`, `eigenPanel`, `oosCovPanel`, `cardinalityPanel`, `meanEstimatesPanel` |
| `quantlab/tail.js` | `tailPanel`, `tailTablePanel`, `tailDepPanel` |
| `quantlab/walkforward.js` | `wfNavPanel`, `wfStatsPanel`, `wfCostPanel` |
| `quantlab/snapshot.js` | `quantSnapshotPanel` |
| `quantlab/page.js` | `renderQuantLab` (ensambla la página) |
| `quantlab/index.js` | re-exporta todos los nombres exportados hoy |

Consumidores actuales que deben seguir funcionando sin cambiar su lógica: `overview` (`monthlyHeatPanel`, `quantSnapshotPanel`), `analytics` (8 paneles de factores/PCA/covarianza), `risk` (7 paneles de riesgo/tail), `construction` (8 paneles de frontera/covarianza/walk-forward), `journal` (5 paneles de regímenes/clusters). No cambia ninguna llamada a `/api/*` ni ningún número; sólo se mueven funciones y se actualiza el import path.

---

## 4. Dependencias no declaradas

Verificación con AST/imports sobre `backend/app`, `src`, `scripts`, `docs`, `tests` y notebooks (sin imprimir notebooks):

| Paquete | Dónde se importa | Estado antes | Acción |
|---|---|---|---|
| `seaborn` | `src/portfolio_pipeline.py:16`; notebooks 02 y `Portfolio*` | No declarado (además faltaba en el venv de PHASE 1) | Agregado a `requirements-research.txt` como `seaborn>=0.13` |
| `fredapi` | `src/portfolio_engine.py:25` (try/except; sólo si hay `FRED_API_KEY`) | No declarado | Agregado a `requirements-research.txt` como `fredapi>=0.5` |
| `PyYAML` | `scripts/render_features.py:9`, `scripts/check_doc_numbers.py:18`, `scripts/check_consistency.py:333`, `docs/build_docs.py:21`, `research/notebooks/Phases/phase_utils.py:21` | No declarado | Agregado a `requirements-research.txt` como `PyYAML>=6.0` |
| `pytest` | suite en `tests/` y CI (`python -m pytest -q` en `.github/workflows/research.yml`) | No declarado; se había instalado a mano en el venv de PHASE 1 | Agregado a `requirements-research.txt` como `pytest>=8.0` (necesario para que el CI no dependa de que el runner lo traiga) |

Comprobación de instalación/imports en el venv temporal después de declarar y ejecutar `uv pip install` de los faltantes:

```text
seaborn 0.13.2
fredapi 0.5.2
yaml 6.0.5
```

Notas:

- Los tres paquetes van en `requirements-research.txt` (no en `requirements.txt`) porque el backend Docker no los importa; el Dockerfile sólo instala `requirements.txt`. `PyYAML` también lo usan scripts/docs/research, que corren con el entorno de research/CI.
- Queda **sin declarar** `playwright`, importado sólo por `scripts/capture_screenshots.py` (herramienta opcional de capturas; no lo agregué porque no lo pide esta fase y agrandaría la imagen/entorno). Lo dejo anotado para decidir si va en un extra o en requirements de desarrollo.

---

## 5. Conflicto de nombre "Phase 6"

Situación actual:

- **Labs / research:** Phase 6 = **Advanced Research** (`docs/templates/phase6.md.tmpl:1`, `backend/app/advanced.py:1`, `research/notebooks/Phases/06_advanced_lab.ipynb`, `research/results/phase6_advanced_metrics.json`).
- **App:** la vista `Journal` está etiquetada como Phase 6 (`backend/app/main.py:194` módulo `journal` number `06` phase `6`; `frontend/js/router.js:20` badge `P6`; `frontend/js/views/journal.js:2` comentario "Journal (Phase 6)"). Además `journal.js` renderiza paneles de advanced research (regímenes/clusters/HMM), y `ARCHITECTURE.md:252` menciona un `06_journal.ipynb` que no existe (el 06 real es Advanced Research).

Propuesta de nombre único: **"Phase 6" = "Advanced Research"** en labs, docs y backend (`backend/app/advanced.py` y el laboratorio `06_advanced_lab`). La app conserva el módulo **"Journal"** como funcionalidad propia de la app, sin número de Phase: quitar el badge `P6` en `router.js`, cambiar el comentario de `journal.js` y en `/api/meta` dejar `phase: null` (o `"journal"`) para ese módulo, sin tocar sus endpoints ni su tabla. Así "Phase 6" no tiene dos significados y el Journal no parece un laboratorio de research. Si preferís mantener seis módulos numerados en la UI, la alternativa es `Journal` = módulo 07 sin Phase, y documentar que el Quant Lab es transversal; no la implementé porque es una decisión de producto y toca metadatos/UI.

---

## 6. Evidencia de comandos de PHASE 2

- `git status`, `git log --oneline -15`, `git branch -a`, `crontab -l`, `git worktree list`: repo principal en `main` limpio salvo `prompt_opencode_portfolio.md` sin trackear (no tocado); worktree `../Portfolio-audit` en `audit/cleanup`; cron de heartbeat intacto.
- AST de imports de `backend/app`, `src`, `scripts`, `docs` y notebooks (con `nbformat`/AST, sin imprimir `.ipynb`): sin imports de `src` en backend, sin imports de backend en `src`.
- `pytest -q tests/test_cross_implementations.py`: 8 passed.
- `pytest -q` (suite completa en el venv temporal): **190 passed, 1 failed**. El único fallo es el ya registrado en PHASE 1 (`tests/test_build_docs.py::test_companion_docs_have_no_blank_tables_or_none_tickers`) porque `phase6_advanced_metrics.json` guarda la ruta absoluta `/home/alex/TRADING/Portfolio/...` y el companion usa `./...`; no es causado por estos cambios.
- `python -m py_compile` de los archivos tocados/importados: OK.

## 7. Decisiones pendientes (esperando OK)

1. Aprobar la propuesta de división de `quant.py` y `quantlab.js` (se puede implementar en commits separados, sin cambiar API ni números).
2. Elegir variante canónica de HRP y corregir la etiqueta de `inverse_volatility_weights` (no RP) en la fase cuantitativa.
3. Confirmar nombre único: `Phase 6 = Advanced Research` y `Journal` sin número de Phase en la app.
4. Confirmar si `playwright` se declara como dependencia opcional de capturas o queda fuera.
5. Revisar si `docs/audit/PHASE2_ARCHITECTURE.md` queda versionado o se mueve a histórico más adelante.
