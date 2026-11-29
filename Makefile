# Cutback: common tasks. Run `make help`.
PY      := .venv/bin/python
UV_PIP  := VIRTUAL_ENV=.venv uv pip
API_ENV := PYTHONPATH=backend
PROJECTS := assets/projects

.PHONY: help setup lock api api-mock web build dev test lint sample-media music check-key save-demo clean-jobs

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

setup: ## Create .venv (Python 3.11), install backend + frontend deps, create .env.local
	uv venv --python 3.11 .venv
	$(UV_PIP) install -r requirements-dev.txt
	@test -f .env.local || (cp .env.example .env.local && echo "Created .env.local: add GEMINI_API_KEY")
	cd frontend && npm install

lock: ## Re-pin exact versions into requirements.lock.txt
	uv pip compile requirements.txt -o requirements.lock.txt --python-version 3.11

api: ## Run the API on :8000 (uses .env.local)
	$(API_ENV) .venv/bin/uvicorn cutback.api:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend

api-mock: ## Run the API in mock mode (no Gemini calls)
	CUTBACK_MOCK=1 $(API_ENV) .venv/bin/uvicorn cutback.api:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend

web: ## Run the dashboard dev server on :5173 (proxies /api to :8000)
	cd frontend && npm run dev

build: ## Build the dashboard; the API then serves it at http://127.0.0.1:8000
	cd frontend && npm run build

test: ## Run backend tests
	$(PY) -m pytest

lint: ## Lint backend + typecheck frontend
	.venv/bin/ruff check backend scripts
	cd frontend && npm run typecheck

sample-media: ## Generate synthetic refs + clips in samples/media
	$(PY) scripts/make_sample_media.py

music: ## Generate placeholder music loops in assets/music
	$(PY) scripts/make_placeholder_music.py

check-key: ## Verify GEMINI_API_KEY and model names with a tiny call
	$(API_ENV) $(PY) scripts/check_key.py

save-demo: ## Cache a finished job as the stage demo: make save-demo JOB=<id>
	@test -n "$(JOB)" || (echo "usage: make save-demo JOB=<job_id>" && exit 1)
	rm -rf $(PROJECTS)/demo && cp -R $(PROJECTS)/$(JOB) $(PROJECTS)/demo && echo "Saved $(JOB) as $(PROJECTS)/demo"

clean-jobs: ## Delete all projects except the cached demo
	find $(PROJECTS) -mindepth 1 -maxdepth 1 -type d ! -name demo -exec rm -rf {} +
