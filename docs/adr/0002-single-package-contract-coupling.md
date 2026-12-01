# ADR-0002: Single Python package, contract-based coupling

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
The assignment is small (one model). The lakehouse project used a multi-member uv workspace, which is overhead here.

## Decision
One root package `greentaxi` (`src/` layout) shared by training and serving so preprocessing is identical (no train/serve skew).
Services (`services/api`, `services/web`) talk only through a versioned feature schema and the MLflow registry alias `champion`.

## Consequences
Simple dependency management; the API image installs the same package. If components diverge later, split into a workspace.
