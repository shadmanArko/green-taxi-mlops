# ADR-0004: Gated promotion with MLflow registry aliases

- **Status:** Accepted
- **Date:** 2026-12-01

## Decision
Every trained best model is registered as a new version of `green-taxi-ride-duration`. It gets the `champion` alias only if,
re-scored with the champion on the same temporal test split, its RMSE is >= 0.5% lower and no distance slice
(short <1 mi, medium 1-3, long >=3) is more than 5% worse. The displaced champion keeps the `previous` alias; `rollback`
swaps it back. The decision is stored as a `promotion` tag on the version. The API (Phase 3) only knows the alias.

## Consequences
Retraining can run unattended without silently degrading serving; rollback is one command.
