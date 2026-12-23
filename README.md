# StudentPulse AI

A Flask career-readiness platform that uses SQLite for local development and supports PostgreSQL deployments. It helps students identify role-specific skill gaps, build evidence, follow a growth plan, and review progress through data-backed analytics.

**GitHub repository:** <https://github.com/Arjun-kashyap982/StudentPulseAI>

**Live application:** <https://studentpulse-ai-gamma.vercel.app/>

## AI Fundamentals Project Submission

**Project title:** StudentPulse AI

**Project challenge:** How can a student connect a chosen career role and their recorded progress to a clear, transparent next step?

**Solution:** StudentPulse AI converts a student's selected role, recorded proficiency, evidence, and assessment history into transparent readiness scores, prioritized skill gaps, recommended growth tasks, and visual progress analytics.

**Technology stack:**

- Python and Flask
- SQLite and PostgreSQL
- Jinja templates, HTML, CSS, and JavaScript
- Chart.js for account-scoped visualizations
- Optional Google Gemini API (`google-genai` SDK, default `gemini-helium`) + legacy OpenAI-compatible fallback

**Main outputs:**

- Role readiness and skill-gap reports with interactive SVG dependency graph
- Data-backed dashboard, 3-step student onboarding, and actionable milestones
- Personalized growth plans, learning calendar, and project/certification evidence
- Assessment history, confidence calibration, and readiness trend charts
- Gemini-powered Career Advisor with transparent rules-based fallback and faculty cohort mentoring showcase
- Gemini-powered Mock Interview Studio (7 categories including Behavioral + rubric scoring + interview performance summary + rules-based practice fallback)

**Repository contents:** complete source code, database initialization and migration logic, HTML/CSS/JavaScript assets, Mermaid and SVG architecture diagrams, documentation, and integration tests. Project report material is available in [docs/architecture.md](docs/architecture.md); ESE objective, evaluation, and integration evidence is in [docs/ese-evidence-and-evaluation.md](docs/ese-evidence-and-evaluation.md), with editable architecture sources in [docs/diagrams/](docs/diagrams/).

**Viva-ready scope:** The implementation uses deterministic, rules-based scoring rather than a predictive machine-learning model. Career Advisor is rules-based; optional provider-backed features generate growth tasks, analytics explanations, and mock-interview questions/evaluations. No API key is stored in the browser or application database.

## Run on Windows

1. Install Python 3.10+.
2. Double-click `run.bat` from File Explorer, or open PowerShell in this project folder and run:

   ```powershell
   .\run.bat
   ```

   The script creates `.venv` and installs dependencies if needed. The first local startup generates a private `.env` secret key that is reused on later launches.
3. Open <http://127.0.0.1:5000>.

In development, Flask creates `instance\studentpulse.sqlite3`, seeds the sample student profile, and creates a faculty test account on first startup. The faculty account has no assigned students. On login, **Keep me signed in on this device** creates a signed session cookie that lasts up to 30 days; uncheck it for a browser-session-only login. The `.env` secret is local-only and ignored by Git. Production defaults disable debug mode, demo account seeding, and public faculty registration. Existing signed-in browsers will need to log in once after upgrading because the new session-version check intentionally rejects older cookies.

To restore the demo profile, sign in as the demo account and choose **Settings → Reset demo data**, or run:

```powershell
.\.venv\Scripts\python.exe -m flask --app app reset-demo
```

### Career Advisor, Gemini API setup, and rules-based fallback

StudentPulse AI integrates **Google's official Gemini API** using the supported **`google-genai` Python SDK** (`client.interactions.create`, default model **`gemini-helium`**). API calls happen strictly server-side with `store=False`, explicit timeouts, strict prompt/response limits, `attempts=1` (no automatic cost-multiplying retries), and zero exposure of keys in frontend code, logs, or API responses.

**Features powered by Google Gemini (when `GEMINI_API_KEY` is configured):**

- **Career Advisor** (`/career-advisor`): personalized MCA/college career guidance, plain-language skill-gap explanations, practical project ideas, learning roadmaps, and multi-turn conversational context. Never invents achievements, certifications, or skills not present in your saved profile. Falls back automatically to the transparent rules-based advisor when unavailable.
- **Mock Interview Studio** (`/mock-interview`): tailored question generation across 7 categories (`Technical`, `HR`, `Behavioral`, `Project-based`, `DSA/Coding`, `Resume-based`, `Situational`) and 3 difficulty levels (`Beginner`, `Intermediate`, `Advanced`); rubric evaluation (`relevance`, `correctness`, `clarity`, `completeness`); constructive feedback; improved sample answer framed as *one possible approach*; recommended practice topics; follow-up question; and **final interview performance summary** (`POST /api/ai/mock-interview/summary`). Static rules-based practice mode and deterministic summary remain available as fallbacks.
- **AI Growth Plan** (`/growth-plan`): personalized task generation including a **weekly & daily plan** focus mode with milestones and priority explanations. Additive only — existing tasks and completion history are never overwritten.
- **Analytics Insights** (`/analytics`, Dashboard): three grounded observations generated from saved readiness, skill-alignment, assessment, and weekly-task aggregates.

**How to obtain a Gemini API key:**

1. Visit **Google AI Studio** at <https://aistudio.google.com/apikey>.
2. Sign in with your Google account and click **Create API key**.
3. Copy the key securely — treat it like a password and never commit it to GitHub.

**Configure locally (`.env`):**

Copy `.env.example` to `.env` (already git-ignored) and set:

```dotenv
GEMINI_API_KEY=your-real-gemini-api-key
# Optional overrides:
# GEMINI_MODEL=gemini-helium
# GEMINI_TIMEOUT_SECONDS=30
```

Or in PowerShell for the current session:

```powershell
$env:GEMINI_API_KEY = "your-real-gemini-api-key"
.\.venv\Scripts\python.exe app.py
```

**Configure in Vercel Environment Variables:**

1. Open your project in the **Vercel Dashboard → Settings → Environment Variables**.
2. Add `GEMINI_API_KEY` (mark it sensitive / encrypted) for **Production** (and Preview/Development as desired).
3. Optionally add `GEMINI_MODEL=gemini-helium` and `GEMINI_TIMEOUT_SECONDS=30`.
4. **Redeploy** the project so serverless functions pick up the new variable.

**What happens when Gemini is unavailable (missing key, invalid key, timeout, quota/429, or network error):**

- The app **never crashes**, **never fabricates fake AI output**, and **never leaks API keys**.
- **Career Advisor** clearly displays a fallback indicator and returns transparent in-app rules-based guidance grounded in your saved career goal and skill gaps.
- **Mock Interview Studio** keeps the clearly labelled **Rules-Based Practice Mode (Not AI-Generated)** with static prompts, self-review checklist, and deterministic interview summary.
- **Growth Plan** and **Analytics** keep all deterministic scoring, adaptive rules-based tasks, charts, and Digital Twin diagnostics active.
- Students see friendly error messages with a Retry option instead of raw environment-variable instructions (admin configuration status lives under **Settings → Optional AI provider status**).

**Quota & cost notes:**

- Google AI Studio offers a free tier with rate and daily quota limits that vary by model and account tier; check your current limits in Google AI Studio.
- StudentPulse AI sends privacy-minimized context (no student name, email, college, or external URLs), enforces strict prompt/output caps, applies per-IP Flask-Limiter rate limits (`RATE_LIMIT_AI_*`), and disables automatic SDK retries (`attempts=1`) to prevent unexpected quota exhaustion or cost spikes.
- If `GEMINI_API_KEY` is unset, the app still honors the legacy OpenAI-compatible variables (`AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`) for backward compatibility.

Provider prompts treat user-supplied content as untrusted data and request constrained text or JSON (using Gemini structured `response_format` JSON schemas when active); outputs are validated strictly before display or persistence. Chat retention is account-scoped and opt-in cleanup is described below.

### Student data and retention

The configured SQLite or PostgreSQL database stores account name and email, a Werkzeug password hash, role and verification/session-version fields; profile and academic/career details; skill levels and evidence; project and certification records; manually entered assessments and self-reported confidence; growth tasks and activity; faculty feedback; and per-account Career Advisor conversations. Passwords are never stored in plaintext. Email-verification and password-reset tokens are high-entropy, one-time values; only their SHA-256 hashes and expiry/consumption metadata are stored. Faculty student records remain limited to explicitly assigned students.

Career Advisor conversation history is retained until a student clears a thread, deletes their account, or an administrator configures and runs the opt-in cleanup described above. No automatic purge runs at startup. Career Advisor messages are not sent to an external AI provider. Other student records are retained until the student deletes their account or an operator handles them under the deployment's retention policy. Email and optional AI-provider services are external processors when configured; review their policies and contract terms before sending real student data.

### Public Entry Page & Guest Demo Mode

Opening `/` without logging in opens the **Welcome Entry Page** (`"Your Journey. Your Skills. Your Future."`) with a one-click **Start Your Journey →** button that enters the **read-only Public Guest Demo Mode** (`/demo/dashboard`). Guest Demo Mode is backed by an isolated in-memory SQLite database (`PRAGMA query_only = ON`) with strictly fictional sample data (`@studentpulse.invalid`) and zero fake `example.com` links.

| Route | Access | Purpose |
| --- | --- | --- |
| `/` | Public | Modern welcome entry page with one-click Guest Demo button |
| `/demo/dashboard` | Public (read-only) | Sample student dashboard (`58%` readiness) |
| `/demo/skills`, `/demo/gap-analysis` | Public (read-only) | Sample skills, retention, and SVG dependency graph |
| `/demo/projects`, `/demo/certifications`, `/demo/assessments` | Public (read-only) | Sample portfolio and assessment diagnostics |
| `/demo/growth-plan`, `/demo/analytics` | Public (read-only) | Sample growth timeline, charts, and What-If simulator |
| `/demo/career-advisor` | Public (stateless) | Rules-based Career Advisor (`POST /demo/api/chat`, zero DB writes) |
| `/demo/faculty`, `/demo/faculty/students/<id>` | Public (read-only) | Sample faculty cohort dashboard & student reports |
| `/login`, `/register`, `/forgot-password` | Public | Private account authentication & optional password recovery |
| `/onboarding` | Authenticated (Student) | 3-step setup wizard (role, skills, weekly goal) with skip/resume & idempotent upsert |
| `/dashboard`, `/skills`, `/faculty`, `/api/v1/*` | Authenticated | Full read/write account-scoped student & faculty workspace |

No login, registration, or `SEED_DEMO_DATA=1` is required for public exploration. Login and Register pages include an **`Explore Demo (read-only)`** link, and Guest Demo Mode provides an **`Exit demo`** link returning to `/`. All guest page routes are `GET`-only (`POST`/`PUT`/`PATCH`/`DELETE` return `405`), write controls are omitted in HTML and replaced with sign-in prompts, and private student/faculty accounts and routes remain fully protected. `API Explorer` and `System Architecture` are intentionally excluded from student, faculty, guest, Settings, and command-palette navigation (their source files and routes remain preserved in the repository for future developer/portfolio demonstrations). The original marketing landing page remains at `/landing`.

### Visual identity & responsive design

Internal workspace pages follow the approved purple/lavender brand system aligned with the landing page: deep navy sidebar (`#17152D`), soft lavender canvas (`#F2EEFF`), white cards (`#FFFFFF`), crisp lavender borders (`#E7DFFF`), primary purple (`#7656E8`, hover `#6242D5`), dark plum headings (`#292044`), and muted secondary text (`#77718A`), with full dark-mode support and responsive breakpoints across desktop, laptop, tablet, and mobile.

### Rules-Based Features vs. Gemini AI Features

| Feature | Engine | Requires `GEMINI_API_KEY`? |
| --- | --- | --- |
| Role readiness scoring (`58%` sample) & Skill Gap Map | Deterministic rules | **No** |
| Analytics charts, Digital Twin, calibration & retention | Deterministic SQL aggregates | **No** |
| What-If readiness simulator | Client-side calculation | **No** |
| Adaptive growth plan & interventions | Deterministic rules | **No** |
| Faculty cohort analytics & mentoring reports | Deterministic SQL aggregates | **No** |
| Career Advisor (`/career-advisor`) | Google Gemini (`gemini-helium`) + rules-based fallback | Optional |
| Mock Interview Studio (questions, rubric eval & summary) | Google Gemini (`gemini-helium`) + static practice fallback | Optional |
| AI Growth Plan (weekly/daily roadmap generator) | Google Gemini (`gemini-helium`) | Optional |
| AI Analytics Insights synthesis | Google Gemini (`gemini-helium`) | Optional |

### Email verification and password recovery

Mandatory email verification is disabled so newly registered users can log in immediately without SMTP configuration, and existing unverified accounts (`email_verified=0`) can also log in. Password hashing (Werkzeug), `session_version` invalidation on password change/reset, CSRF protection, rate limiting, and role-based access control remain fully enforced.

Password recovery (`/forgot-password`, `/reset-password`) uses one-time SHA-256-hashed tokens that expire after one hour and requires outbound SMTP configuration when sending reset emails:

```text
MAIL_SERVER=<SMTP hostname>
MAIL_PORT=587
MAIL_USERNAME=<SMTP username, if required>
MAIL_PASSWORD=<SMTP password, if required>
MAIL_DEFAULT_SENDER=StudentPulse AI <no-reply@example.com>
MAIL_USE_TLS=1
MAIL_USE_SSL=0
PUBLIC_BASE_URL=https://your-public-hostname
```

In production, use HTTPS for `PUBLIC_BASE_URL` and TLS or SSL for SMTP. Without SMTP, registration and login still work normally; password recovery simply displays a neutral info message. Tests use an in-process mail capture and never send real email.

### Development demo data

When `SEED_DEMO_DATA` is enabled, the login page provides demo-fill buttons for the seeded student and faculty accounts. Demo seeding is disabled in production. The demo profile name, certificate issuer, project URLs, and activity are sample information; links use `example.com` and do not claim to be real credentials or hosted work.

## Features

- Immediate registration and login (no mandatory email verification or SMTP required), logout, optional SMTP hashed one-time password recovery, Werkzeug password hashing, and account-scoped data.
- Public read-only Guest Demo Mode (`/`, `/demo/*`, `/demo/faculty`) backed by an isolated in-memory sample database with no access to real user records.
- Password changes and resets invalidate existing sessions. Account deletion requires the current password and an explicit `DELETE` confirmation, then removes associated records.
- Student profile (including programming languages), career-goal selection, role requirements, and proficiency/evidence management.
- Skills CRUD, including edit and delete.
- Transparent gap analysis with strong, developing, and missing skill categories.
- Rules-based recommendations grounded in role requirements, recorded skills, and project evidence.
- Skill proof map that connects role skills to profile evidence notes and exact mentions in project technologies or certification names. Matches are useful signals, not verification.
- Private assessment log with score and confidence history, skill-focused trends, monthly performance charts, and assessment CRUD.
- Database-backed analytics: skill and career-signal radar charts, activity area chart and heatmap, assessment trends, goal progress, and growth-plan completion.
- Interactive what-if readiness simulator. Slider changes are client-side only and never update saved skill levels.
- Optional provider-generated analytics explanations, growth plans, and mock interview questions/evaluations; the provider key stays server-side and responses are validated.
- Deterministic readiness, recommendations, interventions, and adaptive tasks remain available when AI is unconfigured or unavailable. They are labeled as rules-based rather than AI-generated.
- Career Advisor conversations are handled by Flask and saved per account in the configured SQLite or PostgreSQL database. Provider-generated growth plans are a separate feature and are validated before use. Conversation retention cleanup is opt-in.
- Generated starter growth plans, editable custom tasks, priorities, estimates, completion tracking, and activity history.
- Optional task deadlines, overdue/upcoming dashboard lists, editable weekly learning goals, and rolling seven-day completion tracking.
- Add/edit/remove projects and certifications; profile data is used as career evidence.
- Data-backed dashboard and analytics charts for skill alignment, task completion, and daily activity over the last seven days.
- Data-derived milestone achievements and a System Architecture page explaining data flow and the optional AI boundary.
- Session-protected, read-only REST API for readiness, portfolio, roadmap, and analytics data, documented with OpenAPI 3.1 and an interactive API Explorer.
- Animated progress flow and architecture diagrams with reduced-motion support.
- Responsive dark dashboard, status messages, confirmation dialogs, and empty states.
- A labeled demo profile and reset workflow.

## Project structure

```text
app.py                    Flask entry point
run.bat                   One-click Windows setup and local launcher
api/index.py              Vercel WSGI entry point
pythonanywhere_wsgi.py    PythonAnywhere WSGI entry point
vercel.json               Vercel routing and build configuration
studentpulse/
  __init__.py             App factory, configuration, and CLI commands
  db.py                   SQLite/PostgreSQL schemas, migrations, seed data, and DB helpers
  database.py             SQLite/PostgreSQL connection compatibility
  routes.py               Authentication, student, faculty, and API routes
  account_security.py     Verification, password recovery, and account lifecycle logic
  mailer.py               Configured email delivery
  extensions.py           Shared Flask extensions, including rate limiting
  ai.py                   Optional provider client and response validation
  services.py             Readiness, recommendations, analytics, and evidence calculations
templates/                Jinja pages, including Career Advisor, faculty, and interview workflows
static/css/               Responsive application styles and reduced-motion behavior
static/js/                Navigation, charts, API Explorer, Career Advisor, and growth-plan behavior
static/images/            Architecture diagrams and local SVG illustrations
docs/                     Architecture notes and editable Mermaid diagrams
scripts/                  SQLite-to-PostgreSQL migration utility
tests/                    SQLite-focused integration tests and opt-in PostgreSQL workflows
instance/                 Local SQLite database (created at runtime; not committed)
```

## Readiness algorithm (viva explanation)

Each career pathway has a small, editable-in-code list of required skills and target levels. Beginner, Intermediate, and Advanced are represented as 1, 2, and 3. For each required skill:

`skill score = min(student level / target level, 1) × 100`

A missing skill has level 0 and therefore scores 0. Readiness is the arithmetic mean of the required-skill scores, rounded to the nearest whole percentage. A level above the target cannot earn more than 100% for that skill. A gap is **Strong** when the current level meets the target, **Developing** when it is present but below target, and **Missing** when it has not been recorded. A missing skill with a target of Intermediate or Advanced is marked High priority; other gaps are Medium. The gap page shows the reason each role skill matters.

The dashboard and gap-analysis recommendations, readiness scores, Career Advisor responses, interventions, and adaptive plan suggestions are transparent, deterministic rules; they are not generated by an LLM. Optional provider-backed features are generated growth plans, analytics explanations, and mock-interview question generation/evaluation. Provider responses are validated, and failures do not produce invented fallback answers. Analytics and interview prompts exclude account identity, college, profile notes, project text, and certificate details; the interview answer itself is sent when required for evaluation. To enable provider-backed features, set `AI_API_KEY` in the server environment; `AI_BASE_URL`, `AI_MODEL`, and `AI_TIMEOUT_SECONDS` configure an OpenAI-compatible endpoint, model, and bounded request timeout. The API key is never sent to the browser or stored in the application database. Career Advisor chat is handled locally and does not use this key. Review your provider's privacy and retention policies before enabling external processing.

## Pages

Landing, welcome entry, registration, login, 3-step onboarding, dashboard, profile, career goals, skills, skill gap analysis, Career Advisor, growth plan, projects, certifications, assessment log, progress intelligence, mock interview studio, faculty dashboard and assigned-student reports, and settings. Protected pages require login. *(Note: `API Explorer` and `System Architecture` are intentionally omitted from normal student, faculty, and guest navigation; their source files remain preserved in the repo for future developer use.)*

## REST API

The read-only `/api/v1` endpoints use the signed-in StudentPulse session and return only the current account's data:

- `GET /api/v1/readiness` returns role alignment, skill levels, recommendations, and the proof map.
- `GET /api/v1/portfolio` returns saved projects and certifications.
- `GET /api/v1/roadmap` returns growth tasks and weekly activity.
- `GET /api/v1/analytics` returns chart-ready, account-scoped skill, activity, assessment, and goal aggregates.
- `GET /api/v1/openapi.json` serves the OpenAPI 3.1 schema.

Open **API Explorer** after signing in to try each endpoint. The OpenAPI document is public; student data endpoints return JSON `401` without a valid session. These v1 endpoints are read-only. The Career Advisor chat `POST` endpoint is rules-based and does not require a provider key; other provider-backed generation endpoints require CSRF protection and a configured server-side provider.

## Context diagram and system architecture

The diagrams below describe the **implemented release**, not the proposed future features. The SVGs are scalable vector exports suitable for PowerPoint and project reports. Editable Mermaid sources and scope notes are in [docs/architecture.md](docs/architecture.md) and [docs/diagrams/](docs/diagrams/).

### Level 0 context diagram

![StudentPulse AI Level 0 context diagram](static/images/architecture-context.svg)

### Internal system architecture

![StudentPulse AI internal system architecture](static/images/architecture-internal.svg)

## Tests

Run the full test suite from the project root with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The ESE evidence document records the current automated result, source-backed career-readiness framing, evaluation limitations, integration status, and verifiable Copilot commit evidence: [`docs/ese-evidence-and-evaluation.md`](docs/ese-evidence-and-evaluation.md).

PostgreSQL workflow tests are opt-in. Point `TEST_DATABASE_URL` only at a disposable PostgreSQL database (never production) and run:

```powershell
$env:TEST_DATABASE_URL = "postgresql://USER:PASSWORD@TEST-HOST/DATABASE?sslmode=require"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_postgres.py -v
```

Without `TEST_DATABASE_URL`, the PostgreSQL schema/query-translation tests still run, but the live database workflow tests are skipped. The test suite does not verify a hosted Neon/Vercel deployment or connect to a Redis service; validate those integrations separately against disposable/staging services.

The assignment migration unit tests use temporary SQLite databases and mocked PostgreSQL responses. For a live migration test, set `TEST_MIGRATION_DATABASE_URL` to a separate, disposable, empty PostgreSQL database whose name ends in `_migration_test`, then run:

```powershell
$env:TEST_MIGRATION_DATABASE_URL = "postgresql://USER:PASSWORD@TEST-HOST/studentpulse_migration_test?sslmode=require"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_migration.py -v
```

That test migrates fixture records and removes only the fixture users afterward; it leaves the created schema and role catalog in place. Dispose of the dedicated test database after use. Do not point either PostgreSQL test variable at production or a database containing records that must be preserved.

## SQLite to Neon PostgreSQL migration

The application supports SQLite for local development and PostgreSQL through `DATABASE_URL` for production.

Create a verified backup and run the source inspection without writing to PostgreSQL:

```powershell
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py --backup-only
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py --dry-run
```

After creating a Neon database and configuring `DATABASE_URL`, perform the real migration. The command creates the PostgreSQL schema additively if needed:

```powershell
$env:DATABASE_URL = "postgresql://USER:PASSWORD@POOLER-HOST/DATABASE?sslmode=require"
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py --database-url $env:DATABASE_URL
```

The migration script:

- Creates a timestamped backup under `backups/`, which is excluded from Git.
- Verifies SQLite integrity and foreign keys.
- Reports source row counts for each included table.
- Refuses to write into non-empty destination tables in its migration list (the seeded `role_skills` catalog is merged with conflict-ignore behavior); it does not provide a rerun/overwrite option.
- Preserves primary keys and relationships for the tables it migrates, including `faculty_student_assignments` and each assignment's `assigned_at` timestamp when that column is present. For older SQLite sources that predate the assignment table, the migration treats it as empty and does not create or infer assignments.
- Verifies migrated faculty/student assignment pairs, both user references, the composite primary key, the self-assignment check, the cascading foreign keys, and the student lookup index. The PostgreSQL schema is created additively; this verification does not replace a live migration test against a disposable PostgreSQL database.
- Never drops or truncates tables.
- Resets PostgreSQL ID sequences.
- Verifies destination counts and listed PostgreSQL foreign-key references.

Use the **pooled Neon connection URL** for Vercel. For a bulk migration, Neon may also offer a direct URL for the migration process. Do not put credentials in `.env.example`, source code, or GitHub.
The application opens a short-lived PostgreSQL connection per Flask request and closes it during request teardown; Neon’s pooled endpoint provides server-side pooling for Vercel’s serverless workers.

### Vercel configuration

In **Vercel Project Settings → Environment Variables**, configure:

```text
DATABASE_URL=<Neon pooled PostgreSQL connection URL>
APP_ENV=production
SECRET_KEY=<at least 32 random characters>
SEED_DEMO_DATA=0
ALLOW_FACULTY_REGISTRATION=0
FLASK_DEBUG=0
```

Apply `DATABASE_URL` to Production and, if needed, Preview and Development environments. Redeploy after saving the variable.

`RATELIMIT_STORAGE_URI` is optional. If it is unset, the app starts with Flask-Limiter's `memory://` backend and logs a warning. This keeps rate limiting enabled without an external Redis service, but the counters are temporary and local to each serverless instance. For shared, production-grade abuse protection, configure a Redis service as described below.

### Optional: configure Upstash Redis for shared rate limits

Flask-Limiter uses the Redis protocol, not Upstash's HTTP REST API:

1. Create an Upstash Redis database and open its Redis/RESP connection details.
2. Copy the TLS connection URL, which has the form `rediss://default:<password>@<host>:6379`. Use the URL supplied by Upstash; do not use `UPSTASH_REDIS_REST_URL` or `UPSTASH_REDIS_REST_TOKEN`.
3. In Vercel **Project Settings → Environment Variables**, optionally add `RATELIMIT_STORAGE_URI` with that full URL. Apply it to Production and to Preview/Development environments where you deploy.
4. Keep the value private, save it, and redeploy so new function instances receive it.

The application accepts `rediss://` and uses TLS through the Redis extra provided by `Flask-Limiter[redis]`. If a Redis URL is configured but Redis is unavailable, the app does not silently switch to memory: rate-limited requests fail instead. Check the Upstash endpoint, credentials and network availability.

## Production deployment baseline

The app supports PostgreSQL through `DATABASE_URL` and SQLite through `DATABASE_PATH`. Neon PostgreSQL is the recommended production database for Vercel. SQLite deployments need a persistent local disk and are best suited to a local or single-instance service. Serverless `/tmp` SQLite storage is not durable.

Set these private hosting environment variables before startup:

```text
APP_ENV=production
SECRET_KEY=<at least 32 random characters; generate 64 with Python secrets.token_hex(32)>
FLASK_DEBUG=0
SEED_DEMO_DATA=0
ALLOW_FACULTY_REGISTRATION=0
DATABASE_URL=<Neon pooled PostgreSQL connection URL>
TRUSTED_HOSTS=<your public hostname>
MAIL_SERVER=<SMTP hostname>
MAIL_PORT=587
MAIL_USERNAME=<SMTP username, if required>
MAIL_PASSWORD=<SMTP password, if required>
MAIL_DEFAULT_SENDER=StudentPulse AI <no-reply@example.com>
MAIL_USE_TLS=1
MAIL_USE_SSL=0
PUBLIC_BASE_URL=https://<your public hostname>
AI_CHAT_RETENTION_DAYS=0
```

Production startup still requires a strong `SECRET_KEY`, but Redis is optional. If `RATELIMIT_STORAGE_URI` is absent, the app logs a warning and uses temporary, per-instance memory storage. Those counters are not shared between serverless instances and reset when an instance restarts, so this fallback is not suitable for production-grade abuse protection on Vercel. Configure a shared managed Redis service with a TLS (`rediss://`) URL for consistent limits across instances. If an explicitly configured Redis service fails, requests do not fall back to memory. Rate-limit thresholds can be tuned with `RATE_LIMIT_*` environment variables; defaults and endpoint scopes are listed below.

The app forces debug off, disables sample/demo credentials, requires HTTPS cookies, and adds baseline security headers plus `/healthz` for a database readiness check. It also caps request bodies at 2 MiB. Do not enable sample-data seeding or public faculty registration for real student accounts. Create faculty users from a trusted deployment console using `flask --app app create-faculty`; it prompts for credentials without echoing the password.

SMTP is optional and only needed for outbound password-recovery emails (`/forgot-password`); registration and login work without SMTP or mandatory email verification. A positive `AI_CHAT_RETENTION_DAYS` value does not schedule deletion itself: configure a trusted scheduler to invoke `flask --app app purge-ai-chat` at the chosen cadence. With the default value `0`, the command is a no-op and existing conversations remain stored until a user clears them or deletes their account. No startup or migration code purges chat.

Limits use Flask's `REMOTE_ADDR`; configure the hosting proxy to provide the actual client address. Do not trust arbitrary client-supplied `X-Forwarded-For` values.

### Application rate limits

Limits are per client IP. They use shared Redis when `RATELIMIT_STORAGE_URI` is configured; otherwise they use temporary process-local memory, which is not shared between instances. Login counts failed attempts; registration counts all submissions. Password limits apply to password changes, AI limits apply to provider-backed endpoints, and the general API limit applies to account analytics/read endpoints.

| Environment variable | Default | Scope |
| --- | --- | --- |
| `RATE_LIMIT_LOGIN` | `5 per minute` | Failed login attempts |
| `RATE_LIMIT_REGISTRATION` | `5 per hour` | Registration submissions |
| `RATE_LIMIT_PASSWORD` | `5 per hour` | Password changes |
| `RATE_LIMIT_AI_CHAT` | `20 per hour` | Career Advisor conversations |
| `RATE_LIMIT_AI_GROWTH_PLAN` | `6 per hour` | AI growth-plan generation |
| `RATE_LIMIT_AI_ANALYTICS` | `12 per hour` | AI analytics explanations |
| `RATE_LIMIT_AI_INTERVIEW` | `10 per hour` | Mock interview question generation and evaluation |
| `RATE_LIMIT_EXPENSIVE_API` | `60 per minute` | Readiness, portfolio, roadmap, analytics, and digital-twin API reads |

When `RATELIMIT_STORAGE_URI` is unset, rate limits use process-local memory storage and are not shared across instances. This is convenient for development and allows Vercel to run without an external Redis service, but it is not production-grade abuse protection on multi-instance/serverless deployments. Requests over the limit receive HTTP 429; API routes return a generic JSON message and browser routes show a retry message.

Faculty can access only students explicitly assigned by a trusted operator. After creating both accounts, grant or revoke access from the deployment console:

```text
flask --app app assign-student --faculty-email faculty@example.edu --student-email student@example.edu
flask --app app unassign-student --faculty-email faculty@example.edu --student-email student@example.edu
```

Assignments are not inferred or created during startup, including for demo accounts. An unassigned faculty account sees an empty cohort.

Before accepting real student information, configure managed backups and restore testing, TLS, monitoring/error alerts, SMTP, and a reviewed privacy/retention policy.

## Publish a demo on PythonAnywhere

1. Create a PythonAnywhere account and add a manual web app using a supported Python version. Treat this as a demo deployment, not a production service for real student records.
2. In a Bash console, clone the repository and install dependencies in a virtual environment. Replace `python3.13` with the Python version selected for the web app:

   ```bash
   cd ~
   git clone https://github.com/Arjun-kashyap982/StudentPulseAI.git
   cd StudentPulseAI
   python3.13 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. Set the web app's virtualenv to `/home/YOUR_USERNAME/StudentPulseAI/.venv`.
4. Open the WSGI configuration file from the Web tab. Replace its contents with `pythonanywhere_wsgi.py`, then set `STUDENTPULSE_PROJECT_DIR` to `/home/YOUR_USERNAME/StudentPulseAI`, set `APP_ENV=production`, and set a random `SECRET_KEY` before the `from app import app` line. Do not put that secret in this repository. Ensure `DATABASE_PATH` points to persistent storage if it is outside the checked-out project.
5. Optionally add `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` as private environment variables in the hosting service to enable provider-generated growth plans, analytics explanations, and mock-interview features. Career Advisor does not require a provider key. Reload the web app. Demo seeding is off in production by default; create a normal student account through registration. To use faculty features, provision faculty accounts from a trusted console with the `create-faculty` Flask command and explicitly assign each student with `assign-student`. Never use sample demo credentials for real data.

The included WSGI entry point requires a production `SECRET_KEY`, enables secure session-cookie settings, and enables CSRF protection on form submissions. PythonAnywhere account setup and its current free/paid limits are managed by the hosting provider; review them before relying on the service for long-term data.

## Limitations and future work

- The role catalog and skill targets are starter examples, not labor-market research or professional certification standards.
- The proof map uses exact text mentions in saved skill notes, project technologies, and certification names; missing or incorrect wording can create false negatives or matches. It does not verify a skill or credential.
- Assessment history is entered by the student; the app does not deliver quizzes or independently validate scores. Activity charts count saved account events, not study minutes.
- Self-reported proficiency and evidence are not independently verified; scores are guidance, not hiring predictions.
- Dashboard recommendations and Career Advisor guidance remain rules-based. Provider-generated growth tasks, analytics explanations, and mock-interview content require an API key and process the limited context described above.
- Chart.js and the typography are loaded from CDNs; data entry and server-rendered pages still work without those assets, but charts/fonts may not load offline.
- If a non-production Vercel run falls back to SQLite, its default database path is `/tmp/studentpulse.sqlite3`, which is temporary serverless storage. Production Vercel startup requires `DATABASE_URL`; use PostgreSQL for durable student accounts and progress.
- This is a student demonstration, not a fully operated production service. Production operations still require monitored SMTP and AI-provider configuration, scheduled retention cleanup if desired, managed backups, restore testing, and a reviewed privacy policy.

## Suggested viva demonstration

1. Sign in with the demo credentials and point out the DEMO PROFILE label.
2. Show the Software Developer pathway and its required skill target levels.
3. Open Skill Gap Analysis and explain the level ratio and arithmetic mean.
4. Add or edit a skill and show how the score and recommendation change.
5. Complete a growth task and show the dashboard and chart update from SQLite data.
6. Add a project/certification, then show the activity history and evidence.
7. Reset demo data from Settings and clarify that all suggestions are rules-based, not external AI output.
8. Show the weekly learning goal, complete a task, and point out that weekly progress, deadlines, and earned milestones come from saved records.
9. Open **System Architecture** to explain Flask, SQLite/PostgreSQL storage, deterministic Career Advisor guidance, and the separate optional provider-backed features.


---

## StudentPulse AI 2.0 Modules & Setup

### Provider-Independent AI Manager (`studentpulse/ai_providers/`)
Configure one or more providers server-side and control priority with `AI_PROVIDER_ORDER` (default: `gemini,groq,openrouter,ollama,openai_compatible`). Each provider is tried at most once per request (`attempts=1`).

**Strict cross-provider fallback policy (`AI_ALLOW_CROSS_PROVIDER_FALLBACK=0` by default):**
- When **disabled** (default `0`), if the primary configured provider (for example Google Gemini) fails, StudentPulse immediately falls back to transparent local rules-based guidance and **never** forwards prompts to Groq, OpenRouter, Ollama, or any other provider.
- Set `AI_ALLOW_CROSS_PROVIDER_FALLBACK=1` only if you explicitly opt in to cross-provider failover. Even when enabled, unconfigured providers are always skipped, each configured provider is tried once, and if all fail the app falls back to local rules.

- **Google Gemini** (`GEMINI_API_KEY`, default model `gemini-helium`, official `google-genai` SDK with `store=False`).
- **Groq** (`GROQ_API_KEY`, OpenAI-compatible; check current org-level limits in Groq Console).
- **OpenRouter** (`OPENROUTER_API_KEY` + `OPENROUTER_MODEL`; note underlying free-endpoint data/retention policies vary — enable training opt-out in OpenRouter privacy settings).
- **Ollama (local)** (`OLLAMA_ENABLED=1`, `OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`, `OLLAMA_MODEL=...` — local dev/demo only; not reachable from Vercel serverless).
- **Health & Usage Telemetry:** `GET /api/ai/providers/health` returns non-secret provider readiness and 30-day aggregate token/call counts (`ai_usage_logs`, zero prompts or responses stored).
- **Per-User Rate Limiting:** AI endpoints key limits by authenticated user ID (falling back to IP for anonymous requests) to prevent campus Wi-Fi NAT collisions.

### New Student Modules
- **Role Comparison** (`GET /career/compare`, `/career`): side-by-side comparison of any two pathways against saved skills.
- **Resume Builder, ATS-Style Checklist & JD Matcher** (`/resume-builder`, `/api/resume/analyze`, `/api/resume/match-jd`): print/PDF-ready resume draft, deterministic ATS-style heuristic score (**not** an employer ATS result), JD keyword overlap + optional AI tailoring tips, and gap-mapped coding practice tracks.
- **GitHub Portfolio Analyzer** (`/github-portfolio`, `/auth/github`): official GitHub REST API public scan (60 req/hr, cached 30 min) or optional OAuth (`read:user`, 5,000 req/hr, Fernet-encrypted token at rest). Never asks for passwords.
- **Smart Learning Hub** (`/learning`): curated official free courses ordered by skill gaps + optional YouTube Data API v3 search (`YOUTUBE_API_KEY`, cached 24h to preserve the 100 `search.list`/day quota) + self-marked progress strictly separated from external recommendations.
- **Jobs & Internship Tracker** (`/jobs`): real listings from Remotive (attributed, cached 30m), Arbeitnow (attributed, cached 30m), and optional Adzuna (`ADZUNA_APP_ID` / `ADZUNA_APP_KEY`). Never fabricates listings or salaries.

### Placement Officer Role & CLI Provisioning
Public registration cannot create `placement_officer` accounts. Provision and scope officers from a trusted console:

```powershell
.\.venv\Scripts\python.exe -m flask --app app create-placement-officer
.\.venv\Scripts\python.exe -m flask --app app grant-batch-access --officer-email officer@example.edu --department MCA --graduation-year 2027
.\.venv\Scripts\python.exe -m flask --app app revoke-batch-access --officer-email officer@example.edu --department MCA --graduation-year 2027
```

Placement officers access `/placement` and `/placement/export.csv` scoped strictly to their authorized `(department, graduation_year)` grants.
