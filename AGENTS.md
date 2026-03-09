# AGENTS.md

## Purpose

This repository is a personal portfolio analytics dashboard used in solo development.
The goal of this file is to give future agents enough project-specific context to act
quickly without re-discovering the basics each time.

## Project Snapshot

- Repo shape:
  - `backend/`: FastAPI API, analytics logic, ingestion scripts, tests
  - `frontend/`: React + TypeScript + Vite dashboard
  - `data/`: fixtures, market data, generated parquet, IBKR imports
  - `Makefile`: canonical entry point for setup, run, test, and scripts
- Stack:
  - Backend: Python 3.11+, FastAPI, Polars, PyArrow, pytest
  - Frontend: React 19, TypeScript, Vite, Plotly
- Local storage only. No DB service is required.
- The repo owner works in French. Prefer concise French for collaboration unless asked otherwise.

## Canonical Commands

Run commands from the repo root unless there is a reason not to.

- Initial setup: `make setup`
- Install backend only: `make backend-install`
- Install frontend only: `make frontend-install`
- Load sample data: `make ingest`
- Run tests: `make test`
- Start backend only: `make backend`
- Start frontend only: `make frontend`
- Start both: `make run`
- Stop local dev servers: `make stop`

Extra scripts:

- Allocation helper: `make allocate`
- IBKR sync: `make ibkr-sync`
- IBKR live valuation: `make ibkr-live`

## Environment Notes

- Python virtualenv lives at repo root in `.venv/`.
- Frontend dependencies live in `frontend/node_modules/`.
- The repo can use local runtimes under `.tools/` when the machine is missing Python 3.11+ or Node.js.
- Root `.env` is used for IBKR-related secrets. Never commit it.
- Data storage is split by source:
  - manual CSV uploads: `data/parquet/transactions.parquet`
  - demo/sample transactions: `data/parquet/transactions_sample.parquet`
  - IBKR transactions: `data/parquet/transactions_ibkr.parquet`
  - IBKR position history: `data/parquet/positions_history.parquet`
  - derived current snapshot: `data/parquet/positions_current.parquet`
  - derived daily position diffs: `data/parquet/positions_daily_diffs.parquet`
- Default ports are defined by `Makefile`:
  - backend: `8001`
  - frontend: `5173`
- `make frontend` injects `VITE_API_URL=http://localhost:8001` by default.
- Generated parquet files under `data/parquet/` are ignored and can be regenerated.

## Working Rules

- Read `README.md`, `Makefile`, and the touched files before changing behavior.
- Prefer minimal, targeted edits over broad refactors unless explicitly requested.
- Preserve any user changes already present in the worktree.
- When touching backend logic, run `make test` when feasible.
- When touching frontend behavior, run `cd frontend && npm run build` when feasible.
- If a change affects both sides of the app, validate both backend tests and frontend build when practical.
- Keep docs aligned with actual defaults. If you notice drift, fix it in the same change when it is cheap and safe.
- Do not mix demo data and IBKR data in the same parquet. Preserve the separation above.
- Treat `positions_history.parquet` as the source of truth for daily portfolio snapshots.

## Git Workflow

This repo is currently solo-maintained.

- Commit regularly.
- Prefer small, atomic commits with clear messages.
- Do not wait for a large batch of unrelated edits before committing.
- It is acceptable to commit directly to the current branch unless the user asks for a dedicated branch.
- Before risky or cross-cutting changes, checkpoint with a commit first if the tree is clean enough.
- Never rewrite or discard user work unless explicitly requested.

## Useful Files

- `README.md`: product and usage overview
- `Makefile`: source of truth for local commands and ports
- `backend/pyproject.toml`: backend dependencies and pytest config
- `backend/app/main.py`: FastAPI entrypoint
- `frontend/src/App.tsx`: main dashboard page

## Agent Checklist

Before editing:

- Check `git status --short`
- Identify the smallest relevant set of files
- Confirm the validation path for the area being changed

Before finishing:

- Re-run the relevant validation commands if possible
- Review the diff for accidental changes
- Commit if the work is in a coherent state
