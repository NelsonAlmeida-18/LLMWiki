.PHONY: setup install dev lint format type-check test test-unit test-functional test-cov pre-commit pre-commit-all clean help

VENV := .venv
UV := uv
PYTHON := $(VENV)/bin/python
PRE_COMMIT := $(VENV)/bin/pre-commit

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

setup: $(VENV) install dev pre-commit ## Full project setup (venv + deps + pre-commit hooks)
	@echo "\n✅ Project ready. Activate with: source $(VENV)/bin/activate"

$(VENV):
	$(UV) venv

install: $(VENV) ## Install project dependencies
	$(UV) pip install -e .

dev: $(VENV) ## Install project with dev dependencies
	$(UV) pip install -e ".[dev]"

pre-commit: $(VENV) ## Install pre-commit git hooks
	$(PRE_COMMIT) install
	$(PRE_COMMIT) install --hook-type commit-msg

pre-commit-all: $(VENV) ## Run all pre-commit hooks on all files
	$(PRE_COMMIT) run --all-files

lint: $(VENV) ## Run ruff linter
	$(VENV)/bin/ruff check src/ tests/

format: $(VENV) ## Run ruff formatter
	$(VENV)/bin/ruff format src/ tests/

format-check: $(VENV) ## Check formatting without modifying files
	$(VENV)/bin/ruff format --check src/ tests/

type-check: $(VENV) ## Run mypy type checker
	$(VENV)/bin/mypy

test: $(VENV) ## Run all tests
	$(PYTHON) -m pytest tests/ -v

test-unit: $(VENV) ## Run unit tests only
	$(PYTHON) -m pytest tests/ -v --ignore=tests/test_functional_kb.py

test-functional: $(VENV) ## Run functional tests only
	$(PYTHON) -m pytest tests/test_functional_kb.py -v

test-cov: $(VENV) ## Run tests with coverage
	$(PYTHON) -m pytest tests/ -v --cov=llmwiki --cov-report=term-missing

check: lint format-check type-check test ## Run all checks (lint + format + types + tests)

clean: ## Remove build artifacts and caches
	rm -rf $(VENV) dist/ build/ *.egg-info .pytest_cache .mypy_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
