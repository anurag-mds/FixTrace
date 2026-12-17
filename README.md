# FixTrace Verify

Report it. Track it. Verify it.

A local multi-user civic issue service. The organisation running this instance handles its reports. There is no automatic forwarding to government agencies.

## Start on one computer

Run from the repository root in PowerShell with Python 3.14 and Node 24. On this workstation use `$python = "$HOME/miniconda3/python.exe"` if the Windows Store alias hides Python. On another computer set `$python = "python"` when Python is on PATH.

```powershell
$python = "$HOME/miniconda3/python.exe"
# First install only. Skip these two commands on the prepared workstation.
& $python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
# Build once or after frontend changes.
npm.cmd --prefix frontend run build
# First administrator only. The terminal prompts privately for the password twice.
& $python -m backend.provision administrator civicadmin
# Start or restart the service. Stop with Ctrl+C.
& $python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Protect access to the host, the SQLite file and backups. Use a unique 12?128 character password. There is no default administrator or officer password. Use a distinct username for each account. The old shared key file is no longer used. The isolated legacy tests supply an explicit loopback-only demo key, disabled whenever any staff account exists.

Open http://127.0.0.1:8000/#account in separate browser profiles for separate people. Tabs in one profile share a session.

1. Sign in as the administrator. Create an officer under Officer access. Use Disable to end their sessions and release assigned reports. Enable restores sign-in access. The administrator can also monitor unresolved cases, verification counts, linked reports and recent actions. An authorised host operator can provision staff directly with `& $python -m backend.provision officer roads1`.
2. Register a resident. Submit a report, then use My reports for personal history and the latest 50 officer notifications. Keep the tracking link private. Anyone with it can read the street, landmark, description, public notes, dates and related references. Avoid personal details in those fields.
3. Open http://127.0.0.1:8000/#officer and sign in. Accept a report with a public work note. The first officer to acknowledge it becomes responsible. Record further progress and complete the repair with a note and optional photo. Other officers can inspect the case but cannot modify an assigned report. Disputes return to the assigned officer.
4. The resident checks the repair in the tracking view. Guest submissions remain supported. To use personal history and notifications, sign in before submitting.

## Trusted network with multiple devices

Use only a trusted private network approved for this service. Arrange a certificate from a CA already trusted by each device, including the host's private IPv4 address in the certificate IP SAN. Keep the PEM key and certificate outside the repository. Provision staff first. Stop the loopback server before switching. Substitute your actual address and files below.

```powershell
& $python -m backend.lan 192.168.1.42 --cert "$HOME/certs/fixtrace.crt" --key "$HOME/certs/fixtrace.key"
```

Open `https://192.168.1.42:8443/` on each approved device with the substituted host address. They use the same database. Leave the firewall enabled. Use only an already permitted private subnet and port. Do not forward ports, tunnel publicly or bypass certificate warnings. If certificate trust or network access is unavailable, keep the loopback setup. The launcher accepts one private IPv4 address, requires TLS and disables proxy header trust. No internet connection is needed at runtime.

Browser location usually needs HTTPS or localhost and explicit permission. Ordinary LAN HTTP is blocked. Manual street and landmark entry works without location permission. Coordinates and attachments are only returned to signed-in officers. The client compresses JPEG, PNG or WebP files up to 8 MB. The server checks the decoded format, 1.5 MB limit and 12 megapixel limit, then re-encodes without metadata. Avoid identifying people in photos.

## Storage, sync and recovery

SQLite stores accounts, reports, assignments, event actors, private attachments and audit history in `backend/fixtrace.sqlite`. Startup adds missing tables and marks old events without attributed actors as legacy. Back up this file while the server is stopped. Passwords use salted scrypt. Random session cookies are HttpOnly, SameSite Strict and Secure on TLS. The database holds session hashes, checked on each request. Sessions expire after eight hours. Log out on shared devices.

Signed-in workspaces poll a role-specific version every 2.5 seconds. Unchanged versions omit the lists. Open tracking pages check the event count every three seconds. Retries back off to 30 seconds and the browser online event triggers a new check. Notifications come from persisted event IDs. A changed workspace returns its current lists, suitable for small deployments.

The main complaint form keeps a draft in this tab's session storage. Keep the tab open if offline. Reload after reconnecting if necessary. An unchanged retry uses the same random request ID. Wait for confirmation before considering a complaint submitted. Editing the draft starts a new request. The app needs the local server to load or save records.

Guest report capabilities and transferred access are stored in browser local storage. Signed-in residents use their account directly. Open an authorised report, expand **Add another browser** and issue a one-time code. Open the public link in the other browser and choose **Restore reporter access**. Codes are private, expire after 15 minutes, allow five attempts per minute and are replaced by a new code. A transfer grants ongoing access to that individual report independent of account logout. Use it only on trusted personal devices. The server stores hashes of reporter credentials and codes.

## Verification and repair history

After completion, leave unchecked, dispute with a reason to reopen the same record, or confirm. A reopened report goes back through acknowledgement, work and completion. After confirmation, record an intact observation, file an independent nearby issue or explicitly confirm that the same defect returned. A return creates a new linked complaint and flags both for engineering review. Each observation checks the current event count inside a write transaction to reject stale updates.

Open http://127.0.0.1:8000/#example to compare synthetic recurrence, dispute and insufficient evidence without database writes. The same linear scan over events selects the latest completion R, last intact check L and first subsequent damage D. Assuming accurate observations of the same defect and no intervening repair, elapsed lifetime T satisfies L − R < T ≤ D − R. Width is D − L. These are server recording times, so delayed observations limit interpretation. No cause is inferred. Missing observations give unknown lifetime.

## Administrator analytics

Sign in as administrator and select **Infrastructure analytics**. Operational records come from one SQLite read transaction. Changing the grouping radius or inspection thresholds changes this view only. Synthetic demonstration generates 84 fictional cases in memory with seed 90317 and a fixed observation date. It uses the same analysis code, with no database inserts or links into the live queue.

- The complaint denominator includes linked cases. Unresolved means the current status is anything except Verified. Administrative completion counts complaints that reached officer completion at least once, including later disputes. Category bars instead show the share currently verified. The two medians use valid, nonnegative submission-to-first-milestone times separately. Missing durations are excluded and counted.
- Every officer completion starts a repair attempt. Resident verification, its complement (verification gap), disputes and observation coverage all use **all attempts** as denominator. Coverage requires a usable intact observation, including confirmation. Follow-up requires a second condition observation. A dispute gives no evidence that the repair was ever intact. The interval plot uses original bounds, with rounding for display. No survival probabilities are inferred.
- A recurrence requires a distinct parent-child link and verified parent deterioration. Repeated observations alone do not multiply it. Return counts follow explicit ancestors only. Default review rules flag every linked return, active disputes, chains of at least two returns, unresolved reports at least 14 days old, and pending verification at least three days after completion. Days are elapsed 24-hour periods. These adjustable review thresholds are design choices.
- Spatial grouping sorts by reference. The first unused report starts a group and later points join the first qualifying anchor within 250 metres by default. Haversine uses a 6,371 km spherical radius. The grouping depends on anchor order, avoids transitive chaining, and costs up to O(n²) distance checks. The schematic uses relative local coordinates only. Missing coordinates and differences in reporting activity limit interpretation.

## Local Civic Copilot (Ollama + Qwen3 1.7B)

Open http://127.0.0.1:8000/#copilot to describe a civic problem naturally in English, Hindi or Hinglish, or query an `FT-…` reference.

- **Architecture**: `backend/inference.py` sends only the resident's text to local Ollama (`http://127.0.0.1:11434`, model `qwen3:1.7b`, no paid cloud APIs) with strict JSON schema extraction (`Extraction` and `Reply` Pydantic models), rate limiting and a concurrency lock. The model receives no credentials, database handles or tools. `backend/copilot.py` applies defense-in-depth input checks and handles `track`, `durability` and `inspection` queries deterministically from SQLite records.
- **Setup**: Install Ollama locally, pull the model (`ollama pull qwen3:1.7b`) and ensure the Ollama service is running on `127.0.0.1:11434` before starting `uvicorn`.
- **Confirmation & authorization boundaries**: When the model extracts `prepare` with street and landmark (or requests clarification if mandatory fields are missing), the backend issues a short-lived, single-owner gate token in `confirmations` for an authenticated `resident` session. The UI renders an editable draft preview (including optional coordinates and photo) with an explicit review checkbox. `POST /api/copilot/confirm` requires `confirmed: true`, an authenticated `resident` session, and a matching unused or retried `request_id` gate token; officers, administrators and guests receive `403`/`401` and cannot submit via Copilot. `inspection` queries require `administrator`, and `track`/`durability` queries enforce `require_reporter` for residents and guests.
- **Offline fallback**: `GET /api/copilot/status` reports model availability and lock state. When Ollama is unavailable, the UI switches to an offline status banner and links directly to the manual `#report` form while keeping rule-based `FT-…` reference checks active.
- **Measured inference latencies** (`tests/copilot_live.py --cold`, `qwen3:1.7b` on local hardware): cold English `22.09 s`; warm English `3.66 s`, warm Hindi `8.16 s`, warm Hinglish `4.85 s`, warm missing-location prompt `3.48 s`, warm unsupported prompt `3.70 s`.

## Browser-native WebMCP

FixTrace exposes six browser-native tools via the experimental `document.modelContext` API (`frontend/webmcp.tsx`) with `AbortSignal`-bound registration lifecycles (`registerTool(tool, { signal })` and optional `waitForToolsUntil`).

- **Progressive enhancement & browser compatibility**: When `document.modelContext.registerTool` is absent, FixTrace reports `Browser support unavailable` in the footer status disclosure and continues operating normally with zero polyfills or mock registries. Only Chrome/Chromium builds with the experimental `document.modelContext` WebMCP surface enabled expose native agent registration (`Tools registered`).
- **Role-based tool availability** (registrations abort and rebuild on session change/logout, and backend endpoints enforce authorization independently):
  - `get_civic_categories` *(Public, `readOnlyHint: true`, input: `{}`)*: Returns the canonical `categories` list from `frontend/api.ts`.
  - `track_civic_report` *(Public, `readOnlyHint: true`, `untrustedContentHint: true`, input: `{ ref }` matching `^FT-[0-9A-F]{20}$`)*: Reads public status and chronological `events` via `GET /api/reports/{ref}` without exposing private reporter info, credentials, coordinates or photos.
  - `explain_repair_durability` *(Public, `readOnlyHint: true`, `untrustedContentHint: true`, input: `{ ref }`)*: Returns deterministic `lifetime` bounds (`lowerBoundSeconds`, `upperBoundSeconds`, `uncertaintyWidthSeconds`), timestamps and explicit missing-observation limitations from `GET /api/reports/{ref}` without fabricating failure dates.
  - `prepare_civic_report` *(Resident only, `readOnlyHint: false`, input: `{ category?, street?, landmark?, description? }`)*: Validates fields, verifies an active resident session, writes the draft to `sessionStorage` and updates `#report`. **Never submits or inserts a database record**—explicit human review and clicking **Submit report** are mandatory.
  - `get_my_complaints` *(Resident only, `readOnlyHint: true`, `untrustedContentHint: true`, input: `{}`)*: Returns the signed-in resident's own complaints and notifications via `GET /api/workspace`; rejects arbitrary account arguments.
  - `get_inspection_priorities` *(Administrator only, `readOnlyHint: true`, `untrustedContentHint: true`, input: `{ radius?, overdue?, grace?, repeat? }`)*: Returns live rule-based engineering inspection flags via `GET /api/analytics?source=live` without raw coordinates.
- **WebMCP vs backend MCP vs Civic Copilot**: WebMCP registers client-side page tools inside the active browser tab bound to the user's current cookie session (no standalone backend MCP server, SQL access or credential exposure). By contrast, Civic Copilot is FixTrace's built-in natural-language interface backed by local Ollama `qwen3:1.7b`.
- **Testing**: `tests/webmcp_check.py` first probes standard Playwright Chromium *without* shims to confirm genuine native capability detection and fallback operation, and separately exercises a test-only `document.modelContext` shim for all six tools, structured error responses, role/logout `AbortSignal` cleanup, duplicate-registration prevention, and draft-only preparation.

## Verification
Build the frontend first (`npm.cmd --prefix frontend run build`) and install test tools if missing:

```powershell
& $python -m pip install playwright httpx
& $python -m playwright install chromium
& $python tests/check.py
& $python tests/verify.py
& $python tests/polish.py
& $python tests/users.py
& $python tests/migration.py
& $python tests/analytics_check.py
& $python tests/copilot_mock.py
& $python tests/copilot_browser.py
# Explicit live Ollama benchmark (requires local Ollama with qwen3:1.7b):
& $python tests/copilot_live.py --cold
# Optional HTTPS loopback check on port 8128 with the installed cryptography package:
& $python tests/transport.py
```

Tests use synthetic reports, isolated databases, ephemeral local test ports (`tests/support.py` binds port `0` to avoid Windows `TIME_WAIT` port collisions) and screenshots in `tests/artifacts`. `frontend/Analytics.tsx` uses `onMouseMove` rather than `onMouseEnter` on spatial group buttons so scrolling during keyboard focus does not override the highlighted group under a stationary pointer.

Latest verified test results (all 10 suites + production build passing):
- Frontend build (`tsc --noEmit && vite build`): PASS (`12.17 s`).
- `tests/check.py`: PASS (desktop & mobile submission, lookup, officer transitions, live polling, network recovery, validation, restart persistence).
- `tests/verify.py`: PASS (interval bounds, missing evidence, chronology errors, verification, disputes, intact checks, independent issues, recurrence links, example scenarios).
- `tests/polish.py`: PASS (recovery codes, throttling, expiry, migration, clipboard, mobile layout order, queue filters, keyboard & hover plot controls, zero console/page errors).
- `tests/users.py`: PASS (registration, RBAC, staff provisioning, incremental sync, offline draft, lost-ack retry deduplication, GPS, private photos, notifications, suspension, session expiry).
- `tests/migration.py`: PASS (pre-account SQLite migration and repeated startup).
- `tests/analytics_check.py`: PASS (admin gate, 84-case synthetic isolation, SQLite aggregation, Haversine grouping, desktop/mobile plots, rule adjustments).
- `tests/transport.py`: PASS (private LAN address guard, TLS verification, secure cookies).
- `tests/copilot_mock.py`: PASS (intent allowlist, injection filters, confirmation gate, role auth, invalid JSON and unavailable model handling).
- `tests/copilot_browser.py`: PASS (mobile offline fallback, live `qwen3:1.7b` extraction, GPS attachment + confirmation, tracking link, workspace & officer queue sync, officer confirmation block, zero browser errors).
- `tests/copilot_live.py --cold`: PASS (cold English `22.09 s`; warm English `3.66 s`, Hindi `8.16 s`, Hinglish `4.85 s`, Missing `3.48 s`, Unsupported `3.70 s`).
