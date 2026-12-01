# Model card: Green Taxi trip duration

Numbers come from `reports/train_metrics.json`, `reports/route_eval.json` and `reports/model_card_stats.json`
(regenerate with `make train && uv run python tools/model_card_stats.py`).

## Summary

| | |
|---|---|
| Task | Regression: trip duration in minutes |
| Model | LightGBM (300 trees, 63 leaves) in a scikit-learn pipeline: one-hot zone ids + numeric distance |
| Inputs | pickup zone id, dropoff zone id, trip distance (derived from the zones, or user-supplied) |
| Output | duration in minutes (the API also reports the distance used and where it came from) |
| Training data | NYC TLC Green Taxi trip records, January 2024 (about 52 000 trips after cleaning) |
| Evaluation | the last 20% of the month by pickup time (25-31 January, 10 478 trips), never seen in training |
| Owner | repository owner; version = git commit SHA = image tag |

## Intended use

Give a rough duration for a Green Taxi trip between two NYC taxi zones, for a demo, planning or as a baseline. The distance is
filled in from past trips on that route, so the estimate is available at pickup time.

**Not for:** safety-critical or contractual promises (arrival guarantees, fares, driver pay), other vehicle types
(yellow taxis, ride-hailing), other cities, or travel at specific times (the model has no time-of-day, weather or traffic input).

## Data and cleaning

- Source: TLC Green Taxi parquet for 2024-01, verified on ingest (required columns and types, SHA-256 manifest).
- Duration = dropoff minus pickup. Trips outside 1-60 minutes or 0.1-100 miles are dropped as likely errors or outliers.
- Zone ids are categories, not numbers. Distance in the training data is the taximeter reading; see below for what the model sees.
- One month only: no seasonality, holidays or events.

## How the distance is derived (and why it matters)

Users pick zones, not miles. The system uses the median metered distance of past trips on the exact (pickup, dropoff) pair when at
least 5 exist (912 routes), otherwise a straight-line distance between zone centres times a learned circuity factor (1.26).
The model is trained on **out-of-fold** route distances, so it learns from the same noisy input it will receive
([ADR-0009](adr/0009-train-on-route-distances.md)).

## Performance (held-out, with route distances as served)

| Model | RMSE | MAE | R2 |
|---|---|---|---|
| Mean baseline | 8.88 | 6.46 | 0.00 |
| Linear regression | 5.59 | 3.81 | 0.60 |
| **LightGBM** | **5.32** | **3.57** | **0.64** |

Mean trip: 13.8 min. **57%** of predictions are within 3 minutes and **79%** within 5 minutes. With a user-supplied real metered
distance: RMSE 4.65, MAE 3.21, R2 0.73.

### Where it is better and worse

| Slice | Trips | RMSE | MAE | Bias (pred - actual) |
|---|---|---|---|---|
| Route with history ("observed") | 9 063 | 4.61 | 3.17 | +0.02 |
| Route without history ("estimated") | 1 415 | **8.54** | **6.16** | -1.25 |
| Short (<1 mi) | 1 384 | 4.83 | 2.88 | +0.13 |
| Medium (1-3 mi) | 6 500 | 4.70 | 3.14 | -0.15 |
| Long (>=3 mi) | 2 594 | **6.82** | **5.04** | -0.32 |
| Pickup in Manhattan | 6 442 | 4.54 | 3.17 | -0.04 |
| Pickup in Queens | 2 494 | 5.96 | 3.92 | -0.04 |
| Pickup in Brooklyn | 1 404 | 6.61 | 4.49 | -0.69 |
| Pickup in the Bronx | 130 | **9.56** | **6.54** | -1.86 |
| Night (0-5 h) | 578 | 6.39 | 4.57 | +1.60 |
| Evening (20-23 h) | 1 510 | 4.87 | 3.53 | +1.75 |
| Midday and peaks (6-19 h) | 8 390 | 5.1-5.6 | 3.4-3.8 | -0.4 to -0.8 |

(The 86% of trips on routes with history carry the headline numbers; the UI shows a typical error matched to the distance source:
about 3.2 min for known routes, 6.2 min for map-estimated ones.)

## Limitations and risks

- **Coverage:** Green taxis mostly serve the outer boroughs and Manhattan north of 96th Street. Routes elsewhere (e.g. Midtown) have little
  or no history, get a map-based distance and are roughly twice as inaccurate.
- **No time or traffic features:** the model is systematically **biased by time of day**: it over-predicts at night and in the evening (about +1.6 and
  +1.7 min) and under-predicts during the day (-0.4 to -0.8 min), because it predicts one average for all hours. Rush-hour trips are not distinguished.
- **Long and unusual trips** (>= 3 miles, Bronx pickups, very few examples) are least reliable.
- **Single month of 2024**, and the test month is the same month as training (later weeks): it says nothing about other seasons.
- **Zone-level only:** no street-level information; two trips in the same pair can differ a lot.
- **Fairness:** the model predicts a duration, not a decision about people. Errors differ by borough (Bronx worst), which matters if the output
  were used to compare service levels between neighbourhoods. It was not designed for that.
- **Known deployment limits:** production serves the packaged model; drift needs 500 logged requests and refreshes every 6 hours.

## Monitoring and retraining

- **Drift:** Evidently compares the last served requests with the January training inputs (PSI 0.2 for distance and prediction,
  Jensen-Shannon 0.15 for zones; dataset drift when half the columns drift) every 6 hours. A deliberate airport-bound batch is detected;
  normal traffic is not ([ADR-0006](adr/0006-drift-monitoring-design.md)).
- **Quality:** true durations are not available at serving time, so live RMSE is not measured. Retraining is manual or monthly in CI; a
  new model reaches production only if it passes the regression gate and a human deploys the resulting image.
- **Rollback:** deploy the previous image SHA ([deployment](deployment.md)).

## Ethical and privacy notes

Training data are public trip records without passenger identifiers. The API logs only zone ids, distance, prediction and model version
(no IP addresses or user data) in a capped file on the server, used solely for drift monitoring.
