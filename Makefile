LOCAL_PYTHON := $(firstword $(wildcard .tools/python/*/bin/python3.11) $(wildcard .tools/python/*/bin/python3))
PYTHON ?= $(if $(LOCAL_PYTHON),$(LOCAL_PYTHON),python3)
VENV ?= .venv
BACKEND_HOST ?= 0.0.0.0
BACKEND_PORT ?= 8001
FRONTEND_HOST ?= 0.0.0.0
FRONTEND_PORT ?= 5173
API_ORIGIN ?= http://localhost:$(BACKEND_PORT)
NODE_BIN_DIR := $(abspath .tools/node/bin)
NPM ?= npm
PYBIN := $(VENV)/bin/python

ifneq (,$(wildcard .env))
include .env
export
endif

.PHONY: setup backend-install frontend-install ingest test run stop backend frontend allocate ibkr-sync ibkr-live

setup: backend-install frontend-install ingest

backend-install:
	$(PYTHON) -m venv $(VENV)
	$(PYBIN) -m pip install --upgrade pip
	$(PYBIN) -m pip install -e 'backend[dev]'

frontend-install:
	cd frontend && PATH="$(NODE_BIN_DIR):$$PATH" $(NPM) install

ingest:
	cd backend && ../$(VENV)/bin/python scripts/load_sample_data.py

test:
	cd backend && ../$(PYBIN) -m pytest

backend:
	cd backend && ../$(PYBIN) -m uvicorn app.main:app --reload --host $(BACKEND_HOST) --port $(BACKEND_PORT)

frontend:
	cd frontend && PATH="$(NODE_BIN_DIR):$$PATH" VITE_API_URL=$(API_ORIGIN) $(NPM) run dev -- --host $(FRONTEND_HOST) --port $(FRONTEND_PORT)

stop:
	@ps -axo pid=,command= | awk '/uvicorn/ && /app.main:app/ && /$(BACKEND_PORT)/ && !/awk/ {print $$1}' | xargs kill -9 2>/dev/null || true
	@ps -axo pid=,command= | awk '/vite/ && /$(FRONTEND_PORT)/ && !/awk/ {print $$1}' | xargs kill -9 2>/dev/null || true
	@sleep 1

run:
	@$(MAKE) stop; \
	trap 'kill 0' INT TERM EXIT; \
	$(MAKE) backend & \
	$(MAKE) frontend & \
	wait

allocate:
	cd backend && ../$(VENV)/bin/python scripts/portfolio_allocation.py --amount 1000 --currency EUR --symbols AAPL,MSFT,NVDA

ibkr-sync:
	cd backend && ../$(VENV)/bin/python scripts/sync_ibkr.py --mode sync

ibkr-live:
	cd backend && ../$(VENV)/bin/python scripts/sync_ibkr.py --mode live-value
