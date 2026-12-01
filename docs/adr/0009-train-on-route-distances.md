# ADR-0009: Train on the route distances the API serves

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
[ADR-0008](0008-distance-derived-from-zones.md) fed the metered-distance model with route-average distances at serving time
(train/serve mismatch, RMSE 4.49 -> 5.48).

## Decision
Training and evaluation now use exactly what the API feeds the model (`routes.serving_features`):
- **Train rows:** *out-of-fold* route distance (5 folds): the table that supplies a row's distance never saw that row. Using the
  in-sample table would let the row's own metered distance leak into its pair median, most visibly for pairs with ~5 trips.
- **Test rows:** distance from the table built on the whole train split, which is also the table that ships (`models/route_distances.json`).
- Promotion (`promote.py`) re-scores champion and challenger on those same route-distance test rows; the drift reference
  (`monitoring/reference.parquet`) uses the same features, otherwise drift would fire on the metered-vs-route difference alone.
- MLflow logs the served-input metrics plus `*_metered_input` metrics, for reference.

## Measured (test split, LightGBM)
| Trained on | Scored with route distance (what users get) | Scored with true metered distance (manual override) |
|---|---|---|
| true metered distance (before) | RMSE 5.48, MAE 3.57 | RMSE 4.49, MAE 2.93 |
| OOF route distance (now) | **RMSE 5.32, MAE 3.57** | RMSE 4.65, MAE 3.21 |
| in-sample route distance (leaky, rejected) | RMSE 5.28 | RMSE 4.62 |

The gate promoted it (RMSE 2.95% better, no distance slice regressed). Registry hot reload was verified against the real
registry: rollback moved the serving version in under 35 s and restoring `champion` moved it back.

## Consequences
- Only ~0.16 RMSE of the ~0.98 gap is recovered: a route average simply carries less information than the real path. MAE is unchanged.
- Users who enter a metered distance now get slightly worse accuracy (4.65 vs 4.49 RMSE): the price of one model; two models
  (metered for the override, route for the default) were not worth the extra moving parts for a rarely used escape hatch.
- Measured but not adopted: adding zone-centroid coordinates and offsets as features lowers route RMSE to ~5.21 (-2%). It changes
  the feature contract, so it is left as an explicit follow-up.
- Traffic replay (`make traffic`) now sends zone-only requests to `/predict/route`; the shifted batch is an airport-destination shift.
