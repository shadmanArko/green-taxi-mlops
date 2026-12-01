# ADR-0012: Time of day (hour and weekday) as a model input

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The first model ignored when a trip starts, although trips of the same length take longer in the day than at night. The slice analysis in the
model card showed it: +1.6 and +1.8 minutes of bias at night and in the evening, -0.4 to -0.8 in the day.

## Measured before building (same held-out week, route distances as served, LightGBM)
| Features | RMSE | MAE |
|---|---|---|
| zones + distance | 5.32 | 3.57 |
| + hour | 5.10 | 3.37 |
| + hour + weekday | 5.00 | 3.26 |
| + hour + weekday + rush-hour flag | 5.01 | 3.26 |

The rush-hour flag adds nothing a tree cannot learn from hour and weekday, so it was left out.

## Decision
- Two numeric features, `hour` (0-23) and `weekday` (0 = Monday), derived from the pickup timestamp in training and supplied by the caller in serving.
  The TLC timestamps are New York local time, so the API reads "now" in `America/New_York`.
- **API:** `hour` and `weekday` are optional on `/predict/route` (and the internal endpoints), both or neither (otherwise 422); missing means now in New York.
  The response echoes `hour`, `weekday` and `time_source` (`now` or `given`); the schema version is 2 (backwards compatible).
  The request log stores the time actually used, so monitoring sees what the model saw.
- **UI:** a *Leave* control: **Now** (default) or a chosen day and hour with quick picks (morning rush, Friday evening, late night, quiet midday).
- **Drift:** hour and weekday are scored and shown but do not count towards the dataset-drift verdict: visitors choose them, so a different mix of hours is
  a different audience, not a different environment. Rows logged before this change get their time derived from the request timestamp.
- **Evidence for not counting them:** replaying the held-out week against the 3.5-week training reference already gives weekday a PSI of 0.36 (a
  different mix of days, nothing wrong), while the real drift columns stay quiet (0.01 to 0.06). A shifted airport-bound batch is still detected.
- **Release:** retrained and promoted through the same gate (5.88% better RMSE, no slice worse); the regression gate in CI compares with the previous commit.

## Consequences
- RMSE 5.32 to 5.00 and MAE 3.57 to 3.26; with a typed real distance RMSE 4.27 (was 4.65). Night and evening bias is gone.
- The model learned weekly rhythm from about 3.5 weeks; holidays, events and weather remain unknown (model card).
- Traffic replay (`make traffic`) now sends the real pickup hour and weekday of each replayed trip.
