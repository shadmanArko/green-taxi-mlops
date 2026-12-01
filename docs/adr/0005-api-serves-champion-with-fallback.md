# ADR-0005: API serves the registry champion, hot-reloaded, with a local fallback

- **Status:** Accepted for local/registry mode; production serves the packaged artifact (see ADR-0010)
- **Date:** 2026-12-01

## Decision
The API resolves `models:/green-taxi-ride-duration@champion` and re-checks the alias every 30 s; a moved alias swaps the model
without a restart, a failed check keeps the current model. If no registry is configured or reachable at startup it serves
`models/model.joblib` (version `local`). Every served prediction is appended to a JSONL log (drift input, Phase 4); a log
failure is counted but never fails a prediction. Request validation rejects out-of-range input with 422 before it is logged;
internal errors return a generic 500. Per-app Prometheus registry, no global state.

## Consequences
Promotion/rollback take effect on a running API in <= 30 s. The image is currently large (~1.9 GB) because training,
DVC and Evidently share one dependency set; splitting dependency groups is planned for Phase 6.
