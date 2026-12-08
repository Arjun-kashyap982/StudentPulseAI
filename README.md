# StudentPulse AI

A Flask and SQLite career-readiness platform that helps students identify role-specific skill gaps, build evidence, follow a growth plan, and review progress through data-backed analytics.

**GitHub repository:** <https://github.com/Arjun-kashyap982/StudentPulseAI>

## AI Fundamentals Project Submission

**Project title:** StudentPulse AI

**Problem:** Students often need a clear, personalized answer to “What should I learn next?” for a chosen career role.

**Solution:** StudentPulse AI converts a student's selected role, recorded proficiency, evidence, and assessment history into transparent readiness scores, prioritized skill gaps, recommended growth tasks, and visual progress analytics.

**Technology stack:**

- Python and Flask
- SQLite
- Jinja templates, HTML, CSS, and JavaScript
- Chart.js for account-scoped visualizations
- Optional OpenAI-compatible Chat Completions API

**Main outputs:**

- Role readiness and skill-gap reports
- Data-backed dashboard and analytics
- Personalized growth plans and project/certification evidence
- Assessment history and readiness trend charts
- REST API documentation and interactive API Explorer
- Editable context and architecture diagrams

**Repository contents:** complete source code, database initialization and migration logic, HTML/CSS/JavaScript assets, Mermaid and SVG architecture diagrams, documentation, and integration tests. Project report material is available in [docs/architecture.md](docs/architecture.md), with architecture sources in [docs/diagrams/](docs/diagrams/).

**Viva-ready scope:** The implementation uses deterministic, rules-based scoring rather than a predictive machine-learning model. Optional AI features are limited to server-side coaching, growth-task generation, and explanations. No API key is stored in the browser or SQLite database.

## Run on Windows

1. Install Python 3.10+.
2. Double-click `run.bat` from File Explorer, or open PowerShell in this project folder and run:

   ```powershell
   .\run.bat
   ```

   The script creates `.venv` and installs dependencies if needed. The first local startup generates a private `.env` secret key that is reused on later launches.
3. Open <http://127.0.0.1:5000>.

In development, Flask creates `instance\studentpulse.sqlite3` and the clearly labeled demo accounts on first startup. On login, **Keep me signed in on this device** creates a signed session cookie that lasts up to 30 days; uncheck it for a browser-session-only login. The `.env` secret is local-only and ignored by Git. Production defaults disable debug mode, demo account seeding, and public faculty registration.

To restore the demo profile, sign in as the demo account and choose **Settings → Reset demo data**, or run:

```powershell
flask --app app reset-demo
```

### Optional AI features

The AI Career Coach is disabled unless you configure a provider key. In PowerShell, set the key before starting the Flask app:

```powershell
$env:AI_API_KEY = "your-provider-key"
python app.py
```

By default, the app uses the OpenAI API and `gpt-4o-mini`. Set `AI_BASE_URL` and `AI_MODEL` in the server environment to use a compatible provider. Never put a real key in `.env.example`, source control, or browser code. For a hosted deployment, configure these values as private environment variables in the hosting service.

The integration speaks the OpenAI-compatible Chat Completions protocol; it does not include a Gemini-specific client. Gemini can only be used if you configure a compatible endpoint and model. The AI Coach sends the selected career goal, role-skill names and levels, and chat messages to that provider. It excludes account identity, college, profile notes, and skill evidence. Chat messages are not saved to the app database.

### Faculty demo account

- **Email:** `demo@studentpulse.ai`
- **Password:** `Demo1234!`

The demo profile name, certificate issuer, project URLs, and activity are explicitly sample/demo information. Links use `example.com` and do not claim to be real credentials or hosted work.

## Features

- Registration, login, logout, Werkzeug password hashing, and account-scoped data.
- Student profile (including programming languages), career-goal selection, role requirements, and proficiency/evidence management.
- Skills CRUD, including edit and delete.
- Transparent gap analysis with strong, developing, and missing skill categories.
- Rules-based recommendations grounded in role requirements, recorded skills, and project evidence.
- Skill proof map that connects role skills to profile evidence notes and exact mentions in project technologies or certification names. Matches are useful signals, not verification.
- Private assessment log with score and confidence history, skill-focused trends, monthly performance charts, and assessment CRUD.
- Database-backed analytics: skill and career-signal radar charts, activity area chart and heatmap, assessment trends, goal progress, and growth-plan completion.
- Interactive what-if readiness simulator. Slider changes are client-side only and never update saved skill levels.
- Optional AI analytics explanations based on limited score summaries; the provider key stays server-side.
- Optional AI career-coach chat and AI-generated growth tasks, served by Flask and saved to SQLite.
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
studentpulse/
  __init__.py             App factory, setup, and CLI command
  db.py                   SQLite schema, role catalog, assessments, demo data, activity helpers
  routes.py               Authentication and application routes
  ai.py                   Server-side AI provider client and growth-task validation
  services.py             Readiness, recommendations, analytics, and evidence-map calculations
templates/                Reusable Jinja templates, assessment log, API Explorer, and diagrams
docs/                     MCA report notes and editable Mermaid architecture/API diagrams
static/css/style.css      Responsive premium UI, diagrams, and reduced-motion styles
static/js/app.js          Navigation, reveal motion, role selection, confirmations, flash behavior
static/js/api_explorer.js Same-origin REST API preview interactions
static/js/analytics.js    Charts, hypothetical readiness simulator, and optional AI insights
static/images/            Locally hosted, responsive career and empty-state SVG illustrations
tests/test_app.py         Focused integration tests
instance/                 Local SQLite database (created at runtime; not committed)
```

## Readiness algorithm (viva explanation)

Each career pathway has a small, editable-in-code list of required skills and target levels. Beginner, Intermediate, and Advanced are represented as 1, 2, and 3. For each required skill:

`skill score = min(student level / target level, 1) × 100`

A missing skill has level 0 and therefore scores 0. Readiness is the arithmetic mean of the required-skill scores, rounded to the nearest whole percentage. A level above the target cannot earn more than 100% for that skill. A gap is **Strong** when the current level meets the target, **Developing** when it is present but below target, and **Missing** when it has not been recorded. A missing skill with a target of Intermediate or Advanced is marked High priority; other gaps are Medium. The gap page shows the reason each role skill matters.

The dashboard and gap-analysis recommendations are transparent, deterministic rules. The optional AI Career Coach can answer questions and generate validated growth tasks. Analytics also offers an optional AI explanation using the selected role, role-skill levels, assessment categories, scores, confidence ratings, and focused-skill trend labels. It excludes account identity, college, free-text notes, project text, and certificate details. To enable AI, set `AI_API_KEY` in the server environment; `AI_BASE_URL` and `AI_MODEL` optionally select an OpenAI-compatible endpoint and model. The API key is never sent to the browser or stored in SQLite. Review your provider's privacy and retention policies before enabling it. Without a configured key, saved-data analytics and all non-AI features continue to work.

## Pages

Landing, registration, login, dashboard, profile, career goals, skills, skill gap analysis, growth plan, projects, certifications, assessment log, progress intelligence, API Explorer, settings, and system architecture. Protected pages require login.

## REST API

The read-only `/api/v1` endpoints use the signed-in StudentPulse session and return only the current account's data:

- `GET /api/v1/readiness` returns role alignment, skill levels, recommendations, and the proof map.
- `GET /api/v1/portfolio` returns saved projects and certifications.
- `GET /api/v1/roadmap` returns growth tasks and weekly activity.
- `GET /api/v1/analytics` returns chart-ready, account-scoped skill, activity, assessment, and goal aggregates.
- `GET /api/v1/openapi.json` serves the OpenAPI 3.1 schema.

Open **API Explorer** after signing in to try each endpoint. The OpenAPI document is public; student data endpoints return JSON `401` without a valid session. These v1 endpoints are read-only. The optional AI `POST` routes are documented separately and still require CSRF protection and server-side provider configuration.

## Context diagram and system architecture

The diagrams below describe the **implemented release**, not the proposed future features. The SVGs are scalable vector exports suitable for PowerPoint and project reports. Editable Mermaid sources and scope notes are in [docs/architecture.md](docs/architecture.md) and [docs/diagrams/](docs/diagrams/).

### Level 0 context diagram

![StudentPulse AI Level 0 context diagram](static/images/architecture-context.svg)

### Internal system architecture

![StudentPulse AI internal system architecture](static/images/architecture-internal.svg)

## Tests

Run the integration tests with:

```powershell
python -m unittest discover -s tests -v
```

## Production deployment baseline

The app currently uses SQLite; PostgreSQL is recommended for a real multi-user production service but is **not yet supported by this codebase**. Do not point `DATABASE_PATH` at a PostgreSQL URL. SQLite deployments need a persistent local disk and are best suited to a single application instance. Serverless `/tmp` storage is not durable.

Set these private hosting environment variables before startup:

```text
APP_ENV=production
SECRET_KEY=<at least 32 random characters; generate 64 with Python secrets.token_hex(32)>
FLASK_DEBUG=0
SEED_DEMO_DATA=0
ALLOW_FACULTY_REGISTRATION=0
DATABASE_PATH=<absolute path on persistent disk>
TRUSTED_HOSTS=<your public hostname>
```

Production startup refuses a missing or short secret, forces debug off, disables sample/demo credentials, requires HTTPS cookies, and adds baseline security headers plus `/healthz` for a database readiness check. The app also caps request bodies at 2 MiB. Do not enable sample-data seeding or public faculty registration for real student accounts. Create faculty users from a trusted deployment console using `flask --app app create-faculty`; it prompts for credentials without echoing the password.

Before accepting real student information, additionally configure managed backups and restore testing, TLS, monitoring/error alerts, and a privacy/retention policy. The present code still needs a PostgreSQL adapter and schema migration workflow before it can use PostgreSQL.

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
5. Optionally add `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` as private environment variables in the hosting service to enable the AI Career Coach. Reload the web app. Demo seeding is off in production by default; create a normal student account through registration. To use faculty features, provision faculty accounts from a trusted console with the `create-faculty` Flask command. Never use sample demo credentials for real data.

The included WSGI entry point requires a production `SECRET_KEY`, enables secure session-cookie settings, and enables CSRF protection on form submissions. PythonAnywhere account setup and its current free/paid limits are managed by the hosting provider; review them before relying on the service for long-term data.

## Limitations and future work

- The role catalog and skill targets are starter examples, not labor-market research or professional certification standards.
- The proof map uses exact text mentions in saved skill notes, project technologies, and certification names; missing or incorrect wording can create false negatives or matches. It does not verify a skill or credential.
- Assessment history is entered by the student; the app does not deliver quizzes or independently validate scores. Activity charts count saved account events, not study minutes.
- Self-reported proficiency and evidence are not independently verified; scores are guidance, not hiring predictions.
- Dashboard recommendations remain rules-based. AI-generated chat and growth tasks are clearly labeled; an external provider requires an API key and processes the limited context described above.
- Chart.js and the typography are loaded from CDNs; data entry and server-rendered pages still work without those assets, but charts/fonts may not load offline.
- The Vercel SQLite adapter stores its database under `/tmp`, which is temporary serverless storage; do not rely on Vercel for durable student accounts or progress. Use a persistent database integration before treating a hosted deployment as production.
- This is a student demonstration, not a fully operated production service. Account recovery, rate limiting, operational monitoring, backups, and a reviewed privacy policy remain future work.

## Suggested viva demonstration

1. Sign in with the demo credentials and point out the DEMO PROFILE label.
2. Show the Software Developer pathway and its required skill target levels.
3. Open Skill Gap Analysis and explain the level ratio and arithmetic mean.
4. Add or edit a skill and show how the score and recommendation change.
5. Complete a growth task and show the dashboard and chart update from SQLite data.
6. Add a project/certification, then show the activity history and evidence.
7. Reset demo data from Settings and clarify that all suggestions are rules-based, not external AI output.
8. Show the weekly learning goal, complete a task, and point out that weekly progress, deadlines, and earned milestones come from saved records.
9. Open **System Architecture** to explain Flask, SQLite, the deterministic readiness logic, and the optional AI provider.
