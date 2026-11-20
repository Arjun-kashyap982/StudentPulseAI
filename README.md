# StudentPulse AI

A beginner-friendly Flask and SQLite career-readiness companion. Students maintain a profile, select a role, record skill proficiency and evidence, understand skill gaps, and track a personalized growth plan.

## Run on Windows

1. Install Python 3.10+.
2. Double-click `run.bat` from File Explorer, or open PowerShell in this project folder and run:

   ```powershell
   .\run.bat
   ```

   The script creates `.venv` and installs dependencies if needed. The first local startup generates a private `.env` secret key that is reused on later launches.
3. Open <http://127.0.0.1:5000>.

Flask creates `instance\studentpulse.sqlite3` and the clearly labeled demo account the first time the app starts. On login, **Keep me signed in on this device** creates a signed session cookie that lasts up to 30 days; uncheck it for a browser-session-only login. The `.env` secret is local-only and ignored by Git. Before deploying anywhere, set a private `SECRET_KEY` environment variable and turn off debug mode.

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
- Optional AI career-coach chat and AI-generated growth tasks, served by Flask and saved to SQLite.
- Generated starter growth plans, editable custom tasks, priorities, estimates, completion tracking, and activity history.
- Optional task deadlines, overdue/upcoming dashboard lists, editable weekly learning goals, and rolling seven-day completion tracking.
- Add/edit/remove projects and certifications; profile data is used as career evidence.
- Data-backed dashboard and analytics charts for skill alignment, task completion, and daily activity over the last seven days.
- Data-derived milestone achievements and a System Architecture page explaining data flow and the optional AI boundary.
- Responsive dark dashboard, status messages, confirmation dialogs, and empty states.
- A labeled demo profile and reset workflow.

## Project structure

```text
app.py                    Flask entry point
run.bat                   One-click Windows setup and local launcher
studentpulse/
  __init__.py             App factory, setup, and CLI command
  db.py                   SQLite schema, role catalog, demo data, activity helpers
  routes.py               Authentication and application routes
  ai.py                   Server-side AI provider client and growth-task validation
  services.py             Readiness and recommendation calculations
templates/                Reusable Jinja templates, including the architecture diagram
docs/                     MCA project-report architecture notes and editable Mermaid diagrams
static/css/style.css      Responsive dark UI
static/js/app.js          Navigation, role selection, confirmations, flash behavior
static/images/            Locally hosted, responsive career and empty-state SVG illustrations
tests/test_app.py         Focused integration tests
instance/                 Local SQLite database (created at runtime; not committed)
```

## Readiness algorithm (viva explanation)

Each career pathway has a small, editable-in-code list of required skills and target levels. Beginner, Intermediate, and Advanced are represented as 1, 2, and 3. For each required skill:

`skill score = min(student level / target level, 1) × 100`

A missing skill has level 0 and therefore scores 0. Readiness is the arithmetic mean of the required-skill scores, rounded to the nearest whole percentage. A level above the target cannot earn more than 100% for that skill. A gap is **Strong** when the current level meets the target, **Developing** when it is present but below target, and **Missing** when it has not been recorded. A missing skill with a target of Intermediate or Advanced is marked High priority; other gaps are Medium. The gap page shows the reason each role skill matters.

The dashboard and gap-analysis recommendations are transparent, deterministic rules. The optional AI Career Coach can answer questions using the student's selected role and role-skill levels, and generate 3–5 growth tasks saved to SQLite. To enable it, set `AI_API_KEY` in the server environment; `AI_BASE_URL` and `AI_MODEL` optionally select an OpenAI-compatible endpoint and model. The default model is `gpt-4o-mini`. The API key is never sent to the browser or stored in SQLite. AI calls send the selected career goal, skill names and levels, and (for chat) the chat messages; account identity, college, profile notes, and skill evidence are excluded. Review your provider's privacy and retention policies before enabling it. Without a configured key, the rest of the app continues to work and the coach displays setup guidance.

## Pages

Landing, registration, login, dashboard, profile, career goals, skills, skill gap analysis, growth plan, projects, certifications, progress & analytics, settings, and system architecture. Protected pages require login.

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

## Publish a demo on PythonAnywhere

The public source repository is <https://github.com/Arjun-kashyap982/StudentPulseAI>. The app uses SQLite, so keep its database inside your persistent PythonAnywhere home directory; do not put it in a temporary directory.

1. Create a PythonAnywhere account and add a manual web app using a supported Python version.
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
4. Open the WSGI configuration file from the Web tab. Replace its contents with `pythonanywhere_wsgi.py`, then set `STUDENTPULSE_PROJECT_DIR` to `/home/YOUR_USERNAME/StudentPulseAI` and set `SECRET_KEY` to the random value from step 2 before the `from app import app` line. Do not put that secret in this repository. Keep `APP_ENV` as `production`.
5. Optionally add `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` as private environment variables in the hosting service to enable the AI Career Coach. Reload the web app and open its PythonAnywhere URL. The SQLite database is created under the app's `instance/` folder and persists with the source checkout. The public demo login is `demo@studentpulse.ai` / `Demo1234!`; it is sample data and is intentionally not private.

The included WSGI entry point requires a production `SECRET_KEY`, enables secure session-cookie settings, and enables CSRF protection on form submissions. PythonAnywhere account setup and its current free/paid limits are managed by the hosting provider; review them before relying on the service for long-term data.

## Limitations and future work

- The role catalog and skill targets are starter examples, not labor-market research or professional certification standards.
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
