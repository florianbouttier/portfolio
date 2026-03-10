# Portfolio Analytics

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
make stop
```
