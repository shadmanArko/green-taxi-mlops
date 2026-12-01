# Model card: Green Taxi trip duration

Numbers come from `reports/train_metrics.json`, `reports/route_eval.json` and `reports/model_card_stats.json`
(regenerate with `make train && uv run python tools/model_card_stats.py`).

## Summary

| | |
|---|---|
| Task | Regression: trip duration in minutes |
| Model | LightGBM (300 trees, 63 leaves) in a scikit-learn pipeline: one-hot zone ids + numeric distance, pickup hour and weekday |
| Inputs | pickup zone, dropoff zone, pickup time (hour 0-23 and weekday, New York time, default now), distance (derived from the zones, or user-supplied) |
| Output | duration in minutes (the API also reports the distance and the time used) |
| Training data | NYC TLC Green Taxi trip records, January 2024 (about 52 000 trips after cleaning) |
| Evaluation | the last 20% of the month by pickup time (25-31 January, 10 478 trips), never seen in training |
| Owner | repository owner; version = git commit SHA = image tag |

## Intended use

Give a rough duration for a Green Taxi trip between two NYC zones at a chosen time of the week, for a demo, planning or as a baseline.
The distance is filled in from past trips on that route and the time defaults to now, so the estimate is available at pickup time.

**Not for:** safety-critical or contractual promises (arrival guarantees, fares, driver pay), other vehicle types
(yellow taxis, ride-hailing), other cities, or anything that depends on live traffic, weather or events (the model has none of them).

## Data and cleaning

- Source: TLC Green Taxi parquet for 2024-01, verified on ingest (required columns and types, SHA-256 manifest).
- Duration = dropoff minus pickup. Trips outside 1-60 minutes or 0.1-100 miles are dropped as likely errors or outliers.
- Zone ids are categories, not numbers. Pickup hour and weekday come from the pickup timestamp, which the TLC records in New York local time.
- One month only: no seasonality or holidays.

## How the distance is derived (and why it matters)

Users pick zones, not miles. The system uses the median metered distance of past trips on the exact (pickup, dropoff) pair when at
least 5 exist (912 routes), otherwise a straight-line distance between zone centres times a learned circuity factor (1.26).
The model is trained on **out-of-fold** route distances, so it learns from the same noisy input it will receive
([ADR-0009](adr/0009-train-on-route-distances.md)).

## Why time of day is an input

Trips of the same length take noticeably different times through the day (1 to 3 mile trips average about 9.4 minutes late at night and
about 12.7 minutes mid-afternoon). Adding hour and weekday lowered RMSE from 5.32 to 5.00 and removed the night and evening bias
([ADR-0012](adr/0012-time-of-day-as-an-input.md)).

## Performance (held-out, with route distances as served)

| Model | RMSE | MAE | R2 |
|---|---|---|---|
| Mean baseline | 8.88 | 6.46 | 0.00 |
| Linear regression | 5.57 | 3.78 | 0.61 |
| **LightGBM** | **5.00** | **3.26** | **0.68** |

Mean trip: 13.8 min. **62%** of predictions are within 3 minutes and **82%** within 5 minutes. With a user-supplied real metered
distance: RMSE 4.27, MAE 2.84, R2 0.77. Before time of day was added the served model had RMSE 5.32 and MAE 3.57.

### Where it is better and worse

| Slice | Trips | RMSE | MAE | Bias (pred - actual) |
|---|---|---|---|---|
| Route with history ("observed") | 9 063 | 4.32 | 2.88 | -0.22 |
| Route without history ("estimated") | 1 415 | **8.11** | **5.72** | -1.69 |
| Short (<1 mi) | 1 384 | 4.77 | 2.75 | +0.04 |
| Medium (1-3 mi) | 6 500 | 4.46 | 2.89 | -0.38 |
| Long (>=3 mi) | 2 594 | **6.25** | **4.47** | -0.75 |
| Pickup in Manhattan | 6 442 | 4.14 | 2.82 | -0.30 |
| Pickup in Queens | 2 494 | 5.74 | 3.71 | -0.24 |
| Pickup in Brooklyn | 1 404 | 6.37 | 4.22 | -1.11 |
| Pickup in the Bronx | 130 | **9.11** | **5.88** | -1.96 |
| Night (0-5 h) | 578 | 5.93 | 3.87 | -0.35 |
| Evening (20-23 h) | 1 510 | 4.43 | 2.82 | -0.25 |
| Day and peaks (6-19 h) | 8 390 | 4.8-5.3 | 3.2-3.4 | -0.3 to -0.8 |

(The 86% of trips on routes with history carry the headline numbers; the UI shows a typical error matched to the distance source:
about 2.9 min for known routes, 5.7 min for map-estimated ones and 2.8 min when the real metered distance is entered.)

## Limitations and risks

- **Coverage:** Green taxis mostly serve the outer boroughs and Manhattan north of 96th Street. Routes elsewhere (e.g. Midtown) have little
  or no history, get a map-based distance and are almost twice as inaccurate.
- **Time is only hour and weekday:** learned from about 3.5 weeks, so it captures typical weekday and weekend rhythms, not holidays, events,
  weather, or how traffic differs from week to week. The model is still slightly biased towards short predictions (about -0.4 min in the day).
- **No live traffic:** two trips on the same route, hour and weekday can differ by many minutes.
- **Long and unusual trips** (>= 3 miles, Bronx pickups, very few examples) are least reliable.
- **Single month of 2024**, and the test month is the same month as training (later weeks): it says nothing about other seasons.
- **Zone-level only:** no street-level information.
- **Fairness:** the model predicts a duration, not a decision about people. Errors differ by borough (Bronx worst), which matters if the output
  were used to compare service levels between neighbourhoods. It was not designed for that.
- **Known deployment limits:** production serves the packaged model; drift needs 500 logged requests and refreshes every 6 hours.

## Monitoring and retraining

- **Drift:** Evidently compares the last served requests with the January training inputs (PSI 0.2 for distance and prediction,
  Jensen-Shannon 0.15 for zones; dataset drift when half of those columns drift) every 6 hours. Pickup hour and weekday are scored and shown but
  not counted, because visitors choose them. A deliberate airport-bound batch is detected; normal traffic is not
  ([ADR-0006](adr/0006-drift-monitoring-design.md)).
- **Quality:** true durations are not available at serving time, so live RMSE is not measured. Retraining is manual or monthly in CI; a
  new model reaches production only if it passes the regression gate and a human deploys the resulting image.
- **Rollback:** deploy the previous image SHA ([deployment](deployment.md)).

## Ethical and privacy notes

Training data are public trip records without passenger identifiers. The API logs only zone ids, distance, pickup hour and weekday,
prediction and model version (no IP addresses or user data) in a capped file on the server, used solely for drift monitoring.
