# Green Taxi Trip Time

[![CI](https://github.com/shadmanArko/green-taxi-mlops/actions/workflows/ci.yml/badge.svg)](https://github.com/shadmanArko/green-taxi-mlops/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![uv](https://img.shields.io/badge/deps-uv-purple)

An end-to-end **MLOps** system that estimates how long an NYC Green Taxi trip takes from the pickup and dropoff
zones: versioned data, tracked experiments, a gated model registry, an API, drift monitoring, automated CI/CD and a
scale-to-zero deployment on a home lab.

**Try it: <https://homelab.tailc055f3.ts.net:10000>** (the first visit after a quiet period wakes the app: a few seconds).
**How it was built: <https://homelab.tailc055f3.ts.net:10000/engineering.html>**: requirements, departments, technology and a clickable high-level to low-level design, linked to this code.

It started from the neuefische MLOps template (a taxi notebook plus an Iris reference solution, kept in
[`01-train-ml-model.ipynb`](01-train-ml-model.ipynb) and [`solution/`](solution/)) and was built the way a production team would:
requirements first, [ADRs](docs/adr/README.md), tests, a real pipeline, and a public deployment.

## What it does

Pick two zones and when you leave (now by default); the API works out the typical road distance for that route from past trips and predicts the duration at that time of the week.

| Pickup to dropoff | Distance (derived) | Estimate |
|---|---|---|
| East Harlem North to Upper East Side North | 2.0 mi (942 past trips) | 14 min (Friday 17:00) · 9 min (Saturday 01:00) |
| East Harlem North to LaGuardia Airport | 6.7 mi (145 past trips) | 18 min (Friday 17:00) · 13 min (Saturday 01:00) |

Entering a known metered distance is optional and slightly more accurate. See the [model card](docs/model-card.md) for honest
accuracy numbers and limits (for example: Green taxis rarely serve Midtown, so those routes are map-based guesses; the model knows hour and weekday but not traffic, weather or holidays).

## Architecture

```mermaid
flowchart LR
    TLC[(NYC TLC<br/>Green Taxi parquet)] --> ING[ingest + verify<br/>checksum manifest]
    ING --> DVC[(DVC pipeline)]
    DVC --> TR[train: baseline, linear,<br/>LightGBM, temporal split]
    TR --> ML[(MLflow runs<br/>+ registry)]
    TR --> ART[model.joblib +<br/>route_distances.json]
    ART --> IMG[container image<br/>tag = commit SHA]
    IMG --> GW{Caddy + Sablier<br/>scale-to-zero}
    GW --> WEB[web UI + nginx<br/>allow-list proxy]
    WEB --> API[FastAPI<br/>/predict/route]
    API --> LOG[request log]
    LOG --> DR[Evidently drift job<br/>every 6 h]
    DR --> API
    FUN((Tailscale Funnel)) --> GW
    U((visitors)) --> FUN
```

Pasting either link into Discord, Slack or WhatsApp shows a preview card (the hero/prediction page, or the architecture) without waking the app ([ADR-0011](docs/adr/0011-link-previews-and-engineering-showcase.md)).

More: [architecture](docs/architecture.md) | [deployment runbook](docs/deployment.md) | [walkthrough](docs/walkthrough.md).

## Results (held-out last 20% of January 2024, split by time)

| Model | RMSE (min) | MAE (min) | R2 |
|---|---|---|---|
| Mean baseline | 8.88 | 6.46 | 0.00 |
| Linear regression | 5.57 | 3.78 | 0.61 |
| **LightGBM (served)** | **5.00** | **3.26** | **0.68** |

Scored with the route distances users actually get. With a real metered distance the same model reaches RMSE 4.27 / MAE 2.84. Adding the pickup
hour and weekday took RMSE from 5.32 to 5.00 ([ADR-0012](docs/adr/0012-time-of-day-as-an-input.md)).
How the numbers moved as the design changed is recorded in [ADR-0008](docs/adr/0008-distance-derived-from-zones.md) and
[ADR-0009](docs/adr/0009-train-on-route-distances.md).

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) 0.13+, Docker (for the stack).

```bash
uv sync                      # Python 3.13, locked dependencies
make train                   # dvc repro: ingest -> train -> reference -> route evaluation
make promote                 # gate the new model into the MLflow @champion alias
make check                   # hooks, mypy --strict, tests with an 85% coverage floor
make up                      # API + web + drift + Prometheus + Grafana (all on 127.0.0.1)
make traffic                 # replay realistic requests; `make traffic-shifted` simulates drift
```

| Service (local) | URL |
|---|---|
| Web UI | <http://127.0.0.1:8088> |
| API docs | <http://127.0.0.1:8000/docs> |
| Prometheus / Grafana | <http://127.0.0.1:9090> / <http://127.0.0.1:3000> (password in `secrets/grafana_admin_password`) |

```bash
# zones only: distance is derived, the time defaults to now in New York
curl -s -X POST http://127.0.0.1:8000/predict/route -H 'Content-Type: application/json' \
  -d '{"PULocationID": 74, "DOLocationID": 236}'

# a chosen time (weekday 0 = Monday; give hour and weekday together) and, optionally, a known metered distance
curl -s -X POST http://127.0.0.1:8000/predict/route -H 'Content-Type: application/json' \
  -d '{"PULocationID": 74, "DOLocationID": 138, "hour": 17, "weekday": 4, "trip_distance": 7.1}'
```

## Repository layout

```text
src/greentaxi/      ingest, preprocess, routes (distance table), models, train, promote, api, drift, traffic
services/api/       Dockerfile: `api` (serving) and `monitor` (drift job) targets
services/web/       static UI, engineering showcase, nginx allow-list proxy (strict CSP, rate limits)
infra/compose/      local stack with Prometheus and Grafana
infra/gateway/      scale-to-zero gateway (Caddy + Sablier + socket proxy) and static link-preview cards
infra/server/       home-lab compose, deploy script, drift/prune timers (systemd user units)
monitoring/         Prometheus config, provisioned Grafana dashboard, drift reference
tools/              zone data builders, regression gate, image smoke test, GHCR clean-up, model-card stats,
                    latency check, showcase data and preview-card generators
tests/              unit, API, web, drift, routes, gateway, compose, docs, regression-gate tests
reports/            metrics from the last pipeline run (train, route evaluation, model-card slices, latency)
docs/               requirements register, ADRs, architecture, model card, deployment, walkthrough
.github/workflows/  ci.yml, retrain.yml (reusable), cd.yml, cleanup-images.yml
dvc.yaml            ingest -> train -> reference, route_eval
```

## Engineering practices

- **Requirements first:** [`docs/requirements.yaml`](docs/requirements.yaml) lists functional and non-functional requirements with
  implementation and evidence; a test checks that every referenced path exists.
- **Reproducible:** locked dependencies (`uv.lock`), DVC pipeline, deterministic training, data checksummed on ingest.
- **Honest evaluation:** temporal split, out-of-fold route features (no leakage), a promotion gate that re-scores the champion on the
  same data, slice metrics ([model card](docs/model-card.md)).
- **Quality gates:** Ruff, `mypy --strict`, pytest with coverage floor, pre-commit, Conventional Commits, gitleaks (history), hadolint, actionlint.
- **CI/CD:** CI retrains from scratch and fails if the model regresses against the previous commit; CD publishes signed amd64 images
  (SBOM + provenance) to GHCR; Grype scan on the images.
- **Secure by default:** non-root read-only containers, dropped capabilities, loopback ports, secret files, an API allow-list at the proxy,
  per-visitor rate limits that header spoofing cannot dodge ([ADR-0013](docs/adr/0013-per-visitor-rate-limiting.md)), strict CSP, no default credentials.
- **Cheap to run:** scale-to-zero; only a ~50 MB gateway stays up while idle.

## Known limits

- **Time:** the model knows hour and weekday (learned from about 3.5 weeks), not traffic, weather, events or holidays; one month of data.
- **Coverage:** Green taxis rarely serve Midtown, so routes there use a map-based distance and are about twice as inaccurate ([model card](docs/model-card.md)).
- **Monitoring:** drift needs 500 logged requests and refreshes every 6 hours on the server (every 5 minutes locally); each completed run is appended to `drift_history.jsonl` and charted under "Drift over time". To demo it on the server, replay traffic through the public site (`make traffic TRAFFIC_URL=https://<host>/api TRAFFIC_RATE=4`, then `make traffic-shifted ...`) and run `infra/server/run-drift.sh` once after each batch instead of waiting for the timer; true durations are unknown at serving time, so live accuracy is not measured.
- **Delivery:** production serves the model baked into the image (the MLflow registry gate runs locally and in CI), and drift-triggered retraining is not implemented.
- **Public rate limit:** verified for tailnet visitors; for anonymous public visitors it relies on Funnel's documented client-address header ([deployment](docs/deployment.md)).

## Mapping to the original assignment

| Deliverable | Where |
|---|---|
| Training code outside the notebook | [`src/greentaxi/train.py`](src/greentaxi/train.py), [`preprocess.py`](src/greentaxi/preprocess.py) |
| Data versioned with DVC | [`dvc.yaml`](dvc.yaml), `dvc.lock` |
| MLflow runs and artifacts | every training run; registry with `champion` / `previous` aliases ([ADR-0004](docs/adr/0004-gated-promotion-with-registry-aliases.md)) |
| Retraining in GitHub Actions | [`retrain.yml`](.github/workflows/retrain.yml), used by [`ci.yml`](.github/workflows/ci.yml) |
| Model served through an API | [`src/greentaxi/api.py`](src/greentaxi/api.py) |
| Prometheus, Grafana, Evidently | [`monitoring/`](monitoring/), [`drift.py`](src/greentaxi/drift.py), [ADR-0006](docs/adr/0006-drift-monitoring-design.md) |
| Bonus: shifted batch and drift | `make traffic-shifted`; drift-triggered retraining is **not** implemented |
| Bonus: smoke tests | `tools/smoke_images.sh`, API and web tests |

The original assignment text is in [docs/assignment.md](docs/assignment.md).

## Credits

Template and Iris reference: neuefische. Data: [NYC Taxi & Limousine Commission](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)
trip records and taxi zone files. The template content in this repository keeps its original terms; no license file is added here.
