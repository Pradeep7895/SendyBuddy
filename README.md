# AI Executive Email & Calendar Copilot

An AI executive assistant integrating **Gmail**, **Google Calendar API v3**, and a **PostgreSQL** task database. Powered by an enterprise Generative Engine (OpenAI API compatible) with deterministic fallbacks, supervisor validation, user-approved actions, and an interactive 3-column React.js dashboard.

---

## 🌟 Key Capabilities

1. **Gmail OAuth2 & Calendar Integration:**
   - Authenticates configured Google accounts via OAuth 2.0 and isolated server-side browser sessions.
   - Stores revocable application sessions in the database and keeps Google credentials in backend memory.
   - Fetches emails across `inbox`, `sent`, `spam`, and `trash` folders.
   - Proposes meetings for review and books the exact selected time only after explicit approval and a live calendar availability check.
   - 30-day scheduled meetings view with attendee formatting (first 3 + count).

2. **Enterprise AI Engine with Fallbacks:**
   - Integrates with company Generative Engine OpenAI models (`gpt-4o-mini`).
   - Resilient fallback to regex and heuristic keyword matching when the AI engine is offline.
   - Autonomous intent (`meeting`, `task`, `question`, `other`) & urgency (`high`, `medium`, `low`) classification.
   - Natural language date/time parsing (e.g., *"tomorrow at 3pm"*, *"next week"*).
   - Identifies tasks, action items, assignees, deadlines, and priorities.

3. **Supervisor Agent Quality Gate:**
   - Validates meeting dates, times, and attendee email formats.
   - Validates task completeness (owner and deadline).
   - Generates polite clarification questions for missing or ambiguous details.

4. **PostgreSQL Task Tracking:**
   - Full CRUD operations (`create_task`, `get_all_tasks`, `update_task`, `delete_task`).
   - Startup requires the configured database. To keep existing local SQLite records, set DATABASE_URL=sqlite:///tasks_fallback.db. Back up and reconcile records before changing stores.

5. **Modern 3-Column React UI:**
   - **Left Column:** Mailbox navigation (Inbox, Sent, Spam, Trash) with item counts, system status, and view toggles.
   - **Middle Column:** Searchable email list with 200-character preview truncation and active item highlighting.
   - **Right Column:** Full email view, "Run AI Copilot" action button, and 4 color-coded analysis and review cards:
     - 🟦 **Blue:** Classification, intent, urgency, and reasoning.
     - 🟧 **Orange:** Extracted meeting entities (dates, times, location, attendees).
     - 🟩 **Green:** Meeting and task proposals awaiting approval, execution results, and smart reply drafts.
     - 🟥 **Red:** Supervisor validation warnings and clarification questions.
   - **Floating Action Button (FAB):** Compose modal with AI draft auto-generation from subject line.

---

## 📁 Project Structure

```
L3/
├── PRD.md                         # Product Requirements Document
├── requirements.txt               # Backend dependencies
├── .env.example                   # Environment configuration template
├── README.md                      # Setup and usage guide
├── backend/
│
├── app/
│   ├── api/
│   │   ├── endpoints/
│   │   │   ├── auth.py            # OAuth & health endpoints
│   │   │   ├── emails.py          # Email fetching, AI processing, compose & send
│   │   │   ├── tasks.py           # PostgreSQL task CRUD endpoints
│   │   │   └── calendar.py        # Calendar 30-day upcoming meetings
│   │   └── api_router.py          # Aggregated FastAPI router
│   ├── services/
│   │   ├── gmail_service.py       # GmailAPI (OAuth, fetch, reply)
│   │   ├── calendar_service.py    # GoogleCalendarAPI (free/busy, 30d view)
│   │   ├── calendar_slot_finder.py# CalendarSlotFinder (9am-5pm business hours)
│   │   └── email_processor.py     # Multi-step pipeline orchestrator
│   ├── agents/
│   │   ├── classifier.py          # Email intent & urgency classifier
│   │   ├── entity_extractor.py    # Entity extractor with natural language dates
│   │   ├── task_extractor.py      # Action item & task extractor
│   │   ├── supervisor_agent.py    # Validation & clarification generator
│   │   └── smart_reply_generator.py# Contextual AI replies & templates
│   ├── models/
│   │   └── task.py                # TaskModel SQLAlchemy ORM definition
│   ├── schemas/
│   │   ├── email.py               # Email request & draft schemas
│   │   ├── task.py                # Task CRUD schemas
│   │   └── process.py             # 4-card AI processing response schemas
│   ├── repositories/
│   │   └── task_repository.py     # TaskDatabase CRUD operations & fallbacks
│   ├── database/
│   │   └── session.py             # Engine, SessionLocal, and DB connection manager
│   ├── utils/
│   │   └── ai_client.py           # Generative Engine OpenAI client wrapper
│   ├── core/
│   │   ├── config.py              # Environment configuration & settings
│   │   ├── logger.py              # Structured logger
│   │   └── exceptions.py          # Custom domain exceptions
│   └── main.py                    # Core FastAPI app setup & exception handlers
└── main.py                        # Entrypoint proxy for uvicorn
└── frontend/
    ├── package.json
    ├── vite.config.js
    ├── index.html
    └── src/
        ├── App.jsx
        ├── App.css
        ├── index.css
        ├── main.jsx
        ├── services/api.js        # API client
        └── components/
            ├── Sidebar.jsx
            ├── EmailList.jsx
            ├── EmailDetail.jsx
            ├── AnalysisCards.jsx  # Color-coded 4-card AI display
            ├── ComposeModal.jsx   # FAB compose with AI drafting
            ├── ScheduledMeetings.jsx # 30-day calendar view
            ├── TasksView.jsx      # PostgreSQL tasks manager
            └── Toast.jsx          # Notification system
```

---

## 🚀 Quickstart Guide

### 1. Backend Setup

1. **Configure Environment Variables:**
   For a new installation use a fresh Python 3.12 virtual environment and a private data directory. For an existing project .env see Deployment and upgrades below first.

   ~~~powershell
   python -m pip install -r requirements.lock
   $homeDir = Join-Path $env:LOCALAPPDATA "SendyBuddy"
   New-Item -ItemType Directory -Force -Path $homeDir
   if (!(Test-Path "$homeDir\.env")) { Copy-Item .env.example "$homeDir\.env" }
   ~~~

   Edit the private .env file. Configure PostgreSQL authentication locally or set DATABASE_URL in .env to use your existing database. Never commit the local configuration.
   ```ini
   GENERATIVE_ENGINE_URL=https://api.openai.com/v1
   GENERATIVE_ENGINE_API_KEY=
   GENERATIVE_ENGINE_MODEL=gpt-4o-mini

   DATABASE_URL=postgresql://localhost:5432/email_copilot_langgraph_db
   BACKEND_PORT=8000
   APP_ORIGIN=http://localhost:5173
   REDIRECT_URI=http://localhost:5173/auth/callback
   ALLOWED_GOOGLE_EMAILS=first-account@example.com,second-account@example.com
   LEGACY_DATA_OWNER_EMAIL=
   SESSION_TTL_SECONDS=28800
   ```

2. **Configure Google OAuth:**
   - Download OAuth 2.0 Client credentials from [Google Cloud Console](https://console.cloud.google.com/).
   - Add authorized redirect URI: `http://localhost:5173/auth/callback` (the Vite proxy forwards it to FastAPI).
   - For an older Google OAuth client already registered with `http://localhost:8080/`, set `REDIRECT_URI=http://localhost:8080/` in `.env` and run the optional loopback relay with `uvicorn backend.oauth_relay:app --host 127.0.0.1 --port 8080 --no-access-log`. It forwards the callback to the secure application handler on port 5173.
   - Save the downloaded file as `credentials.json` in the same private directory as the .env file.
   - Set `ALLOWED_GOOGLE_EMAILS` to the comma-separated Google accounts permitted to use this installation. The existing `ALLOWED_GOOGLE_EMAIL` setting also remains supported. Login is denied until at least one account is configured.
   - Each verified Google account has its own Gmail and Calendar clients, mailbox cache, task records, sent emails and deletion records. One active browser session is supported per account. Signing in again replaces that account's previous connection. Other accounts remain connected. Restarting the backend requires signing in again.
   - Existing records created before account isolation are retained with unknown ownership and hidden from all mailboxes and task lists. To recover them, set `LEGACY_DATA_OWNER_EMAIL` to their verified original owner's exact email and have that owner sign in. The login assigns previously unowned records to that account without moving records already assigned to another account. Leave the setting empty if ownership is unknown.
   - For an HTTPS deployment, configure `APP_ORIGIN` and `REDIRECT_URI` for the same public HTTPS origin. Serve the frontend and API through that origin and keep the backend on a single worker while Google connections are held in memory.

3. **Start the FastAPI Backend:**
   ```bash
   uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log
   ```
   API interactive docs: `http://localhost:8000/docs`

---

### 2. Frontend Setup

Use Node.js 20.19+ (20.x) or 22.12+. The Vite development server binds to `localhost` only.

1. **Install and Run Vite React Server:**
   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

2. Open `http://localhost:5173` in your browser and sign in with the configured account.

---

## 📡 API Reference Summary

| Endpoint | Method | Description |
|---|---|---|
| `GET /api/emails?folder=inbox` | GET | Fetch emails from Gmail (`inbox`, `sent`, `spam`, `trash`) |
| `POST /api/process` | POST | Analyze an owned email and prepare action proposals and a reply draft |
| `POST /api/ai-actions/{id}/approve` | POST | Execute the exact saved proposal after explicit confirmation with `{"confirmed": true}` |
| `POST /api/ai-actions/{id}/dismiss` | POST | Discard a pending proposal |
| `GET /api/tasks` | GET | List all tasks from PostgreSQL |
| `POST /api/tasks` | POST | Manually create task in PostgreSQL |
| `PUT /api/tasks/{id}` | PUT | Update task status or priority |
| `DELETE /api/tasks/{id}` | DELETE | Delete task |
| `GET /api/scheduled-meetings` | GET | 30-day upcoming meetings (with first 3 attendees + count) |
| `POST /api/compose` | POST | Generate AI email draft from subject |
| `POST /api/send` | POST | Dispatch email via Gmail API |
| `GET /auth/status` | GET | Check the current browser session (authenticated callers receive service status) |
| `POST /auth/url` | POST | Start an origin-bound Google OAuth login |
| `GET /auth/profile` | GET | Retrieve the verified identity and CSRF token |
| `POST /auth/logout` | POST | Revoke the browser session |

All mailbox, task, calendar, and AI routes require a valid application session. Mutating requests also require the `X-CSRF-Token` returned by the authenticated profile endpoint.

## Review AI proposals

Running AI analysis creates draft replies and reviewable meeting and task proposals. It cannot send messages, book calendars, or add tasks by itself. The legacy `auto_send: true` request is rejected.

Each proposal belongs to the current account and browser session, expires after 15 minutes, and can be approved or dismissed individually. Re-analyzing the same email supersedes its earlier pending proposals. Approval uses the saved arguments, validates them again and claims the action once before execution. Meeting times are shown in UTC, must be within configured weekday business hours, and are checked for availability immediately before booking. An unavailable or occupied calendar blocks the action without choosing a different time. Review and send replies using the existing editable confirmation dialog.

## Deployment and upgrades

Set SENDYBUDDY_HOME to an absolute private directory to override the Windows default above or the Linux XDG data directory (normally ~/.local/share/SendyBuddy). Restrict access to the service user. Keep it outside the repository and web root. Relative OAuth paths and the built-in SQLite filename resolve here.

Legacy installations with a project .env continue to use that directory. **Do not create a second configuration over existing data.** Back up the database and credentials securely, stop all backend and relay processes, and run the following from the project root for the default SQLite layout only.

~~~powershell
python -m backend.move_runtime
~~~

The utility asks for MOVE, checks the database, and relocates .env, credentials.json and tasks_fallback.db on the same volume. It refuses existing destination data. Restart the backend, sign in and verify your records. For custom paths or PostgreSQL, configure the private directory manually and keep DATABASE_URL pointed at the original database. Back up before starting an upgraded release. Startup applies ordered migrations in a transaction and records each version in sendy_schema. To roll back a schema change, stop the server and restore the matching database backup and code together.

Use one backend worker. Account connections and sliding rate windows live in process memory. Restarting clears them. Per minute each account gets 90 reads, 30 other writes, 12 AI requests and 10 combined sends or approvals. The client address also has a separate login budget of 20 and a general budget of 240. Respect HTTP 429 and Retry-After. The request cap is 16 MiB for sending (10 MiB decoded attachments) and 1 MiB elsewhere. A reverse proxy should enforce matching limits and trusted forwarding.

Gmail returns up to 50 messages per page by default (limit 1–100). Use Load more or pass next_cursor as the URL-encoded cursor for the same folder. A null cursor ends the list. Search filters loaded rows. Folder totals come from label counts plus local-only messages. Calendar follows all pages for the selected date range.

Direct pins live in requirements.txt and requirements-dev.txt. Regenerate both deployment locks together after dependency changes and run the test suite in a clean environment.

~~~powershell
uv pip compile requirements.txt --python-version 3.12 --universal --no-header --no-annotate -o requirements.lock
uv pip compile requirements-dev.txt -c requirements.lock --python-version 3.12 --universal --no-header --no-annotate -o requirements-dev.lock
~~~

## Authentication regression tests

```bash
python -m pip install -r requirements-dev.lock
python -m pytest -q tests
cd frontend
npm ci
npm test
npm run build
```

The Python suite uses a temporary SQLite database, disables external AI calls, and mocks Google login and email delivery in authenticated API tests.

## Browser security and privacy

External AI is off by default even when a model API key is configured. Review
[AI data use](docs/AI-DATA-USE.md) before enabling it. Each analysis or compose
request requires consent to send the listed fields to the approved destination.
Declining uses local rules and templates.

Local email copies and AI history expire after 30 days. The sidebar also offers
account-scoped manual deletion. Read [retention behavior](docs/LOCAL-DATA-RETENTION.md)
for timing, preserved records, sign-out behavior and backup limitations.

The backend exposes `/health/live` for process liveness and `/health/ready` for
database and schema readiness. These probes make no Google or AI calls.

Before future hosting, set `APP_ENV=production`. This rejects HTTP origins and
callbacks that do not match the application's HTTPS origin, restricts accepted
Host headers and disables public API documentation. The proxy must preserve the
public Host header. Trust forwarded headers only from the actual reverse proxy.
Frontend hosting headers and TLS still need deployment verification.

The protected email reader rebuilds a small set of formatting elements without loading sender HTML in a frame. Images stay blocked. Opening an HTTPS link or image requires confirmation and can disclose the visit to the destination. Non-HTTPS destinations are disabled. Review warnings for recipients, unusual files and possible private data are local heuristics. They cannot verify sender identity or scan attachments for malware.

Use **Hide workspace** before sharing your screen. The curtain conceals the current tab and preserves drafts. It is a display control only. Sign out before leaving a shared computer. The app warns during the last minute of a session and signs out after 15 minutes of inactivity. Save drafts before leaving. The server checks inactivity on access and accepts activity signals only with a valid session and CSRF token. Restart the backend and reload all tabs together when deploying this change.

Vite serves security headers in development and preview. A static build cannot set HTTP response headers itself. Configure your production HTTPS host to apply the following to the UI, including the SPA fallback, and proxy /api and /auth to FastAPI on the same origin.

~~~
Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; frame-src 'none'
Referrer-Policy: no-referrer
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
Permissions-Policy: camera=(), microphone=(), geolocation=()
~~~

## Pull request checks

The workflow also supports manual runs and runs weekly on the default branch.
Scheduled checks become active after this workflow change is published to that branch.

[SendyBuddy PR checks](.github/workflows/pr-checks.yml) runs on pull requests targeting dev or main. Opening, reopening, editing (including changing the target), marking ready for review or pushing new commits triggers the workflow. New runs cancel older runs for the same PR. See the PR Checks tab for individual logs.

| Check | What must succeed |
| --- | --- |
| Backend tests | Python 3.12 installs requirements-dev.lock, checks dependency compatibility and runs pytest with temporary SQLite and mocked providers. |
| Frontend tests | Node 24 installs frontend/package-lock.json with npm ci and runs npm test. |
| Production build | A fresh npm ci and npm run build produce a nonempty dist/index.html. |
| npm security audit | npm audit checks frontend runtime and development packages, failing at low severity or higher. |
| Python security audit | pip-audit checks pinned runtime and test dependencies from both lock files for the runner platform. |

Update the affected dependency and regenerate the relevant lock files when an audit fails. Rerun the checks after pushing the correction. The jobs use read-only repository access and do not require a real mailbox, production database or OAuth secrets. GitGuardian runs separately. This workflow verifies build output without deploying it. Running checks and requiring them for merge are separate GitHub settings.

## Database and mailbox reliability

Production uses explicit migrations and a restricted runtime database account.
See [database recovery](docs/DATABASE-RECOVERY.md) for encrypted backups, isolated
restore, verification and the mandatory restore review hold. See
[mailbox controls](docs/MAILBOX-CONTROLS.md) for per-message outcomes and native
Gmail restore semantics.
