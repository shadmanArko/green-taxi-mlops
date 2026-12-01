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
