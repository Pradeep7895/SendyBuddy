# Product Requirements Document (PRD)
## Autonomous AI Email & Calendar Assistant with Gmail, Google Calendar & PostgreSQL

---

### Document Control
- **Project Name:** AI Executive Email & Calendar Copilot
- **Document Version:** 1.0.0
- **Status:** Draft / Ready for Review
- **Target Architecture:** Python FastAPI Backend + React.js Frontend + PostgreSQL + Google Workspace APIs + Enterprise Generative Engine (OpenAI API Compatible)

---

## 1. Executive Summary & Vision

The **AI Executive Email & Calendar Copilot** is an enterprise-grade productivity assistant designed to eliminate email management friction. It connects directly with Gmail and Google Calendar via OAuth2 to autonomously ingest incoming messages, perform intent classification, extract operational entities and tasks, cross-reference calendar availability to suggest or auto-book meetings, track action items in PostgreSQL, validate critical decisions through a Supervisor Agent, and draft or dispatch contextual smart replies.

The system is resilient by design: it utilizes an enterprise Generative Engine endpoint (OpenAI compatible) for high-order natural language understanding, while maintaining strict deterministic regex and rule-based fallbacks to ensure uninterrupted operation during API downtime, quota exhaustion, or network disconnects.

---

## 2. System Architecture & High-Level Flow

```mermaid
flowchart TD
    subgraph Client ["Frontend: React.js (Port 3000 / 5173)"]
        UI_Sidebar["Folder Navigation (Counts, Folders)"]
        UI_List["Email List & Preview (Truncation, Badges)"]
        UI_Detail["Detail & Action Cards (Color Coded)"]
        UI_Compose["Compose Modal (AI Draft Generator)"]
        UI_Calendar["Scheduled Meetings View (30 Days)"]
    end

    subgraph API_Gateway ["Backend: FastAPI (Port 8000 / 8080 OAuth)"]
        AuthRouter["OAuth Handler (/auth, /oauth2callback)"]
        EmailRouter["Email API (/api/emails, /api/process)"]
        TaskRouter["Task API (/api/tasks)"]
        CalRouter["Calendar API (/api/scheduled-meetings)"]
        ComposeRouter["Compose API (/api/compose, /api/send)"]
    end

    subgraph AI_Core ["AI & Processing Pipeline"]
        Classifier["Intent & Urgency Classifier"]
        EntityExt["Entity Extractor (OpenAI + Regex Fallback)"]
        TaskExt["Task Extractor"]
        SlotFinder["CalendarSlotFinder (Free/Busy, 9AM-5PM)"]
        Supervisor["SupervisorAgent (Validation & Clarifications)"]
        SmartReply["SmartReplyGenerator (Templates & AI)"]
    end

    subgraph External_Services ["External & Storage Integrations"]
        GmailAPI["Gmail API v3 (session-bound OAuth2 credentials)"]
        GoogleCal["Google Calendar API v3"]
        GenEngine["Generative Engine (Company OpenAI Endpoint)"]
        PostgresDB[("PostgreSQL Database: tasks table")]
    end

    UI_List --> EmailRouter
    UI_Detail --> EmailRouter
    UI_Compose --> ComposeRouter
    UI_Calendar --> CalRouter
    UI_Sidebar --> EmailRouter

    EmailRouter --> GmailAPI
    EmailRouter --> AI_Core
    AI_Core --> GenEngine
    AI_Core --> GoogleCal
    AI_Core --> PostgresDB
    AuthRouter --> GmailAPI
    AuthRouter --> GoogleCal
```

---

## 3. Core Feature Requirements Breakdown

### 3.1 Google OAuth2 & Gmail Integration (Prompt 1, 19, 20)
* **Authentication Engine:**
  * Uses `google-auth-oauthlib` and `google-api-python-client`.
  * Scopes:
    * `https://www.googleapis.com/auth/gmail.modify`
    * `https://www.googleapis.com/auth/gmail.send`
    * `https://www.googleapis.com/auth/calendar`
    * `https://www.googleapis.com/auth/calendar.events`
  * Credential storage: Keep OAuth credentials in memory and bind them to the authenticated application session. Never deserialize token files.
  * OAuth Redirect URI: `http://localhost:8080/` (or designated callback on port 8080).
  * Template configuration: `credentials.json` template provided with explicit configuration instructions.
* **`GmailAPI` Class:**
  * `authenticate()`: Validates token, refreshes expired tokens, or launches OAuth local server flow.
  * `fetch_emails(folder='inbox', max_results=20)`: Retrieves emails categorized by folder (`inbox`, `sent`, `spam`, `trash`) including headers (`Subject`, `From`, `To`, `Date`), raw message body parsing (handling MIME parts, text/plain, text/html), and message snippet.
  * `send_replies(to, subject, body, in_reply_to, thread_id)`: Creates MIME email message with appropriate `In-Reply-To` and `References` headers and dispatches via Gmail API `messages.send`.
  * `send_email(to, subject, body)`: Standard outbound email dispatch for newly composed emails.

---

### 3.2 Google Calendar API v3 & Scheduling Engine (Prompt 2, 9, 10, 21)
* **`GoogleCalendarAPI` Class:**
  * `find_free_busy_slots(time_min, time_max, calendar_ids=['primary'])`: Queries Google Calendar `freeBusy.query` endpoint.
  * `create_calendar_event(summary, start_time, end_time, attendees, description, location)`: Inserts event via `events.insert`, dispatches Google Meet/invite notifications (`sendUpdates='all'`), returns event metadata and HTML link.
  * `query_upcoming_meetings(days=30)`: Retrieves all scheduled events across the next 30 calendar days, handling recurring instances and all-day events properly.
* **`CalendarSlotFinder` Class:**
  * Analyzes target date range extracted from emails.
  * Default constraint: Business hours (9:00 AM – 5:00 PM local time).
  * Evaluates current user busy periods from Google Calendar.
  * Proposes 3 non-overlapping alternative candidate slots of standard durations (default: 30 or 60 minutes).
  * Auto-selects the **first available slot** for immediate booking when auto-schedule triggers, while packing the remaining 2 alternatives into the generated email reply.

---

### 3.3 Natural Language Entity & Task Extraction (Prompt 3, 4, 6)
* **`EntityExtractor` Class:**
  * **Input:** Email subject + raw plain-text body.
  * **Extracted Entities:**
    * `dates` & `times`: Standardized to ISO 8601 (`YYYY-MM-DDTHH:MM:SS`).
    * Natural language parsing support: "tomorrow", "next Tuesday", "Monday at 3pm", "in two weeks" using `python-dateutil` and contextual email timestamp reference.
    * `duration`: Meeting length (e.g., 30m, 45m, 1h). Default fallback: 30 minutes.
    * `location`: Virtual (Google Meet, Zoom, Teams) or physical address / conference room.
    * `attendees`: List of email addresses or named parties parsed from headers and message text.
  * **Dual Engine Extraction:**
    1. Primary: Company Generative Engine (OpenAI API compatible) with structured JSON output schema.
    2. Fallback: Compiled Regular Expressions + dateutil parser if the LLM endpoint is unavailable or returns an invalid payload.
* **`TaskExtractor` Class:**
  * Identifies action items and commitments directed to or from the user.
  * Attributes extracted:
    * `title`: Concise summary of action item.
    * `description`: Detailed action requirement and context.
    * `owner`: Assignee (defaults to current user or mentioned colleague).
    * `due_date`: Standardized ISO date or `null` if unstated.
    * `priority`: Categorized into `high`, `medium`, or `low`.
    * `email_id`: Foreign key tracking the source message.

---

### 3.4 PostgreSQL Task Database (Prompt 5)
* **`TaskDatabase` Class:**
  * Managed via SQLAlchemy / psycopg2 with automatic connection pooling and resilient reconnection.
* **Schema Definition (`tasks` Table):**
  ```sql
  CREATE TABLE tasks (
      id SERIAL PRIMARY KEY,
      title VARCHAR(255) NOT NULL,
      description TEXT,
      owner VARCHAR(120),
      due_date TIMESTAMP WITH TIME ZONE,
      priority VARCHAR(20) DEFAULT 'medium', -- 'high', 'medium', 'low'
      status VARCHAR(50) DEFAULT 'pending',  -- 'pending', 'in_progress', 'completed'
      email_id VARCHAR(100),
      created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
  );
  ```
* **Required CRUD Operations:**
  * `create_task(task_data)`: Persists extracted task record.
  * `get_all_tasks(filter_status=None, filter_owner=None)`: Returns task collection ordered by priority and due date.
  * `update_task(task_id, update_fields)`: Modifies task properties (status, due date, owner).
  * `delete_task(task_id)`: Removes task item by primary ID.

---

### 3.5 AI Supervisor & Smart Reply Generator (Prompt 7, 8, 15)
* **Intent & Urgency Classification:**
  * Classifies message into:
    * Intent: `meeting`, `task`, `question`, `other`.
    * Urgency: `high`, `medium`, `low`.
  * Primary: LLM JSON prompt; Fallback: Weighted keyword heuristics.
* **`SupervisorAgent` Class (Quality & Safety Gatekeeper):**
  * **Validation Logic:**
    * Meeting Validation: Verifies presence of valid future date, defined time window, and at least one valid attendee email.
    * Task Validation: Flags tasks without an explicit owner or with ambiguous deadlines ("ASAP", "sometime soon").
  * **Clarification Engine:**
    * If ambiguity is detected, generates specific clarification questions (e.g., *"Did you mean 3:00 PM EST or PST?"*, *"Please confirm attendee email for Alex"*).
    * Prevents unauthorized calendar bookings or invalid task entries when confidence threshold (< 0.7) or safety checks fail.
* **`SmartReplyGenerator` Class:**
  * Dynamically constructs contextual email replies based on intent:
    * **Meeting Request:** Confirms scheduled slot (1st slot), lists alternative backup slots, embeds calendar invite link.
    * **Task Assignment:** Formal acknowledgment of action item, committed deadline, and owner.
    * **General Inquiry / Draft:** Synthesizes professional response based on email content or subject line prompt.
  * **Template Fallback Engine:** Employs pre-rendered deterministic templates if the Generative Engine is unreachable.

---

## 4. End-to-End Processing Workflow (Prompt 13, 14)

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Frontend
    participant API as FastAPI (/api/process)
    participant Gmail as GmailAPI
    participant AI as AI Engine & Extractor
    participant Cal as GoogleCalendarAPI & SlotFinder
    participant DB as TaskDatabase (PostgreSQL)
    participant Sup as SupervisorAgent
    participant Reply as SmartReplyGenerator

    User->>API: POST /api/process (email_id)
    API->>Gmail: Fetch full email content
    Gmail-->>API: Raw email (Subject, Body, Sender)
    
    API->>AI: Classify Intent & Urgency + Extract Entities
    AI-->>API: Intent, Dates, Times, Location, Attendees, Tasks
    
    API->>Sup: Validate extracted data
    alt Ambiguities / Missing Info Detected
        Sup-->>API: Flag warnings + Clarification questions
    else Data Valid
        Sup-->>API: Validation Passed
    end

    opt Intent == 'meeting' AND Validated
        API->>Cal: Check Free/Busy for target date range
        Cal-->>API: Free slots within 9 AM - 5 PM
        API->>Cal: Auto-book 1st available slot with attendees
        Cal-->>API: Event booked + Calendar link + 2 alternative slots
    end

    opt Tasks Extracted AND Validated
        API->>DB: Persist tasks to PostgreSQL
        DB-->>API: Task IDs confirmed
    end

    API->>Reply: Generate smart reply (AI or Template)
    Reply-->>API: Composed reply body
    API->>Gmail: Send reply email (In-Reply-To thread)
    Gmail-->>API: Sent confirmation

    API-->>User: Process Result JSON (Analysis, Actions, Links, Clarifications)
```

---

## 5. API Interface Specifications (Prompt 11, 12)

| Method | Endpoint | Description | Request Payload | Response Schema |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/auth/login` | Initiates Google OAuth2 web authorization | None | Redirect URL |
| `GET` | `/` or `/oauth2callback` | Receives OAuth authorization code on port 8080 | Query: `code`, `state` | HTML/JSON authorization status |
| `GET` | `/api/emails` | Fetches emails by folder category | Query: `folder` (`inbox`, `sent`, `spam`, `trash`), `limit` | `{ "emails": [EmailObject], "total": int }` |
| `POST` | `/api/process` | End-to-end autonomous analysis and execution | `{ "email_id": string, "auto_send": bool }` | `{ "analysis": {...}, "entities": {...}, "actions": {...}, "clarifications": [...] }` |
| `GET` | `/api/tasks` | Retrieves all tracked tasks | Query: `status`, `owner` | `{ "tasks": [TaskObject] }` |
| `POST` | `/api/tasks` | Manually creates or updates a task | `{ "title": "...", "due_date": "...", ... }` | `{ "task": TaskObject }` |
| `GET` | `/api/scheduled-meetings` | Fetches upcoming events for next 30 days | None | `{ "meetings": [CalendarEventObject] }` |
| `POST` | `/api/compose` | Generates AI draft email from subject/context | `{ "subject": string, "recipient": string, "notes": string }` | `{ "draft": string }` |
| `POST` | `/api/send` | Dispatches email via Gmail API | `{ "to": string, "subject": string, "body": string, "in_reply_to": optional }` | `{ "status": "sent", "message_id": string }` |

---

## 6. Frontend UI / UX Architecture (Prompt 16, 17, 18, 21, 22)

### 6.1 Layout Overview (Three-Column Responsive Grid)
* **Left Column — Navigation & Folders:**
  * Folder List: Inbox, Sent, Scheduled Meetings, Spam, Trash.
  * Real-time counters showing total/unread messages for each folder.
  * OAuth connection status badge (Connected / Disconnected).
* **Middle Column — Email List & Feeds:**
  * Header with search bar, folder switch indicator, and Refresh button.
  * Email cards displaying Sender, Subject, Date, and **truncated preview text (200 characters)**.
  * Active state highlighting for the currently selected email.
  * Loading skeletons/spinners for asynchronous fetching.
* **Right Column — AI Analysis & Automated Actions:**
  * **Color-Coded Status Cards:**
    * 🟦 **Blue Card (Analysis):** Intent badge (`meeting`, `task`, etc.), Urgency badge (`high`, `medium`, `low`), summary overview.
    * 🟧 **Orange Card (Extracted Entities):** Dates, times, estimated duration, parsed location, detected attendees.
    * 🟩 **Green Card (Automated Actions):** Confirmed calendar event with clickable Google Calendar link, created tasks with badges, sent reply status.
    * 🟥 **Red Card (Clarifications Needed):** Ambiguity warnings, missing fields flagged by `SupervisorAgent`, with user clarification prompt.
  * Interactive action buttons: "Run AI Analysis", "Resend Reply", "Adjust Slot".

### 6.2 Compose Experience & Floating Action Button (FAB)
* Prominent Floating Action Button (FAB) on bottom-right of the viewport.
* Interactive modal featuring:
  * Fields: `To`, `Subject`, `Prompt / Directives`.
  * **"Auto-Generate Body"** button: Communicates with `/api/compose` to draft a complete professional email using AI based on Subject and notes.
  * Editable preview canvas with markdown/plain text editing.
  * Dispatches via `/api/send`.

### 6.3 Scheduled Meetings View (Prompt 21)
* Dedicated view accessible from sidebar:
  * Displays all calendar events for the upcoming 30 days.
  * Formatted event cards showing:
    * Event summary / title.
    * Start and end times (supporting all-day events and timezone formatting).
    * Attendee avatars / pills: Displays the first 3 attendees + `+N more` counter.
    * Direct clickable calendar link opening event in Google Calendar.

### 6.4 Security & UX Polish (Prompt 22)
* **HTML Sanitization & Escaping:** All untrusted HTML email bodies are sanitized against XSS before rendering.
* **Notification System:** Toast notifications for success, warnings, API rate-limits, and errors.
* **Loading State Management:** Button disable states and spinners during LLM inferences and external API calls.

---

## 7. Technical Configuration & Dependencies (Prompt 19)

### 7.1 Python Backend Dependencies (`requirements.txt`)
```text
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
google-auth>=2.28.0
google-auth-oauthlib>=1.2.0
google-api-python-client>=2.122.0
python-dateutil>=2.9.0
openai>=1.14.0
psycopg2-binary>=2.9.9
sqlalchemy>=2.0.28
pydantic>=2.6.4
pydantic-settings>=2.2.1
python-dotenv>=1.0.1
email-validator>=2.1.1
```

### 7.2 Google Credentials Specification (`credentials.json`)
```json
{
  "installed": {
    "client_id": "YOUR_CLIENT_ID.apps.googleusercontent.com",
    "project_id": "your-gcp-project-id",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
    "token_uri": "https://oauth2.googleapis.com/token",
    "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
    "client_secret": "YOUR_CLIENT_SECRET",
    "redirect_uris": [
      "http://localhost:8080/",
      "http://localhost:8080/oauth2callback"
    ]
  }
}
```

### 7.3 Environment Variables (`.env.example`)
```ini
# Server Configuration
PORT=8000
OAUTH_PORT=8080
REDIRECT_URI=http://localhost:8080/

# Generative Engine / OpenAI Configuration
GENERATIVE_ENGINE_URL=https://api.openai.com/v1
GENERATIVE_ENGINE_API_KEY=
GENERATIVE_ENGINE_MODEL=gpt-4o-mini

# Database Configuration (PostgreSQL)
DATABASE_URL=postgresql://localhost:5432/email_copilot_langgraph_db

# Business Hours Config
BUSINESS_START_HOUR=9
BUSINESS_END_HOUR=17
DEFAULT_MEETING_DURATION=30
```

---

## 8. Error Handling & Fallback Matrix (Prompt 20)

| Error Scenario | Detection / Exception | System Reaction & Fallback Strategy |
| :--- | :--- | :--- |
| **OAuth `redirect_uri_mismatch`** | `google_auth_oauthlib.flow.OAuthError` | Catch during flow initialization; log explicit warning explaining required GCP console redirect URI configuration; instruct user to verify port 8080. |
| **Missing `credentials.json`** | `FileNotFoundError` | Check on startup; provide descriptive error logging and serve fallback warning in `/api/status`. |
| **Generative Engine Outage / Timeout** | `openai.APIConnectionError`, `openai.RateLimitError` | Seamlessly fall back to `EntityExtractor` regex parser and `SmartReplyGenerator` template engine. Return flag `"ai_fallback_triggered": true` in response. |
| **Gmail API Quota Limit** | `googleapiclient.errors.HttpError (429/403)` | Exponential backoff retry logic; inform UI with rate-limit toast warning; prevent repeated spam requests. |
| **Calendar Permission Error** | `googleapiclient.errors.HttpError (403)` | Log error with traceback; mark action card as red with explanation ("Calendar access insufficient; event draft saved"). |
| **PostgreSQL Connection Failure** | `psycopg2.OperationalError`, `SQLAlchemyError` | Catch and retry with backoff; log stack trace; queue or buffer tasks in memory temporarily with warning. |

---

## 9. Verification & Testing Strategy

1. **OAuth Verification:** Validate OAuth identity, granted permissions, and session-bound in-memory credential handling.
2. **Entity Extraction Verification:**
   * Test with clear meeting invitation text: *"Let's meet tomorrow at 3 PM for 45 mins at Room 4B with john@example.com"*.
   * Test LLM extraction vs Regex fallback when API key is intentionally invalid.
3. **Calendar Slot Finder Verification:**
   * Verify candidate slots fall exclusively between 9:00 AM and 5:00 PM.
   * Verify non-overlapping slots with existing calendar events.
4. **PostgreSQL Persistence:**
   * Verify schema creation and task insertion, retrieval, and status updates.
5. **Supervisor Validation Test:**
   * Input ambiguous meeting: *"Let's meet sometime next week"*.
   * Verify `SupervisorAgent` rejects auto-booking and flags clarification questions.
6. **Frontend UI Rendering:**
   * Verify 3-column layout responsiveness, color-coded action cards, FAB compose modal, and HTML escaping.

---

## 10. Implementation Phase Roadmap

* **Phase 1:** Core Authentication & Google APIs (`GmailAPI`, `GoogleCalendarAPI`, session-bound OAuth flow).
* **Phase 2:** Database & Storage Layer (PostgreSQL setup, `TaskDatabase` class, CRUD endpoints).
* **Phase 3:** AI Engine & Fallbacks (`EntityExtractor`, `TaskExtractor`, Regex fallbacks, `SupervisorAgent`, `SmartReplyGenerator`).
* **Phase 4:** Calendar Slot Scheduling & End-to-End Orchestration (`CalendarSlotFinder`, `/api/process` pipeline).
* **Phase 5:** FastAPI REST Endpoints & Error Handling (All `/api/*` endpoints, logging, error wrappers).
* **Phase 6:** React.js Frontend UI (3-column layout, color cards, Compose modal, Meetings view, Real-time status).

