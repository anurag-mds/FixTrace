# FixTrace
Report it. Track it. Verify it.

Local civic reporting demo. Repair Completed records the officer's statement. Resident verification is separate.

## Verification and repair history
Submit a fresh complaint. The browser keeps a private UUID in local storage. The server checks its SHA-256 hash, including for browsers that submitted reports under P1. Public links omit this secret. Use a separate browser profile for the officer demo.

To transfer access, open the report in an authorised browser and choose **Add another browser**. Generate a private one-time code. Open the public link in a second browser on the same machine, expand **Restore reporter access** and enter the code. Keep this code private. It expires after 15 minutes, is replaced by a new code and is consumed on use. Each active code allows five attempts per minute. Each browser has its own credential. Only hashes of recovery codes and reporter credentials are stored in SQLite. Losing every browser credential without a current code leaves tracking read-only. Reports submitted before P1 had no saved browser credential.

After completion, leave unchecked, dispute with a reason to reopen the same record, or confirm. A reopened report goes back through acknowledgement, work and completion. After confirmation, record an intact observation, file an independent nearby issue or explicitly confirm that the same defect returned. A return creates a new linked complaint and flags both for engineering review. Each observation checks the current event count inside a write transaction to reject stale updates.

Open http://127.0.0.1:8000/#example to compare synthetic recurrence, dispute and insufficient evidence without database writes. The same linear scan over events selects the latest completion R, last intact check L and first subsequent damage D. Assuming accurate observations of the same defect and no intervening repair, elapsed lifetime T satisfies L − R < T ≤ D − R. Width is D − L. These are server recording times, so delayed observations limit interpretation. No cause is inferred. Missing observations give unknown lifetime.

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
python tests/verify.py
python tests/polish.py
```

Tests use synthetic reports, isolated databases and screenshots in tests/artifacts. They stop and restart the test server without touching the demo database.
