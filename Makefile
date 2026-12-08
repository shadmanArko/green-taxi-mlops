# Developer entry points: CI and humans run exactly the same commands.
.DEFAULT_GOAL := help
SHELL := /bin/bash

.PHONY: help setup hooks lint format typecheck test check
help: ## List available targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

setup: ## Install dependencies and git hooks
	uv sync --locked
	$(MAKE) hooks

hooks: ## Install pre-commit, commit-msg and pre-push hooks
	uv run pre-commit install

lint: ## Run every pre-commit hook on the whole repo
	uv run pre-commit run --all-files

format: ## Auto-format and auto-fix Python
	uv run ruff format .
	uv run ruff check --fix .

typecheck: ## Strict type check
	uv run mypy

test: ## Tests with coverage gate
	uv run pytest

check: lint typecheck test ## Everything CI runs

.PHONY: train promote rollback mlflow-ui
train: ## Reproduce the DVC pipeline (ingest -> train)
	uv run dvc repro

promote: ## Gate the latest trained model into @champion
	uv run python -m greentaxi.promote promote

rollback: ## Point @champion back at @previous
	uv run python -m greentaxi.promote rollback

mlflow-ui: ## Open the local MLflow UI on :5000
	uv run mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5000

.PHONY: api up down smoke
api: ## Run the API locally with reload (needs a trained model)
	uv run uvicorn greentaxi.api:app_from_env --factory --reload --port 8000

up: ## Build and start the containerised API
	docker compose -f infra/compose/compose.yaml up --build -d

down: ## Stop the containerised API
	docker compose -f infra/compose/compose.yaml down

smoke: ## Send a sample prediction to the running API
	curl -fsS -X POST localhost:8000/predict -H 'Content-Type: application/json' \
	  -d '{"PULocationID": 43, "DOLocationID": 237, "trip_distance": 2.4}'

.PHONY: traffic traffic-shifted drift
# Public site: make traffic TRAFFIC_URL=https://<host>/api TRAFFIC_RATE=4 (stays under its rate limit)
TRAFFIC_URL ?= http://127.0.0.1:8000
TRAFFIC_RATE ?= 0
traffic: ## Replay 800 realistic trips against the API
	uv run python -m greentaxi.traffic --kind baseline -n 800 --url $(TRAFFIC_URL) --rate $(TRAFFIC_RATE)

traffic-shifted: ## Replay 800 long airport trips (deliberate drift)
	uv run python -m greentaxi.traffic --kind shifted -n 800 --url $(TRAFFIC_URL) --rate $(TRAFFIC_RATE)

drift: ## Run the Evidently drift job once (local paths)
	uv run python -m greentaxi.drift run
