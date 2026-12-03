# Web app

The web MVP is a separate browser client and Python API. It currently supports season and
event selection, historical position replays, playback controls and an on-track driver
field. It does not yet include live timing, the desktop analysis panels, authentication or
user accounts.

## Run locally

In one terminal, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r web_api\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn web_api.main:app --reload
```

In another terminal:

```powershell
Set-Location web
npm install
npm run dev
```

Open the Vite URL printed in the terminal. The development server proxies `/api` requests
to `http://127.0.0.1:8000`. Session loading fetches public historical data through FastF1
and may take a while on the first request.

## Deploy

The frontend is a static Vite build for Vercel; the FastF1 API runs as a Python web service
on Render. The repository includes `web/vercel.json` and `render.yaml`.

1. Create a Render web service from this repository using the included Blueprint. Its
   health check is `/api/health`.
2. Create a Vercel project from this repository and set its **Root Directory** to `web`.
   Set `VITE_API_URL` to the public Render service URL (for example,
   `https://f1-replay-studio-api.onrender.com`) before deploying.
3. Keep the Render `FRONTEND_ORIGINS` value set to the Vercel site origin if using a
   custom domain. Standard `*.vercel.app` origins and the local Vite origin are already
   allowed by the API.

Render's free service may sleep when idle, so the first API call after inactivity can be
slow. Its default `/tmp` FastF1 cache is ephemeral; repeated sessions may need to download
data again. Configure a persistent Render disk and set `F1_REPLAY_CACHE` to its mount path
if persistent caching is needed.
