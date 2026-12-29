# Audit progress

## PHASE 0 — Exposición de datos personales (2026-12-28)

Estado: hallazgos relevados y propuesta presentada. Esperando aprobación antes de modificar archivos.

### Reglas de seguridad cumplidas

- Inspección inicial de solo lectura hecha: `git status`, `git log -15`, `git branch -a`, `crontab -l`.
- Trabajo en worktree `Portfolio-audit`, rama `audit/cleanup`, creado desde `main` (`edb36d5`). No se cambió de rama en el repo principal.
- No se modificó el crontab. Confirmado: heartbeat diario a las 13:00 en el repo principal.
- No se ejecutaron `reset --hard`, `clean`, push, force push ni cambios de remotos.
- No se leyeron `./.env` ni `data/portfolio.db`.
- Snapshot `research/data/snapshots/2026-12-19/` copiado desde el repo principal al worktree (está gitignored). Verificación contra `manifest.json`: 162 hashes SHA-256, 0 faltantes, 0 mismatches.
- Hay un archivo sin trackear en el repo principal: `prompt_opencode_portfolio.md`. No se tocó.

### Hallazgos (valores enmascarados)

| Prioridad | Archivos / ubicación | Dato expuesto | Detalle |
|---|---|---|---|
| Alta | `screenshots_ui/*.png` (10 archivos) | ID de cuenta live, NAV, posiciones, P&L, rutas locales | Todas las capturas muestran el chip de cuenta live (`U2•••••••`) y el footer con la ruta local de SQLite. Overview/Portfolio/Analytics/Risk/Research/Construction muestran además saldos y tenencias reales. Settings/Data muestran cuenta, ruta de DB y ruta DATABANK. Quantlab y Journal también muestran la cuenta en el header. |
| Alta | `docs/AUDIT_2026-12-23.md:223` | IDs de cuenta paper y live + rangos de NAV | `DUQ••••••` (paper, NAV ~$8••k–$9••k) y `U2•••••••` (live, NAV ~$1.6k). |
| Alta | `docs/POST_AUDIT_VERIFICATION.md:187-188` | IDs completos + tabla de reconciliación de saldos | Tabla con NAV, cash, equity/ETF MV, accrued, futures unrealised y residual de ambas cuentas reales. |
| Alta | `scripts/daily_heartbeat.sh:10-11` | Email personal + ruta local | `EMAIL` personal usado como `git config user.email`; `REPO_DIR` absoluto. |
| Media/Alta | Metadatos de autor de Git | Email personal en 4 commits | Commits `5bdaac8`, `d27efd5`, `f27409c`, `edb36d5` tienen `author email` personal. El resto usa `alex@local`. |
| Media | `PLAN.md:553` | ID de cuenta paper real usado como ejemplo | Comentario de ejemplo con el ID real de la cuenta paper. |
| Media | `PLAN.md:780-781` | Hostname Tailscale personal e IP privada de tailnet | URL `alex••••.tail••••••.ts.net:8443` y IP `100.78.•••.•••`. |
| Media/Baja | `docker-compose.yml:24`, `PLAN.md:355`, `research/docs/databank_guide.md:53` | Ruta del disco local `/DATA/...` | Montaje real del lake en Docker y documentación asociada. |
| Media/Baja | `PLAN.md:800`, `research/docs/ibkr_guide.md:213`, `docs/env_before.txt:152,199,210,366` | Ruta `/home/<usuario>` y nombres de otros proyectos locales | `env_before.txt` además revela nombres de otros proyectos personales en instalaciones editables. |
| Baja | `logs/run_all.log:1`, `logs/task6_run_all.log:1` | Ruta local en manifiesto | Sin IDs de cuenta ni emails. |
| Baja | `research/results/run_manifest.json`, `research/results/phase6_advanced_metrics.json`, y sus pares en `research/results_before/` | Rutas `/home/<usuario>` | 7 apariciones en cada `run_manifest.json` (stderr de nbconvert) y 1 en cada métrica de Phase 6. |
| Baja | 17 notebooks en `research/notebooks/` | Rutas `/home/<usuario>` en outputs | Phases 01–06 (5–9 apariciones cada uno), `Quant-Research-Stack` (3), `Portfolio*` (1 cada uno) y `_backup_before_audit` (1 cada uno). Barrido con `nbformat`/outputs: no se encontraron IDs de cuenta ni emails en outputs. |
| Sin hallazgos | `Linkedin/*.png` (26 archivos) | Sin datos personales | Generados por `research/notebooks/Phases/viz_linkedin.py` con datos de research; footer educativo. Sin metadata EXIF/ICC ni texto de cuenta o rutas. No requieren acción. |
| Sin hallazgos | `logs/*.log` | Sin IDs ni emails | Solo 2 líneas con ruta local. |
| Sin hallazgos | Archivos de texto versionados | Sin claves privadas/tokens/API keys | No se encontraron patrones de claves, tokens ni passwords en archivos versionados. `.env` y `data/portfolio.db` no se leyeron (regla 5) y están gitignored. `.env.example` solo tiene placeholders. |

### Exposición en historial

Los archivos sensibles están en commits públicos anteriores (no solo en HEAD). Fechas/commits relevantes:

- `screenshots_ui/`, `docs/AUDIT_2026-12-23.md`, `docs/POST_AUDIT_VERIFICATION.md`: introducidos en `d27efd5` (2026-12-27).
- `docker-compose.yml`, `PLAN.md`, `docs/env_before.txt`: desde `47d61fa` (2026-12-19) y commits posteriores.
- Outputs de notebooks, manifests y logs: múltiples commits desde 2026-12-19.
- `scripts/daily_heartbeat.sh`: `5bdaac8` (2026-12-27).
- Email personal en autoría: 4 commits listados arriba.
- Hay ramas locales adicionales (`audit-fixes`, `fix/research-major-issues`) que conservan historia previa.

### Propuesta (no ejecutada)

1. Anonimizar textos:
   - Reemplazar IDs reales por placeholders (`U_LIVE_REDACTED`, `DU_PAPER_REDACTED`) y quitar saldos exactos de docs; dejar solo descripciones cualitativas si hace falta.
   - Reemplazar email personal en `daily_heartbeat.sh` por variable de entorno o email genérico/noreply; definir política de autoría para futuros commits.
   - Reemplazar hostname/IP de Tailscale y rutas absolutas por placeholders o variables.
2. Parametrizar rutas:
   - `daily_heartbeat.sh`: calcular `REPO_DIR` relativo al propio script.
   - `docker-compose.yml`: usar variable `${DATABANK_HOST_DIR:-...}` con default relativo/documentado.
   - Docs y código: usar `<REPO_ROOT>` / `<DATABANK_DIR>` o rutas relativas.
   - Outputs generados (notebooks, `run_manifest.json`, `phase6_advanced_metrics.json`, logs) se regeneran corrigiendo el código que imprime rutas absolutas; no editarlos a mano.
3. Regenerar capturas con base demo sintética:
   - Crear una SQLite demo temporal (fuera de `data/portfolio.db`) con cuenta ficticia (`DU0000000`), saldos/posiciones inventados y fecha fija.
   - Levantar el backend contra esa base en un puerto local temporal y regenerar `screenshots_ui/*.png` con `scripts/capture_screenshots.py`.
   - Evitar que la UI muestre la ruta real de la DB o el nombre real de cuenta en el demo (usar entorno demo/placeholder).
   - No hay seed/demo script existente en `backend/app`; requiere un script mínimo o datos de prueba (se propone, no se agrega aún).
4. Tailscale: sacar hostname/IP de la documentación y evaluar renombrar/rotar la tailnet o revisar ACLs, ya que el endpoint estuvo público.

### Opciones para el historial (explicación, no ejecutadas)

- **Solo nuevo commit:** limpia HEAD pero no el historial. Los commits viejos, clones y cachés siguen teniendo los datos. No alcanza para datos personales.
- **Reescribir historial con `git filter-repo`/BFG:** elimina o reemplaza archivos/rutas y permite cambiar emails de autoría. Requiere force-push (prohibido en esta sesión sin tu decisión), cambia todos los SHAs, rompe clones y puede dejar cachés en GitHub; además el cron de las 13:00 volvería a pushear si no se coordina. GitHub puede requerir pedido a soporte para purgar objetos cacheados.
- **Repo nuevo con historia limpia (o huérfana):** crea un repo con los archivos ya sanitizados y deja el viejo privado/archivado/eliminado. Es lo más simple para dejar de exponer datos, pero se pierde el historial y el contribution graph; hay que actualizar remoto y cron.
- **Hacer privado/borrar el repo público ya:** detiene la exposición mientras se decide, pero no garantiza que clones o crawlers no lo tengan.

### Decisiones pendientes

- Aprobar la propuesta de sanitización y qué opción de historial preferís (no ejecuto nada de historial sin tu OK).
- Confirmar si querés que avance con la base demo sintética y la regeneración de capturas.
- Indicar qué hacer con `prompt_opencode_portfolio.md` (queda sin trackear en el repo principal).
- Confirmar si `docs/audit_progress.md` puede quedar en el repo o si preferís que sea solo temporal.

## PHASE 1 — Descubrimiento y línea base (2026-12-28)

Estado: completada. Esperando OK para pasar a PHASE 2.

### Seguridad y alcance

- Seguí trabajando solo en el worktree `../Portfolio-audit`, rama `audit/cleanup`. El repo principal sigue en `main` y no se tocó.
- No leí `.env` ni `data/portfolio.db`. No modifiqué el crontab, datos originales ni el snapshot.
- Verifiqué el snapshot copiado en el worktree contra `research/data/snapshots/2026-12-19/manifest.json`: 162 hashes SHA-256 revisados, 0 faltantes, 0 mismatches.
- Para poder correr `make check` en el worktree copié desde el repo principal, sin modificar el original, los archivos ignorados derivados de `research/data/` (book exports, metadata y features; 23 archivos). Verifiqué sus hashes contra el repo principal: coinciden. No copié `.env`, `data/portfolio.db` ni statements.
- Al terminar la fase, `research/results/` quedó idéntico a la copia de línea base (solo se revirtió el timestamp que `make check` escribe en `consistency_report.json`). También se revirtió el timestamp que `make smoke` escribe en `tests/fixtures/smoke_notebook.ipynb`.

### Inventario

- Archivo generado: `docs/audit_inventory.csv` (472 filas, una por archivo; columnas: ruta, bytes, MIME, extensión, categoría, estado en git, MD5, cantidad de referencias y archivos que lo referencian).
- Composición: 285 archivos trackeados y 187 ignorados (164 del snapshot + 23 datos derivados de research copiados para los checks).
- Total: unos 35,7 MiB. Por tipo: 179 `.parquet`, 64 `.py`, 52 `.json`, 37 `.md`, 36 `.png`, 30 `.js`, 23 `.ipynb`.
- Por área: research 289 archivos (incluye 164 del snapshot), tests 25, frontend 36, backend 18, docs 25, scripts 15, src 8, Linkedin 26, screenshots_ui 10, logs 6.
- Tamaño por categoría (top): `screenshots_ui` 10,44 MiB; labs de research 6,42 MiB; notebooks de research 5,36 MiB; datos de research 3,06 MiB; snapshot 2,93 MiB; backup de notebooks 2,49 MiB.
- Referencias: el índice es heurístico (busca rutas, nombres de archivo únicos, basenames únicos y nombres de módulos importables en archivos de texto). 180 archivos tienen al menos una referencia detectada y 292 no tienen ninguna; puede faltar una referencia dinámica armada con f-strings.
- Duplicados exactos relevantes para PHASE 4: `Portfolio-Copy1.ipynb` y `Portfolio.ipynb` tienen el mismo MD5 (`1083f6d...`); también hay 18 archivos idénticos entre `research/results/` y `research/results_before/` (por ejemplo `baseline_before.json`, `phase2_analytics_metrics.json`, `phase4_fundamentals_metrics.json`, `phase6_bayes_cov.parquet`).

### Entorno y línea base

- Entorno virtual nuevo en `/tmp/portfolio-audit-venv` (Python 3.10.12), separado del repo para no ensuciarlo.
- Instalé `requirements-research.txt` (que incluye `requirements.txt`) con `uv pip install`; quedaron 182 paquetes, incluido `torch 2.14.1`.
- `pytest` no está declarado en los requirements; lo instalé solo en el venv temporal para poder correr los tests. Anotado para PHASE 2, junto con `seaborn` y `fredapi`, que no están instalados/declarados.
- Línea base guardada en `/tmp/portfolio_phase1_baseline/results/` (21 archivos, 992 KiB) con `/tmp/portfolio_phase1_baseline/results_sha256.txt`.

### Evidencia de comandos

- `pytest -q` (venv nuevo): **182 passed, 1 failed** en 12,69 s (183 tests).
  - Único fallo: `tests/test_build_docs.py::test_companion_docs_have_no_blank_tables_or_none_tickers`.
  - Causa: `research/results/phase6_advanced_metrics.json` tiene grabada la ruta absoluta `<REPO_ROOT>/research/data/factors`, mientras el companion markdown tiene `./research/data/factors`; al renderizar desde el JSON no coinciden.
  - Diferencia con tu referencia (178 pasan, 5 fallan): acá `torch` sí está instalado, así que desaparecen los fallos por falta de torch. El test de cardinalidad MIP pasa porque este `cvxpy 1.7.5` solo instaló los solvers `CLARABEL, OSQP, SCIPY, SCS` (sin HiGHS), entonces cae al fallback de enumeración y el mensaje contiene `available=`, que es lo que pide el test. Si se agrega HiGHS/highspy podría volver el fallo descripto en la referencia.
- `make check` en el worktree limpio: **falla** porque faltan los parquets ignorados de `research/data/book_*` (`FileNotFoundError` al leer `book_nav_buy_and_hold.parquet`). `check_consistency --skip-data` también fallaba con 8 errores por faltar `phase_metadata.json`.
- Después de copiar los datos derivados ignorados desde el repo principal:
  - `make check`: **PASSED (0 error(s))**.
  - `check_consistency.py --skip-data --write-report /tmp/phase1_consistency_report.json`: **PASSED (0 error(s))**.
- `make smoke`: **PASSED** (1/1 notebook, 0 errores, 3,98 s).
- `python scripts/check_doc_numbers.py`: **FAILED (73 undocumented numeric tokens)**.
  - 67 ya existían antes de este archivo de progreso: 35 en `docs/POST_AUDIT_VERIFICATION.md`, 31 en `docs/AUDIT_2026-12-23.md` y 1 en `docs/recon.md` (coincide con tu referencia de 67).
  - Los 6 restantes son números del propio `docs/audit_progress.md` de PHASE 0; al agregar esta sección el contador va a subir solo por este registro temporal de auditoría.

### Pendientes / notas para PHASE 2

- Confirmar si se deja `docs/audit_inventory.csv` versionado o se mueve a `/tmp`.
- Revisar dependencias no declaradas (`pytest`, `seaborn`, `fredapi`, `PyYAML`) en la fase de arquitectura; no modifiqué `requirements*.txt` todavía.
- El fallo de `test_companion_docs_have_no_blank_tables_or_none_tickers` y los 67 números sin documentar quedan registrados como deuda para las fases de corrección/documentación.

## PHASE 2 — Auditoría de arquitectura (2026-12-28)

Estado: completada. Esperando OK para pasar a PHASE 3 (y decisiones abajo).

### Evidencia y cambios

- Informe completo: `docs/audit/PHASE2_ARCHITECTURE.md` (mapa de imports/flujo, tabla de implementaciones duplicadas, propuesta de división, dependencias y conflicto de nombre).
- Tests cruzados nuevos: `tests/test_cross_implementations.py`, **8 passed** en 1,49 s. Comparan con los mismos inputs las copias de min variance, risk parity, HRP, OAS/Ledoit-Wolf, Black-Litterman y max Sharpe.
- Suite completa con el venv temporal: **190 passed, 1 failed**; el único fallo es el preexistente `test_companion_docs_have_no_blank_tables_or_none_tickers` (ruta absoluta en `phase6_advanced_metrics.json`). `py_compile` de los archivos importados: OK.
- `requirements-research.txt`: agregué `seaborn>=0.13`, `fredapi>=0.5`, `PyYAML>=6.0` y `pytest>=8.0` (este último lo usa el CI y no estaba declarado). Verificado en el venv temporal: `seaborn 0.13.2`, `fredapi 0.5.2`, `yaml 6.0.5`.
- No unifiqué implementaciones ni cambié números/API. No leí `.env` ni `data/portfolio.db`, no toqué el crontab ni el repo principal.

### Hallazgos principales

- Fronteras limpias: el backend no importa `src/` (el Docker solo copia `backend/` y `frontend/`); `src/` no importa backend. Los labs 05/06 y `Portfolio*` importan `src`; `phase_utils` importa `yaml`; 02 y `Portfolio*` importan `seaborn`; `portfolio_engine` importa `fredapi` opcionalmente.
- Duplicaciones y acuerdo numérico: min variance (3 copias) difiere ≤ `1.3e-6`; risk parity backend vs `src` difiere `9.3e-9`; OAS backend vs sklearn `4.2e-22`; Ledoit-Wolf NumPy vs sklearn `1.0e-17`; BL engine vs `quant` exactamente igual (`0.0`); max Sharpe engine vs `src` `0.0` y vs `quant` gradiente `2.0e-6`.
- Divergencias reales: `portfolio_engine.inverse_volatility_weights` no es risk parity (difiere `2.6e-2` en covarianza correlacionada); HRP backend vs `src` tree difiere `8.0e-2` y vs `halves` `7.3e-2` (otra partición/orden de hojas). Defaults de tope distintos: engine/src minvar 0.40, backend 1.0; max Sharpe cuant gradiente 0.35.
- `quant.py` (2.340 líneas; 9 builders) y `quantlab.js` (1.641 líneas; paneles reutilizados por 5 vistas) tienen propuesta de división por dominio con re-exports para conservar API y números; no ejecutada.
- `Phase 6` choca: labs = Advanced Research; app = Journal (`main.py:194`, `router.js:20`, `journal.js:2`). Propuesta: Phase 6 = Advanced Research y Journal sin número de Phase en la app.
- `playwright` (solo `scripts/capture_screenshots.py`) sigue sin declarar; lo dejé anotado para decisión.

### Decisiones pendientes

1. Aprobar la división propuesta de `quant.py` y `quantlab.js` (implementar en commits separados, sin cambiar API/números).
2. Definir HRP canónico y renombrar/etiquetar `inverse_volatility_weights` como baseline, no risk parity.
3. Confirmar `Phase 6 = Advanced Research` y `Journal` sin Phase en la app.
4. Decidir si `playwright` va como dependencia opcional.
5. Confirmar si el informe `docs/audit/PHASE2_ARCHITECTURE.md` queda versionado o se mueve luego a `docs/history/`.

## PHASE 3 — Correcciones de desempeño, causalidad y reproducibilidad (2026-12-28)

Estado: implementado y testeado en el worktree; sin commitear a la espera de revisión.

### Correcciones

- **Performance chart:** `frontend/js/components/series.js` centraliza `cleanSeries` con precedencia `index ?? value`; `chart.js` y `risk.js` alineados; test Node `tests/test_frontend_chart.py`.
- **MWR:** `performance.py` expone `mwr` anualizado (XIRR) solo con flujos y ventana ≥ 365 días; ventanas cortas usan `mwr_period` acumulado; sin flujos MWR = `None`; UI muestra label dinámico y nota.
- **Walk-forward motor:** `src/portfolio_engine.py` usa covarianza de retornos simples, rf histórica (`Series`), vistas BL causales trailing 63d por defecto (`view_mode="trailing_momentum"`), `Q` fijo solo explícito, drift de pesos, costo 10 bps en entrada y rebalanceo, y Sharpe aritmético de excesos diarios.
- **Walk-forward dashboard:** `backend/app/quant.py` agrega universo explícito/disclosure current-book, rf histórica causal (`^IRX`/`^TNX`/3%, clamp 0–8%), cash con rf diaria, drift y costos, p-values bilaterales + Holm; `quantlab.js` actualizado.
- **Sharpe y rf:** convención única documentada en `METHODS.md`/`LIMITATIONS.md`; `risk.py` mantiene `sharpe_rf0` con nombre explícito.
- **Reproducibilidad:** fecha de fin de notebooks fijada en `config/research_config.yaml`; los 3 `Portfolio*.ipynb` usan `END_DATE`; covarianza simple en notebooks y `prepare_returns`; propuesta de muestra sintética en el informe (sin commitear snapshot real por términos de fuente).

### Evidencia

- Informe completo: `docs/audit/PHASE3_FINDINGS.md`.
- Tests con `/tmp/portfolio-audit-venv/bin/python`:
  - focalizados (`test_phase3_audit`, `test_backend_performance`, `test_backend_quant`, `test_frontend_chart`, `test_rf`): **45 passed**.
  - suite completa: **202 passed, 1 failed** (fallo preexistente de ruta absoluta en `test_build_docs`, ya anotado en PHASE 1/2).
- `node --check` de los JS tocados y `py_compile` de los Python tocados: OK.
- No se tocó el repo principal, `.env`, `data/portfolio.db`, statements, crontab ni snapshot original.

### Pendientes

- Revisar/commitear los cambios en `audit/cleanup`.
- Decidir si se implementa el generador sintético redistribuible.
- Decidir si se corrige el fallo preexistente de `test_build_docs` en la fase de limpieza.

## PHASE 4 — Limpieza (2026-12-29)

Estado: **ejecutada y verificada** (commit pendiente/realizado en `audit/cleanup`). Sin push.

- PHASE 3 fue commiteada en `abcc181`; tag local `pre-cleanup` creado en ese commit.
- Propuesta completa y evidencia: `docs/audit/PHASE4_CLEANUP_PROPOSAL.md`.

### PHASE 0 pendiente aplicado primero (sin reescribir historial)

- `git rm -r screenshots_ui/` (10 PNG con datos de cuenta real; se regeneran luego con datos demo).
- Enmascarados IDs de cuenta, saldos y residuales en `docs/history/AUDIT_2026-12-23.md` y `docs/history/POST_AUDIT_VERIFICATION.md` (placeholders `DU_PAPER_REDACTED`, `U_LIVE_REDACTED`, `redacted`).
- Enmascarados email/ruta en el script de heartbeat (luego borrado), rutas personales de usuario y del disco local, host/IP de Tailscale y ID de cuenta de ejemplo en `docs/history/PLAN.md`, `docs/history/env_before.txt`, `docker-compose.yml`, `research/docs/*.md`, outputs de notebooks y `research/results/*.json` (prefijo reemplazado por `./` o `~`).
- `docker-compose.yml` ahora usa `${DATABANK_HOST_DIR:-../DATABANK}:/databank:ro`.
- Sin reescritura de historial.

### Movimientos y borrados ejecutados

- `git mv Linkedin/` -> `docs/assets/linkedin/`; `viz_linkedin.py` actualizado a `docs/assets/linkedin/<post>`.
- `git mv` a `docs/history/`: `opencode_fix_prompt.md`, `Quant_Research_Stack_Audit.md`, `PLAN.md`, `docs/recon.md`, `docs/env_before.txt`, `docs/tree_2levels.txt`, `docs/AUDIT_2026-12-23.md`, `docs/POST_AUDIT_VERIFICATION.md`, `docs/FINAL_REPORT.md`, `docs/AUDIT_RESOLUTION.md`, `research/FIX_REPORT.md`.
- `SUMMARY.md` se mantiene en la raíz (decisión: queda hasta PHASE 5).
- `git mv` a `research/notebooks/archive/`: `Untitled.ipynb`, `Portfolio.ipynb`, `Portfolio-Research.ipynb`.
- `git rm`: `research/notebooks/Portfolio-Copy1.ipynb`, `research/notebooks/_backup_before_audit/`, `research/results_before/`, `logs/`, `heartbeat.json`, `scripts/daily_heartbeat.sh`.
- Referencias actualizadas: `phase_utils.project_root()` ya no exige `PLAN.md` (busca `research/notebooks/Phases` o `research/`+`src/`); `test_phase3_audit.py` apunta al archivo archivado; links en `ARCHITECTURE.md`, `research/README.md`, `README.md`/`docs/build_readme.py`, `backend/app/performance.py`, comentarios de frontend y markdown de notebooks activos.
- No se creó `docs/history/README.md` ni `research/notebooks/archive/README.md` porque en esta fase se pidió solo mover archivos, sin fusionar contenido.

### Verificación

- Desde `research/notebooks/archive` con el venv: ambos roots detectados encuentran `src/` y `config/research_config.yaml`; `phase_utils.project_root()` devuelve la raíz con `PLAN.md` ausente y `docs/history/PLAN.md` presente.
- `pytest -q`: **203 passed, 2 warnings** en 18.74 s.
- `make check`: **PASSED (0 error(s))**.
- `make smoke`: **passed** (1/1 notebook, 0 errores, 3.96 s).
- `scripts/check_doc_numbers.py`: 16 tokens sin documentar, todos en este `docs/audit_progress.md` temporal; los informes históricos movidos a `docs/history/` ya no se escanean.
- No se tocaron datos originales, snapshot, `.env`, DB, crontab ni repo principal.

## PHASE 5 — Documentación actual y actualización del README (2026-12-29)

Estado: **implementada y verificada**; sin tocar datos, snapshot, `.env`, DB, crontab ni repo principal. Cambios en `audit/cleanup`.

### Entregables

- `README.md` regenerado por `docs/build_readme.py`: qué es, qué funciona, instalación, demo sin IBKR, reproducción, limitaciones y cheat sheet de números desde JSON.
- `ARCHITECTURE.md`: los tres sistemas, flujos app/import/compute/research, mapa `PROJECT_STRUCTURE`, SQLite, seguridad y guía de extensión.
- `docs/METHODS.md`: fórmulas, supuestos, interpretación, limitaciones, archivo y test por método/fase.
- Nuevos: `docs/DATA_DICTIONARY.md` (SQLite, extractos, snapshot, derivados, configs y resultados), `docs/DEVELOPMENT.md` (setup, demo, tests, checks, generadores y flujo), `docs/GUIA_DE_ESTUDIO.md` (orden de lectura, ejemplos a mano y 20 preguntas de entrevista).
- `docs/PROJECT_STATUS.md` y `research/docs/features_status_generated.md` generados desde `features_status.yaml` por `scripts/render_features.py` con `--check`.
- `examples/demo_statement.csv`: extracto sintético `DU0000000` (5 snapshots, 3 posiciones, 3 transacciones, 3 flujos) que alimenta la demo offline documentada.
- `SUMMARY.md` movido a `docs/history/SUMMARY.md`; creado `docs/history/README.md` para separar histórico de documentación actual.
- `scripts/check_doc_numbers.py` actualizado: sin `SUMMARY.md` raíz y excluyendo `docs/audit_progress.md`; `docs/history/` fuera de escaneo.
- Tests añadidos: generadores README/estado de features (`tests/test_docs_generators.py`) e import idempotente del CSV demo (`tests/test_backend_importers.py`).

### Evidencia

- `python -m pytest -q`: **206 passed, 2 warnings**.
- `scripts/check_consistency.py --skip-data --write-report /tmp/consistency_report.json`: **PASSED (0 error(s))**.
- `scripts/run_all.py --smoke --manifest /tmp/quant_research_run_manifest.json`: **passed** (1/1 notebook, 0 errores, 4.03 s).
- `docs/build_readme.py --check`: README coincide.
- `docs/build_docs.py --check`: **ALL COMPANIONS MATCH** (6 fases).
- `scripts/render_features.py --check`: ambos documentos generados coinciden con `features_status.yaml` (95 features).
- `scripts/check_doc_numbers.py`: **PASSED** (17 archivos escaneados).
- No se tocaron `.env`, `data/portfolio.db`, statements, snapshot, crontab ni el repo principal.

## PHASE 6 — Validación (2026-12-29)

Estado: **completada y verificada**; cambios en `audit/cleanup`, sin push. Esperando OK para PHASE 7.

- Informe completo: `docs/audit/PHASE6_VALIDATION.md`.
- `pytest -q`: **206 passed, 2 warnings** (worktree y copia limpia sin archivos ignorados).
- `make check`: **PASSED (0 error(s))**; `check_consistency --skip-data`: **PASSED**; `make smoke`: **passed** (1/1, 0 errores).
- Docs: `build_readme --check`, `build_docs --check` (6 companions), `render_features --check` y `check_doc_numbers` **PASSED**.
- Imports: 17 módulos de `backend/app` + 7 de `src/`; `node --check` sobre todo `frontend/js/` OK.
- Servidor con base demo sintética (`DU0000000`, `/tmp` borrado al final): 29 rutas OpenAPI, GET de lectura 200, exports CSV 200/404, journal CRUD 200/404.
- Playwright: 10/10 vistas cargan `#content`, 0 errores de consola/página y 0 requests fallidos.
- Incidencia: una prueba de `POST /api/sync` contra la base temporal alcanzó el gateway configurado; se detuvo el servidor, se borró la base temporal y no se usaron datos de la cuenta. No se repitió.
- Notebooks re-ejecutados con log: Phase 3 **766.96 s** y Phase 6 **2265.73 s**, ambos passed con 0 errores.
- Comparación vs línea base PHASE 1: 19/21 resultados idénticos; `run_manifest.json` ya difería por redacción de rutas (PHASE 4); `phase6_advanced_metrics.json` solo cambió `factor_message` (ruta relativa) y 4 valores en ~1e-13; `phase6_regime_cov.parquet` max diff `3.41e-14`. Sin cambios metodológicos.
- Rutas: corregido el leak de `/home/<usuario>` al re-ejecutar (fuente en `src/factors.py`, `viz_linkedin.py`, `phase_utils.py` y notebooks activos); test agregado en `tests/test_phase6_advanced.py`.
- CI en limpio: pytest, `check-ci` y `smoke` pasan en copia con solo archivos trackeados; no requirió cambios el workflow.

## PHASE 7 — Informe final (2026-12-29)

Estado: **completado**; informe en `docs/audit/PHASE7_FINAL_REPORT.md`. Sin push y sin tocar el repo principal, `.env`, `data/portfolio.db`, statements, snapshot ni crontab.

### Contenido del informe

- Árbol final versionado (254 archivos antes de sumar el informe) y qué hace cada sistema/parte.
- Tabla de movidos (`Linkedin/`, históricos, notebooks legacy), archivados y borrados (capturas reales, duplicados, respaldos, logs, heartbeat).
- Correcciones con antes/después (7 defectos de PHASE 3 + rutas, dependencias y documentación).
- Salida real de tests: **206 passed, 2 warnings** en 66.88 s; `make check` PASSED; `make smoke` passed en 4.77 s; generadores y `check_doc_numbers` PASSED; resumen de la validación de PHASE 6 (servidor demo, Playwright, notebooks).
- Pendientes: historia de git/datos personales, cron del heartbeat obsoleto tras borrar el script, integración rama/main, capturas demo, deuda de PHASE 2 (duplicaciones, división de `quant.py`/`quantlab.js`, nombre Phase 6, playwright), muestra sintética redistribuible y alcance de research.
- Qué se puede afirmar y qué no en LinkedIn/entrevista.

### Verificación

- `git status` limpio antes de este cambio; `pytest -q` re-ejecutado en PHASE 7: 206 passed, 2 warnings.
- `make check` y `make smoke` re-ejecutados; `research/results/consistency_report.json` y `tests/fixtures/smoke_notebook.ipynb` restaurados para no dejar cambios por timestamp.
- `build_readme --check`, `build_docs --check`, `render_features --check` y `check_doc_numbers` PASSED.
