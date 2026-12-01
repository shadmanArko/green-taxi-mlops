# Walkthrough: a 10-minute tour

A script for showing the project end to end, from the public site to the pipeline behind it. Every step names what to point at.

## 1. The product (2 min) - <https://homelab.tailc055f3.ts.net:10000>

1. Open the link. If nothing was used for 15 minutes you see the self-refreshing "waking up" page for a few seconds: that is **scale-to-zero**.
2. **Predict:** the form opens with East Harlem North to Upper East Side North. Note the distance box: *filled in for you*, "typical road distance from 942 past trips".
   Click **To LaGuardia**: 6.7 mi from 145 trips, about 14 min on a typical weekday, with the typical error (+/- 2.9 min) shown.
   Open **Leave: Pick day and time** and try *Friday evening* (about 18 min) then *Late night* (about 13 min): the same route, a different time of the week.
3. Pick **Midtown Center** as pickup: the note changes to "estimated from the position of the two zones" and the typical error grows to about 6 minutes (5.7).
   *Why:* Green taxis rarely serve Midtown, so there is no route history ([model card](model-card.md)).
4. Tick **I know the metered distance** to override the derived value.

## 1b. The engineering story (2 min) - <https://homelab.tailc055f3.ts.net:10000/engineering.html>

Open **How it was built**. Scroll through: the requirement analysis (filter by department, each requirement links to its code and evidence), the ten
departments (open a card for what was done and with which tools), then the **architecture**: click *Prediction API* (or any box) to drop from the
high-level design into its low-level design: step flow, interfaces, key numbers, failure behaviour, tests and code on GitHub. Paste the link into
Discord to show the preview card that appears without waking the app.

## 2. Model health (1 min)

Open the **Model health** tab: serving model, drift status, drift per feature with thresholds, and the embedded Evidently report.
It says "collecting data" until 500 requests are logged; to see drift, replay traffic locally (step 5).

## 3. The pipeline (2 min)

```bash
uv sync && make train                 # ingest -> train -> reference -> route evaluation (DVC)
cat reports/train_metrics.json        # baseline 8.88, linear 5.57, LightGBM 5.00 RMSE
make promote                          # champion/challenger gate; a worse model is refused
uv run mlflow ui --backend-store-uri sqlite:///mlflow.db   # every run: params, metrics, data hash, model
```

Point out: temporal split, out-of-fold route features ([ADR-0009](adr/0009-train-on-route-distances.md)), the promotion gate
([ADR-0004](adr/0004-gated-promotion-with-registry-aliases.md)).

## 4. CI/CD (2 min) - GitHub Actions tab of the repository

- **CI:** hooks (Ruff, hadolint, actionlint, gitleaks), `mypy --strict`, tests with a coverage floor, a from-scratch **retrain with a regression gate**,
  image build for linux/amd64, a smoke test of the images together, a vulnerability scan.
- **CD:** four signed images (api, web, monitor, gateway) published by commit SHA. Open a run summary: it prints the deploy command.
- Deploy on the home lab: `IMAGE_TAG=<sha> infra/server/deploy.sh` pulls, verifies with a real prediction, puts the stack to sleep.
  Rollback is the same command with the previous SHA.

## 5. Monitoring and drift (2 min)

```bash
make up                  # API, web (:8088), drift job, Prometheus (:9090), Grafana (:3000)
make traffic             # 800 realistic requests -> drift job -> "Stable"
make traffic-shifted     # 800 airport-bound trips -> "Drift detected" (distance, prediction, dropoff zone)
```

Show the Grafana dashboard (request rate, p50/p95 latency, errors, mean prediction, drift scores) and the Evidently report;
explain the threshold choices in [ADR-0006](adr/0006-drift-monitoring-design.md).

## 6. Wrap-up (1 min)

- Requirements register with evidence: [requirements.yaml](requirements.yaml).
- Honest limits: [model card](model-card.md) (Midtown, time of day, Bronx), shared rate-limit bucket and baked-in model ([deployment](deployment.md)).
- Not done: drift-triggered retraining (the bonus); a live quality metric (true durations are unknown at serving time).
