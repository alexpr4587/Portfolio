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
