# ADR-0006: Drift monitoring design

- **Status:** Accepted
- **Date:** 2026-12-01

## Decision
- **Reference** = the January training split scored by the model (20k rows, DVC stage `reference`). **Current** = the last 5000
  requests the API logged. A job (`greentaxi.drift`) runs every 5 min in its own container and writes an Evidently HTML report
  plus a JSON summary to a shared volume.
- **Methods:** PSI (threshold 0.2) for distance and prediction, Jensen-Shannon (0.15) for zone ids; dataset drift when >= 50% of
  columns drift. P-value tests (Evidently's default) flagged everything on large samples, so they are not used.
- **Zone ids:** the 25 most common reference zones are kept, the rest pooled as `other`: ~260 sparse categories made JS fire on
  perfectly normal traffic. Measured on baseline replays: JS 0.05-0.08 (n = 500-1500), shifted airport batch 0.26-0.55.
- **Minimum 500 rows** before any verdict; below that the status is `insufficient_data`, never "no drift".
- **Export:** the API reads the summary at scrape time and exposes `taxi_drift_*` gauges, so Prometheus has one scrape target.
  Grafana dashboard and datasource are provisioned from files; the admin password is a mounted secret file, not a default.

## Consequences
Drift is a leading indicator only: labels (actual durations) are not available at serving time, so RMSE-based monitoring
needs a later ground-truth join. A real-time model-quality panel is out of scope for this phase.
