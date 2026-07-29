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

.PHONY: install setup backend-install frontend-install ingest test run stop backend frontend allocate ibkr-sync ibkr-live expose install-cloudflared research-sync prod-build prod-backend prod-tunnel prod-install-launchd prod-enable prod-disable prod-backend-install-launchd prod-backend-enable prod-backend-disable prod-ibkr-sync-install-launchd prod-ibkr-sync-enable prod-ibkr-sync-disable prod-healthcheck prod-healthcheck-install-launchd prod-healthcheck-enable prod-healthcheck-disable

install: setup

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
	cd frontend && PATH="$(NODE_BIN_DIR):$$PATH" VITE_DEV_BACKEND_URL=http://127.0.0.1:$(BACKEND_PORT) $(NPM) run dev -- --host $(FRONTEND_HOST) --port $(FRONTEND_PORT)

stop:
	@ps -axo pid=,command= | awk '/uvicorn/ && /app.main:app/ && /$(BACKEND_PORT)/ && !/awk/ {print $$1}' | xargs kill -9 2>/dev/null || true
	@ps -axo pid=,command= | awk '/vite/ && /$(FRONTEND_PORT)/ && !/awk/ {print $$1}' | xargs kill -9 2>/dev/null || true
	@sleep 1

run:
	@./scripts/run_local.sh

install-cloudflared:
	@./scripts/install_cloudflared_macos.sh

expose:
	@PATH="$(abspath .tools/cloudflared):$$PATH" FRONTEND_PORT=$(FRONTEND_PORT) ./scripts/expose_quick_tunnel.sh

research-sync:
	@./scripts/sync_alpharank_research_center.sh

prod-build:
	@./scripts/prod_build.sh

prod-backend:
	@./scripts/prod_run_backend.sh

prod-tunnel:
	@./scripts/prod_run_tunnel.sh

prod-install-launchd:
	@./scripts/install_launch_agents.sh

prod-enable:
	@./scripts/load_launch_agents.sh

prod-disable:
	@./scripts/unload_launch_agents.sh

prod-backend-install-launchd:
	@./scripts/install_backend_launch_agent.sh

prod-backend-enable:
	@./scripts/load_backend_launch_agent.sh

prod-backend-disable:
	@./scripts/unload_backend_launch_agent.sh

prod-ibkr-sync-install-launchd:
	@./scripts/install_ibkr_sync_launch_agent.sh

prod-ibkr-sync-enable:
	@./scripts/load_ibkr_sync_launch_agent.sh

prod-ibkr-sync-disable:
	@./scripts/unload_ibkr_sync_launch_agent.sh

prod-healthcheck:
	@./scripts/prod_healthcheck.sh

prod-healthcheck-install-launchd:
	@./scripts/install_healthcheck_launch_agent.sh

prod-healthcheck-enable:
	@./scripts/load_healthcheck_launch_agent.sh

prod-healthcheck-disable:
	@./scripts/unload_healthcheck_launch_agent.sh

allocate:
	cd backend && ../$(VENV)/bin/python scripts/portfolio_allocation.py --amount 1000 --currency EUR --symbols AAPL,MSFT,NVDA

ibkr-sync:
	cd backend && ../$(VENV)/bin/python scripts/sync_ibkr.py --mode sync

ibkr-live:
	cd backend && ../$(VENV)/bin/python scripts/sync_ibkr.py --mode live-value
