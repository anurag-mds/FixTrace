# FixTrace
Report it. Track it. Verify it.

Local civic reporting demo. Repair Completed records the officer's statement only.

## Setup in PowerShell from the repository root
Use Python 3.14 and Node 24. Install dependencies once, then rebuild after frontend changes.

```powershell
python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ and submit a pothole. Keep the reference private because anyone with the link can see the record and notes. Open http://127.0.0.1:8000/#officer in a second window. On first startup the server generates a random local key unless FIXTRACE_KEY is set. In a separate PowerShell window in this folder, copy the generated key privately.

```powershell
(Get-Content -Raw .officer-key).Trim() | Set-Clipboard
```

Paste into Officer key, sign in and refresh the queue after new submissions. Add a public work note for each step. Tracking polls every three seconds while open. Use Ctrl+C to stop. Runtime needs no internet.

## How it works
FastAPI serves the Vite build and API. SQLite stores complaints in backend/fixtrace.sqlite and indexes each complaint's events in insertion order. Submission retries use a unique request ID. A write transaction checks the next allowed status and appends the event alongside the status change. A separate event table preserves history. Queue filtering runs in the browser and scans all complaints, suitable for small demos. The shared key provides no individual officer identity. Keep the service on loopback.

## Verification
With the build ready and port 8127 free, install test tools if missing and run:

```powershell
python -m pip install playwright httpx
python -m playwright install chromium
python tests/check.py
```

Tests use synthetic reports, isolated databases and screenshots in tests/artifacts. They stop and restart the test server without touching the demo database.
