# Portfolio Analytics

## Bilan privé du CTO

[Mode d’emploi du générateur Python](backend/app/closing_report/README.md) et [prompt pour Dot](backend/app/closing_report/DOT.md).

## Stack

- Frontend: React + TypeScript + Vite
- Backend: FastAPI + Uvicorn
- Default local ports:
  - frontend: `5173`
  - backend: `8001`

## Install

```bash
make install
```

This installs:

- Python backend dependencies into `.venv`
- frontend dependencies into `frontend/node_modules`
- sample data needed by the app

To install `cloudflared` locally in this repo on macOS:

```bash
make install-cloudflared
export PATH="$PWD/.tools/cloudflared:$PATH"
```

## Run Locally

Start the full app:

```bash
make run
```

This starts:

- FastAPI on [http://localhost:8001](http://localhost:8001)
- Vite on [http://localhost:5173](http://localhost:5173)

The frontend proxies API calls to the backend, so exposing the frontend port is enough for a quick public test.

## Expose Publicly With Cloudflare Quick Tunnel

In a second terminal:

```bash
export PATH="$PWD/.tools/cloudflared:$PATH"
make expose
```

This runs:

```bash
cloudflared tunnel --url http://127.0.0.1:5173
```

Cloudflare will print a public `https://*.trycloudflare.com` URL. Open that URL from your iPhone.

## Important Note

- The `trycloudflare.com` URL changes every time you restart the tunnel.
- Keep `make run` running in one terminal and `make expose` running in another.
- No domain, no Cloudflare dashboard, and no durable tunnel are required for this test.

## Useful Commands

```bash
make install
make run
make expose
make research-sync
make stop
```

`make research-sync` copies the complete AlphaRank research center from the
sibling `alpharank` repository into the website. Production builds run this
synchronization automatically before Vite builds the site.

## Production on a Mac mini

This repo can run in a durable way on a Mac mini without opening ports on your router:

- build the frontend once with `npm run build`
- serve the built frontend directly from FastAPI
- expose the local app with a Cloudflare named tunnel
- run backend + tunnel automatically with macOS `launchd`

### What you need

- a domain name, ideally managed in Cloudflare DNS
- a Mac mini that stays powered on
- `cloudflared` installed locally with `make install-cloudflared`

### One-time setup

1. Install dependencies:

   ```bash
   make install
   ```

2. Build the frontend bundle:

   ```bash
   make prod-build
   ```

3. Create a Cloudflare named tunnel in the dashboard.

4. Add a public hostname such as `portfolio.example.com` pointing to:

   ```text
   http://127.0.0.1:8001
   ```

5. Copy the production env template and paste the tunnel token from Cloudflare:

   ```bash
   cp .env.prod.example .env.prod
   ```

6. Install the macOS launch agents:

   ```bash
   make prod-install-launchd
   ```

7. Enable the services now:

   ```bash
   make prod-enable
   ```

### Daily operation

- Update frontend/backend after a code change:

  ```bash
  make prod-build
  make prod-enable
  ```

- Run the backend in foreground for debugging:

  ```bash
  make prod-backend
  ```

- Run the tunnel in foreground for debugging:

  ```bash
  make prod-tunnel
  ```

- Stop the auto-start services:

  ```bash
  make prod-disable
  ```

- Install and enable the nightly IBKR sync:

  ```bash
  make prod-ibkr-sync-install-launchd
  make prod-ibkr-sync-enable
  ```

  This runs `make ibkr-sync` every day at `06:15` local time and writes logs to `logs/ibkr-sync.out.log` and `logs/ibkr-sync.err.log`.

### Important macOS note

The generated setup uses user `LaunchAgents`, so the Mac mini should auto-login after reboot if you want the app to come back by itself after a restart.

### Smoke checks

- Local health check: [http://127.0.0.1:8001/health](http://127.0.0.1:8001/health)
- Tunnel health check: `https://portfolio.example.com/api/health`
