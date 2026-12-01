# ADR-0010: Home-lab deployment: scale-to-zero, baked model, public via Tailscale Funnel

- **Status:** Accepted (rollout needs the operator's go-ahead for the public link)
- **Date:** 2026-12-01

## Context
The system must run on the owner's home lab, be shareable by link, and cost almost nothing while idle: first visitor may wait a few
seconds, nothing should run otherwise. The home lab already hosts other projects, including another scale-to-zero stack.

## Decision
- **Own gateway, independent of other stacks.** `infra/gateway`: Caddy (with the Sablier plugin) + Sablier + a socket proxy that can only
  list/inspect/start/stop containers. Compose project `green-taxi-gateway`, listens on `127.0.0.1:8095`. Containers labelled
  `sablier.group=green-taxi-serving` (web, api) are started by the first request and stopped after 15 idle minutes. Visitors see a "waking up"
  page that refreshes itself; API calls simply wait (up to 90 s) and then succeed.
- **Public link = Tailscale Funnel on port 10000** -> `127.0.0.1:8095`. Funnel allows only 443/8443/10000: 443 is tailnet-only (Portainer) and
  8443 already serves another project, so 10000 is the free one. No inbound ports, TLS terminated by Tailscale. Only the web proxy's
  allow-list is reachable (ADR-0007); metrics, batch and admin routes are not.
- **The model is baked into the image.** CI trains (`dvc repro`), gates against the previous commit's metrics, and the *same* artifact is
  baked into `green-taxi-api`; image tag = commit SHA = code + data + model, rollback = deploy the previous SHA. The production API has no MLflow
  dependency (`mlflow` lives in the `train` dependency group), which also took the image from 1.93 GB to ~0.7 GB.
- **No Prometheus/Grafana in production.** They would be always-on compute for a rarely used demo; the homelab already has a monitoring stack.
  The API still exposes `/metrics` on the internal network for it, and the UI's *Model health* page is fed by the drift job.
- **Drift runs on a timer, not as a daemon:** `green-taxi-drift.timer` (every 6 h) starts a throwaway `green-taxi-monitor` container that reads
  the request log (capped at 20 000 lines) and writes the Evidently report and summary to the shared data directory.
- **Delivery:** CD publishes `green-taxi-{api,web,monitor,gateway}` for amd64 with SBOM and signed provenance for green `main`; the server pulls
  by SHA via `infra/server/deploy.sh`, which verifies the release once (smoke test through the proxy) and then puts it to sleep.

## Measured (local Docker, same compose files)
| | |
|---|---|
| Cold request (everything stopped) | 3.2 s end to end |
| Warm request | 6-9 ms |
| Idle footprint (gateway only) | ~80 MB RAM, no CPU |
| Awake footprint | api ~125 MB, web ~8 MB |

## Consequences
- The first visitor after 15 idle minutes waits ~3-5 s. Longer idle windows trade RAM for fewer cold starts (`SABLIER_SESSION_DURATION`).
- Production serves the packaged model, not the MLflow registry; the registry/promotion gate remains the local and CI workflow
  (`make promote`), and CI's regression gate protects what ships.
- Drift status updates at most every 6 h and only with >= 500 logged requests; the UI says "collecting data" otherwise.
