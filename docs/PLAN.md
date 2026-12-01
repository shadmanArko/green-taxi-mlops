# Green Taxi Trip-Duration MLOps — Requirements & Delivery Plan

Status: **Historical planning document** (written before the build; delivered, with changes recorded in the ADRs). Current status of every requirement: [requirements.yaml](requirements.yaml). · Date: 2026-12-01 · Base: `neuefische/mle-mlops-project` (remote `upstream`)

Goal: turn the supplied notebook (Green Taxi, Jan 2024, `LinearRegression` on pickup zone, dropoff zone and
`trip_distance`) into a production-style system, built to the same standard as
`nyc-taxi-lakehouse-mlops`: requirements first, ADRs, tests, CI/CD, signed images, a public UI, deployed to the home lab.

> Scope note (from the assignment): `trip_distance` is the taximeter distance of a *completed* trip, not known at pickup.
> The API, UI and model card say so explicitly: this is a historical-replay estimator, not a pickup-time ETA.

## 1. Requirements

### Functional
| ID | Requirement | Evidence (planned) |
|---|---|---|
| FR-01 | Download a TLC Green month, verify schema and checksum, store via DVC | ingest test: bad schema never lands |
| FR-02 | Preprocess with documented rules (1–60 min, 0.1–100 mi, zones as categories), shared by train and serve | unit tests on rule funnel |
| FR-03 | Train from a CLI (`train.py`) with config, deterministic seed, saved artifact in `models/` | repeatable `dvc repro` |
| FR-04 | Compare baseline (mean) vs linear vs one stronger model (e.g. LightGBM); metrics RMSE, MAE, R² | metrics JSON + MLflow |
| FR-05 | Log params, metrics, tags, data hash and model to MLflow; register `green-taxi-ride-duration` with `@champion` alias | MLflow run + registry test |
| FR-06 | Promote only if better than the current champion (RMSE gate); keep previous for rollback | promotion test |
| FR-07 | `POST /predict` (validated schema, minutes + model version), `/health`, `/ready`, `/metrics`, `/docs` | API tests |
| FR-08 | Batch endpoint `POST /predict/batch` | API test |
| FR-09 | Log every prediction request (features + prediction) for monitoring | log-file test |
| FR-10 | Evidently report: reference vs current (data drift + prediction drift), generated on schedule and on demand | report test |
| FR-11 | Prometheus metrics: request count/latency/errors, prediction histogram, model version info, drift score gauge | metrics test |
| FR-12 | Grafana dashboard provisioned from files (traffic, latency p50/p95, errors, prediction distribution, drift) | dashboard JSON in repo |
| FR-13 | Front end: predict form with zone names (TLC zone lookup), map-style zone picker, model info, live monitoring page, drift report view | e2e smoke |
| FR-14 | GitHub Actions retrains on data/code change or manual dispatch, logs to MLflow, uploads artifacts | green workflow |
| FR-15 | Optional bonus: drift-triggered retrain, shifted-batch demo | demo script |

### Non-functional
| ID | Requirement |
|---|---|
| NFR-01 | Reproducible: `uv sync --locked`, Python 3.13, `dvc repro` rebuilds data → model → metrics |
| NFR-02 | Quality gates: Ruff, mypy strict, pytest with coverage floor (≥85%), pre-commit, Conventional Commits |
| NFR-03 | Security: gitleaks, image scan (Grype), SHA-pinned actions, Dependabot, non-root read-only containers, secrets never in Git, no default Grafana `admin/admin` in deployment |
| NFR-04 | API latency p95 < 100 ms single prediction on the home lab |
| NFR-05 | Loose coupling: components agree only on a contract (feature schema in `libs/contracts`, registry alias `champion`) |
| NFR-06 | Delivery: CD builds amd64 images to GHCR (SBOM + provenance) for green `main` |
| NFR-07 | Ports on `127.0.0.1`; public access via a tunnel only; admin tools (MLflow, Grafana, Prometheus) private |
| NFR-08 | Docs: architecture, ADRs, model card, deployment runbook, requirements register with CI-checked traceability |

## 2. Target architecture

```
TLC Green parquet ──> ingest+verify ──> DVC (data) ──> train (MLflow) ──> registry @champion
                                                                              │ hot reload
Browser ──> web UI (nginx) ──> FastAPI /predict ──> Prometheus ──> Grafana    ▼
                                   └─ request log ──> Evidently ──> HTML report + drift gauge
GitHub Actions: CI (lint, types, tests, image build) ─> CD (GHCR) ─> home lab pull
```

Repo layout (extends the suggested one): `libs/contracts`, `src/{ingest,preprocess,train,evaluate,promote}`,
`services/{api,web}`, `monitoring/{prometheus,grafana,evidently}`, `infra/{compose,server}`, `tests/`, `docs/{adr,...}`,
`dvc.yaml`, `Makefile`. The original `solution/` (Iris) stays untouched as reference.

## 3. Phases (each ends demoable, with its own PR)

0. **Foundation** — own GitHub repo, branch protection, uv workspace, Makefile, pre-commit, CI skeleton, ADR-0001/0002, this requirements register.
1. **Data + training** — baseline notebook run, EDA justifying cleaning rules, `src/` refactor, DVC remote, MLflow logging, model comparison.
2. **Registry + promotion** — champion alias, RMSE gate, rollback, tests.
3. **API** — FastAPI service, contract, request logging, Prometheus metrics, Dockerfile (hardened).
4. **Monitoring** — Evidently reports + drift gauge, Prometheus, provisioned Grafana, shifted-batch demo.
5. **Front end** — polished UI (predict, zone names, model info, live monitoring, drift report), accessibility and mobile check.
6. **CI/CD** — retrain workflow, image build/scan/sign, GHCR, retention clean-up.
7. **Home-lab deployment** — compose overrides, secrets as files, tunnel, runbook, smoke test, scale-to-zero optional.
8. **Docs + hand-in** — README with diagram, model card, final walkthrough.

## 4. Decisions I need from you

1. **GitHub repo**: create a new private/public repo (e.g. `shadmanArko/green-taxi-mlops`) and push? Not done yet; `origin` is intentionally absent, `upstream` points at neuefische.
2. **Home-lab access**: how do I reach the server (SSH host, Tailscale, who approves deployments)? Same operator-approval flow as the lakehouse project?
3. **Public exposure**: Tailscale Funnel again, or a different route?
4. **Stronger model**: keep scope to linear + LightGBM, or also keep a Databricks/lakehouse link? (Recommended: linear + LightGBM only, no Databricks.)
5. **Data span**: Jan 2024 only (as in notebook), or train on Jan and replay Feb–Mar as the drift/retrain story (recommended).
6. **Front-end stack**: static HTML/JS behind nginx like before (recommended), or a React/Astro app?

## 5. Risks

- Python 3.13.17 patch pin needs `uv` to fetch it; `dvc` is not installed globally (comes via `uv sync`).
- Pandas 3 copy-on-write: the notebook's `preprocess` mutates a slice; the refactor must copy explicitly.
- Evidently API changed across versions (0.7.x); pin and test the report call.
