# research/models — the registry

Calibrated artefacts and their **model cards**. If a model produces weights,
scores, regimes or forecasts that another notebook or the app depends on, it
belongs here with a card.

## Naming

```
<name>_<asof>_v<version>.<ext>      e.g. hrp_weights_2026-12-07_v1.parquet
<name>.md                           the model card
```

## Model card template

Copy the block below into `<name>.md`.

```markdown
# <Model name>

- **Phase:** 2 / 3 / 4 / 5 / 6
- **Owner:** you
- **Status:** draft | validated | shipped | retired
- **Formula version:** v1
- **Data vintage:** 2026-12-07
- **Code:** research/notebooks/05_construction_lab.ipynb
- **Artefact:** hrp_weights_2026-12-07_v1.parquet

## Purpose
What decision it supports. What happens if it is wrong.

## Inputs
Schema, source (book / DATABANK layer+dataset / other), as-of handling.

## Method
Formula and parameters, in enough detail to reimplement.

## Validation
Toy case, out-of-sample / walk-forward, baseline, metrics.

## Known failure modes
Regimes, data gaps, look-ahead risks, capacity, turnover.

## Change log
- v1 (2026-12-07): initial.
```

## Current models

| Model | Phase | Status | Card |
|-------|-------|--------|------|
| Phase 5 Construction Reference — HRP | 5 | draft | [phase5_construction_2026-12-19.md](phase5_construction_2026-12-19.md) |

## Graduation to the app

Move a model into `backend/app/` only when it has a fixed input schema, a
documented formula + version, a toy-case test, deterministic output, and a note on
limitations. Then add the module, a route in `main.py`, and replace the matching
placeholder under `frontend/js/views/`.
