# Basira — dev & ops entrypoints. Run `make help` for a summary.

PY ?= python3

.PHONY: help install seed dev test up down logs seed-docker backup

help:
	@echo "Basira targets:"
	@echo "  make install      create backend/ml venvs and install all deps (incl. frontend npm)"
	@echo "  make seed         create/seed the dev database with demo clinic + users + patients"
	@echo "  make dev          run ml + backend + worker + frontend concurrently (Ctrl-C stops all)"
	@echo "  make test         run backend and ml pytest suites"
	@echo "  make up           docker compose up --build (full stack incl. postgres)"
	@echo "  make down         docker compose down"
	@echo "  make logs         tail docker compose logs"
	@echo "  make seed-docker  seed the database inside the docker stack"
	@echo "  make backup       archive DATA_DIR (+ pg_dump when docker is up), keep last 14"

install:
	$(PY) -m venv backend/.venv
	backend/.venv/bin/pip install --upgrade pip
	backend/.venv/bin/pip install -r backend/requirements.txt
	$(PY) -m venv ml/.venv
	ml/.venv/bin/pip install --upgrade pip
	ml/.venv/bin/pip install -r ml/requirements.txt
	cd frontend && npm install
	@echo ""
	@echo "Install complete. Next: 'make seed' then 'make dev'."

seed:
	cd backend && .venv/bin/python -m app.seed

dev:
	@echo "Starting the four dev processes (equivalent to running these yourself):"
	@echo "  1. (cd ml       && .venv/bin/uvicorn service.main:app --host 0.0.0.0 --port 8001)"
	@echo "  2. (cd backend  && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000)"
	@echo "  3. (cd backend  && .venv/bin/python -m app.workers.runner)"
	@echo "  4. (cd frontend && npm run dev)"
	@echo ""
	@bash scripts/dev.sh

test:
	cd backend && .venv/bin/python -m pytest
	cd ml && .venv/bin/python -m pytest

up:
	docker compose up -d --build
	@echo ""
	@echo "Stack is starting: frontend :3000, backend :8000, ml :8001."
	@echo "First run? Seed demo data with: make seed-docker"

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

seed-docker:
	docker compose exec backend python -m app.seed

backup:
	bash scripts/backup.sh
