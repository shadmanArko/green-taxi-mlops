# ADR-0007: Static front end behind an allow-listing nginx proxy

- **Status:** Accepted
- **Date:** 2026-12-01

## Decision
Plain HTML/CSS/JS (no build step, no framework) served by unprivileged nginx, which also proxies **only** these API routes:
`POST /api/predict`, `/api/ready`, `/api/model`, `/api/monitoring/drift`, `/api/monitoring/drift/report`. `/api/metrics`,
`/api/predict/batch` and the API docs are not reachable from the public side; everything else under `/api/` is 404.
Prediction is rate limited (5 r/s, burst 10). The page runs under a strict CSP (no inline script or style, `textContent` only,
enforced by tests). The Evidently report is a self-contained page with inline code, so its response carries its own
sandbox CSP (`sandbox allow-scripts`, opaque origin, no network); the iframe must not add a second sandbox attribute.
Zone names come from the TLC zone lookup (`tools/build_zones.py` -> `zones.json`, 263 selectable zones).

## Lessons recorded
- nginx `limit_req` zones are shared per client IP across locations: a low `burst` on one route 429s it once the page has
  fired its other requests. All general routes use `burst=40`.
- Host port 8080 was already used on the dev machine; the stack publishes the UI on `${WEB_PORT:-8088}`.

## Consequences
No Node toolchain to maintain or scan; the UI can be replaced without touching the API contract.
