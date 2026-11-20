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

### Implemented components

1. **Frontend:** Jinja-rendered HTML, CSS and JavaScript. Chart.js renders analytics from values produced by Flask.
2. **Flask routes:** handle page requests, JSON AI endpoints, validation, CSRF, signed sessions and user ownership checks.
3. **Authentication and profile service:** registration/login, Werkzeug password hashes, profiles and account-scoped records.
4. **Career and skill-gap service:** role-to-skill targets, readiness scoring, gap priority and transparent Python rules. This is not a trained ML model.
5. **Growth-plan and task service:** starter/custom tasks, skill association, priority, estimate, optional deadline and completion activity.
6. **Projects and certifications:** account-scoped CRUD for portfolio evidence.
7. **Dashboard and analytics:** readiness, progress, weekly activity and achievements are calculated from saved SQLite records.
8. **Optional AI Career Coach:** a server-side OpenAI-compatible API client for chat guidance and validated AI-generated growth tasks. It is disabled without `AI_API_KEY`.
9. **SQLite:** current tables are `users`, `profiles`, `role_skills`, `skills`, `projects`, `certifications`, `tasks`, and `activities`.

### Explicitly out of scope in the current implementation

There is no predictive machine-learning model, resume-analysis service, quiz/assessment service, LMS/course catalog, course-progress or quiz-result tables, persisted chat history, direct learning-provider API layer, or Gemini-specific API adapter. The internal diagram marks these as future scope rather than active modules.

## High-resolution exports

The diagrams are scalable vector SVGs (1600×900 and 1800×1200 viewBoxes). They can be inserted directly into PowerPoint or a report without raster-resolution loss. The source of truth for editing is the Mermaid files linked above and [`diagrams/internal-architecture.mmd`](diagrams/internal-architecture.mmd).
