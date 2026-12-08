# StudentPulse AI — Context and System Architecture

This section is suitable for the MCA project report and viva. It documents the current Flask/SQLite implementation; dashed or “future scope” items are not implemented features.

## Diagram 1 — Level 0 Context Diagram

![Level 0 context diagram showing the student, StudentPulse AI, optional AI endpoint, and browser-opened learning links](../static/images/architecture-context.svg)

The Level 0 process treats StudentPulse AI as one system and keeps internal modules and SQLite inside the system boundary.

### External data flows

- **Student → StudentPulse AI:** registration/login, profile and career-goal edits, skills and evidence, project/certificate details, growth-task updates, analytics and AI Coach requests.
- **StudentPulse AI → Student:** dashboard metrics, readiness and skill-gap explanations, rules-based suggestions, saved growth tasks, and optional AI Coach responses.
- **StudentPulse AI ↔ optional AI endpoint:** when configured, the server sends prompts with the selected career goal, role-skill names/levels, and chat messages; the provider returns chat text or proposed growth-plan tasks. Account identity, college, profile notes and skill evidence are excluded. The app does not persist chat history.
- **Student ↔ external learning websites:** recommendations currently provide Google skill-search links that the student opens in a browser. StudentPulse AI does not call YouTube, GitHub, Coursera, freeCodeCamp, Microsoft Learn, AWS Skill Builder, or other learning-platform APIs.

The AI client uses an OpenAI-compatible Chat Completions request format. The default configuration is OpenAI; there is no Gemini-specific client or verified Gemini integration in this release. A compatible endpoint can be configured through server environment variables, but Gemini support should not be claimed unless configured and tested separately.

### Editable Mermaid source

See [`diagrams/context-level0.mmd`](diagrams/context-level0.mmd).

## Diagram 2 — Internal System Architecture

![Internal StudentPulse AI architecture showing the frontend, Flask routes, implemented Python services, SQLite, optional AI endpoint, and unimplemented future scope](../static/images/architecture-internal.svg)

The current in-app architecture page also includes a live request-flow diagram for the REST API and optional AI path. The API-specific editable diagram is [`diagrams/api-readiness-flow.mmd`](diagrams/api-readiness-flow.mmd).

### Implemented components

1. **Frontend:** Jinja-rendered HTML, CSS and JavaScript. Chart.js renders analytics from values produced by Flask.
2. **Flask routes:** handle page requests, session-protected REST v1 endpoints, JSON AI endpoints, validation, CSRF, signed sessions and user ownership checks.
3. **Authentication and profile service:** registration/login, Werkzeug password hashes, profiles and account-scoped records.
4. **Career and skill-gap service:** role-to-skill targets, readiness scoring, gap priority and transparent Python rules. This is not a trained ML model.
5. **Growth-plan and task service:** starter/custom tasks, skill association, priority, estimate, optional deadline and completion activity.
6. **Projects and certifications:** account-scoped CRUD for portfolio evidence.
7. **Dashboard and analytics:** readiness, progress, saved activity, achievements, text-based proof signals, and chart aggregates are derived from SQLite. Assessment comparisons use the student's manually recorded score and confidence values.
8. **Assessments:** account-scoped create, edit, and delete for manually recorded scores, category, focused skill, date, and self-reported confidence.
9. **REST API v1:** read-only, account-scoped JSON endpoints for readiness, portfolio, roadmap, and analytics data. The OpenAPI 3.1 document is served at `/api/v1/openapi.json`; the signed-in API Explorer can try each endpoint.
10. **Optional AI Career Coach:** a server-side OpenAI-compatible API client for chat guidance, validated AI growth tasks, and opt-in analytics explanations. It is disabled without `AI_API_KEY`.
11. **SQLite:** current tables are `users`, `profiles`, `role_skills`, `skills`, `projects`, `certifications`, `assessments`, `tasks`, and `activities`.

## REST API v1

The read-only endpoints use the signed-in StudentPulse session cookie and return records belonging to that account. They are intended for same-origin app integrations and the in-app API Explorer; they do not issue API tokens or support cross-origin access.

| Endpoint | Returns |
| --- | --- |
| `GET /api/v1/readiness` | Role readiness, skill levels, recommendation summaries, and text-based evidence matches |
| `GET /api/v1/portfolio` | Saved projects and certifications |
| `GET /api/v1/roadmap` | Growth tasks, completion percentage, and weekly activity |
| `GET /api/v1/analytics` | Account-scoped chart aggregates for skills, assessments, activity, and goals |
| `GET /api/v1/openapi.json` | OpenAPI 3.1 schema for the REST endpoints and optional AI routes |

Unauthenticated data requests return JSON `401` responses. The OpenAPI schema is public and contains no student data. The v1 data endpoints are read-only. Existing AI `POST` routes are separate, require CSRF protection, and only call the configured provider when `AI_API_KEY` is set.

### Explicitly out of scope in the current implementation

There is no predictive machine-learning model, resume-analysis service, quiz-delivery engine, LMS/course catalog, persisted chat history, direct learning-provider API layer, faculty/admin role, or Gemini-specific API adapter. Students manually record assessment results; the app does not administer or verify tests. The internal diagram marks these as future scope rather than active modules.

## High-resolution exports

The diagrams are scalable vector SVGs (1600×900 and 1800×1200 viewBoxes). They can be inserted directly into PowerPoint or a report without raster-resolution loss. The source of truth for editing is the Mermaid files linked above and [`diagrams/internal-architecture.mmd`](diagrams/internal-architecture.mmd).
