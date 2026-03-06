.PHONY: setup setup-server setup-client server client dev test lint format clean

# ─── Setup ────────────────────────────────────────────────────────────

setup: setup-server setup-client ## Full project setup

setup-server: ## Install server dependencies in venv
	@echo "──▶  Setting up Python server..."
	python3 -m venv server/.venv && \
		. server/.venv/bin/activate && \
		pip install --upgrade pip setuptools wheel && \
		pip install -e ".[dev]"
	@echo "✓  Server ready (activate with: source server/.venv/bin/activate)"

setup-client: ## Install client dependencies
	@echo "──▶  Setting up Next.js client..."
	cd client && npm install
	@echo "✓  Client ready"

# ─── Run ──────────────────────────────────────────────────────────────

server: ## Start FastAPI server (dev mode with auto-reload)
	cd server && . .venv/bin/activate && \
		uvicorn voice_bridge.main:app --host 0.0.0.0 --port 8000 --reload --log-level info

client: ## Start Next.js dev server
	cd client && npm run dev

dev: ## Start both server and client (requires tmux or two terminals)
	@echo "Start in two terminals:"
	@echo "  Terminal 1: make server"
	@echo "  Terminal 2: make client"

# ─── Quality ──────────────────────────────────────────────────────────

test: ## Run Python tests
	cd server && . .venv/bin/activate && \
		python -m pytest tests/ -v --tb=short

test-cov: ## Run tests with coverage
	cd server && . .venv/bin/activate && \
		python -m pytest tests/ -v --tb=short --cov=voice_bridge --cov-report=term-missing

lint: ## Lint server (ruff + mypy) and client (next lint)
	cd server && . .venv/bin/activate && \
		ruff check voice_bridge/ tests/ && \
		mypy voice_bridge/ --ignore-missing-imports
	cd client && npm run lint

format: ## Auto-format Python code
	cd server && . .venv/bin/activate && \
		ruff format voice_bridge/ tests/ && \
		ruff check --fix voice_bridge/ tests/

# ─── Utilities ────────────────────────────────────────────────────────

clean: ## Remove build artifacts and caches
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf server/.venv client/node_modules client/.next

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help
