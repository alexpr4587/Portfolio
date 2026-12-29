# PHASE 7 — Informe final de auditoría

Fecha: 2026-12-29
Rama: `audit/cleanup` (worktree `../Portfolio-audit`)
Base: `edb36d5` (main local al crear el worktree)
Estado: **auditoría completa en la rama; sin push y sin tocar `main` ni el crontab.**

Este informe resume el estado final del repositorio después de las fases 0 a 6.
No reemplaza los informes de cada fase:

- `docs/audit/PHASE2_ARCHITECTURE.md` — arquitectura, duplicaciones y dependencias.
- `docs/audit/PHASE3_FINDINGS.md` — defectos cuantitativos, correcciones y tests.
- `docs/audit/PHASE4_CLEANUP_PROPOSAL.md` — clasificación y evidencia de limpieza.
- `docs/audit/PHASE6_VALIDATION.md` — validación, servidor demo, Playwright y notebooks.
- `docs/audit_progress.md` — registro operativo fase por fase.
- `docs/history/README.md` — índice de documentos históricos movidos.

---

## 1. Resumen ejecutivo

- Se pasó de una línea base de **182 tests passed, 1 failed** a **206 tests passed, 0 failed**
  (2 warnings de deprecación del entorno, no del repo).
- Se corrigieron los 7 defectos confirmados de la fase 3 (gráfico de performance, MWR,
  look-ahead en dos walk-forwards, Sharpe inconsistente, risk-free inconsistente y
  reproducibilidad con fecha fija).
- Se eliminaron datos personales del árbol versionado (IDs de cuenta, saldos, email,
  rutas locales, capturas reales). **La historia de git no se reescribió** (decisión pendiente).
- Se limpió y archivó documentación, notebooks legacy, respaldos y logs; el repo quedó
  con **254 archivos trackeados** (255 contando este informe) más datos ignorados.
- La documentación actual está generada y consistente: README, ARCHITECTURE, METHODS,
  DATA_DICTIONARY, DEVELOPMENT, PROJECT_STATUS, GUIA_DE_ESTUDIO y companions de fases.
- No se tocó `.env`, `data/portfolio.db`, statements, snapshot original ni crontab.
- No hay endpoints de órdenes, no se conectó a IBKR para operar y no se hizo push.

---

## 2. Árbol final

Solo archivos versionados (el snapshot congelado y los parquets derivados de
`research/data/` siguen ignorados por `.gitignore`).

```text
Portfolio-audit/
├── ARCHITECTURE.md
├── README.md
├── Dockerfile
├── Makefile
├── pyproject.toml
├── docker-compose.yml
├── docker-compose.ibkr-live.yml
├── requirements.txt
├── requirements-research.txt
├── features_status.yaml
├── .env.example
├── .github/workflows/research.yml
├── backend/app/                  # FastAPI + SQLite + IBKR solo lectura (18 archivos)
│   ├── main.py  config.py  db.py  ibkr.py  ingest.py  importers.py
│   ├── queries.py  benchmarks.py  performance.py  analytics.py
│   ├── fundamentals.py  risk.py  optimizer.py  advanced.py
│   ├── quant.py  journal.py  classify.py
├── frontend/                     # JS vanilla, sin build (37 archivos)
│   ├── index.html  css/  js/
│   └── js/components/  js/views/  js/data.js  js/router.js  ...
├── config/
│   └── research_config.yaml      # fecha de fin fijada del backtest de notebooks
├── examples/
│   └── demo_statement.csv        # extracto sintético DU0000000 para demo offline
├── src/                          # librería de research (import independiente del backend)
│   ├── portfolio_engine.py  portfolio_pipeline.py  optimizers.py
│   ├── estimators.py  advanced.py  factors.py  forecast_eval.py
├── research/
│   ├── notebooks/
│   │   ├── Phases/               # 6 labs activos + companions .md + utils
│   │   ├── archive/              # Untitled, Portfolio, Portfolio-Research
│   │   ├── Quant-Research-Stack.ipynb
│   │   ├── 00_databank_tour.ipynb  01_portfolio_data.ipynb  ibkr_connect.ipynb
│   ├── results/                  # JSON/parquet generados y manifest
│   ├── models/  theses/  docs/  config/
│   └── data/                     # snapshot y derivados ignorados (no versionados)
├── scripts/
│   ├── run_all.py  check_consistency.py  render_features.py
│   ├── check_doc_numbers.py  capture_screenshots.py
│   └── seed_instrument_meta.py  install_service.sh  sync.sh  ...
├── tests/                        # 29 archivos de test + fixture de smoke
├── docs/
│   ├── METHODS.md  DATA_DICTIONARY.md  DEVELOPMENT.md
│   ├── PROJECT_STATUS.md  GUIA_DE_ESTUDIO.md
│   ├── ASSUMPTIONS.md  LIMITATIONS.md  GLOSSARY.md  CHANGELOG.md
│   ├── build_readme.py  build_docs.py  build_numbers*.py
│   ├── templates/                # plantillas de companions y model cards
│   ├── assets/linkedin/          # 26 PNG movidos desde Linkedin/
│   ├── audit/                    # informes PHASE2, PHASE3, PHASE4, PHASE6, PHASE7
│   ├── history/                  # 13 documentos históricos + README
│   ├── audit_progress.md  audit_inventory.csv
└── scripts/daily_heartbeat.sh    # ELIMINADO en esta rama (ver pendientes)
```

---

## 3. Qué hace cada parte

| Parte | Responsabilidad | Entradas / salidas |
|---|---|---|
| **Portfolio OS — backend** (`backend/app/`) | API FastAPI, SQLite como libro de registro, sincronización IBKR de solo lectura, importación de statements, performance, analytics, riesgo, fundamentals, construction, quant lab, journal. | Lee `.env`, `data/portfolio.db`, CSV de statements y cachés; expone `/api/*` y exports CSV. **No importa `src/`** (Docker solo copia `backend/` y `frontend/`). |
| **Portfolio OS — frontend** (`frontend/`) | UI de 10 vistas sin build (ES modules): overview, portfolio, analytics, risk, research, construction, journal, quantlab, data, settings. | Consume `/api/*`; el chart normaliza series con `index ?? value`; `quantlab.js` comparte paneles con varias vistas. |
| **Librería de research** (`src/`) | Estimadores, optimizadores (min var, max Sharpe, risk parity, HRP, Black-Litterman, OAS/Ledoit-Wolf), motor de portafolio, pipeline, modelos avanzados, factores y evaluación de forecasts. | NumPy/Pandas/SciPy/sklearn/cvxpy/statsmodels/torch; genera tablas y métricas para notebooks y tests. |
| **Labs de research** (`research/notebooks/Phases/`) | 6 notebooks ejecutables (overview, analytics, risk, fundamentals, construction, advanced) + master `Quant-Research-Stack.ipynb`. | Leen snapshot congelado y resultados previos; escriben `research/results/*.json`, parquets, companions `.md`, model cards y PNG de LinkedIn. |
| **Datos de research** (`research/data/`) | Snapshot congelado `2026-12-19` con manifest SHA-256 y exports derivados (`book_*`). | Gitignored; un clon limpio no los tiene (ver limitaciones). |
| **Generadores de documentación** (`docs/build_*.py`, `scripts/render_features.py`) | README, companions por fase, model cards y `PROJECT_STATUS.md` desde `features_status.yaml`. | Se verifican con `--check`; no se editan a mano. |
| **Calidad y operación** (`tests/`, `Makefile`, `.github/workflows/research.yml`, `scripts/`) | pytest, consistencia, smoke de notebooks, chequeo de números en docs, CI, capturas y scripts de servicio. | `make test`, `make check`, `make check-ci`, `make smoke`; CI corre sin archivos ignorados. |
| **Documentación** (`docs/`, `ARCHITECTURE.md`, `README.md`) | Explicación de métodos, supuestos, límites, esquema de datos, setup, estado de features y guía de estudio en español. | Documentación primaria en inglés; `docs/GUIA_DE_ESTUDIO.md` en español. |
| **Histórico y assets** (`docs/history/`, `docs/assets/linkedin/`) | Documentos de auditorías previas, planes, reportes viejos e imágenes de LinkedIn. | Separados de la documentación actual; assets referenciados por `viz_linkedin.py`. |

---

## 4. Movidos, archivados y borrados

Tag local creado antes de limpiar: `pre-cleanup` (en `abcc181`).

### 4.1 Movidos (`git mv`)

| Origen | Destino | Cantidad | Motivo |
|---|---|---:|---|
| `Linkedin/` | `docs/assets/linkedin/` | 26 PNG | Assets fuera de la raíz; `viz_linkedin.py` actualizado. 4 de risk y 4 de advanced se regeneraron al re-ejecutar los notebooks y por eso figuran como borrado + alta en el diff. |
| `PLAN.md`, `SUMMARY.md`, `opencode_fix_prompt.md`, `Quant_Research_Stack_Audit.md` | `docs/history/` | 4 | Documentos históricos/de planificación. |
| `docs/AUDIT_2026-12-23.md`, `docs/POST_AUDIT_VERIFICATION.md`, `docs/FINAL_REPORT.md`, `docs/AUDIT_RESOLUTION.md`, `docs/recon.md`, `docs/env_before.txt`, `docs/tree_2levels.txt`, `research/FIX_REPORT.md` | `docs/history/` | 8 | Histórico; además se anonimizaron IDs, saldos, rutas y datos personales. |
| `research/notebooks/Portfolio.ipynb`, `Portfolio-Research.ipynb`, `Untitled.ipynb` | `research/notebooks/archive/` | 3 | Legacy fuera del flujo activo; referencias actualizadas. |

### 4.2 Borrados (`git rm`)

| Archivo / carpeta | Archivos | Motivo |
|---|---:|---|
| `screenshots_ui/*.png` | 10 | Contenían ID de cuenta real, saldos, posiciones y rutas locales. |
| `research/notebooks/Portfolio-Copy1.ipynb` | 1 | Duplicado exacto por MD5 de `Portfolio.ipynb`. |
| `research/notebooks/_backup_before_audit/` | 7 | Copia previa a la auditoría; no referenciada. |
| `research/results_before/` | 21 | Resultados obsoletos/duplicados; línea base preservada en `/tmp` y en git. |
| `logs/` | 6 | Logs viejos; sin referencias de código. |
| `heartbeat.json` + `scripts/daily_heartbeat.sh` | 2 | Evitar commits diarios artificiales y email/ruta personal (ver pendientes de cron). |

### 4.3 Agregados principales

| Archivo / carpeta | Función |
|---|---|
| `docs/DATA_DICTIONARY.md`, `docs/DEVELOPMENT.md`, `docs/GUIA_DE_ESTUDIO.md`, `docs/PROJECT_STATUS.md` | Documentación faltante de datos, desarrollo, estudio y estado real. |
| `docs/history/README.md` | Índice del archivo histórico. |
| `docs/audit/*`, `docs/audit_progress.md`, `docs/audit_inventory.csv` | Evidencia de la auditoría. |
| `examples/demo_statement.csv` | Demo offline sintética `DU0000000`. |
| `frontend/js/components/series.js` | Normalización común de series para charts. |
| `tests/test_cross_implementations.py`, `test_docs_generators.py`, `test_frontend_chart.py`, `test_phase3_audit.py` | Cobertura nueva de arquitectura, docs, frontend y correcciones. |

---

## 5. Correcciones con antes y después

| # | Antes | Después | Test / evidencia |
|---|---|---|---|
| 1 | Chart de performance tomaba `p.value` con `baseline: 100`; ejes podían salir como +1600%. | `cleanSeries` prioriza `p.index ?? p.value`; `risk.js` entrega `index`; chart y risk alineados. | `tests/test_frontend_chart.py` |
| 2 | MWR/XIRR anualizado se mostraba en ventanas de pocos días junto a TWR acumulado; nota contradictoria. | Con flujos y ventana ≥ 365 días se muestra MWR anualizado; ventana corta usa MWR del período; sin flujos MWR = `None` y nota explícita. | `tests/test_backend_performance.py` |
| 3 | Walk-forward de `portfolio_engine` usaba `Q` fijo, rf actual para todo el pasado y no cobraba costos. | Covarianza de retornos simples, rf histórica causal, vistas trailing por defecto (`fixed` solo explícito), drift de pesos y costo de 10 bps en entrada y rebalanceo. | `tests/test_phase3_audit.py` |
| 4 | Walk-forward del dashboard usaba holdings actuales sin avisar, cash a 0% con Sharpe que restaba rf, rf actual, pesos constantes sin costo y p-values unilaterales sin corrección. | Universo explícito o disclosure `current_book`; rf histórica `^IRX`→`^TNX`→3% con clamp; cash devenga rf; drift y costos; p-values bilaterales + Holm. | `tests/test_phase3_audit.py`, `test_backend_quant.py` |
| 5 | Sharpe inconsistente: `(CAGR − rf)/vol` en un lado y media aritmética en otro. | Definición canónica: media aritmética de excesos diarios / std × √252 con rf diaria; el Sharpe de optimización y `sharpe_rf0` quedan etiquetados distinto. | `tests/test_phase3_audit.py` |
| 6 | Risk-free inconsistente: GS10 fallback 4% vs `^IRX` vs fallback 3% y clamp 8%. | Convención compartida: T-bill 3 meses (`^IRX`/`DTB3`), fallback `^TNX`, clamp 0–8%, fallback 3%. | `tests/test_rf.py`, `test_phase3_audit.py` |
| 7 | Snapshot gitignored y notebooks con `datetime.today()`; clon no reproducible. | Fecha de fin fija `2026-12-18` en `config/research_config.yaml`; los 3 `Portfolio*.ipynb` la usan; covarianza de retornos simples. | `test_notebooks_use_pinned_end_date_and_simple_covariance` |
| 8 | Outputs y JSON con ruta local `/home/<usuario>/...`; test de companions fallaba. | `src/factors.py`, `viz_linkedin.py` y `phase_utils.py` usan rutas relativas o `~`; notebooks re-ejecutados; test de ruta absoluta agregado. | `tests/test_build_docs.py`, `test_phase6_advanced.py` |
| 9 | Dependencias `seaborn`, `fredapi` y `PyYAML` importadas pero no declaradas; `pytest` usado por CI sin declarar. | Declaradas en `requirements-research.txt`. | PHASE 2 / instalación en venv |
| 10 | Documentación desactualizada y `PLAN.md` decía que fases 2–6 estaban vacías. | README, ARCHITECTURE, METHODS, DATA_DICTIONARY, DEVELOPMENT, PROJECT_STATUS y GUIA_DE_ESTUDIO actualizados/generados; `PLAN.md` archivado como histórico. | `--check` de generadores y `check_doc_numbers` |

---

## 6. Salida real de los tests y controles

Entorno: venv temporal `/tmp/portfolio-audit-venv` (Python 3.10.12), snapshot congelado
presente en el worktree.

### 6.1 `pytest -q` (corrida final de PHASE 7)

```text
........................................................................ [ 34%]
........................................................................ [ 69%]
..............................................................           [100%]
206 passed, 2 warnings in 66.88s (0:01:06)
```

Los 2 warnings son de FastAPI/Starlette (`opentelemetry._logs` y `httpx`), no del repo.

### 6.2 Controles de consistencia y docs

```text
$ make check
Loaded frozen snapshot prices (2026-12-19): 2005-01-03 -> 2026-12-18 | 5526 rows x 17 symbols
consistency checker: PASSED (0 error(s))

$ make smoke
[1/1] Executing tests/fixtures/smoke_notebook.ipynb ...
  -> passed in 4.77s (0 error outputs)
Overall status: passed

$ python docs/build_readme.py --check
README.md matches generator

$ python docs/build_docs.py --check
ALL COMPANIONS MATCH  (6 fases)

$ python scripts/render_features.py --check
generated feature status documents match features_status.yaml

$ python scripts/check_doc_numbers.py
check_doc_numbers: PASSED (scanned 17 files)
```

### 6.3 Validación adicional de PHASE 6

- 17 módulos de `backend/app` + 7 de `src/` importados sin error; `node --check` sobre
  todo `frontend/js/` OK.
- Servidor FastAPI con base demo sintética `DU0000000`: 29 rutas OpenAPI, GET de lectura
  200, exports CSV 200/404, journal CRUD 200/404.
- Playwright headless: 10/10 vistas cargan `#content`, 0 errores de consola/página y
  0 requests fallidos.
- Notebooks re-ejecutados: Phase 3 en **766.96 s** y Phase 6 en **2265.73 s**, ambos
  passed con 0 error outputs.
- Comparación con línea base: 19/21 resultados idénticos byte a byte; `run_manifest.json`
  difiere solo por la anonimización de rutas; en `phase6_advanced_metrics.json` solo
  cambió `factor_message` y 4 números en ~1e-13; `phase6_regime_cov.parquet` con
  diferencia máxima `3.41e-14`. Sin cambios metodológicos.
- CI en copia limpia (solo archivos trackeados): `pytest`, `check-ci` y `smoke` pasan.
- `research/results/consistency_report.json` y el fixture de smoke se restauraron
  después de estas corridas para no dejar cambios por timestamp.

---

## 7. Pendientes y decisiones abiertas

### 7.1 Antes de publicar/mergear

1. **Historia de git (PHASE 0):** los datos personales siguen en commits anteriores.
   Borrarlos de `HEAD` no los borra del historial. Decidir entre: mantener repo privado,
   repo nuevo con historia limpia, o reescribir con `filter-repo`/BFG y force-push
   (no ejecutado). También hay 4 commits con email personal de autoría.
2. **Cron del heartbeat:** la rama borra `scripts/daily_heartbeat.sh` y `heartbeat.json`,
   pero el crontab del host todavía ejecuta el script a las 13:00. Al mergear hay que
   quitar esa entrada del crontab (no se tocó por regla de seguridad).
3. **Worktree y rama:** los cambios están sólo en `audit/cleanup`; `main` local tiene
   commits de heartbeat (`2026-12-28`/`2026-12-29`) que no están en la rama. Falta
   decidir cómo integrar (merge/rebase manual, revisar antes de push).
4. **Capturas de UI:** `screenshots_ui/` fue borrado; no se regeneraron capturas con
   base demo sintética. Si se quieren en el README/repo público, hay que generarlas
   contra la base demo y revisar que no muestren rutas reales.
5. **Incidente de validación:** al probar `POST /api/sync` contra la base temporal en
   PHASE 6, el endpoint alcanzó el gateway IBKR configurado y devolvió datos de una
   cuenta. No se copiaron ni usaron datos; no repetir esa prueba con credenciales reales.

### 7.2 Deuda técnica / decisiones de diseño (PHASE 2)

6. **Duplicación de métodos:** hay varias implementaciones de min variance, risk parity,
   HRP, Black-Litterman, max Sharpe y OAS. Los tests cruzados documentan diferencias
   reales (por ejemplo `inverse_volatility_weights` no es risk parity y HRP backend vs
   `src` difiere por partición/orden). No se unificó a ciegas; falta decidir cuál es
   canónica y renombrar/etiquetar.
7. **División de archivos grandes:** `backend/app/quant.py` (~2340 líneas) y
   `frontend/js/views/quantlab.js` (~1640 líneas) tienen propuesta de división por
   dominio sin cambiar API/números; no ejecutada.
8. **Nombre "Phase 6":** en labs es Advanced Research y en la app Journal. Propuesta:
   Phase 6 = Advanced Research y Journal sin número de Phase; no ejecutada.
9. **Dependencia `playwright`:** sólo la usa `scripts/capture_screenshots.py`; falta
   decidir si va como dependencia opcional o script extra.
10. **Reproducibilidad completa:** el snapshot congelado no se redistribuye por términos
    de la fuente. Se propuso un generador de muestra sintética determinística; no se
    implementó. Un clon limpio puede correr tests/CI/smoke, pero no los 6 labs completos
    sin aportar el snapshot y los parquets derivados.
11. **Sesgos y alcance de research:** el universo es chico (8 acciones) y el dashboard
    mantiene sesgo de selección cuando usa holdings actuales (ahora declarado y
    configurable con `universe=`); metadata/fundamentals son de hoy y no se usan para
    backtests históricos; el prior BL del dashboard usa pesos del libro, no de mercado
    (documentado). El mercado argentino (Merval, CEDEARs, CCL, ARS) está fuera de
    alcance y anotado en el roadmap.
12. **Reportes de auditoría:** decidir si `docs/audit/*` y `docs/audit_progress.md`
    quedan versionados o se mueven a `docs/history/` / se descartan al terminar.
13. **Limpieza previa:** en el repo principal quedó `prompt_opencode_portfolio.md`
    sin trackear; no se tocó.

---

## 8. Qué se puede afirmar y qué no (LinkedIn / entrevista)

### 8.1 Afirmaciones defendibles

- "Construí una plataforma local de gestión e investigación de portafolios con FastAPI,
  SQLite, JavaScript vanilla y un stack de research en Python/Notebooks."
- "El backend es read-only hacia el broker; no existen endpoints de órdenes."
- "Implementé métricas de performance y riesgo (TWR, MWR/XIRR, VaR/ES, stress,
  volatilidad EWMA/GARCH, covarianzas con shrinkage, optimización de portafolios,
  Black-Litterman, HRP, regímenes HMM y evaluación de forecasts), con supuestos y
  límites documentados."
- "Armé un pipeline de investigación reproducible con fecha de corte fija, 6 notebooks
  ejecutables, generación automática de tablas de resultados y model cards."
- "Escribí tests cruzados entre implementaciones duplicadas para detectar divergencias
  antes de refactorizar."
- "Pasé de 182 tests con 1 fallo a 206 tests pasando, y dejé chequeos automáticos de
  consistencia de datos, documentación generada y números citados."
- "Corregí problemas de look-ahead en walk-forwards: rf histórica causal, vistas
  trailing, drift de pesos, costos y corrección múltiple de p-values."
- "Documenté limitaciones y supuestos en lugar de presentar el backtest como una
  estrategia validada."

### 8.2 Afirmaciones que NO debés hacer

- "Es un sistema de trading automatizado / ejecuta órdenes / conecta en vivo para
  operar." No hay endpoints de órdenes y no se probó ejecución.
- "El portafolio rinde 31.67% anual / vence a SPY de forma sostenida." Son resultados
  históricos de un libro chico y concentrado (NVDA domina), no una promesa de retorno.
- "El walk-forward es 100% out-of-sample y libre de sesgos." Hubo correcciones de
  causalidad, pero quedan universo pequeño, sesgo de selección en el dashboard y datos
  de metadata actuales.
- "El modelo de riesgo/VaR es producción." Es un prototipo educativo; varias métricas
  son históricas, con supuestos simplificados y arquitectura single-user local.
- "Los notebooks se reproducen en un clon limpio." Requieren el snapshot congelado que
  no se distribuye; el CI sólo valida checks estáticos y smoke.
- "Los algoritmos están unificados y auditados externamente." Hay implementaciones
  duplicadas con diferencias conocidas y no hay auditoría externa.
- "No contiene datos personales." En `HEAD` de esta rama se limpiaron, pero la historia
  de git anterior todavía los conserva hasta decidir la reescritura o repo nuevo.
- "Es un producto listo para producción / multi-usuario / con seguridad de servidor
  endurecida." Es un proyecto personal de aprendizaje; el deployment es local.

---

## 9. Cómo reproducir esta evidencia

```bash
# En el worktree audit/cleanup con el venv de research y el snapshot congelado presente
python -m pytest -q
make check
make smoke
python docs/build_readme.py --check
python docs/build_docs.py --check
python scripts/render_features.py --check
python scripts/check_doc_numbers.py
```

Para un clon limpio sin snapshot:

```bash
make test
make check-ci
make smoke
```
