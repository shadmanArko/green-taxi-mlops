# ADR-0003: Model scope, data span and front-end stack

- **Status:** Accepted
- **Date:** 2026-12-01

## Decision
- Models: mean baseline, linear regression (required by the brief), LightGBM. No Databricks.
- Data: train on Green Taxi 2024-01; replay 2024-02 and 2024-03 as the drift and retraining story.
- Front end: static HTML/JS served by nginx, which also reverse-proxies the API.

## Consequences
Small, cheap to host on the home lab, and mirrors the lakehouse project's web service.
