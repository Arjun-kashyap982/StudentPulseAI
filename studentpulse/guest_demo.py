"""Read-only Public Guest Demo Mode backed by an isolated in-memory SQLite database.

Security guarantees:
- Never reads from or writes to the real application SQLite/PostgreSQL database.
- Never sets g.user or creates a signed-in session.
- Uses strictly fictional sample accounts (@studentpulse.invalid, unusable password hash '!').
- Locks the in-memory database with PRAGMA query_only = ON immediately after seeding.
- All page routes are GET-only; private student/faculty routes keep full auth + RBAC.
"""

from contextlib import contextmanager
from datetime import date, timedelta
import re
import sqlite3

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from .db import ROLE_DESCRIPTIONS, ROLE_SKILLS, init_db
from .extensions import limiter
from .services import (
    LEVEL_LABELS,
    analytics_data,
    analyze_readiness,
    build_digital_twin,
    career_advisor_response,
    career_explorer,
    confidence_calibration,
    dashboard_data,
    evidence_map,
    faculty_dashboard_data,
    faculty_student_detail,
    get_profile,
    intervention_engine,
    recommendations,
    retention_monitor,
    skill_gap_graph_data,
    skill_management_data,
    study_streak_and_calendar,
)

guest = Blueprint("guest", __name__)

GUEST_STUDENT_ID = 1
GUEST_FACULTY_ID = 4
GUEST_ALLOWED_STUDENT_IDS = (1, 2, 3)

GUEST_STUDENT_USER = {
    "id": GUEST_STUDENT_ID,
    "name": "Aarav Sharma (Guest Demo)",
    "email": "aarav.guest@studentpulse.invalid",
    "role": "student",
}

GUEST_FACULTY_USER = {
    "id": GUEST_FACULTY_ID,
    "name": "Dr. Meera Nair (Demo Showcase)",
    "email": "faculty.showcase@studentpulse.invalid",
    "role": "faculty",
}

_ASSESSMENT_CATEGORIES = (
    "Technical",
    "Aptitude",
    "Communication",
    "Project",
    "Resume",
    "Interview",
)

# Exact internal links rewritten to /demo/* ONLY inside guest HTML responses.
_GUEST_LINK_MAP = (
    ("/dashboard", "/demo/dashboard"),
    ("/profile", "/demo/profile"),
    ("/career-advisor", "/demo/career-advisor"),
    ("/career", "/demo/career"),
    ("/skills", "/demo/skills"),
    ("/gap-analysis", "/demo/gap-analysis"),
    ("/growth-plan", "/demo/growth-plan"),
    ("/projects", "/demo/projects"),
    ("/certifications", "/demo/certifications"),
    ("/assessments", "/demo/assessments"),
    ("/analytics", "/demo/analytics"),
    ("/mock-interview", "/demo/mock-interview"),
    ("/architecture", "/demo/architecture"),
    ("/api-docs", "/demo/api-docs"),
    ("/faculty/students/", "/demo/faculty/students/"),
    ("/faculty", "/demo/faculty"),
)


def _rewrite_guest_html(html):
    # Replace faculty CSV export link directly so guests stay in the read-only showcase.
    html = html.replace(
        'href="/faculty/export/cohort.csv"', 'href="/demo/faculty"'
    )
    for src, dst in _GUEST_LINK_MAP:
        # Match href="/path", href="/path?...", href="/path#..." without breaking /demo/path
        if src.endswith("/"):
            html = html.replace(f'href="{src}', f'href="{dst}')
        else:
            html = re.sub(
                rf'href="{re.escape(src)}(?=["?#])',
                f'href="{dst}',
                html,
            )
    # Rewrite evidence inspector JS target URLs on /demo/gap-analysis
    for js_path in ("/projects", "/certifications", "/skills"):
        html = html.replace(f'"{js_path}"', f'"/demo{js_path}"')
    # Rewrite student CSV export links on /demo/faculty/students/<id>
    html = re.sub(
        r'href="/demo/faculty/students/(\d+)/export\.csv"',
        r'href="/demo/faculty/students/\1"',
        html,
    )
    # Keep API Explorer interactive against read-only fictional sample endpoints.
    html = html.replace('data-api-url="/api/v1/', 'data-api-url="/demo/api/v1/')
    return html


def _seed_guest_sqlite(conn):
    today = date.today()

    # Fictional accounts only — unusable password hashes ('!') prevent authentication.
    users = [
        (1, "Aarav Sharma (Demo)", "aarav.guest@studentpulse.invalid", "!", "student"),
        (2, "Priya Nair (Sample)", "priya.sample@studentpulse.invalid", "!", "student"),
        (3, "Rohan Verma (Sample)", "rohan.sample@studentpulse.invalid", "!", "student"),
        (4, "Dr. Meera Nair (Showcase)", "faculty.showcase@studentpulse.invalid", "!", "faculty"),
    ]
    conn.executemany(
        "INSERT INTO users(id, name, email, password_hash, role, email_verified, session_version) "
        "VALUES (?, ?, ?, ?, ?, 1, 1)",
        users,
    )

    profiles = [
        (
            1,
            "Northstar Institute of Technology (Sample)",
            "MCA",
            "Year 2 · Semester 3",
            "Software Developer",
            "Python, JavaScript, SQL",
            "Full-stack web engineering, APIs, testing",
            "Academic capstone & open-source coursework projects.",
            "MCA student exploring software engineering roles with focus on backend APIs and data structures.",
            "",
            "",
            3,
            "Full-stack & Python developer portfolio (sample data)",
            "May 2027",
        ),
        (
            2,
            "Northstar Institute of Technology (Sample)",
            "MCA",
            "Year 2 · Semester 3",
            "Data Analyst",
            "SQL, Python",
            "Dashboards, statistics, storytelling",
            "Coursework SQL reporting mini-projects.",
            "Aspiring data analyst building SQL, Python, and dashboarding skills.",
            "",
            "",
            3,
            "",
            "May 2027",
        ),
        (
            3,
            "Northstar Institute of Technology (Sample)",
            "MCA",
            "Year 2 · Semester 3",
            "Python Developer",
            "Python, SQL, Git",
            "Automation, REST APIs, cloud basics",
            "Completed Flask API coursework and testing lab.",
            "Backend-focused MCA student practicing clean Python services.",
            "",
            "",
            4,
            "",
            "May 2027",
        ),
        (
            4,
            "Northstar Institute of Technology (Sample)",
            "Department of Computer Applications",
            "",
            "",
            "",
            "",
            "",
            "Faculty advisor overseeing sample cohort readiness and project reviews.",
            "",
            "",
            3,
            "",
            "",
        ),
    ]
    conn.executemany(
        "INSERT INTO profiles(user_id, college, degree, year_semester, career_goal, "
        "programming_languages, interests, experience, professional_summary, github_url, "
        "linkedin_url, weekly_task_goal, portfolio_headline, target_graduation) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        profiles,
    )

    # Skills for Student 1 (Aarav)
    student1_skills = [
        ("Python", 2, "Built a Flask task tracker and REST API endpoints.", (today - timedelta(days=2)).isoformat()),
        ("Git", 2, "Used branches, pull requests, and tagged releases.", (today - timedelta(days=5)).isoformat()),
        ("SQL", 2, "Designed normalized schemas and analytical join queries.", (today - timedelta(days=9)).isoformat()),
        ("HTML/CSS", 2, "Created responsive dashboard layouts and dark theme.", (today - timedelta(days=4)).isoformat()),
        ("JavaScript", 1, "Implemented form validation and interactive charts.", (today - timedelta(days=19)).isoformat()),
        ("Data Structures", 1, "Practiced arrays, stacks, hash maps, and Big-O.", (today - timedelta(days=24)).isoformat()),
    ]
    student2_skills = [
        ("SQL", 1, "Basic SELECT and WHERE queries.", (today - timedelta(days=28)).isoformat()),
        ("Excel", 2, "Built pivot summaries for sample sales data.", (today - timedelta(days=14)).isoformat()),
    ]
    student3_skills = [
        ("Python", 3, "Built modular CLI and Flask microservices.", (today - timedelta(days=1)).isoformat()),
        ("SQL", 2, "PostgreSQL query optimization and indexing lab.", (today - timedelta(days=3)).isoformat()),
        ("Git", 3, "Maintained collaborative team repository.", (today - timedelta(days=2)).isoformat()),
        ("Testing", 2, "Wrote unit and integration test suites.", (today - timedelta(days=6)).isoformat()),
        ("REST APIs", 2, "Documented OpenAPI endpoints with JSON schemas.", (today - timedelta(days=4)).isoformat()),
    ]
    for uid, rows in ((1, student1_skills), (2, student2_skills), (3, student3_skills)):
        conn.executemany(
            "INSERT INTO skills(user_id, name, level, evidence, last_practiced_on) VALUES (?, ?, ?, ?, ?)",
            [(uid, *row) for row in rows],
        )

    conn.execute(
        "INSERT INTO skill_history(skill_id, user_id, level, recorded_at) "
        "SELECT id, user_id, level, updated_at FROM skills"
    )

    # Projects
    conn.executemany(
        "INSERT INTO projects(user_id, name, description, technologies, link, demo_link, skill_names, "
        "completion_date, status, mentor_feedback, feedback_by, feedback_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                1,
                "Campus Event Planner",
                "Web app for discovering, filtering, and RSVPing to campus workshops and hackathons.",
                "Python, Flask, SQLite, HTML/CSS",
                "",
                "",
                '["Python", "SQL", "HTML/CSS"]',
                (today - timedelta(days=60)).isoformat(),
                "Completed",
                "Clean blueprint structure. Consider adding automated edge-case tests for date filtering.",
                "Dr. Meera Nair (Showcase)",
                (today - timedelta(days=12)).isoformat(),
            ),
            (
                1,
                "Interactive Study Tracker",
                "Responsive habit tracker displaying weekly consistency bars and streak summaries.",
                "HTML, CSS, JavaScript, Chart.js",
                "",
                "",
                '["HTML/CSS", "JavaScript", "Git"]',
                (today - timedelta(days=25)).isoformat(),
                "Completed",
                "",
                "",
                "",
            ),
            (
                2,
                "Sales KPI Notebook",
                "Monthly regional sales summary notebook with pivot breakdowns.",
                "Excel, SQL",
                "",
                "",
                '["Excel", "SQL"]',
                (today - timedelta(days=40)).isoformat(),
                "In Progress",
                "",
                "",
                "",
            ),
            (
                3,
                "Invoice Parser API",
                "Flask service extracting structured JSON fields from sample invoice documents.",
                "Python, Flask, pytest, PostgreSQL",
                "",
                "",
                '["Python", "REST APIs", "Testing", "SQL"]',
                (today - timedelta(days=18)).isoformat(),
                "Completed",
                "Strong API contract design and test coverage.",
                "Dr. Meera Nair (Showcase)",
                (today - timedelta(days=7)).isoformat(),
            ),
        ],
    )

    # Certifications
    conn.executemany(
        "INSERT INTO certifications(user_id, name, issuer, issue_date, link, skill_names) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                1,
                "Python Essentials",
                "Open Learning Academy (sample)",
                (today - timedelta(days=50)).isoformat(),
                "",
                '["Python"]',
            ),
            (
                1,
                "Relational Databases & SQL",
                "Open Learning Academy (sample)",
                (today - timedelta(days=20)).isoformat(),
                "",
                '["SQL"]',
            ),
            (
                3,
                "API Engineering Foundations",
                "Open Learning Academy (sample)",
                (today - timedelta(days=30)).isoformat(),
                "",
                '["REST APIs", "Testing"]',
            ),
        ],
    )

    # Assessments (with score & confidence across categories/months)
    conn.executemany(
        "INSERT INTO assessments(user_id, title, category, skill_name, score, confidence, taken_on) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "Python Core Quiz", "Technical", "Python", 74, 72, (today - timedelta(days=80)).isoformat()),
            (1, "SQL Joins & Grouping Lab", "Technical", "SQL", 68, 70, (today - timedelta(days=55)).isoformat()),
            (1, "Aptitude & Logic Drill", "Aptitude", "Data Structures", 66, 75, (today - timedelta(days=34)).isoformat()),
            (1, "Communication Pitch Review", "Communication", "", 82, 78, (today - timedelta(days=18)).isoformat()),
            (1, "Flask Project Viva", "Project", "Python", 88, 84, (today - timedelta(days=6)).isoformat()),
            (2, "SQL Basics Check", "Technical", "SQL", 48, 70, (today - timedelta(days=45)).isoformat()),
            (2, "Data Storytelling Quiz", "Aptitude", "Excel", 62, 65, (today - timedelta(days=15)).isoformat()),
            (3, "Python API Test", "Technical", "Python", 90, 86, (today - timedelta(days=50)).isoformat()),
            (3, "Integration Testing Lab", "Project", "Testing", 85, 82, (today - timedelta(days=12)).isoformat()),
        ],
    )

    # Growth tasks
    conn.executemany(
        "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes, "
        "completed, completed_at, due_date, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "Software Developer", "Review Python exception handling", "Summarize patterns and write 3 examples.", "Python", "Medium", 45, 1, (today - timedelta(days=2)).isoformat(), (today - timedelta(days=2)).isoformat(), "plan"),
            (1, "Software Developer", "Practice SQL window functions", "Complete 5 ranking and aggregation queries.", "SQL", "High", 60, 1, (today - timedelta(days=1)).isoformat(), (today - timedelta(days=1)).isoformat(), "plan"),
            (1, "Software Developer", "Solve 6 array & hash map problems", "Focus on time complexity trade-offs.", "Data Structures", "High", 75, 0, "", (today + timedelta(days=2)).isoformat(), "adaptive"),
            (1, "Software Developer", "Build async fetch filter component", "Add keyboard-accessible search filtering in JS.", "JavaScript", "High", 60, 0, "", (today + timedelta(days=5)).isoformat(), "faculty"),
            (1, "Software Developer", "Write README architecture section", "Document endpoints and data flow diagram.", "Git", "Low", 30, 0, "", (today - timedelta(days=3)).isoformat(), "plan"),
            (2, "Data Analyst", "Complete SQL JOIN practice set", "Focus on LEFT JOIN and NULL handling.", "SQL", "High", 60, 0, "", (today - timedelta(days=4)).isoformat(), "faculty"),
            (2, "Data Analyst", "Create pivot chart walkthrough", "Summarize revenue by category.", "Excel", "Medium", 45, 0, "", (today + timedelta(days=3)).isoformat(), "plan"),
            (3, "Python Developer", "Add contract tests for API errors", "Cover 400, 404, and timeout cases.", "Testing", "Medium", 45, 1, today.isoformat(), today.isoformat(), "plan"),
        ],
    )

    # Activities
    conn.executemany(
        "INSERT INTO activities(user_id, message, created_at) VALUES (?, ?, ?)",
        [
            (1, "Updated SQL proficiency with join query evidence.", (today - timedelta(days=9)).isoformat() + " 10:15:00"),
            (1, "Completed Flask Project Viva assessment (88%).", (today - timedelta(days=6)).isoformat() + " 14:30:00"),
            (1, "Practiced Git branching workflows.", (today - timedelta(days=5)).isoformat() + " 16:00:00"),
            (1, "Completed task: Review Python exception handling.", (today - timedelta(days=2)).isoformat() + " 11:20:00"),
            (1, "Completed task: Practice SQL window functions.", (today - timedelta(days=1)).isoformat() + " 18:05:00"),
            (1, "Mentor feedback received (Project).", today.isoformat() + " 09:00:00"),
        ],
    )

    # Faculty assignments (all 3 fictional students assigned to showcase faculty)
    conn.executemany(
        "INSERT INTO faculty_student_assignments(faculty_id, student_id) VALUES (?, ?)",
        [(4, 1), (4, 2), (4, 3)],
    )

    # Faculty feedback
    conn.executemany(
        "INSERT INTO faculty_feedback(student_id, faculty_id, feedback_type, target_title, message) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (
                1,
                4,
                "Project",
                "Campus Event Planner",
                "Clean blueprint structure. Consider adding automated edge-case tests for date filtering.",
            ),
            (
                2,
                4,
                "Skill Gap",
                "SQL",
                "Focus on LEFT JOIN and GROUP BY drills this week before moving to dashboards.",
            ),
            (
                3,
                4,
                "General",
                "",
                "Strong readiness trajectory. Prepare a concise system-design walkthrough for interviews.",
            ),
        ],
    )
    conn.commit()


@contextmanager
def _guest_db_context():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    had_db = "db" in g
    previous_db = g.get("db")
    g.db = conn
    try:
        init_db()
        _seed_guest_sqlite(conn)
        # Enforce read-only at the SQLite engine level for all guest queries.
        conn.execute("PRAGMA query_only = ON")
        yield conn
    finally:
        if had_db:
            g.db = previous_db
        else:
            g.pop("db", None)
        conn.close()


def _guest_ctx(role="student", **extra):
    user = GUEST_FACULTY_USER if role == "faculty" else GUEST_STUDENT_USER
    ctx = {
        "guest_mode": True,
        "guest_role": role,
        "guest_user": user,
        "shell_alerts": [],
        "shell_alert_count": 0,
        "shell_feedback_count": 1 if role == "student" else 0,
        "shell_today": date.today().isoformat(),
    }
    ctx.update(extra)
    return ctx


def _guest_skill_options(db, user_id):
    names = [
        row["name"]
        for row in db.execute(
            "SELECT name FROM skills WHERE user_id=? ORDER BY name", (user_id,)
        ).fetchall()
    ]
    role_skills = [item["name"] for item in analyze_readiness(user_id)["skills"]]
    return sorted(set(names + role_skills))


def _decode_skill_list(raw):
    import json

    try:
        parsed = json.loads(raw or "[]")
        return parsed if isinstance(parsed, list) else []
    except ValueError:
        return []


def render_guest_dashboard():
    with _guest_db_context():
        return _rewrite_guest_html(
            render_template(
                "dashboard.html",
                data=dashboard_data(GUEST_STUDENT_ID),
                ai_configured=False,
                **_guest_ctx("student"),
            )
        )


@guest.after_request
def _rewrite_links(response):
    if response.content_type.startswith("text/html"):
        response.set_data(_rewrite_guest_html(response.get_data(as_text=True)))
    return response


@guest.get("/demo")
@guest.get("/demo/dashboard")
def demo_dashboard():
    with _guest_db_context():
        return render_template(
            "dashboard.html",
            data=dashboard_data(GUEST_STUDENT_ID),
            ai_configured=False,
            **_guest_ctx("student"),
        )


@guest.get("/demo/profile")
def demo_profile():
    with _guest_db_context():
        from .services import profile_completeness

        profile_data = get_profile(GUEST_STUDENT_ID)
        return render_template(
            "profile.html",
            profile=profile_data,
            completeness=profile_completeness(profile_data),
            twin=build_digital_twin(GUEST_STUDENT_ID),
            skills=skill_management_data(GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/career")
def demo_career():
    with _guest_db_context():
        return render_template(
            "career.html",
            profile=get_profile(GUEST_STUDENT_ID),
            roles=ROLE_DESCRIPTIONS,
            role_skills=ROLE_SKILLS,
            career_matches=career_explorer(GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/skills")
def demo_skills():
    with _guest_db_context():
        return render_template(
            "skills.html",
            skills=skill_management_data(GUEST_STUDENT_ID),
            labels=LEVEL_LABELS,
            retention=retention_monitor(GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/gap-analysis")
def demo_gap_analysis():
    with _guest_db_context():
        analysis = analyze_readiness(GUEST_STUDENT_ID)
        return render_template(
            "gap.html",
            analysis=analysis,
            recommendations=recommendations(GUEST_STUDENT_ID, analysis),
            labels=LEVEL_LABELS,
            career_matches=career_explorer(GUEST_STUDENT_ID),
            skill_graph=skill_gap_graph_data(GUEST_STUDENT_ID, analysis),
            **_guest_ctx("student"),
        )


@guest.get("/demo/projects")
def demo_projects():
    with _guest_db_context() as db:
        rows = db.execute(
            "SELECT * FROM projects WHERE user_id=? ORDER BY id DESC",
            (GUEST_STUDENT_ID,),
        ).fetchall()
        projects_data = []
        for row in rows:
            rec = dict(row)
            rec["selected_skill_names"] = _decode_skill_list(rec.get("skill_names"))
            projects_data.append(rec)
        return render_template(
            "projects.html",
            projects=projects_data,
            skill_options=_guest_skill_options(db, GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/certifications")
def demo_certifications():
    with _guest_db_context() as db:
        rows = db.execute(
            "SELECT * FROM certifications WHERE user_id=? ORDER BY issue_date DESC, id DESC",
            (GUEST_STUDENT_ID,),
        ).fetchall()
        certs = []
        for row in rows:
            rec = dict(row)
            rec["selected_skill_names"] = _decode_skill_list(rec.get("skill_names"))
            certs.append(rec)
        return render_template(
            "certifications.html",
            certifications=certs,
            skill_options=_guest_skill_options(db, GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/assessments")
def demo_assessments():
    with _guest_db_context() as db:
        items = db.execute(
            "SELECT * FROM assessments WHERE user_id=? ORDER BY taken_on DESC, id DESC",
            (GUEST_STUDENT_ID,),
        ).fetchall()
        return render_template(
            "assessments.html",
            assessments=[dict(i) for i in items],
            categories=_ASSESSMENT_CATEGORIES,
            skill_names=_guest_skill_options(db, GUEST_STUDENT_ID),
            calibration=confidence_calibration(GUEST_STUDENT_ID),
            today=date.today().isoformat(),
            **_guest_ctx("student"),
        )


@guest.get("/demo/growth-plan")
def demo_growth_plan():
    with _guest_db_context() as db:
        tasks = [
            dict(row)
            for row in db.execute(
                "SELECT * FROM tasks WHERE user_id=? ORDER BY completed ASC, "
                "CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, id ASC",
                (GUEST_STUDENT_ID,),
            ).fetchall()
        ]
        return render_template(
            "growth_plan.html",
            profile=get_profile(GUEST_STUDENT_ID),
            analysis=analyze_readiness(GUEST_STUDENT_ID),
            tasks=tasks,
            skill_options=_guest_skill_options(db, GUEST_STUDENT_ID),
            streak=study_streak_and_calendar(GUEST_STUDENT_ID),
            retention=retention_monitor(GUEST_STUDENT_ID),
            interventions=intervention_engine(GUEST_STUDENT_ID),
            today=date.today().isoformat(),
            ai_configured=False,
            **_guest_ctx("student"),
        )


@guest.get("/demo/analytics")
def demo_analytics():
    period = request.args.get("period", "12w")
    if period not in {"30d", "12w", "90d", "6m", "12m"}:
        period = "12w"
    with _guest_db_context():
        return render_template(
            "analytics.html",
            data=analytics_data(GUEST_STUDENT_ID, period=period),
            ai_configured=False,
            career_matches=career_explorer(GUEST_STUDENT_ID),
            **_guest_ctx("student"),
        )


@guest.get("/demo/career-advisor")
def demo_career_advisor():
    with _guest_db_context():
        analysis = analyze_readiness(GUEST_STUDENT_ID)
        return render_template(
            "career_advisor.html",
            ai_chat_retention_days=0,
            analysis=analysis,
            active_session="guest-demo",
            sessions=[],
            history=[],
            chat_endpoint=url_for("guest.demo_advisor_chat"),
            ai_status={"configured": False, "provider": "rules_based", "provider_label": "Not configured", "model": ""},
            ai_configured=False,
            **_guest_ctx("student"),
        )


@guest.post("/demo/api/chat")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AI_CHAT"])
def demo_advisor_chat():
    """Stateless, rules-based Career Advisor reply using only fictional guest sample data."""
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    payload = request.get_json(silent=True) or {}
    messages = payload.get("messages") or []
    question = ""
    for msg in reversed(messages):
        if isinstance(msg, dict) and msg.get("role") == "user":
            question = str(msg.get("content", "")).strip()
            break
    if not question or len(question) > 2000:
        return jsonify(error="Enter a career question (1 to 2000 characters)."), 400
    with _guest_db_context():
        answer = career_advisor_response(GUEST_STUDENT_ID, question)
    return jsonify(
        answer=answer,
        session_id="guest-demo",
        read_only=True,
        source="rules_based",
        provider_label="Rules-based (Guest Demo)",
        model="",
        fallback=False,
    )


@guest.get("/demo/mock-interview")
def demo_mock_interview():
    with _guest_db_context() as db:
        analysis = analyze_readiness(GUEST_STUDENT_ID)
        return render_template(
            "mock_interview.html",
            analysis=analysis,
            skill_options=_guest_skill_options(db, GUEST_STUDENT_ID),
            interview_categories=("Technical", "HR", "Behavioral", "Project-based", "DSA/Coding", "Resume-based", "Situational"),
            sessions=[],
            progress_stats={"total": 0, "scored_count": 0, "avg_score": None, "best_score": None},
            ai_status={"configured": False, "provider": "rules_based", "provider_label": "Not configured", "model": ""},
            ai_configured=False,
            **_guest_ctx("student"),
        )


@guest.get("/demo/faculty")
def demo_faculty():
    with _guest_db_context():
        return render_template(
            "faculty.html",
            cohort=faculty_dashboard_data(GUEST_FACULTY_ID),
            **_guest_ctx("faculty"),
        )


@guest.get("/demo/faculty/students/<int:student_id>")
def demo_faculty_student(student_id):
    if student_id not in GUEST_ALLOWED_STUDENT_IDS:
        abort(404)
    with _guest_db_context():
        report = faculty_student_detail(GUEST_FACULTY_ID, student_id)
        if report is None:
            abort(404)
        return render_template(
            "faculty_student.html",
            report=report,
            today=date.today().isoformat(),
            **_guest_ctx("faculty"),
        )


@guest.get("/demo/architecture")
def demo_architecture():
    return render_template("architecture.html", **_guest_ctx("student"))


@guest.get("/demo/api-docs")
def demo_api_docs():
    return render_template("api_docs.html", **_guest_ctx("student"))


# Read-only fictional sample API endpoints for the public API Explorer.
@guest.get("/demo/api/v1/readiness")
def demo_api_readiness():
    with _guest_db_context():
        analysis = analyze_readiness(GUEST_STUDENT_ID)
        return jsonify(
            guest_demo=True,
            role=analysis["role"],
            readiness=analysis["readiness"],
            skills=analysis["skills"],
            evidence_map=evidence_map(GUEST_STUDENT_ID, analysis),
            recommendations=recommendations(GUEST_STUDENT_ID, analysis),
        )


@guest.get("/demo/api/v1/portfolio")
def demo_api_portfolio():
    with _guest_db_context() as db:
        projects = [
            dict(r)
            for r in db.execute(
                "SELECT id, name, description, technologies, status, link, demo_link, skill_names, completion_date "
                "FROM projects WHERE user_id=? ORDER BY id DESC",
                (GUEST_STUDENT_ID,),
            ).fetchall()
        ]
        certs = [
            dict(r)
            for r in db.execute(
                "SELECT id, name, issuer, issue_date, link, skill_names "
                "FROM certifications WHERE user_id=? ORDER BY issue_date DESC, id DESC",
                (GUEST_STUDENT_ID,),
            ).fetchall()
        ]
        return jsonify(guest_demo=True, projects=projects, certifications=certs)


@guest.get("/demo/api/v1/roadmap")
def demo_api_roadmap():
    with _guest_db_context() as db:
        tasks = [
            dict(r)
            for r in db.execute(
                "SELECT id, title, skill_name, priority, estimated_minutes, completed, due_date, source "
                "FROM tasks WHERE user_id=? ORDER BY id ASC",
                (GUEST_STUDENT_ID,),
            ).fetchall()
        ]
        completed = sum(1 for t in tasks if t["completed"])
        streak = study_streak_and_calendar(GUEST_STUDENT_ID)
        return jsonify(
            guest_demo=True,
            tasks=tasks,
            progress_percent=round(completed / len(tasks) * 100) if tasks else 0,
            weekly_goal=3,
            weekly_activity=streak.get("weekly_activity", []),
            streak=streak,
        )


@guest.get("/demo/api/v1/analytics")
def demo_api_analytics():
    with _guest_db_context():
        data = analytics_data(GUEST_STUDENT_ID, period="12w")
        return jsonify(
            guest_demo=True,
            readiness=data["analysis"]["readiness"],
            role=data["analysis"]["role"],
            skill_metrics=data["skill_metrics"],
            skill_distribution=data["skill_distribution"],
            assessment_count=data["assessment_count"],
            assessment_average=data["assessment_average"],
            confidence_average=data["confidence_average"],
            assessment_change=data["assessment_change"],
            calibration=data["calibration"],
            skill_trends=data["skill_trends"],
            monthly_assessments=data["monthly_assessments"],
            monthly_category_series=data["monthly_category_series"],
            recorded_activity=data["recorded_activity"],
            activity_heatmap=data["activity_heatmap"],
            career_breakdown=data["career_breakdown"],
            task_progress=data["task_progress"],
            weekly_goal=data["weekly_goal"],
            weekly_completed=data["weekly_completed"],
        )


@guest.get("/demo/api/v1/digital-twin")
def demo_api_digital_twin():
    with _guest_db_context():
        return jsonify(
            guest_demo=True,
            digital_twin=build_digital_twin(GUEST_STUDENT_ID),
            calibration=confidence_calibration(GUEST_STUDENT_ID),
            retention=retention_monitor(GUEST_STUDENT_ID),
            interventions=intervention_engine(GUEST_STUDENT_ID),
        )
