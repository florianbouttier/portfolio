# Personal Portfolio Analytics Dashboard

Interactive web app to analyze `CTO` and `PEA` accounts with a focus on CTO vs S&P 500 (`SPY`) benchmark.

## Stack

- Backend: Python 3.11+, FastAPI, Polars, Pydantic, Uvicorn
- Frontend: React + TypeScript + Vite + Plotly
- Storage: local CSV/parquet (`data/`)

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm

If the machine does not provide them globally, the repo can use local runtimes placed
under `.tools/`.

## Repository Structure

- `backend/`: API + analytics engine (Polars)
- `frontend/`: dashboard UI
- `data/fixtures/`: sample transactions CSV
- `data/prices/`: sample historical prices CSV (includes `SPY`)
- `data/parquet/`: normalized events parquet

## Quick Start

```bash
make setup
make run
```

Then open:

- Frontend: <http://localhost:5173>
- Backend docs: <http://localhost:8001/docs>

If port `8001` or `5173` is already used:

```bash
BACKEND_PORT=8001 FRONTEND_PORT=5174 make run
```

The frontend API base URL is automatically set from `BACKEND_PORT`.

## Commands

```bash
make backend-install
make frontend-install
make ingest
make test
make backend
make frontend
make run
make allocate
make ibkr-sync
make ibkr-live
```

## Live Allocation Script

Script file: `backend/scripts/portfolio_allocation.py`

Features:
- Input amount in `USD` or `EUR`
- Input symbols
- Optional custom weights (if omitted: equal-weight)
- Downloads latest Yahoo prices for symbols
- Downloads live EURUSD FX when currency is EUR
- Outputs target allocation in `%` (+ target amounts and estimated shares)

Examples:

```bash
cd backend
../.venv/bin/python scripts/portfolio_allocation.py --amount 5000 --currency EUR --symbols AAPL,MSFT,NVDA
../.venv/bin/python scripts/portfolio_allocation.py --amount 5000 --currency USD --symbols AAPL,MSFT,NVDA --weights 0.5,0.3,0.2 --json
```

## IBKR Production Sync + Live Value

Script file: `backend/scripts/sync_ibkr.py`

This uses **IBKR Flex Web Service** (real account statement export, not paper sandbox market API) to download:
- Trades / transactions
- Cash movements (deposits, withdrawals, dividends, taxes, fees)
- Open positions snapshot

Then for real-time-ish valuation it uses `yfinance` prices + FX (so no IBKR market data API session required).

### Required IBKR setup

1. In IBKR Account Management, create a **Flex Query** including Trades, CashTransactions, OpenPositions.
2. Generate a **Flex Web Service Token**.
3. Keep your `query_id` and `token`.

### Example commands

```bash
cd backend
../.venv/bin/python scripts/sync_ibkr.py --mode sync --token "<TOKEN>" --query-id "<QUERY_ID>" --default-account CTO
../.venv/bin/python scripts/sync_ibkr.py --mode live-value --base-currency EUR
../.venv/bin/python scripts/sync_ibkr.py --mode sync-live --token "<TOKEN>" --query-id "<QUERY_ID>" --account-map U123456=CTO,U987654=PEA --base-currency EUR
../.venv/bin/python scripts/sync_ibkr.py --mode sync --token "<TOKEN>" --query-id "<QUERY_ID>" --account-map-file ../data/ibkr/account_map.example.json
```

### Make shortcuts

```bash
cp .env.example .env
# puis renseigne IBKR_FLEX_TOKEN et IBKR_FLEX_QUERY_ID dans .env
make ibkr-sync
make ibkr-live
```

Le script `sync_ibkr.py` charge automatiquement `.env` à la racine du repo.

Outputs are persisted in:
- `data/parquet/transactions_ibkr.parquet`
- `data/parquet/positions_history.parquet`
- `data/parquet/positions_current.parquet`
- `data/parquet/positions_daily_diffs.parquet`
- `data/ibkr/flex_statement_*.xml`

Notes:
- IBKR sync keeps the full open-position snapshot history by Flex `reportDate`.
- The current portfolio state is derived into `positions_current.parquet`.
- Demo/sample data is stored separately in `data/parquet/transactions_sample.parquet`.
- Manual CSV uploads are stored separately in `data/parquet/transactions.parquet`.

## API Endpoints

- `POST /ingest/transactions` (CSV upload)
- `GET /portfolio/series?account=CTO&start=&end=`
- `GET /portfolio/metrics?account=CTO&start=&end=&rf_rate=0&benchmark=false`
- `GET /portfolio/holdings?account=CTO&date=`
- `GET /portfolio/attribution?account=CTO&start=&end=`
- `GET /benchmark/series?account=CTO&start=&end=&benchmark_symbol=SPY`
- `GET /portfolio/position-diffs?account=CTO`

## CSV Transaction Format

Minimum required columns:

- `date`
- `account` (`PEA` or `CTO`)
- `action` (`BUY`, `SELL`, `DIVIDEND`, `DEPOSIT`, `WITHDRAWAL`, `FEE`, `TAX`, `SPLIT`)

Supported optional columns:

- `symbol`, `quantity`, `price`, `currency`, `fees`, `fx_rate`, `amount`

Normalization writes `data/parquet/transactions.parquet` with derived fields:

- `quantity_delta`
- `external_flow` (`DEPOSIT`, `WITHDRAWAL`)
- `internal_flow` (`DIVIDEND`, `FEE`, `TAX`)

## Analytics Methodology

### Daily invested value

- Positions reconstructed from `quantity_delta` events.
- Daily holdings valued at end-of-day close prices.
- Cash is excluded from portfolio value.

### External vs internal flows

- External cash flows: `DEPOSIT`, `WITHDRAWAL`.
- Internal return flows: `DIVIDEND`, `FEE`, `TAX`.

Daily return (flow-adjusted):

```text
r_t = (V_t - V_{t-1} - ExternalFlow_t + InternalFlow_t) / V_{t-1}
```

(`r_t = 0` when `V_{t-1} = 0`)

### Metrics

- `TWR`: compounded daily flow-adjusted returns
- `MWR (IRR/XIRR)`: on investor cash flows + terminal value
- Total return, annualized return, volatility, max drawdown, Sharpe, Calmar
- Monthly returns heatmap data
- Rolling Sharpe (63-day)

### Benchmark simulator (CTO vs SPY)

- Replays the same external cash flows into `SPY`.
- Buys shares on positive net flow days, sells proportionally on negative flow days.
- Tracks benchmark daily value and flow-adjusted returns with cash excluded.

## Frontend Features

- Filters: account, date range, benchmark toggle/symbol, include/exclude symbols
- Overview: KPI cards, equity curve overlay, drawdown overlay
- Returns: monthly heatmap, rolling Sharpe
- Holdings: weights, value, P&L, contribution + CSV export
- Attribution: waterfall + bar chart + CSV export

## Tests

Core analytics + allocation + IBKR parser tests are in `backend/tests/`.

Run:

```bash
make test
```

## Notes

- Price source is pluggable through `data/prices/prices.csv`.
- Replace sample fixtures with your own CSV imports via `/ingest/transactions`.
