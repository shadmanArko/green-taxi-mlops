# ADR-0008: Trip distance is derived from the selected zones

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The first UI asked users to type the distance, although pickup and dropoff zones already determine the route. The model is trained
on the taximeter's `trip_distance` (known only after a trip).

## Decision
The API derives the distance (`GET /distance`, `POST /predict/route`); the UI no longer asks for it.
1. **observed**: median metered distance of past trips on the exact (pickup, dropoff) pair, if >= 5 trips (912 routes, covering
   86.5% of test trips). Real road distance, including bridges and one-way streets.
2. **estimated**: straight-line distance between zone centroids (TLC zone shapefile, State Plane feet, so Euclidean is accurate)
   times a circuity factor (1.26) learned from observed pairs. Zones without geometry (TLC 264/265) get the median trip distance.
3. **override**: a user who knows the metered distance can enter it (off by default).
The table is built from the **training split only** (DVC stage `routes`), so the numbers below are honest.

## Measured cost (test split, `reports/route_eval.json`)
| Distance fed to the model | RMSE | MAE | R2 |
|---|---|---|---|
| true metered distance | 4.49 | 2.93 | 0.74 |
| route distance (what users now get) | 5.48 | 3.57 | 0.62 |

Still far better than the mean baseline (RMSE 8.88) but worse than with the true distance and slightly worse than the linear
model with true distance (5.03). The UI states the typical error for each case (+/-3.6 min auto, +/-2.9 min manual).

## Consequences
- The system is now usable at **pickup time**; the "historical replay" caveat applies only to the manual override.
- The model was trained on exact distances but is served route averages (train/serve mismatch). Retraining on route distances
  would likely recover some accuracy: candidate follow-up.
- Green taxis rarely serve Midtown/lower Manhattan, so routes there fall back to the map estimate; the UI says so, and the example
  presets use well-observed routes.
- Prediction log records the distance actually used, so drift monitoring sees what the model saw.

## Addendum: retrained on route distances ([ADR-0009](0009-train-on-route-distances.md))
The mismatch above was addressed by training on route distances; the table in this ADR is the "before" picture.
