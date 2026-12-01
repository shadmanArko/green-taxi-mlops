# Architecture

## Components and contracts

Components agree only on small contracts, never on each other's code:

| Contract | Defined in | Between |
|---|---|---|
| Raw data schema (required columns/types) | `ingest.py` | TLC files and the pipeline |
| Feature schema `TripFeatures` / `RouteRequest` (zones, distance, optional hour and weekday, schema version 2) | `schemas.py` ([ADR-0002](adr/0002-single-package-contract-coupling.md), [ADR-0012](adr/0012-time-of-day-as-an-input.md)) | UI, API, drift job, traffic replay |
| Route table `route_distances.json` | `routes.py` | training and serving (built from the train split only) |
| Model artifact `model.joblib` | `models.py` pipelines over dict records | training and API (no train/serve skew: same preprocessing code) |
| Registry aliases `champion` / `previous` | `promote.py` ([ADR-0004](adr/0004-gated-promotion-with-registry-aliases.md)) | local/CI promotion and the optional registry-serving mode |
| Proxy allow-list | `services/web/nginx.conf` ([ADR-0007](adr/0007-static-frontend-behind-allow-listing-proxy.md)) | the internet and the API |

## Request path

```mermaid
sequenceDiagram
    participant V as Visitor
    participant F as Tailscale Funnel
    participant G as Caddy + Sablier
    participant W as nginx (web)
    participant A as FastAPI (api)
    V->>F: HTTPS
    F->>G: 127.0.0.1:8095
    alt containers asleep
        G->>G: Sablier starts web + api (3-6 s)
    end
    G->>W: GET / , zones.json , /api/*
    W->>A: GET /distance  (allow-listed)
    A-->>W: route distance + source
    W->>A: POST /predict/route (rate limited)
    A-->>W: minutes, distance, model version
    A->>A: append to request log
```

## Training and release

```mermaid
flowchart TD
    C[commit to main] --> CI[CI: hooks, mypy, tests]
    CI --> RT[retrain.yml: dvc repro<br/>ingest, train, reference, route_eval]
    RT --> GATE{regression gate<br/>vs previous commit}
    GATE -- fail --> X[stop: nothing published]
    GATE -- pass --> IMG[build + smoke-test + scan images]
    IMG --> CD[CD: publish api, web, monitor, gateway<br/>to GHCR, SBOM + provenance]
    CD --> DEP[infra/server/deploy.sh on the home lab<br/>pull by SHA, verify once, sleep]
```

The same `dvc repro` runs locally. Experiments are logged to MLflow on every run (CI uploads the SQLite store as an artifact).
Locally, `make promote` adds the champion/challenger gate on top (candidate must beat the champion by 0.5% RMSE with no distance
slice more than 5% worse).

## Monitoring

- **Operational:** the API exposes Prometheus metrics (request rate, latency histograms, errors, prediction histogram, serving model,
  drift gauges) on its internal port. Locally a provisioned Grafana dashboard visualises them; in production they are not scraped to avoid
  always-on compute (the home lab has its own monitoring stack that can).
- **Model:** the API appends every served request to a JSONL log; the drift job (Evidently) compares it with the training reference every 6 hours
  and writes an HTML report plus a JSON summary that the UI's *Model health* page shows.

## Link previews and the engineering showcase

Crawlers (Discord, Slack, WhatsApp, Twitter/X, Facebook, Telegram, LinkedIn...) are answered by the gateway from static files with Open Graph tags
and a 1200x630 card, so sharing a link never wakes the stack ([ADR-0011](adr/0011-link-previews-and-engineering-showcase.md)). The public
`/engineering.html` page renders the requirement register, departments and the clickable HLD to LLD from two JSON files; one of them is generated
from `docs/requirements.yaml`, and tests check the page against the repository.

## Failure behaviour

| Failure | Behaviour |
|---|---|
| Invalid input | 422 at the API, rejected and not logged; the UI validates first |
| Prediction error | generic 500, details only in server logs; counted in `taxi_prediction_errors_total` |
| Request-log write fails | counted, prediction still returned |
| Registry unreachable (registry mode) | keeps the current model; falls back to the packaged artifact at start |
| Route with no history | map-based distance, flagged as "estimated" with a larger typical error |
| Drift job fails or has too little data | status `insufficient_data`; never reports "no drift" without evidence |
| Everything asleep | first request waits for the gateway to wake the containers (blocking up to 90 s for API calls, a refreshing page for browsers) |

## Security model

Public surface = the nginx allow-list only (no metrics, no batch, no docs). Containers: non-root, read-only filesystem, no capabilities,
resource limits, loopback-only ports. The Docker socket is reachable only through a proxy that permits list/inspect/start/stop. TLS ends at
Tailscale Funnel; no inbound ports. Supply chain: pinned base images (tag + digest), SHA-pinned actions, locked dependencies, secret scan on
the full history, image vulnerability scan, signed provenance. Limitation: the rate limit is one shared bucket ([deployment](deployment.md)).
