# Web app

The web MVP is a separate browser client and Python API. It currently supports season and
event selection, historical position replays, playback controls and an on-track driver
field. Replays use OpenF1's public historical archive (2023 onward); the desktop app
continues to use FastF1. It does not yet include live timing, the desktop analysis panels,
authentication or user accounts.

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
to `http://127.0.0.1:8000`. Session loading fetches public historical data from OpenF1 and
may take a while on the first request while driver locations are downloaded.

## Deploy

Render hosts both the static Vite frontend and the Python API. The repository's
`render.yaml` Blueprint defines both services.

1. Create a Render Blueprint instance from this repository and select the `render.yaml`
   file. It creates the API web service and static website together.
2. The static site's `VITE_API_URL` is wired to the API service's public URL. The API
   health check is `/api/health`.
3. If you add a custom domain to the static site, set the API's `FRONTEND_ORIGINS`
   environment variable to that exact origin. The local Vite origin and standard
   `*.onrender.com` origins are already allowed by the API.

Render's free service may sleep when idle, so the first API call after inactivity can be
slow. The API caches recently loaded replays in memory; the default `/tmp` FastF1 cache is
ephemeral. OpenF1 historical data is available without authentication from 2023 onward.
