# Dashboard user guide

The dashboard is a local synthetic-only prototype. Use the existing isolated Python 3.12 environment and Node.js; the verified environment was Windows 11, Python 3.12.13 and Node 24.13.1. The dashboard does not establish production security or semantic accuracy.

For the same-origin built Docker application, run `python -m examples.compose_start`, open the printed address and sign in using the terminal credential. Set `VOICEGUARD_PORT` if 8000 is occupied. The following two-process Vite launcher remains available for local development.

After installing the frontend dependencies once, the verified one-command local demo is:

```powershell
.\.venv\Scripts\python.exe -m examples.dashboard_start
```

It starts both loopback services, prints a newly generated local session credential to that terminal and asks you to paste it into the sign-in form. Press Enter in the launcher terminal to stop the services. The latest automated launcher check reached both services in 1.79 seconds with dependencies already installed; this is not a clean-install measurement. On Windows, launcher shutdown terminates its child process trees; accepted work is persisted and may require worker recovery on restart. The launcher uses `voiceguard-dashboard.sqlite3` unless `VOICEGUARD_DB_PATH` is set.

The following two-terminal setup provides explicit control over credentials and service startup.

From the repository root, start the backend in PowerShell. The generated credential is placed on the local clipboard for the sign-in form; it is not written into frontend files or bundled into the application. Treat it as a temporary local secret.

```powershell
$vgToken = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:VOICEGUARD_API_CREDENTIALS = ConvertTo-Json -Compress -InputObject @(@{token=$vgToken; tenant='tenant_demo'; principal='local_admin'; role='admin'})
$env:VOICEGUARD_DB_PATH = 'voiceguard-dashboard.sqlite3'
$env:VOICEGUARD_DEMO_MODE = '1'
$vgToken | Set-Clipboard
.\.venv\Scripts\python.exe -m uvicorn examples.api_server:create_local_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

In a second PowerShell window, from the repository root:

```powershell
cd frontend
npm ci --no-audit --no-fund
npm run dev
```

Open **http://127.0.0.1:5173/** and paste the generated credential. The backend is **http://127.0.0.1:8000/**. Vite proxies API requests to that loopback address; do not expose either server publicly. The local SQLite file persists between backend starts and contains plaintext synthetic envelopes. The demo mode is off unless explicitly enabled. `npm run build` verifies TypeScript and writes `frontend/dist`; the container's `examples.container_server` serves that bundle after registering the API routes.

In **Workload lab**, choose a scenario and submit a small run. `baseline` demonstrates authenticated no-speech / COMPLIANT; `consent_revoked` demonstrates a deterministic VIOLATION; `threatening` produces REVIEW_REQUIRED. Wait for completed jobs and open a report. In its review section choose a decision and select **Record decision**. The record is append-only and the original automated verdict is unchanged. Ingest-only users can submit but cannot inspect reports; reviewers can inspect and review but cannot submit; admin is needed for both plus operational metrics.

Use **Call explorer** for server-side verdict, policy and UTC date filters. Identifier search covers the currently loaded page only. **Review center** shows all review-required reports, including reports with previous review records. **Violations** shows confirmed BLOCK findings; open the report for severity and reason. **Policy explorer** is read-only. **Performance** shows saved synthetic benchmark data separately from live metrics, including the mixed-run sleep interruption. **System health** shows readiness and available worker metrics; disk free space is not exposed.

The UI polls live metrics every 10 seconds and the lab polls jobs at most 60 times, two seconds apart. A timeout or transport failure does not mean the server rejected a job. API 429 indicates backpressure; retry only after checking the current job state. Audit and event identifiers are opaque per-process references and change when the backend restarts. The activity chart groups UTC dates from the currently loaded first page, not a complete historical time series; report timestamps in the table use the browser's local timezone. No raw transcripts are displayed.

Verification commands from `frontend` are `npm run typecheck`, `npm run build`, `npm test`, `npm run test:e2e` and `npm run test:launcher`. The browser and launcher checks start their own loopback services on ports 8000 and 5173 and use ephemeral credentials and temporary synthetic databases. The browser test defaults to installed Windows Chrome; set `VOICEGUARD_BROWSER_PATH` to a compatible local Chrome executable if necessary. Stop other services on those ports before running either check. The generated screenshots are [overview](screenshots/dashboard-overview.png), [performance](screenshots/dashboard-performance.png) and [mobile workload lab](screenshots/dashboard-mobile.png).
