import csv
import io
import json
import re
import sqlite3
from datetime import date
from functools import wraps
from urllib.parse import urlparse

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import BadRequest
from werkzeug.security import check_password_hash, generate_password_hash

from .ai import AIServiceError, parse_growth_tasks, parse_interview_evaluation, request_completion
from .db import ROLE_DESCRIPTIONS, ROLE_SKILLS, create_growth_plan, get_db, log_activity, seed_demo
from .services import (
    LEVEL_LABELS,
    adapt_growth_plan,
    analyze_readiness,
    analytics_data,
    build_digital_twin,
    career_explorer,
    confidence_calibration,
    dashboard_data,
    evidence_map,
    faculty_dashboard_data,
    faculty_student_detail,
    get_profile,
    intervention_engine,
    profile_completeness,
    recommendations,
    retention_monitor,
    skill_gap_graph_data,
    skill_management_data,
    student_public_portfolio,
    study_streak_and_calendar,
)

main = Blueprint("main", __name__)
ASSESSMENT_CATEGORIES = (
    "Technical",
    "Aptitude",
    "Communication",
    "Project",
    "Resume",
    "Interview",
)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "info")
            return redirect(url_for("main.login"))
        g.user = get_db().execute(
            "SELECT id, name, email, role FROM users WHERE id=?", (session["user_id"],)
        ).fetchone()
        if not g.user:
            session.clear()
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)

    return wrapped


def faculty_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "faculty":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def student_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] == "faculty":
            return redirect(url_for("main.faculty_dashboard"))
        return view(*args, **kwargs)

    return wrapped


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            return jsonify(error="Authentication required.", login_url=url_for("main.login")), 401
        g.user = get_db().execute(
            "SELECT id, name, email, role FROM users WHERE id=?", (user_id,)
        ).fetchone()
        if not g.user:
            session.clear()
            return jsonify(error="Your session is no longer valid. Please log in again."), 401
        return view(*args, **kwargs)

    return wrapped


def safe_external_url(value):
    value = value.strip()
    if not value:
        return ""
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def clean_text(field, label, maximum=300):
    value = request.form.get(field, "").strip()
    if len(value) > maximum:
        raise ValueError(f"{label} must be {maximum} characters or fewer.")
    return value


def clean_date(field, label):
    value = clean_text(field, label, 10)
    if value:
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            raise ValueError(f"{label} must be a valid date.") from None
    return value


def clean_session_id(value):
    raw = (value or "default").strip()
    if not raw or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", raw):
        return "default"
    return raw


def csv_safe(value):
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def user_owned(table, record_id):
    row = get_db().execute(
        f"SELECT * FROM {table} WHERE id=? AND user_id=?", (record_id, session["user_id"])
    ).fetchone()
    if not row:
        abort(404)
    return row


def available_skill_names(user_id):
    return [
        row["name"]
        for row in get_db().execute(
            "SELECT name FROM skills WHERE user_id=? ORDER BY name COLLATE NOCASE",
            (user_id,),
        ).fetchall()
    ]


def clean_skill_names(user_id):
    selected = request.form.getlist("skill_names")
    if len(selected) > 30:
        raise ValueError("Choose up to 30 skills for this evidence item.")
    allowed = {name.casefold(): name for name in available_skill_names(user_id)}
    normalized = []
    for value in selected:
        canonical = allowed.get(value.strip().casefold())
        if not canonical:
            raise ValueError("Choose skills from your saved skill profile.")
        if canonical not in normalized:
            normalized.append(canonical)
    return json.dumps(normalized)


def decode_skill_names(value):
    try:
        skills = json.loads(value or "[]")
    except (json.JSONDecodeError, TypeError):
        skills = []
    return skills if isinstance(skills, list) and all(isinstance(item, str) for item in skills) else []


@main.route("/")
def landing():
    if "user_id" in session:
        user = get_db().execute("SELECT role FROM users WHERE id=?", (session["user_id"],)).fetchone()
        if user and user["role"] == "faculty":
            return redirect(url_for("main.faculty_dashboard"))
        return redirect(url_for("main.dashboard"))
    return render_template("landing.html")


@main.route("/register", methods=("GET", "POST"))
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "student").strip().lower() or "student"
        db = get_db()
        error = None
        if not name or len(name) > 80:
            error = "Enter a name between 1 and 80 characters."
        elif "@" not in email or len(email) > 254:
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must contain at least 8 characters."
        elif role not in {"student", "faculty"}:
            error = "Choose a valid account role."
        elif role == "faculty" and not current_app.config["ALLOW_FACULTY_REGISTRATION"]:
            error = "Faculty accounts must be provisioned by an administrator."
        elif db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            error = "An account with that email already exists."
        if error:
            flash(error, "error")
        else:
            cursor = db.execute(
                "INSERT INTO users(name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), role),
            )
            user_id = cursor.lastrowid
            db.execute("INSERT INTO profiles(user_id) VALUES (?)", (user_id,))
            db.commit()
            session.clear()
            session["user_id"] = user_id
            log_activity(user_id, "Created a StudentPulse account.")
            if role == "faculty":
                flash("Your faculty advisor account is ready.", "success")
                return redirect(url_for("main.faculty_dashboard"))
            flash("Your account is ready. Set a career goal to get started.", "success")
            return redirect(url_for("main.profile"))
    return render_template("auth.html", mode="register")


@main.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Email or password is incorrect.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
            session.permanent = request.form.get("remember") == "1"
            flash(f"Welcome back, {user['name'].split(' (')[0]}.", "success")
            if user["role"] == "faculty":
                return redirect(url_for("main.faculty_dashboard"))
            return redirect(url_for("main.dashboard"))
    return render_template("auth.html", mode="login")


@main.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.landing"))


@main.route("/dashboard")
@login_required
def dashboard():
    if g.user["role"] == "faculty":
        return redirect(url_for("main.faculty_dashboard"))
    return render_template(
        "dashboard.html",
        data=dashboard_data(g.user["id"]),
        ai_configured=bool(current_app.config["AI_API_KEY"]),
    )


@main.route("/portfolio/<int:user_id>")
def public_portfolio(user_id):
    portfolio = student_public_portfolio(user_id)
    if portfolio is None:
        abort(404)
    return render_template("public_portfolio.html", portfolio=portfolio)


@main.route("/architecture")
@login_required
def architecture():
    return render_template("architecture.html")


@main.route("/api-docs")
@login_required
def api_docs():
    return render_template("api_docs.html")


@main.get("/api/v1/openapi.json")
def api_openapi():
    spec = {
        "openapi": "3.1.0",
        "info": {
            "title": "StudentPulse API",
            "version": "1.1.0",
            "description": (
                "Account-scoped career readiness, digital twin, portfolio evidence, and growth-plan data. "
                "Application endpoints require the signed-in StudentPulse session cookie."
            ),
        },
        "servers": [{"url": "/"}],
        "security": [{"studentSession": []}],
        "components": {
            "securitySchemes": {
                "studentSession": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "session",
                    "description": "Use the same-site signed-in browser session.",
                }
            },
            "schemas": {
                "ApiError": {
                    "type": "object",
                    "properties": {"error": {"type": "string"}},
                },
                "ReadinessSnapshot": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string"},
                        "readiness": {"type": "integer", "minimum": 0, "maximum": 100},
                        "skills": {"type": "array", "items": {"type": "object"}},
                        "evidence_map": {"type": "object"},
                        "recommendations": {"type": "array", "items": {"type": "object"}},
                    },
                },
            },
        },
        "paths": {
            "/api/v1/readiness": {
                "get": {
                    "operationId": "getReadinessSnapshot",
                    "summary": "Get role readiness and the skill proof map",
                    "responses": {
                        "200": {"description": "Current account readiness snapshot."},
                        "401": {"description": "A signed-in session is required."},
                    },
                }
            },
            "/api/v1/portfolio": {
                "get": {
                    "operationId": "getPortfolioEvidence",
                    "summary": "List this account's projects and certifications",
                    "responses": {
                        "200": {"description": "Account-scoped portfolio records."},
                        "401": {"description": "A signed-in session is required."},
                    },
                }
            },
            "/api/v1/roadmap": {
                "get": {
                    "operationId": "getGrowthRoadmap",
                    "summary": "Get growth tasks and weekly learning activity",
                    "responses": {
                        "200": {"description": "Current account growth plan."},
                        "401": {"description": "A signed-in session is required."},
                    },
                }
            },
            "/api/v1/analytics": {
                "get": {
                    "operationId": "getAnalyticsSnapshot",
                    "summary": "Get account-scoped chart aggregates",
                    "responses": {
                        "200": {"description": "Saved skill, activity, and assessment aggregates."},
                        "401": {"description": "A signed-in session is required."},
                    },
                }
            },
            "/api/v1/digital-twin": {
                "get": {
                    "operationId": "getDigitalTwin",
                    "summary": "Get the student Digital Twin, retention, calibration, and intervention state",
                    "responses": {
                        "200": {"description": "Account-scoped Digital Twin snapshot."},
                        "401": {"description": "A signed-in session is required."},
                    },
                }
            },
            "/api/ai/chat": {
                "post": {
                    "summary": "Ask the optional AI Career Coach",
                    "description": "Requires AI_API_KEY and an X-CSRFToken header.",
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["messages"], "properties": {"messages": {"type": "array", "items": {"type": "object"}}}}}}},
                    "responses": {"200": {"description": "Coach response."}, "400": {"description": "Invalid request."}, "503": {"description": "AI provider is not configured."}},
                }
            },
            "/api/ai/analytics-insights": {
                "post": {
                    "summary": "Generate optional AI insights from saved analytics",
                    "description": "Requires AI_API_KEY and an X-CSRFToken header. The prompt excludes account identity, free-text notes, and portfolio descriptions.",
                    "responses": {"200": {"description": "Grounded analytics summary."}, "503": {"description": "AI provider is not configured."}},
                }
            },
            "/api/ai/growth-plan": {
                "post": {
                    "summary": "Generate and save an AI growth plan",
                    "description": "Requires AI_API_KEY, a selected career goal, and an X-CSRFToken header.",
                    "responses": {"201": {"description": "Validated tasks saved to the account."}, "400": {"description": "Select a career goal first."}, "503": {"description": "AI provider is not configured."}},
                }
            },
            "/api/ai/mock-interview/question": {
                "post": {
                    "summary": "Generate a role-tailored mock interview question",
                    "description": "Requires AI_API_KEY and an X-CSRFToken header.",
                    "responses": {"200": {"description": "Generated interview question."}, "400": {"description": "Invalid parameters."}, "503": {"description": "AI provider is not configured."}},
                }
            },
            "/api/ai/mock-interview/evaluate": {
                "post": {
                    "summary": "Evaluate a mock interview answer and persist to SQLite",
                    "description": "Requires AI_API_KEY and an X-CSRFToken header.",
                    "responses": {"201": {"description": "Saved evaluation score and feedback."}, "400": {"description": "Invalid request."}, "503": {"description": "AI provider is not configured."}},
                }
            },
        },
    }
    return jsonify(spec)


@main.get("/api/v1/readiness")
@api_login_required
def api_readiness():
    user_id = g.user["id"]
    analysis = analyze_readiness(user_id)
    proof = evidence_map(user_id, analysis)
    return jsonify(
        role=analysis["role"],
        readiness=analysis["readiness"],
        skills=[
            {
                "name": item["name"],
                "status": item["status"],
                "current_level": item["level_label"],
                "target_level": item["target_label"],
                "score": round(item["score"]),
            }
            for item in analysis["skills"]
        ],
        evidence_map=proof,
        recommendations=[
            {
                "title": item["title"],
                "skill": item["skill"],
                "priority": item["priority"],
                "minutes": item["minutes"],
                "source": item["source"],
            }
            for item in recommendations(user_id, analysis)[:3]
        ],
    )


@main.get("/api/v1/portfolio")
@api_login_required
def api_portfolio():
    db = get_db()
    user_id = g.user["id"]
    projects = db.execute(
        "SELECT name, description, technologies, status, completion_date, link, demo_link "
        "FROM projects WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    certifications = db.execute(
        "SELECT name, issuer, issue_date, link FROM certifications "
        "WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    return jsonify(
        projects=[dict(row) for row in projects],
        certifications=[dict(row) for row in certifications],
    )


@main.get("/api/v1/roadmap")
@api_login_required
def api_roadmap():
    data = dashboard_data(g.user["id"])
    return jsonify(
        tasks=[
            {
                "title": task["title"],
                "description": task["description"],
                "skill": task["skill_name"],
                "priority": task["priority"],
                "estimated_minutes": task["estimated_minutes"],
                "completed": bool(task["completed"]),
                "due_date": task["due_date"],
                "source": task["source"],
            }
            for task in data["tasks"]
        ],
        progress_percent=data["task_progress"],
        weekly_goal=data["weekly_goal"],
        weekly_activity=data["weekly_activity"],
        streak=data["streak"],
    )


@main.get("/api/v1/analytics")
@api_login_required
def api_analytics():
    period = request.args.get("period", "12w")
    data = analytics_data(g.user["id"], period)
    return jsonify(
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


@main.get("/api/v1/digital-twin")
@api_login_required
def api_digital_twin():
    user_id = g.user["id"]
    return jsonify(
        digital_twin=build_digital_twin(user_id),
        retention=retention_monitor(user_id),
        calibration=confidence_calibration(user_id),
        interventions=intervention_engine(user_id),
    )


@main.route("/profile", methods=("GET", "POST"))
@student_required
def profile():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            college = clean_text("college", "College")
            degree = clean_text("degree", "Degree", 100)
            year = clean_text("year_semester", "Year / semester", 100)
            target_graduation = clean_text("target_graduation", "Target graduation", 60)
            languages = clean_text("programming_languages", "Programming languages", 300)
            interests = clean_text("interests", "Interests", 500)
            experience = clean_text("experience", "Experience", 1000)
            professional_summary = clean_text("professional_summary", "Professional summary", 700)
            portfolio_headline = clean_text("portfolio_headline", "Portfolio headline", 160)
            github_url = safe_external_url(clean_text("github_url", "GitHub URL", 300))
            linkedin_url = safe_external_url(clean_text("linkedin_url", "LinkedIn URL", 300))
            weekly_goal = int(request.form.get("weekly_task_goal", "3"))
            public_portfolio_flag = 1 if request.form.get("public_portfolio") == "1" else 0
            if not name or len(name) > 80:
                raise ValueError("Name must contain 1 to 80 characters.")
            if github_url is None or linkedin_url is None:
                raise ValueError("GitHub and LinkedIn links must be valid http(s) URLs.")
            if not 1 <= weekly_goal <= 20:
                raise ValueError("Your weekly task goal must be between 1 and 20.")
            db.execute("UPDATE users SET name=? WHERE id=?", (name, g.user["id"]))
            db.execute(
                "UPDATE profiles SET college=?, degree=?, year_semester=?, target_graduation=?, "
                "programming_languages=?, interests=?, experience=?, professional_summary=?, "
                "portfolio_headline=?, github_url=?, linkedin_url=?, weekly_task_goal=?, public_portfolio=? "
                "WHERE user_id=?",
                (
                    college,
                    degree,
                    year,
                    target_graduation,
                    languages,
                    interests,
                    experience,
                    professional_summary,
                    portfolio_headline,
                    github_url,
                    linkedin_url,
                    weekly_goal,
                    public_portfolio_flag,
                    g.user["id"],
                ),
            )
            db.commit()
            log_activity(g.user["id"], "Updated profile details.")
            flash("Profile saved.", "success")
            return redirect(url_for("main.profile"))
        except ValueError as exc:
            flash(str(exc), "error")
    profile_data = get_profile(g.user["id"])
    return render_template(
        "profile.html",
        profile=profile_data,
        completeness=profile_completeness(profile_data),
        twin=build_digital_twin(g.user["id"]),
        skills=skill_management_data(g.user["id"]),
    )


@main.route("/career", methods=("GET", "POST"))
@student_required
def career():
    db = get_db()
    profile_data = get_profile(g.user["id"])
    if request.method == "POST":
        role = request.form.get("career_goal", "")
        if role not in ROLE_SKILLS:
            flash("Choose one of the listed career pathways.", "error")
        else:
            previous = profile_data["career_goal"]
            db.execute("UPDATE profiles SET career_goal=? WHERE user_id=?", (role, g.user["id"]))
            db.commit()
            if previous != role:
                create_growth_plan(g.user["id"], role)
                log_activity(g.user["id"], f"Selected the {role} career pathway.")
            flash("Career goal saved and your growth path is ready.", "success")
            return redirect(url_for("main.career"))
    return render_template(
        "career.html",
        profile=profile_data,
        roles=ROLE_DESCRIPTIONS,
        role_skills=ROLE_SKILLS,
        career_matches=career_explorer(g.user["id"]),
    )


@main.route("/skills", methods=("GET", "POST"))
@student_required
def skills():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "add")
        try:
            if action == "practice":
                skill_id = int(request.form.get("skill_id", "0"))
                skill = user_owned("skills", skill_id)
                practiced_on = date.today().isoformat()
                db.execute(
                    "UPDATE skills SET last_practiced_on=? WHERE id=? AND user_id=?",
                    (practiced_on, skill_id, g.user["id"]),
                )
                db.commit()
                log_activity(g.user["id"], f"Practiced the {skill['name']} skill.")
                flash(f"Practice date recorded for {skill['name']}.", "success")
                return redirect(url_for("main.skills"))
            if action not in {"add", "edit"}:
                raise ValueError("Choose a valid skill action.")
            name = clean_text("name", "Skill name", 80)
            evidence = clean_text("evidence", "Evidence", 500)
            level = int(request.form.get("level", "1"))
            if not name or level not in (1, 2, 3):
                raise ValueError("Enter a skill name and a valid proficiency level.")
            if action == "edit":
                skill_id = int(request.form.get("skill_id", "0"))
                previous = user_owned("skills", skill_id)
                db.execute(
                    "UPDATE skills SET name=?, level=?, evidence=?, updated_at=CURRENT_TIMESTAMP "
                    "WHERE id=? AND user_id=?",
                    (name, level, evidence, skill_id, g.user["id"]),
                )
                if previous["level"] != level:
                    db.execute(
                        "INSERT INTO skill_history(skill_id, user_id, level) VALUES (?, ?, ?)",
                        (skill_id, g.user["id"], level),
                    )
                message = f"Updated the {name} skill."
            else:
                cursor = db.execute(
                    "INSERT INTO skills(user_id, name, level, evidence, last_practiced_on) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (g.user["id"], name, level, evidence, date.today().isoformat()),
                )
                db.execute(
                    "INSERT INTO skill_history(skill_id, user_id, level) VALUES (?, ?, ?)",
                    (cursor.lastrowid, g.user["id"], level),
                )
                message = f"Added the {name} skill."
            db.commit()
            log_activity(g.user["id"], message)
            flash("Skill saved.", "success")
            return redirect(url_for("main.skills"))
        except ValueError:
            flash("That skill could not be saved. Check the name, level, and duplicate entries.", "error")
        except sqlite3.IntegrityError:
            db.rollback()
            flash("A skill with that name already exists in your profile.", "error")
    return render_template(
        "skills.html",
        skills=skill_management_data(g.user["id"]),
        labels=LEVEL_LABELS,
        retention=retention_monitor(g.user["id"]),
    )


@main.post("/skills/<int:skill_id>/delete")
@student_required
def delete_skill(skill_id):
    skill = user_owned("skills", skill_id)
    db = get_db()
    db.execute("DELETE FROM skills WHERE id=? AND user_id=?", (skill_id, g.user["id"]))
    db.commit()
    log_activity(g.user["id"], f"Removed the {skill['name']} skill.")
    flash("Skill removed.", "success")
    return redirect(url_for("main.skills"))


@main.route("/gap-analysis")
@student_required
def gap_analysis():
    analysis = analyze_readiness(g.user["id"])
    return render_template(
        "gap.html",
        analysis=analysis,
        recommendations=recommendations(g.user["id"], analysis),
        labels=LEVEL_LABELS,
        career_matches=career_explorer(g.user["id"]),
        skill_graph=skill_gap_graph_data(g.user["id"], analysis),
    )


def ai_student_context(user_id):
    analysis = analyze_readiness(user_id)
    calibration = confidence_calibration(user_id)
    retention = retention_monitor(user_id)
    skill_summary = [
        {
            "skill": item["name"],
            "current_level": item["level_label"],
            "target_level": item["target_label"],
            "status": item["status"],
        }
        for item in analysis["skills"]
    ]
    return analysis, {
        "career_goal": analysis["role"] or "not selected",
        "readiness_percent": analysis["readiness"],
        "skill_gaps": skill_summary,
        "assessment_average": calibration["avg_score"],
        "calibration_status": calibration["status"],
        "skills_due_for_review": [item["name"] for item in retention["items"] if item["status"] in {"At Risk", "Review Due"}][:5],
    }


@main.route("/ai-coach")
@student_required
def ai_coach():
    db = get_db()
    active_session = clean_session_id(request.args.get("session"))
    sessions = db.execute(
        "SELECT session_id, COUNT(*) AS count, MAX(created_at) AS last_at, "
        "MIN(CASE WHEN role='user' THEN content END) AS preview "
        "FROM ai_messages WHERE user_id=? GROUP BY session_id ORDER BY MAX(id) DESC LIMIT 10",
        (g.user["id"],),
    ).fetchall()
    history = db.execute(
        "SELECT role, content, created_at FROM ai_messages WHERE user_id=? AND session_id=? ORDER BY id ASC LIMIT 40",
        (g.user["id"], active_session),
    ).fetchall()
    analysis, _ = ai_student_context(g.user["id"])
    return render_template(
        "ai_coach.html",
        ai_configured=bool(current_app.config["AI_API_KEY"]),
        has_career_goal=bool(get_profile(g.user["id"])["career_goal"]),
        analysis=analysis,
        active_session=active_session,
        sessions=[dict(s) for s in sessions],
        history=[dict(h) for h in history],
    )


@main.post("/ai-coach/clear")
@student_required
def clear_ai_chat():
    session_id = clean_session_id(request.form.get("session_id"))
    db = get_db()
    db.execute(
        "DELETE FROM ai_messages WHERE user_id=? AND session_id=?",
        (g.user["id"], session_id),
    )
    db.commit()
    flash("Conversation history cleared.", "info")
    return redirect(url_for("main.ai_coach"))


@main.post("/api/ai/chat")
@api_login_required
def ai_chat():
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    if request.content_length and request.content_length > 64 * 1024:
        return jsonify(error="The chat request is too large."), 413
    try:
        payload = request.get_json()
    except BadRequest:
        return jsonify(error="The request body must be valid JSON."), 400
    messages = payload.get("messages") if isinstance(payload, dict) else None
    session_id = clean_session_id(payload.get("session_id") if isinstance(payload, dict) else "default")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 12:
        return jsonify(error="Send between 1 and 12 recent chat messages."), 400

    validated_messages = []
    total_characters = 0
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in {"user", "assistant"}:
            return jsonify(error="Chat messages must have a user or assistant role."), 400
        content = message.get("content")
        if not isinstance(content, str) or not content.strip() or len(content) > 2000:
            return jsonify(error="Each chat message must contain 1 to 2000 characters."), 400
        total_characters += len(content)
        validated_messages.append({"role": message["role"], "content": content.strip()})
    if total_characters > 8000 or validated_messages[-1]["role"] != "user":
        return jsonify(error="Keep the conversation under 8000 characters and end with your message."), 400

    _, context = ai_student_context(g.user["id"])
    system_message = {
        "role": "system",
        "content": (
            "You are StudentPulse AI, a supportive career-readiness coach for students. "
            "Give practical, encouraging, honest advice; do not claim to change account data "
            "or guarantee jobs or outcomes. Base personalized guidance only on the following "
            "career goal, readiness, skill levels, calibration, and retention signals. "
            "Ask a brief clarifying question when useful. "
            f"Student career context: {context}"
        ),
    }
    try:
        answer = request_completion([system_message, *validated_messages])
    except AIServiceError as exc:
        return jsonify(error=str(exc)), exc.status_code

    db = get_db()
    regenerate = bool(payload.get("regenerate")) if isinstance(payload, dict) else False
    if regenerate:
        last_assistant = db.execute(
            "SELECT id FROM ai_messages WHERE user_id=? AND session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",
            (g.user["id"], session_id),
        ).fetchone()
        if last_assistant:
            db.execute("UPDATE ai_messages SET content=? WHERE id=?", (answer, last_assistant["id"]))
        else:
            db.execute(
                "INSERT INTO ai_messages(user_id, session_id, role, content) VALUES (?, ?, 'assistant', ?)",
                (g.user["id"], session_id, answer),
            )
    else:
        db.execute(
            "INSERT INTO ai_messages(user_id, session_id, role, content) VALUES (?, ?, 'user', ?)",
            (g.user["id"], session_id, validated_messages[-1]["content"]),
        )
        db.execute(
            "INSERT INTO ai_messages(user_id, session_id, role, content) VALUES (?, ?, 'assistant', ?)",
            (g.user["id"], session_id, answer),
        )
    db.commit()
    return jsonify(answer=answer, session_id=session_id)


@main.post("/api/ai/growth-plan")
@api_login_required
def ai_growth_plan():
    analysis, context = ai_student_context(g.user["id"])
    if not analysis["role"]:
        return jsonify(error="Choose a career goal before generating a growth plan."), 400

    payload = request.get_json(silent=True) or {}
    focus_mode = payload.get("focus", "gaps") if isinstance(payload, dict) else "gaps"
    focus_hints = {
        "gaps": "Address the student's highest-priority skill gaps and sequence tasks from learning to practice.",
        "interview": "Focus on technical interview readiness, algorithmic problem solving, and system explanation drills.",
        "portfolio": "Focus on building demonstrable project features and verifiable portfolio evidence.",
        "sprint": "Create a focused 14-day quick-win sprint with short daily actionable tasks.",
    }
    focus_instruction = focus_hints.get(focus_mode, focus_hints["gaps"])

    skills = [item["name"] for item in analysis["skills"]]
    system_message = {
        "role": "system",
        "content": (
            "Create a practical, beginner-friendly career learning plan for a student. "
            "Return only a JSON object with a 'tasks' array containing 3 to 5 objects. "
            "Each object must have string fields 'title', 'description', 'skill_name', "
            "'priority' and integer 'estimated_minutes'. Titles must be at most 120 "
            "characters, descriptions at most 500 characters, minutes 5 to 1440, priority "
            "exactly High, Medium, or Low, and skill_name must exactly match one item in "
            f"the allowed list: {skills}. {focus_instruction} Context: {context}"
        ),
    }
    try:
        generated = request_completion([system_message])
        tasks = parse_growth_tasks(generated, skills)
    except AIServiceError as exc:
        return jsonify(error=str(exc)), exc.status_code

    db = get_db()
    for task in tasks:
        db.execute(
            "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'ai')",
            (
                g.user["id"],
                analysis["role"],
                task["title"],
                task["description"],
                task["skill_name"],
                task["priority"],
                task["estimated_minutes"],
            ),
        )
    db.commit()
    log_activity(g.user["id"], f"Generated an AI growth plan with {len(tasks)} tasks.")
    return jsonify(tasks=tasks, message="AI-generated tasks were added to your growth plan."), 201


@main.post("/api/ai/analytics-insights")
@api_login_required
def ai_analytics_insights():
    if not current_app.config["AI_API_KEY"]:
        return jsonify(error="AI is not configured. Set AI_API_KEY on the server to enable AI insights."), 503
    data = analytics_data(g.user["id"])
    report = {
        "career_goal": data["analysis"]["role"] or "not selected",
        "readiness_percent": data["analysis"]["readiness"],
        "role_skills": [
            {
                "skill": item["name"],
                "current_level": item["current_level"],
                "target_level": item["target_level"],
                "role_alignment_percent": item["score"],
            }
            for item in data["skill_metrics"]
        ],
        "assessment_signals": [
            {
                "category": item["category"],
                "focused_skill": item["skill_name"],
                "score_percent": item["score"],
                "confidence_percent": item["confidence"],
                "date": item["taken_on"],
            }
            for item in data["assessments"][-12:]
        ],
        "initial_to_recent_assessment_change": data["assessment_change"],
        "skill_assessment_trends": data["skill_trends"],
        "weekly_tasks_completed": data["weekly_completed"],
        "weekly_task_goal": data["weekly_goal"],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are the StudentPulse analytics coach. Write three short, useful bullets. "
                "Ground every observation in the supplied records; identify strengths, a next "
                "focus, and any assessment change only when enough saved results exist. Say "
                "when data is missing. Treat confidence as self-reported. Do not claim that "
                "scores predict hiring or verify a skill. Do not claim to change account data."
            ),
        },
        {"role": "user", "content": json.dumps(report, ensure_ascii=True)},
    ]
    try:
        insight = request_completion(messages)
    except AIServiceError as exc:
        return jsonify(error=str(exc)), exc.status_code
    return jsonify(insight=insight)


@main.route("/growth-plan", methods=("GET", "POST"))
@student_required
def growth_plan():
    db = get_db()
    profile_data = get_profile(g.user["id"])
    if request.method == "POST":
        action = request.form.get("action", "add")
        if action == "adapt":
            added = adapt_growth_plan(g.user["id"])
            if added:
                log_activity(g.user["id"], f"Adapted growth plan with {len(added)} targeted task(s).")
                flash(f"Added {len(added)} adaptive task(s) based on your gaps, scores, and retention.", "success")
            else:
                flash("Your growth plan already covers your current priorities.", "info")
            return redirect(url_for("main.growth_plan"))
        elif action == "add":
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            skill_name = request.form.get("skill_name", "").strip()
            priority = request.form.get("priority", "Medium")
            try:
                minutes = int(request.form.get("estimated_minutes", "60"))
            except ValueError:
                minutes = 0
            try:
                due_date = clean_date("due_date", "Due date")
            except ValueError:
                due_date = None
            if (
                not title
                or len(title) > 120
                or len(description) > 500
                or len(skill_name) > 80
                or priority not in {"High", "Medium", "Low"}
                or not 5 <= minutes <= 1440
                or due_date is None
            ):
                flash("Enter a valid task, priority, estimate (5–1440 minutes), and due date.", "error")
            else:
                db.execute(
                    "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes, due_date) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        g.user["id"],
                        profile_data["career_goal"],
                        title,
                        description,
                        skill_name,
                        priority,
                        minutes,
                        due_date,
                    ),
                )
                db.commit()
                log_activity(g.user["id"], f"Added growth task: {title}.")
                flash("Growth task added.", "success")
                return redirect(url_for("main.growth_plan"))
        elif action == "toggle":
            try:
                task_id = int(request.form.get("task_id", "0"))
            except ValueError:
                abort(400)
            task = user_owned("tasks", task_id)
            completed = 0 if task["completed"] else 1
            db.execute(
                "UPDATE tasks SET completed=?, completed_at=? WHERE id=? AND user_id=?",
                (completed, date.today().isoformat() if completed else None, task_id, g.user["id"]),
            )
            db.commit()
            log_activity(
                g.user["id"],
                f"{'Completed' if completed else 'Reopened'} growth task: {task['title']}.",
            )
            flash("Task progress updated.", "success")
            return redirect(url_for("main.growth_plan"))
        elif action == "edit":
            try:
                task_id = int(request.form.get("task_id", "0"))
            except ValueError:
                abort(400)
            user_owned("tasks", task_id)
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            skill_name = request.form.get("skill_name", "").strip()
            priority = request.form.get("priority", "Medium")
            try:
                minutes = int(request.form.get("estimated_minutes", "60"))
            except ValueError:
                minutes = 0
            try:
                due_date = clean_date("due_date", "Due date")
            except ValueError:
                due_date = None
            if (
                not title
                or len(title) > 120
                or len(description) > 500
                or len(skill_name) > 80
                or priority not in {"High", "Medium", "Low"}
                or not 5 <= minutes <= 1440
                or due_date is None
            ):
                flash("Enter a valid task, priority, estimate (5–1440 minutes), and due date.", "error")
            else:
                db.execute(
                    "UPDATE tasks SET title=?, description=?, skill_name=?, priority=?, estimated_minutes=?, due_date=? "
                    "WHERE id=? AND user_id=?",
                    (title, description, skill_name, priority, minutes, due_date, task_id, g.user["id"]),
                )
                db.commit()
                log_activity(g.user["id"], f"Updated growth task: {title}.")
                flash("Task updated.", "success")
                return redirect(url_for("main.growth_plan"))
        elif action == "delete":
            try:
                task_id = int(request.form.get("task_id", "0"))
            except ValueError:
                abort(400)
            task = user_owned("tasks", task_id)
            db.execute("DELETE FROM tasks WHERE id=? AND user_id=?", (task_id, g.user["id"]))
            db.commit()
            log_activity(g.user["id"], f"Removed growth task: {task['title']}.")
            flash("Task removed.", "success")
            return redirect(url_for("main.growth_plan"))
    tasks = db.execute(
        "SELECT * FROM tasks WHERE user_id=? ORDER BY completed, "
        "CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, id",
        (g.user["id"],),
    ).fetchall()
    analysis = analyze_readiness(g.user["id"])
    return render_template(
        "growth_plan.html",
        tasks=tasks,
        profile=profile_data,
        analysis=analysis,
        recommendations=recommendations(g.user["id"], analysis),
        streak=study_streak_and_calendar(g.user["id"]),
        retention=retention_monitor(g.user["id"]),
        interventions=intervention_engine(g.user["id"]),
        today=date.today().isoformat(),
    )


@main.route("/projects", methods=("GET", "POST"))
@student_required
def projects():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "add")
        try:
            if action not in {"add", "edit"}:
                raise ValueError("Choose a valid project action.")
            if action == "edit":
                project_id = int(request.form.get("project_id", "0"))
                user_owned("projects", project_id)
            name = clean_text("name", "Project name", 120)
            description = clean_text("description", "Description", 1000)
            technologies = clean_text("technologies", "Technologies", 250)
            status = request.form.get("status", "Completed").strip() or "Completed"
            if status not in {"Completed", "In Progress"}:
                raise ValueError("Choose a valid project status.")
            link = safe_external_url(request.form.get("link", ""))
            demo_link = safe_external_url(request.form.get("demo_link", ""))
            image_url = safe_external_url(request.form.get("image_url", ""))
            skill_names = clean_skill_names(g.user["id"])
            completion_date = clean_date("completion_date", "Completion date")
            if not name or link is None or demo_link is None or image_url is None or completion_date is None:
                raise ValueError(
                    "Enter a project name, valid dates, and a valid http(s) project link, demo link, or screenshot URL."
                )
            if action == "edit":
                db.execute(
                    "UPDATE projects SET name=?, description=?, technologies=?, status=?, link=?, demo_link=?, image_url=?, "
                    "skill_names=?, completion_date=? "
                    "WHERE id=? AND user_id=?",
                    (
                        name,
                        description,
                        technologies,
                        status,
                        link,
                        demo_link,
                        image_url,
                        skill_names,
                        completion_date,
                        project_id,
                        g.user["id"],
                    ),
                )
                activity = f"Updated project evidence: {name}."
            else:
                db.execute(
                    "INSERT INTO projects(user_id, name, description, technologies, status, link, demo_link, image_url, "
                    "skill_names, completion_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        g.user["id"],
                        name,
                        description,
                        technologies,
                        status,
                        link,
                        demo_link,
                        image_url,
                        skill_names,
                        completion_date,
                    ),
                )
                activity = f"Added project evidence: {name}."
            db.commit()
            log_activity(g.user["id"], activity)
            flash("Project saved.", "success")
            return redirect(url_for("main.projects"))
        except ValueError as exc:
            flash(str(exc), "error")
    items = db.execute("SELECT * FROM projects WHERE user_id=? ORDER BY id DESC", (g.user["id"],)).fetchall()
    projects_data = []
    for item in items:
        record = dict(item)
        record["selected_skill_names"] = decode_skill_names(record.get("skill_names"))
        projects_data.append(record)
    return render_template(
        "projects.html",
        projects=projects_data,
        skill_options=available_skill_names(g.user["id"]),
    )


@main.post("/projects/<int:project_id>/delete")
@student_required
def delete_project(project_id):
    project = user_owned("projects", project_id)
    db = get_db()
    db.execute("DELETE FROM projects WHERE id=? AND user_id=?", (project_id, g.user["id"]))
    db.commit()
    log_activity(g.user["id"], f"Removed project evidence: {project['name']}.")
    flash("Project removed.", "success")
    return redirect(url_for("main.projects"))


@main.route("/certifications", methods=("GET", "POST"))
@student_required
def certifications():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "add")
        try:
            if action not in {"add", "edit"}:
                raise ValueError("Choose a valid certification action.")
            if action == "edit":
                certificate_id = int(request.form.get("certificate_id", "0"))
                user_owned("certifications", certificate_id)
            name = clean_text("name", "Certificate name", 120)
            issuer = clean_text("issuer", "Issuing organization", 120)
            issue_date = clean_text("issue_date", "Issue date", 10)
            link = safe_external_url(request.form.get("link", ""))
            skill_names = clean_skill_names(g.user["id"])
            if not name or link is None or clean_date("issue_date", "Issue date") is None:
                raise ValueError("Enter a certificate name, valid issue date, and http(s) verification link.")
            if action == "edit":
                db.execute(
                    "UPDATE certifications SET name=?, issuer=?, issue_date=?, link=?, skill_names=? "
                    "WHERE id=? AND user_id=?",
                    (name, issuer, issue_date, link, skill_names, certificate_id, g.user["id"]),
                )
                activity = f"Updated certification: {name}."
            else:
                db.execute(
                    "INSERT INTO certifications(user_id, name, issuer, issue_date, link, skill_names) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (g.user["id"], name, issuer, issue_date, link, skill_names),
                )
                activity = f"Added certification: {name}."
            db.commit()
            log_activity(g.user["id"], activity)
            flash("Certification saved.", "success")
            return redirect(url_for("main.certifications"))
        except ValueError as exc:
            flash(str(exc), "error")
    items = db.execute(
        "SELECT * FROM certifications WHERE user_id=? ORDER BY issue_date DESC, id DESC",
        (g.user["id"],),
    ).fetchall()
    certifications_data = []
    for item in items:
        record = dict(item)
        record["selected_skill_names"] = decode_skill_names(record.get("skill_names"))
        certifications_data.append(record)
    return render_template(
        "certifications.html",
        certifications=certifications_data,
        skill_options=available_skill_names(g.user["id"]),
    )


@main.post("/certifications/<int:certificate_id>/delete")
@student_required
def delete_certification(certificate_id):
    certificate = user_owned("certifications", certificate_id)
    db = get_db()
    db.execute("DELETE FROM certifications WHERE id=? AND user_id=?", (certificate_id, g.user["id"]))
    db.commit()
    log_activity(g.user["id"], f"Removed certification: {certificate['name']}.")
    flash("Certification removed.", "success")
    return redirect(url_for("main.certifications"))


@main.route("/assessments", methods=("GET", "POST"))
@student_required
def assessments():
    db = get_db()
    skill_names = [
        row["name"]
        for row in db.execute(
            "SELECT name FROM skills WHERE user_id=? ORDER BY name", (g.user["id"],)
        ).fetchall()
    ]
    role_skills = analyze_readiness(g.user["id"])["skills"]
    skill_names = sorted(set(skill_names + [item["name"] for item in role_skills]))

    if request.method == "POST":
        action = request.form.get("action", "add")
        try:
            if action not in {"add", "edit"}:
                raise ValueError("Choose a valid assessment action.")
            assessment_id = None
            if action == "edit":
                assessment_id = int(request.form.get("assessment_id", "0"))
                user_owned("assessments", assessment_id)
            title = clean_text("title", "Assessment name", 120)
            category = request.form.get("category", "")
            focus_skill = clean_text("skill_name", "Focused skill", 120)
            taken_on = clean_date("taken_on", "Assessment date")
            try:
                score = int(request.form.get("score", ""))
                confidence = int(request.form.get("confidence", ""))
            except ValueError:
                raise ValueError("Score and confidence must be whole numbers from 0 to 100.") from None
            if not title:
                raise ValueError("Enter an assessment name.")
            if category not in ASSESSMENT_CATEGORIES:
                raise ValueError("Choose a valid assessment category.")
            if focus_skill and focus_skill not in skill_names:
                raise ValueError("Choose a skill from your profile or career pathway.")
            if not 0 <= score <= 100 or not 0 <= confidence <= 100:
                raise ValueError("Score and confidence must be between 0 and 100.")
            if not taken_on or date.fromisoformat(taken_on) > date.today():
                raise ValueError("Assessment date must be today or earlier.")

            if action == "edit":
                db.execute(
                    "UPDATE assessments SET title=?, category=?, skill_name=?, score=?, confidence=?, taken_on=? "
                    "WHERE id=? AND user_id=?",
                    (title, category, focus_skill, score, confidence, taken_on, assessment_id, g.user["id"]),
                )
                message = f"Updated assessment result: {title}."
            else:
                db.execute(
                    "INSERT INTO assessments(user_id, title, category, skill_name, score, confidence, taken_on) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (g.user["id"], title, category, focus_skill, score, confidence, taken_on),
                )
                message = f"Recorded assessment result: {title}."
            if focus_skill:
                db.execute(
                    "UPDATE skills SET last_practiced_on=CASE "
                    "WHEN last_practiced_on='' OR last_practiced_on<? THEN ? ELSE last_practiced_on END "
                    "WHERE user_id=? AND name=? COLLATE NOCASE",
                    (taken_on, taken_on, g.user["id"], focus_skill),
                )
            db.commit()
            log_activity(g.user["id"], message)
            flash("Assessment result saved.", "success")
            return redirect(url_for("main.assessments"))
        except (ValueError, TypeError) as exc:
            flash(str(exc), "error")

    items = db.execute(
        "SELECT * FROM assessments WHERE user_id=? ORDER BY taken_on DESC, id DESC",
        (g.user["id"],),
    ).fetchall()
    return render_template(
        "assessments.html",
        assessments=items,
        categories=ASSESSMENT_CATEGORIES,
        skill_names=skill_names,
        calibration=confidence_calibration(g.user["id"]),
        today=date.today().isoformat(),
    )


@main.post("/assessments/<int:assessment_id>/delete")
@student_required
def delete_assessment(assessment_id):
    assessment = user_owned("assessments", assessment_id)
    db = get_db()
    db.execute(
        "DELETE FROM assessments WHERE id=? AND user_id=?", (assessment_id, g.user["id"])
    )
    db.commit()
    log_activity(g.user["id"], f"Removed assessment result: {assessment['title']}.")
    flash("Assessment result removed.", "success")
    return redirect(url_for("main.assessments"))


@main.route("/analytics")
@student_required
def analytics():
    period = request.args.get("period", "12w")
    data = analytics_data(g.user["id"], period)
    return render_template(
        "analytics.html",
        data=data,
        ai_configured=bool(current_app.config["AI_API_KEY"]),
        all_roles=ROLE_SKILLS,
        role_descriptions=ROLE_DESCRIPTIONS,
        career_matches=career_explorer(g.user["id"]),
    )


@main.route("/mock-interview")
@student_required
def mock_interview():
    db = get_db()
    analysis = analyze_readiness(g.user["id"])
    skill_options = sorted(
        set(available_skill_names(g.user["id"]) + [item["name"] for item in analysis["skills"]])
    )
    sessions = db.execute(
        "SELECT * FROM mock_interviews WHERE user_id=? ORDER BY id DESC LIMIT 20",
        (g.user["id"],),
    ).fetchall()
    return render_template(
        "mock_interview.html",
        analysis=analysis,
        skill_options=skill_options,
        sessions=sessions,
        ai_configured=bool(current_app.config["AI_API_KEY"]),
    )


@main.post("/api/ai/mock-interview/question")
@api_login_required
def ai_mock_interview_question():
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    try:
        payload = request.get_json()
    except BadRequest:
        return jsonify(error="The request body must be valid JSON."), 400
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify(error="The request body must be a JSON object."), 400
    skill_focus = str(payload.get("skill_focus", "")).strip()[:80]
    difficulty = str(payload.get("difficulty", "Intermediate")).strip()
    if difficulty not in {"Beginner", "Intermediate", "Advanced"}:
        return jsonify(error="Choose Beginner, Intermediate, or Advanced difficulty."), 400

    analysis, context = ai_student_context(g.user["id"])
    target_role = analysis["role"] or "Software Developer"
    focus_text = skill_focus or "core role problem solving"
    system_message = {
        "role": "system",
        "content": (
            f"You are a technical interviewer for a {target_role} candidate. "
            f"Ask ONE concise, practical {difficulty}-level interview question focused on {focus_text}. "
            "Do not include the answer or extra preamble—return only the interview question itself. "
            f"Candidate context: {context}"
        ),
    }
    try:
        question = request_completion([system_message])
    except AIServiceError as exc:
        return jsonify(error=str(exc)), exc.status_code
    return jsonify(question=question, role=target_role, skill_focus=focus_text, difficulty=difficulty)


@main.post("/api/ai/mock-interview/evaluate")
@api_login_required
def ai_mock_interview_evaluate():
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    try:
        payload = request.get_json()
    except BadRequest:
        return jsonify(error="The request body must be valid JSON."), 400
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify(error="The request body must be a JSON object."), 400

    question = str(payload.get("question", "")).strip()
    answer = str(payload.get("answer", "")).strip()
    skill_focus = str(payload.get("skill_focus", "")).strip()[:80]
    difficulty = str(payload.get("difficulty", "Intermediate")).strip()
    record_assessment = bool(payload.get("record_assessment", False))

    if not question or len(question) > 1000:
        return jsonify(error="Provide the interview question (1 to 1000 characters)."), 400
    if not answer or len(answer) > 3000:
        return jsonify(error="Enter your interview answer (1 to 3000 characters)."), 400
    if difficulty not in {"Beginner", "Intermediate", "Advanced"}:
        difficulty = "Intermediate"

    analysis, context = ai_student_context(g.user["id"])
    target_role = analysis["role"] or "Software Developer"
    system_message = {
        "role": "system",
        "content": (
            f"Evaluate a {target_role} student's answer to a {difficulty}-level interview question. "
            "Return ONLY valid JSON with integer 'score' (0 to 100) and string fields "
            "'strengths', 'improvements', and 'feedback'. Be constructive, accurate, and concise. "
            f"Context: {context}"
        ),
    }
    user_message = {
        "role": "user",
        "content": f"Question ({skill_focus or target_role}): {question}\n\nStudent Answer: {answer}",
    }
    try:
        raw = request_completion([system_message, user_message])
        evaluation = parse_interview_evaluation(raw)
    except AIServiceError as exc:
        return jsonify(error=str(exc)), exc.status_code

    combined_feedback = evaluation["feedback"]
    if evaluation["strengths"] or evaluation["improvements"]:
        parts = []
        if evaluation["strengths"]:
            parts.append(f"Strengths: {evaluation['strengths']}")
        if evaluation["improvements"]:
            parts.append(f"Improvements: {evaluation['improvements']}")
        parts.append(evaluation["feedback"])
        combined_feedback = "\n".join(parts)

    db = get_db()
    cursor = db.execute(
        "INSERT INTO mock_interviews(user_id, role, skill_focus, difficulty, question, student_answer, ai_feedback, score) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            g.user["id"],
            target_role,
            skill_focus,
            difficulty,
            question,
            answer,
            combined_feedback,
            evaluation["score"],
        ),
    )
    interview_id = cursor.lastrowid
    if record_assessment:
        db.execute(
            "INSERT INTO assessments(user_id, title, category, skill_name, score, confidence, taken_on) "
            "VALUES (?, ?, 'Interview', ?, ?, ?, ?)",
            (
                g.user["id"],
                f"Mock Interview: {skill_focus or target_role}"[:120],
                skill_focus if skill_focus in available_skill_names(g.user["id"]) else "",
                evaluation["score"],
                evaluation["score"],
                date.today().isoformat(),
            ),
        )
    db.commit()
    log_activity(g.user["id"], f"Completed AI mock interview ({skill_focus or target_role}): {evaluation['score']}%.")
    return jsonify(
        id=interview_id,
        score=evaluation["score"],
        strengths=evaluation["strengths"],
        improvements=evaluation["improvements"],
        feedback=evaluation["feedback"],
        recorded_assessment=record_assessment,
    ), 201


@main.post("/mock-interview/<int:interview_id>/delete")
@student_required
def delete_mock_interview(interview_id):
    user_owned("mock_interviews", interview_id)
    db = get_db()
    db.execute("DELETE FROM mock_interviews WHERE id=? AND user_id=?", (interview_id, g.user["id"]))
    db.commit()
    flash("Mock interview record removed.", "info")
    return redirect(url_for("main.mock_interview"))


@main.route("/settings", methods=("GET", "POST"))
@login_required
def settings():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        user = db.execute("SELECT * FROM users WHERE id=?", (g.user["id"],)).fetchone()
        if action == "password":
            current = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            if not check_password_hash(user["password_hash"], current):
                flash("Current password did not match.", "error")
            elif len(new_password) < 8:
                flash("New password must contain at least 8 characters.", "error")
            else:
                db.execute(
                    "UPDATE users SET password_hash=? WHERE id=?",
                    (generate_password_hash(new_password), g.user["id"]),
                )
                db.commit()
                flash("Password changed.", "success")
                return redirect(url_for("main.settings"))
        elif action == "reset_demo":
            if not current_app.config["SEED_DEMO_DATA"]:
                flash("Demo reset is disabled in this environment.", "error")
                return redirect(url_for("main.settings"))
            if user["email"].lower() != "demo@studentpulse.ai":
                flash("Demo reset is only available from the demo account.", "error")
            else:
                seed_demo(reset=True)
                flash("Sample data restored for the demo account.", "success")
                return redirect(url_for("main.dashboard"))
    is_demo = g.user["email"].lower() == "demo@studentpulse.ai"
    return render_template("settings.html", is_demo=is_demo)


# ── Faculty Command Center ────────────────────────────────────────────────────

@main.route("/faculty")
@faculty_required
def faculty_dashboard():
    return render_template("faculty.html", cohort=faculty_dashboard_data())


@main.route("/faculty/students/<int:student_id>")
@faculty_required
def faculty_student_report(student_id):
    report = faculty_student_detail(student_id)
    if report is None:
        abort(404)
    return render_template(
        "faculty_student.html",
        report=report,
        today=date.today().isoformat(),
    )


@main.post("/faculty/students/<int:student_id>/feedback")
@faculty_required
def faculty_leave_feedback(student_id):
    db = get_db()
    student = db.execute(
        "SELECT id, name FROM users WHERE id=? AND role='student'", (student_id,)
    ).fetchone()
    if not student:
        abort(404)
    feedback_type = request.form.get("feedback_type", "General").strip()
    if feedback_type not in {"General", "Project", "Skill Gap", "Intervention"}:
        flash("Choose a valid feedback category.", "error")
        return redirect(url_for("main.faculty_student_report", student_id=student_id))
    try:
        message = clean_text("message", "Feedback message", 1000)
        target_title = clean_text("target_title", "Target subject", 120)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("main.faculty_student_report", student_id=student_id))
    if not message:
        flash("Enter a feedback message.", "error")
        return redirect(url_for("main.faculty_student_report", student_id=student_id))

    project_id_raw = request.form.get("project_id", "").strip()
    if project_id_raw:
        try:
            pid = int(project_id_raw)
        except ValueError:
            abort(400)
        proj = db.execute(
            "SELECT id, name FROM projects WHERE id=? AND user_id=?", (pid, student_id)
        ).fetchone()
        if not proj:
            abort(404)
        target_title = proj["name"]
        feedback_type = "Project"
        db.execute(
            "UPDATE projects SET mentor_feedback=?, feedback_by=?, feedback_at=? WHERE id=? AND user_id=?",
            (message, g.user["name"], date.today().isoformat(), pid, student_id),
        )

    db.execute(
        "INSERT INTO faculty_feedback(student_id, faculty_id, feedback_type, target_title, message) "
        "VALUES (?, ?, ?, ?, ?)",
        (student_id, g.user["id"], feedback_type, target_title, message),
    )
    db.commit()
    log_activity(student_id, f"Mentor feedback received ({feedback_type}).")
    flash(f"Feedback sent to {student['name']}.", "success")
    return redirect(url_for("main.faculty_student_report", student_id=student_id))


@main.post("/faculty/students/<int:student_id>/assign-task")
@faculty_required
def faculty_assign_task(student_id):
    db = get_db()
    student = db.execute(
        "SELECT u.id, u.name, p.career_goal FROM users u JOIN profiles p ON p.user_id=u.id "
        "WHERE u.id=? AND u.role='student'",
        (student_id,),
    ).fetchone()
    if not student:
        abort(404)
    try:
        title = clean_text("title", "Task title", 120)
        description = clean_text("description", "Description", 500)
        skill_name = clean_text("skill_name", "Skill", 80)
        priority = request.form.get("priority", "High")
        minutes = int(request.form.get("estimated_minutes", "60"))
        due_date = clean_date("due_date", "Due date")
        if not title or priority not in {"High", "Medium", "Low"} or not 5 <= minutes <= 1440:
            raise ValueError("Enter a valid task title, priority, and duration (5–1440 min).")
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("main.faculty_student_report", student_id=student_id))

    db.execute(
        "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes, due_date, assigned_by, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'faculty')",
        (
            student_id,
            student["career_goal"],
            title,
            description,
            skill_name,
            priority,
            minutes,
            due_date,
            g.user["id"],
        ),
    )
    db.commit()
    log_activity(student_id, f"Faculty assigned task: {title}.")
    flash(f"Assigned task to {student['name']}.", "success")
    return redirect(url_for("main.faculty_student_report", student_id=student_id))


@main.get("/faculty/export/cohort.csv")
@faculty_required
def faculty_export_cohort():
    cohort = faculty_dashboard_data()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Student Name",
            "Email",
            "College",
            "Degree",
            "Career Goal",
            "Readiness (%)",
            "Assessments",
            "Assessment Avg (%)",
            "Projects",
            "Open Tasks",
            "Overdue Tasks",
            "Skills Due Review",
            "Support Status",
            "Support Reasons",
        ]
    )
    for s in cohort["students"]:
        writer.writerow(
            [
                csv_safe(s["name"]),
                csv_safe(s["email"]),
                csv_safe(s["college"]),
                csv_safe(s["degree"]),
                csv_safe(s["career_goal"] or "Undeclared"),
                s["readiness"],
                s["assessment_count"],
                "" if s["assessment_avg"] is None else s["assessment_avg"],
                s["project_count"],
                s["open_tasks"],
                s["overdue_tasks"],
                s["retention_due"],
                "Needs Support" if s["needs_support"] else "On Track",
                csv_safe("; ".join(s["support_reasons"])),
            ]
        )
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=studentpulse_cohort_report.csv"},
    )


@main.get("/faculty/students/<int:student_id>/export.csv")
@faculty_required
def faculty_export_student(student_id):
    report = faculty_student_detail(student_id)
    if report is None:
        abort(404)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["StudentPulse Individual Progress Report"])
    writer.writerow(["Name", csv_safe(report["student"]["name"])])
    writer.writerow(["Email", csv_safe(report["student"]["email"])])
    writer.writerow(["Career Goal", csv_safe(report["analysis"]["role"] or "Undeclared")])
    writer.writerow(["Readiness (%)", report["analysis"]["readiness"]])
    writer.writerow(["Digital Twin Tier", report["digital_twin"]["tier"]])
    writer.writerow([])
    writer.writerow(["Skill", "Level", "Target", "Status", "Last Practiced"])
    for item in report["analysis"]["skills"]:
        writer.writerow(
            [
                csv_safe(item["name"]),
                csv_safe(item["level_label"]),
                csv_safe(item["target_label"]),
                csv_safe(item["status"]),
                csv_safe(item["last_practiced_on"] or "Not logged"),
            ]
        )
    writer.writerow([])
    writer.writerow(["Assessment", "Category", "Skill", "Score (%)", "Confidence (%)", "Date"])
    for a in report["assessments"]:
        writer.writerow(
            [
                csv_safe(a["title"]),
                csv_safe(a["category"]),
                csv_safe(a["skill_name"]),
                a["score"],
                a["confidence"],
                csv_safe(a["taken_on"]),
            ]
        )
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=student_{student_id}_report.csv"},
    )
