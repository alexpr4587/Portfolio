# PHASE 4 — Propuesta de clasificación y limpieza

Fecha: 2026-12-29
Rama: `audit/cleanup` (worktree `../Portfolio-audit`)
Base: `abcc181` (PHASE 3 commiteada) — tag local `pre-cleanup` creado en ese commit.
Estado: **propuesta; no se ejecutó ningún `git mv` ni borrado.** Esperando aprobación.

---

## 0. Resumen

- Archivos trackeados al inicio: **292** (`git ls-files | wc -l`).
- Se clasifica todo el árbol trackeado por grupo; abajo se listan los archivos concretos que cambian de lugar, se archivan o se borran.
- Se preserva la funcionalidad: cada movimiento/borrado incluye las referencias que hay que actualizar.
- Evidencia: hashes MD5, búsqueda de referencias en texto (excluyendo los propios informes de auditoría), conteo de celdas/celdas únicas de notebooks y logs de git.
- No se tocó el repo principal, el crontab, `.env`, `data/portfolio.db`, statements, el snapshot original ni el commit `main`.

---

## 1. Evidencia clave

### 1.1 Duplicado exacto de notebook

- `research/notebooks/Portfolio-Copy1.ipynb` y `research/notebooks/Portfolio.ipynb`:
  - mismo MD5 `7ceec038172ff636264d83a955698792`;
  - mismo tamaño `1,675,649` bytes;
  - mismas 46 celdas (22 code, 24 markdown, 45 outputs, 0 errores).
- Referencias a `Portfolio-Copy1.ipynb`: solo `tests/test_phase3_audit.py:215` (y documentos de auditoría). Referencias a `Portfolio.ipynb`: comentarios de paleta en `frontend/css/tokens.css` y `frontend/js/palette.js`, el test anterior y docs de auditoría (no dependencias de runtime).

### 1.2 Notebooks legacy (contenido distinto, no duplicados)

| Archivo | Celdas | Evidencia de unicidad | Referencias activas |
|---|---:|---|---|
| `Untitled.ipynb` | 36 (19 code) | Prototipo inicial con tickers distintos (`SPY, META, GOOGL, AMZN, ADBE, QQQ, SPMO, SOXX`), descarga viva de yfinance y `datetime.today()`; no aparece en `run_all.py` ni en tests | Ninguna (solo docs de auditoría) |
| `Portfolio.ipynb` | 46 (22 code) | Versión refactorizada; el walk-forward ya fue corregido en PHASE 3; no está en `DEFAULT_NOTEBOOKS` de `scripts/run_all.py` | Comentarios de paleta en frontend, `tests/test_phase3_audit.py:215`, docs |
| `Portfolio-Research.ipynb` | 55 (24 code) | Variante con features únicas: input IBKR vacío, restricción CVaR paramétrica, test de excepciones VaR; el walk-forward ya fue corregido en PHASE 3; no está en `run_all.py` | `research/README.md`, `research/notebooks/Quant-Research-Stack.ipynb` (link markdown), `tests/test_phase3_audit.py:215`, docs |

Notas de errores para el README del archivo:
- `Untitled.ipynb`: prototipo; descarga datos en vivo, usa `datetime.today()`, anualiza retornos logarítmicos como si fueran simples, usa una única tasa GS10 de FRED como rf, sin Black-Litterman, sin costos, sin walk-forward ni test OOS, restricción solo de suma y tope 40 %.
- `Portfolio.ipynb`: versión simplificada; tras PHASE 3 el walk-forward es causal y con costos, pero las vistas Black-Litterman manuales del bloque estático son subjetivas y la sección de IBKR no existe; fuera del flujo activo de labs.
- `Portfolio-Research.ipynb`: variante más extensa; vistas BL manuales, placeholders de IBKR sin datos; nunca fue auditada por completo y queda superseded por los labs de `Phases/`.

### 1.3 Respaldos, resultados previos y logs

- `research/notebooks/_backup_before_audit/` (7 archivos, 2.6 MiB):
  - contiene versiones anteriores de los 6 labs + master (17/20/24/18/24/28 y 17 celdas frente a 35/35/31/25/38/33 y 17 actuales);
  - tienen celdas con texto único, pero son la copia previa a la auditoría;
  - única referencia: `scripts/check_consistency.py:43` los excluye con la constante `BACKUP_SUBSTRINGS` (no los lee ni depende de ellos).
- `research/results_before/` (21 archivos, ~972 KiB):
  - 14/21 son idénticos por MD5 a `research/results/`;
  - 7 difieren (obsoletos): `consistency_report.json`, `phase1_overview_metrics.json`, `phase3_risk_metrics.json`, `phase5_construction_metrics.json`, `phase6_advanced_metrics.json`, `phase6_regime_cov.parquet`, `run_manifest.json`;
  - no lo lee ningún script; solo aparece en docs históricos (`opencode_fix_prompt.md`, `research/FIX_REPORT.md`) y en el manifiesto generado;
  - línea base de PHASE 1 está en `/tmp/portfolio_phase1_baseline/` y en el historial git.
- `logs/` (6 archivos, 28 KiB):
  - logs viejos de ejecuciones (`run_all`, tareas de fases);
  - ninguna referencia de código; solo los mencionan docs/históricos y `run_manifest.json` (snapshot de estado de git).

### 1.4 Documentos históricos y sus dependencias

Referencias encontradas (además de los propios informes de auditoría):
- `PLAN.md`: `research/notebooks/Phases/phase_utils.py:104-106` (`project_root()` busca `research/` + `PLAN.md`), `ARCHITECTURE.md`, `research/README.md`, `backend/app/performance.py`, `docs/recon.md`, notebooks activos (`00_databank_tour`, `01_portfolio_data`, `Phases/01`, `Phases/02`).
- `SUMMARY.md`: `README.md` / `docs/build_readme.py:81` (link), `scripts/check_doc_numbers.py:98` (lo escanea), más referencias históricas.
- `docs/AUDIT_RESOLUTION.md`: `README.md` / `docs/build_readme.py:85` (link), docs históricos.
- `docs/recon.md`, `docs/env_before.txt`, `docs/tree_2levels.txt`: se referencian entre sí; `env_before.txt` contiene rutas/entornos personales (PHASE 0).
- `docs/AUDIT_2026-12-23.md`, `docs/POST_AUDIT_VERIFICATION.md`: informes previos; contienen números escritos a mano (causan 66 de los fallos actuales de `check_doc_numbers.py`) y datos personales (PHASE 0).
- `docs/FINAL_REPORT.md`, `research/FIX_REPORT.md`, `opencode_fix_prompt.md`, `Quant_Research_Stack_Audit.md`: informes históricos; sin consumidores de código.

### 1.5 LinkedIn y heartbeat

- `Linkedin/` (26 PNG, 1.7 MiB): único consumidor de código `research/notebooks/Phases/viz_linkedin.py:207` (`_repo_root() / "Linkedin" / post`). Los notebooks guardan outputs con la ruta vieja `/home/alex/.../Linkedin/...` (se actualizan al re-ejecutar; PHASE 0 los revisó sin datos personales).
- `heartbeat.json`: generado por `scripts/daily_heartbeat.sh`; único consumidor la propia línea del script.
- `scripts/daily_heartbeat.sh`: crontab diario 13:00 en el repo principal; commits diarios artificiales `5bdaac8`, `f27409c`, `edb36d5`; contiene email personal y `REPO_DIR` absoluto (PHASE 0).

---

## 2. Clasificación propuesta

### KEEP — se queda donde está (sin cambios)

| Ruta | Evidencia / motivo |
|---|---|
| `backend/app/` (18), `frontend/` (37), `src/` (8), `tests/` (28), `config/` (1), `.github/` (1) | Código activo y tests de la app y de research. |
| Raíz: `Dockerfile`, `docker-compose*.yml`, `requirements*.txt`, `pyproject.toml`, `Makefile`, `.gitignore`, `.env.example` | Configuración/build activos. |
| `scripts/*` excepto `daily_heartbeat.sh` (14) | Scripts operativos y de auditoría (`run_all`, `check_consistency`, `check_doc_numbers`, `render_features`, `capture_screenshots`, etc.). |
| `research/config/` (5), `research/docs/` (3), `research/models/` (6), `research/theses/` (2), `research/README.md` | Activos de research; `features_status_generated.md` es salida del generador. |
| `research/data/.gitkeep`, `research/data/etf_holdings/` (3) | Datos versionados permitidos; el resto de `research/data/` está gitignored. |
| `research/notebooks/Phases/` (16) y `00_databank_tour.ipynb`, `01_portfolio_data.ipynb`, `ibkr_connect.ipynb`, `_template_model.ipynb`, `Quant-Research-Stack.ipynb` | Labs activos + master. (`01_portfolio_data.ipynb` tiene 2 outputs de error: se revisa en PHASE 6, no es limpieza.) |
| `research/results/` (21) | Resultados vigentes; los usan build_docs/build_numbers/tests. |
| `docs/ASSUMPTIONS.md`, `docs/GLOSSARY.md`, `docs/LIMITATIONS.md`, `docs/METHODS.md`, `docs/CHANGELOG.md`, `docs/templates/` (7), `docs/build_docs.py`, `docs/build_numbers*.py`, `docs/build_readme.py` | Documentación vigente y generadores. |
| `features_status.yaml` | Fuente del estado de features y de `render_features.py`. |
| `docs/audit/PHASE2_ARCHITECTURE.md`, `docs/audit/PHASE3_FINDINGS.md`, `docs/audit/PHASE4_CLEANUP_PROPOSAL.md`, `docs/audit_progress.md`, `docs/audit_inventory.csv` | Material de auditoría en curso; se decide su archivo al cerrar PHASE 7. |
| `screenshots_ui/` (10, 11 MiB) | **KEEP temporal bloqueado por PHASE 0:** contienen datos de cuenta real. No se mueven ni borran en PHASE 4; PHASE 0 propone regenerarlas con base demo sintética. |

### REORGANIZE — mover con `git mv`

| Ruta actual | Destino | Evidencia | Cambios de referencias |
|---|---|---|---|
| `Linkedin/` (26 PNG, 1.7 MiB) | `docs/assets/linkedin/` | Único consumidor de código: `viz_linkedin.py:207`; ningún test ni script más la lee. | Actualizar `research/notebooks/Phases/viz_linkedin.py` (`_repo_root() / "docs" / "assets" / "linkedin" / post`). Los outputs guardados en notebooks conservan la ruta vieja hasta re-ejecutar (anotar en PHASE 6). |

### CONSOLIDATE — agrupar informes históricos en `docs/history/`

| Archivo(s) actual(es) | Destino | Evidencia | Cambios de referencias |
|---|---|---|---|
| `opencode_fix_prompt.md` | `docs/history/opencode_fix_prompt.md` | Sin consumidores; solo aparece en `run_manifest.json` (snapshot de git status). | Ninguno de código. |
| `Quant_Research_Stack_Audit.md` | `docs/history/Quant_Research_Stack_Audit.md` | Sin consumidores. | Ninguno. |
| `SUMMARY.md` | `docs/history/SUMMARY.md` | Master histórico; reemplazado por docs actuales en PHASE 5. Referencias: `docs/build_readme.py:81`, `scripts/check_doc_numbers.py:98`. | Actualizar `docs/build_readme.py` (link) y `scripts/check_doc_numbers.py` (ruta explícita o excluir history si se decide). |
| `PLAN.md` | `docs/history/PLAN.md` | Plan histórico; PHASE 5 crea `docs/PROJECT_STATUS.md`. Dependencia crítica en `phase_utils.project_root()`. | Actualizar `phase_utils.project_root()` (buscar `research/` + `docs/history/PLAN.md`, o simplemente `research/`), `ARCHITECTURE.md`, `research/README.md`, comentario de `backend/app/performance.py` y referencias markdown de notebooks activos (`00_databank_tour`, `01_portfolio_data`, `Phases/01`, `Phases/02`). |
| `docs/recon.md`, `docs/env_before.txt`, `docs/tree_2levels.txt` | `docs/history/` (mismos nombres) | Referencias solo entre sí y en docs de auditoría; `env_before.txt` expone rutas personales (PHASE 0). | Actualizar enlaces relativos entre los tres; coordinar con sanitización de PHASE 0 (mover no anonimiza). |
| `docs/AUDIT_2026-12-23.md`, `docs/POST_AUDIT_VERIFICATION.md` | `docs/history/` | Informes previos; contienen IDs/saldos (PHASE 0) y números a mano (66 de los fallos de `check_doc_numbers.py`). | Al sacarlos de `docs/*.md` dejan de ser escaneados por `check_doc_numbers.py`; coordinar sanitización PHASE 0. |
| `docs/FINAL_REPORT.md`, `docs/AUDIT_RESOLUTION.md` | `docs/history/` | Informes históricos; `AUDIT_RESOLUTION` está linkeado en `docs/build_readme.py:85`. | Actualizar/retirar link en `docs/build_readme.py`. |
| `research/FIX_REPORT.md` | `docs/history/FIX_REPORT.md` | Informe histórico; solo referenciado por `opencode_fix_prompt.md` (se mueve también). | Ninguno de código. |
| Nuevo `docs/history/README.md` | — | Índice breve de qué es histórico y qué doc vigente lo reemplaza. | Crear en la ejecución aprobada. |

Nota: `docs/CHANGELOG.md` se mantiene como KEEP; no es un informe de auditoría y puede seguir actualizándose.

### ARCHIVE — mover a `research/notebooks/archive/` + nota

| Archivo | Destino | Evidencia | Cambios de referencias |
|---|---|---|---|
| `research/notebooks/Untitled.ipynb` | `research/notebooks/archive/Untitled.ipynb` | Prototipo inicial; contenido único; no está en `run_all.py`. | Ninguno de código. |
| `research/notebooks/Portfolio.ipynb` | `research/notebooks/archive/Portfolio.ipynb` | Versión simplificada; no está en `run_all.py`; comentarios de paleta en frontend apuntan a su paleta (actualizar comentario si se desea). | Actualizar `tests/test_phase3_audit.py:215` para buscar la nueva ruta (o solo los notebooks activos). |
| `research/notebooks/Portfolio-Research.ipynb` | `research/notebooks/archive/Portfolio-Research.ipynb` | Variante extensa no auditada por completo; no está en `run_all.py`. | Actualizar `tests/test_phase3_audit.py:215`, links en `research/README.md` y en `research/notebooks/Quant-Research-Stack.ipynb`. |
| Nuevo `research/notebooks/archive/README.md` | — | Nota de errores/limitaciones de cada notebook (resumen de §1.2). | — |

### DELETE — borrar del árbol con `git rm` (tag `pre-cleanup` ya creado)

| Ruta | Evidencia | Alternativa si preferís preservar |
|---|---|---|
| `research/notebooks/Portfolio-Copy1.ipynb` | Duplicado exacto de `Portfolio.ipynb` (mismo MD5/tamaño/celdas); solo referenciado por test/docs de auditoría. | Ninguna; es 100 % redundante. |
| `research/notebooks/_backup_before_audit/` (7 archivos, 2.6 MiB) | Versiones previas a la auditoría; ninguna referencia de código salvo la exclusión en `check_consistency.py:43`; recuperables en `47d61fa` / tag `pre-cleanup`. | Mover a `docs/history/` en vez de borrar si querés conservar las celdas viejas visibles. |
| `research/results_before/` (21 archivos, ~972 KiB) | 14 idénticos a `results/`; 7 obsoletos; sin consumidores; línea base PHASE 1 en `/tmp` y en git. | — |
| `logs/` (6 archivos, 28 KiB) | Logs viejos con ruta local; sin consumidores. | — |
| `heartbeat.json` | Generado por el script; solo lo usa el propio script; commits artificiales diarios. | Mantener si decidís conservar el heartbeat. |
| `scripts/daily_heartbeat.sh` | Crea commits diarios artificiales; contiene email/ruta personal (PHASE 0); única referencia es el crontab del repo principal. | **Requiere que vos saques la línea del crontab** (`0 13 * * * .../scripts/daily_heartbeat.sh`) antes de borrarlo; yo no toco crontab. |

Recomendación sobre `heartbeat`: **borrar `heartbeat.json` y `scripts/daily_heartbeat.sh` del repo y desactivar el cron**; los commits diarios `chore: daily heartbeat ...` son ruido artificial en el historial y un reclutador puede notarlo. Si querés una señal de uptime, guardar el latido fuera del repo o usar un chequeo externo. Decisión tuya.

---

## 3. Cobertura del inventario

Todos los archivos trackeados (292) quedan cubiertos por las filas KEEP o por los grupos de REORGANIZE / CONSOLIDATE / ARCHIVE / DELETE de arriba. Archivos ignorados por `.gitignore` (`.pytest_cache/`, `__pycache__/`, `research/data/snapshots/`, parquets derivados, `.ipynb_checkpoints/` del repo principal): no se tocaron; son regenerables y no forman parte del árbol versionado. No se borró nada.

---

## 4. Orden de ejecución propuesto (después de tu OK)

1. Confirmar decisiones abiertas (§5).
2. `git mv` de `Linkedin/` -> `docs/assets/linkedin/` y actualizar `viz_linkedin.py`.
3. `git mv` de los documentos históricos -> `docs/history/` y actualizar dependencias (`phase_utils.py`, `build_readme.py`, `check_doc_numbers.py`, links/notas).
4. `git mv` de los 3 notebooks legacy -> `research/notebooks/archive/` + `README.md`; actualizar test y links.
5. `git rm` de `Portfolio-Copy1.ipynb`, `_backup_before_audit/`, `results_before/`, `logs/` y (si aprobás) heartbeat.
6. Verificar: `pytest -q`, `node --check`/`py_compile`, `make check`/`check_consistency --skip-data`, `check_doc_numbers.py`, e inventario final `git status`.
7. Commit en `audit/cleanup` con resumen de movimientos/borrados y actualizar `docs/audit_progress.md`.

---

## 5. Decisiones que necesito antes de ejecutar

1. ¿Aprobás la tabla y los destinos propuestos (`docs/history/`, `docs/assets/linkedin/`, `research/notebooks/archive/`)?
2. `_backup_before_audit/`: ¿DELETE (recomendado, está en git) o ARCHIVE a `docs/history/`?
3. Heartbeat: ¿borro `heartbeat.json` + `scripts/daily_heartbeat.sh` del repo (recomendado) y vos sacás la línea del crontab? ¿O lo mantenemos / solo lo sacamos del repo?
4. `screenshots_ui/` y los docs con datos personales (`env_before.txt`, `AUDIT_2026-12-23.md`, `POST_AUDIT_VERIFICATION.md`): confirmar que la limpieza no reemplaza la decisión de PHASE 0; si querés, los muevo a `docs/history/` solo después de que apruebes también su sanitización.
5. `SUMMARY.md`: ¿lo movemos a `docs/history/` y actualizamos `build_readme.py`/`check_doc_numbers.py`, o preferís mantenerlo en la raíz hasta PHASE 5?
