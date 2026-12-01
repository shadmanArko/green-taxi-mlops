# Architecture decision records

Short, numbered records of the decisions that shaped the system (context, decision, consequences). Add one in the same pull request as the change it records.

| # | Decision | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-single-package-contract-coupling.md) | Single Python package, contract-based coupling | Accepted |
| [0003](0003-defaults-lightgbm-static-ui-drift-replay.md) | Model scope, data span and front-end stack | Accepted |
| [0004](0004-gated-promotion-with-registry-aliases.md) | Gated promotion with MLflow registry aliases | Accepted |
| [0005](0005-api-serves-champion-with-fallback.md) | API serves the registry champion, hot-reloaded, with a local fallback | Accepted for local/registry mode; production serves the packaged artifact (see ADR-0010) |
| [0006](0006-drift-monitoring-design.md) | Drift monitoring design | Accepted |
| [0007](0007-static-frontend-behind-allow-listing-proxy.md) | Static front end behind an allow-listing nginx proxy | Accepted |
| [0008](0008-distance-derived-from-zones.md) | Trip distance is derived from the selected zones | Accepted |
| [0009](0009-train-on-route-distances.md) | Train on the route distances the API serves | Accepted |
| [0010](0010-home-lab-scale-to-zero-deployment.md) | Home-lab deployment: scale-to-zero, baked model, public via Tailscale Funnel | Accepted, deployed 2026-12-01 (public link verified end to end) |
| [0011](0011-link-previews-and-engineering-showcase.md) | Link previews that never wake the app, and a public engineering showcase | Accepted |
| [0012](0012-time-of-day-as-an-input.md) | Time of day (hour and weekday) as a model input | Accepted |
| [0013](0013-per-visitor-rate-limiting.md) | Rate limits per visitor behind the gateway | Accepted |
