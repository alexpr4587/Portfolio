# PHASE 6 — Validación

Fecha: 2026-12-29
Rama: `audit/cleanup` (worktree `../Portfolio-audit`)
Base: `8a960a7` (PHASE 5 commiteada)
Estado: **validación completada; sin push y sin tocar el repo principal.**

Alcance: puertas de calidad, servidor contra base demo, revisión de todas las vistas,
re-ejecución de los notebooks afectados (Fases 3 y 6), comparación contra la línea
base de PHASE 1 y verificación del CI en una copia limpia sin archivos ignorados.

No se modificó el crontab, `.env`, `data/portfolio.db`, statements ni el snapshot
original. Las pruebas del servidor usaron `/tmp/phase6_demo_db` y se borraron al
terminar.

---

## 1. Puertas de calidad

| Comando | Resultado |
|---|---|
| `pytest -q` (venv temporal Python 3.10) | **206 passed, 2 warnings** en 16.56 s |
| `make check` (con snapshot congelado presente) | **PASSED (0 error(s))** |
| `scripts/check_consistency.py --skip-data` | **PASSED (0 error(s))** |
| `make smoke` | **passed** (1/1 notebook, 0 error outputs, ~4 s) |
| `docs/build_readme.py --check` | `README.md matches generator` |
| `docs/build_docs.py --check` | `ALL COMPANIONS MATCH` (6 fases) |
| `scripts/render_features.py --check` | documentos generados coinciden (95 features) |
| `scripts/check_doc_numbers.py` | **PASSED** (17 archivos escaneados) |
| `node --check` sobre todos los `.js` de `frontend/js/` | OK |
| Import de todos los módulos de `backend/app` y `src/` | 17 + 7 módulos importados sin error |

Los 2 warnings de pytest son deprecaciones de FastAPI/httpx del entorno, no fallos
del repositorio.

## 2. Servidor contra base demo sintética

Se levantó FastAPI con `PORTFOLIO_DATA_DIR=/tmp/phase6_demo_db` y
`DATABANK_DIR` a un directorio inexistente, se importó `examples/demo_statement.csv`
(cuenta ficticia `DU0000000`) y se detuvo/borró la base temporal al final.

- OpenAPI expone **29 rutas**; los 25 GET de lectura respondieron **HTTP 200**.
- Exportaciones CSV (`snapshots`, `positions`, `transactions`, `cashflows`,
  `benchmarks`) respondieron 200; dataset inexistente devolvió 404.
- Journal: crear → listar → borrar devolvió 200/200/200; borrar ID inexistente 404.
- `/api/health`, `/`, `openapi.json` y estáticos respondieron 200.
- Re-importar el mismo CSV mantuvo los conteos de tablas; el test de idempotencia
  de `tests/test_backend_importers.py` pasa.

### Revisión de vistas (Playwright headless)

Se cargaron las 10 vistas con `#/overview`, `#/portfolio`, `#/analytics`, `#/risk`,
`#/research`, `#/construction`, `#/journal`, `#/quantlab`, `#/data`, `#/settings`:

| Vista | Paneles renderizados | Errores consola/página | Requests fallidos |
|---|---:|---:|---:|
| overview | 5 | 0 | 0 |
| portfolio | 1 | 0 | 0 |
| analytics | 15 | 0 | 0 |
| risk | 13 | 0 | 0 |
| research | 3 | 0 | 0 |
| construction | 11 | 0 | 0 |
| journal | 11 | 0 | 0 |
| quantlab | 20 (primeros visibles) | 0 | 0 |
| data | 3 | 0 | 0 |
| settings | 5 | 0 | 0 |

Todas muestran `#content` visible y estados de datos insuficientes explícitos
(“Needs more history”, “only 4 NAV returns”, etc.) en lugar de inventar métricas.

### Incidencia operativa a registrar

Al probar el endpoint `POST /api/sync` contra la base temporal, el endpoint alcanzó
el gateway IBKR configurado en el entorno y respondió con datos de una cuenta. Se
detuvo el servidor de inmediato, se borró `/tmp/phase6_demo_db` y no se copiaron ni
usaron esos datos en el repositorio. No se volvió a invocar el endpoint. El resto
de la validación usó solo la base demo sintética.

## 3. Re-ejecución de notebooks afectados

Ejecutados en tandas con `scripts/run_all.py --notebooks ... --manifest /tmp/...` y
log en `/tmp`:

| Notebook | Tiempo | Resultado | Errores |
|---|---:|---|---:|
| `Phases/03_risk_lab.ipynb` | 766.96 s | passed | 0 |
| `Phases/06_advanced_lab.ipynb` | 2265.73 s | passed | 0 |

Los logs completos quedaron en `/tmp/phase6_run_phase3.log` y
`/tmp/phase6_run_phase6.log`; no se versionan. Los notebooks quedaron con outputs
actualizados y sin errores.

## 4. Comparación contra la línea base de PHASE 1

Línea base: `/tmp/portfolio_phase1_baseline/results/` (21 archivos).

- **19 de 21 archivos idénticos byte a byte** (incluidos todos los JSON de fases
  1–5 y `phase3_risk_metrics.json`).
- `run_manifest.json`: ya difería por la anonimización de rutas de PHASE 4; no se
  re-ejecutó el run completo.
- `phase6_advanced_metrics.json`: `factor_message` normalizado a
  `./research/data/factors` (PHASE 4) y **4 números cambiaron solo en el último
  decimal** (~1e-13):

| Campo | Línea base | Re-ejecución | Diferencia |
|---|---:|---:|---:|
| `hmm.regime_summary[0].train_days_weight` | 496.8610652455 | 496.8610652454 | -1e-13 |
| `hmm.regime_summary[2].train_days_weight` | 589.0249698084 | 589.0249698085 | +1e-13 |
| `hmm.stability[4].train_loglik` | -1171.1584475814 | -1171.1584475813 | +1e-13 |
| `hmm.stability[15].train_loglik` | -1162.0049664884 | -1162.0049664885 | -1e-13 |

  Es ruido de punto flotante entre entornos de ejecución (versiones de NumPy/BLAS);
  no cambia ninguna conclusión ni número mostrado. Los companions generados siguen
  coincidiendo (`build_docs.py --check`).
- `phase6_regime_cov.parquet`: mismas 320 filas/columnas y etiquetas; diferencia
  máxima absoluta `3.41e-14` en la covarianza anualizada (mismo redondeo).
- Los 8 PNG de `docs/assets/linkedin/03_risk` y `06_advanced` se regeneraron por
  los notebooks; cambiaron bytes por el renderizador/fuentes del entorno, no por
  cambios de métricas.

No se cambió ninguna metodología ni parámetro de investigación en esta fase.

## 5. Corrección de rutas en outputs generados

Al re-ejecutar se detectó que los notebooks volvían a imprimir rutas absolutas
locales (`/home/<usuario>/...`) en `Project root`, `Saved`, el mensaje de factores y
warnings de statsmodels. Se corrigió en la fuente:

- `src/factors.py`: el mensaje de factores usa una ruta relativa al repo
  (`./research/data/factors`) y nunca la ruta absoluta.
- `research/notebooks/Phases/viz_linkedin.py`: imprime
  `Saved ./docs/assets/linkedin/...`.
- `research/notebooks/Phases/phase_utils.py`: `install_warning_redaction()` cambia
  el home por `~` en warnings capturados; usado en Phase 6.
- Todos los notebooks activos imprimen `Project root: <repo>` y se actualizaron los
  outputs de ruta para reflejar `docs/assets/linkedin/`.
- `tests/test_phase6_advanced.py` verifica que el mensaje de factores no contenga
  `tmp_path` absoluto.

Barrido posterior: no quedan rutas `/home/...` en outputs de notebooks activos,
`research/results/` ni `src/`.

## 6. CI en limpio

`copia limpia` = solo archivos trackeados del árbol de trabajo (sin snapshot,
`research/data` derivado, `.env` ni bases), equivalente a un checkout de CI:

- `pytest -q`: **206 passed, 2 warnings**.
- `scripts/check_consistency.py --skip-data`: **PASSED (0 error(s))**.
- `scripts/run_all.py --smoke`: **passed** (1/1, 0 errores).

El workflow `.github/workflows/research.yml` (Python 3.11, instala
`requirements-research.txt`, corre pytest, `make check-ci` y `make smoke`) ya
funciona sin archivos ignorados; no requirió cambios.

## 7. Pendientes tras esta fase

- Generador de muestra sintética redistribuible para reproducir los labs completos
  sin snapshot real (propuesto en PHASE 3; decisión pendiente).
- PHASE 7: informe final.
