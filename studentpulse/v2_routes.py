"""StudentPulse AI 2.0 blueprint — clean modular routes for Phases 1–7."""

import csv
import io
import json
import secrets
from datetime import date
from functools import wraps
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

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

from .ai import AIServiceError, active_ai_provider, ai_provider_status, request_completion
from .ai_providers import (
    check_provider_health,
    get_provider_statuses,
    get_usage_summary,
    is_cross_provider_fallback_enabled,
)
from .db import ROLE_DESCRIPTIONS, ROLE_SKILLS, get_db, log_activity
from .extensions import limiter, user_or_ip_key
from .integrations.github import (
    GitHubIntegrationError,
    analyze_github_profile,
    decrypt_token,
    encrypt_token,
)
from .integrations.jobs import discover_opportunities
from .integrations.learning import recommend_curated_resources, search_youtube_learning
from .placement import placement_dashboard_data
from .resume import (
    analyze_resume_ats_style,
    build_resume_prefill,
    coding_practice_recommendations,
    match_job_description,
)
from .services import analyze_readiness, compare_roles, get_profile

v2 = Blueprint("v2", __name__)

JOB_STATUSES = ("saved", "applied", "interview", "offer", "rejected")
LEARNING_STATUSES = ("saved", "in_progress", "completed")


def _load_session_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = get_db().execute(
        "SELECT id, name, email, role, email_verified, session_version "
        "FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if not user or session.get("session_version") != user["session_version"]:
        session.clear()
        return None
    return user


def v2_student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = _load_session_user()
        if not user:
            flash("Please log in to continue.", "info")
            return redirect(url_for("main.login"))
        g.user = user
        if user["role"] == "faculty":
            return redirect(url_for("main.faculty_dashboard"))
        if user["role"] == "placement_officer":
            return redirect(url_for("v2.placement_dashboard"))
        return view(*args, **kwargs)
    return wrapped


def v2_student_api_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = _load_session_user()
        if not user:
            return jsonify(error="Authentication required.", login_url=url_for("main.login")), 401
        g.user = user
        if user["role"] != "student":
            return jsonify(error="This endpoint is only available to student accounts."), 403
        return view(*args, **kwargs)
    return wrapped


def v2_login_api_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = _load_session_user()
        if not user:
            return jsonify(error="Authentication required."), 401
        g.user = user
        return view(*args, **kwargs)
    return wrapped


def placement_officer_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = _load_session_user()
        if not user:
            flash("Please log in to continue.", "info")
            return redirect(url_for("main.login"))
        g.user = user
        if user["role"] != "placement_officer":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _safe_url(value):
    val = (value or "").strip()
    if not val:
        return ""
    parsed = urlparse(val)
    return val if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


# ── Phase 1: AI Provider Health & Usage Telemetry ────────────────────────────

@v2.get("/api/ai/providers/health")
@v2_login_api_required
def ai_providers_health():
    statuses = get_provider_statuses()
    health = [check_provider_health(item["name"]) for item in statuses]
    usage = get_usage_summary(user_id=g.user["id"], limit_days=30)
    return jsonify(
        active_provider=active_ai_provider() or "rules_based",
        cross_provider_fallback_enabled=is_cross_provider_fallback_enabled(),
        providers=health,
        policy_notes={item["name"]: item["policy_note"] for item in statuses},
        usage_30d=usage,
    )


# ── Phase 2: Role Comparison Matrix ──────────────────────────────────────────

@v2.get("/career/compare")
@v2_student_api_required
def career_compare():
    role_a = (request.args.get("role_a") or "").strip()
    role_b = (request.args.get("role_b") or "").strip()
    roles = list(ROLE_SKILLS.keys())
    if role_a not in ROLE_SKILLS:
        profile = get_profile(g.user["id"])
        role_a = (profile["career_goal"] if profile else "") or roles[0]
    if role_b not in ROLE_SKILLS:
        role_b = next((r for r in roles if r != role_a), roles[0])
    result = compare_roles(g.user["id"], role_a, role_b)
    if result is None:
        return jsonify(error="Choose two valid career roles."), 400
    return jsonify(result)


# ── Phase 3: Resume Builder, Honest ATS-Style Analyzer, JD Matcher & Coding ─

@v2.route("/resume-builder", methods=("GET", "POST"))
@v2_student_required
def resume_builder():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "save").strip().lower()
        if action != "save":
            flash("Choose a valid resume action.", "error")
            return redirect(url_for("v2.resume_builder"))
        title = (request.form.get("title") or "Primary Resume").strip()[:120] or "Primary Resume"
        target_role = (request.form.get("target_role") or "").strip()
        if target_role and target_role not in ROLE_SKILLS:
            target_role = ""
        fields = {
            "summary": (request.form.get("summary") or "").strip()[:1500],
            "education_text": (request.form.get("education_text") or "").strip()[:1000],
            "skills_text": (request.form.get("skills_text") or "").strip()[:1000],
            "experience_text": (request.form.get("experience_text") or "").strip()[:3000],
            "projects_text": (request.form.get("projects_text") or "").strip()[:3500],
            "certifications_text": (request.form.get("certifications_text") or "").strip()[:1500],
            "links_text": (request.form.get("links_text") or "").strip()[:600],
        }
        existing = db.execute(
            "SELECT id FROM resumes WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (g.user["id"],),
        ).fetchone()
        if existing:
            db.execute(
                "UPDATE resumes SET title=?, target_role=?, summary=?, education_text=?, skills_text=?, "
                "experience_text=?, projects_text=?, certifications_text=?, links_text=?, "
                "updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?",
                (
                    title, target_role, fields["summary"], fields["education_text"],
                    fields["skills_text"], fields["experience_text"], fields["projects_text"],
                    fields["certifications_text"], fields["links_text"], existing["id"], g.user["id"],
                ),
            )
        else:
            db.execute(
                "INSERT INTO resumes(user_id, title, target_role, summary, education_text, skills_text, "
                "experience_text, projects_text, certifications_text, links_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    g.user["id"], title, target_role, fields["summary"], fields["education_text"],
                    fields["skills_text"], fields["experience_text"], fields["projects_text"],
                    fields["certifications_text"], fields["links_text"],
                ),
            )
        db.commit()
        log_activity(g.user["id"], "Saved resume draft.")
        flash("Resume draft saved.", "success")
        return redirect(url_for("v2.resume_builder"))

    saved_row = db.execute(
        "SELECT * FROM resumes WHERE user_id=? ORDER BY id DESC LIMIT 1",
        (g.user["id"],),
    ).fetchone()
    prefill = build_resume_prefill(g.user["id"])
    resume_data = dict(saved_row) if saved_row else prefill
    resume_data.setdefault("display_name", prefill["display_name"])
    resume_data.setdefault("display_email", prefill["display_email"])

    ats_report = analyze_resume_ats_style(resume_data)
    analysis = analyze_readiness(g.user["id"])
    coding_tracks = coding_practice_recommendations(analysis["role"], analysis["skills"])
    return render_template(
        "resume_builder.html",
        resume=resume_data,
        ats=ats_report,
        roles=list(ROLE_SKILLS.keys()),
        role_descriptions=ROLE_DESCRIPTIONS,
        coding_tracks=coding_tracks,
        ai_status=ai_provider_status(),
    )


@v2.post("/api/resume/analyze")
@v2_student_api_required
def api_resume_analyze():
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Send a valid JSON object."), 400
    report = analyze_resume_ats_style(payload)
    return jsonify(report)


@v2.post("/api/resume/match-jd")
@limiter.limit(lambda: current_app.config["RATE_LIMIT_AI_ANALYTICS"], key_func=user_or_ip_key)
@v2_student_api_required
def api_resume_match_jd():
    if not request.is_json:
        return jsonify(error="Send a JSON request."), 415
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Send a valid JSON object."), 400
    jd_text = str(payload.get("job_description") or "").strip()
    if not jd_text or len(jd_text) > 8000:
        return jsonify(error="Paste a job description between 1 and 8000 characters."), 400
    resume_text = str(payload.get("resume_text") or "").strip()[:10_000]
    if not resume_text:
        row = get_db().execute(
            "SELECT summary, skills_text, experience_text, projects_text, certifications_text "
            "FROM resumes WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (g.user["id"],),
        ).fetchone()
        if row:
            resume_text = "\n".join(row[k] or "" for k in row.keys())
    saved_skills = [
        r["name"]
        for r in get_db().execute("SELECT name FROM skills WHERE user_id=?", (g.user["id"],)).fetchall()
    ]
    match = match_job_description(resume_text, jd_text, saved_skills=saved_skills)

    ai_tips = None
    ai_source = "rules_based"
    ai_label = "Rules-based"
    ai_model = ""
    fallback = False
    warning = None
    use_ai = bool(payload.get("use_ai", False))
    provider = active_ai_provider()
    if use_ai and provider is not None and match is not None:
        status_info = ai_provider_status()
        try:
            prompt = {
                "matched_keywords": match["matched_keywords"],
                "missing_keywords": match["missing_keywords"],
                "match_percent": match["match_percent"],
                "job_description_excerpt": jd_text[:2500],
            }
            ai_tips = request_completion(
                [
                    {
                        "role": "system",
                        "content": (
                            "Give 3 concise, honest resume tailoring tips based ONLY on the keyword overlap JSON. "
                            "Never tell the student to lie or add unpracticed skills. Never claim to predict hiring "
                            "or guarantee ATS passage."
                        ),
                    },
                    {"role": "user", "content": json.dumps(prompt, ensure_ascii=True)},
                ],
                max_output_tokens=500,
                feature="jd_match",
            )
            ai_source = provider
            ai_label = status_info["provider_label"]
            ai_model = status_info["model"]
        except AIServiceError as exc:
            ai_tips = None
            ai_source = "rules_fallback"
            ai_label = "Rules-based fallback"
            fallback = True
            warning = str(exc)
    response_body = {
        **match,
        "ai_tips": ai_tips,
        "source": ai_source,
        "provider_label": ai_label,
        "model": ai_model,
        "fallback": fallback,
    }
    if warning:
        response_body["warning"] = warning
    return jsonify(response_body)


# ── Phase 4: GitHub Portfolio Intelligence ───────────────────────────────────

@v2.route("/github-portfolio", methods=("GET", "POST"))
@v2_student_required
def github_portfolio():
    db = get_db()
    oauth_configured = bool(
        current_app.config.get("GITHUB_CLIENT_ID") and current_app.config.get("GITHUB_CLIENT_SECRET")
    )
    if request.method == "POST":
        action = request.form.get("action", "scan").strip().lower()
        if action == "disconnect":
            db.execute("DELETE FROM github_connections WHERE user_id=?", (g.user["id"],))
            db.commit()
            flash("GitHub connection and cached snapshot removed.", "info")
            return redirect(url_for("v2.github_portfolio"))
        if action == "scan":
            username = (request.form.get("github_username") or "").strip()
            clean_target = username.lstrip("@").casefold()
            existing = db.execute(
                "SELECT github_username, encrypted_token FROM github_connections WHERE user_id=?",
                (g.user["id"],),
            ).fetchone()
            same_account = bool(
                existing and (existing["github_username"] or "").strip().casefold() == clean_target
            )
            stored_token = existing["encrypted_token"] if (existing and same_account) else ""
            token = decrypt_token(stored_token) if stored_token else ""
            if stored_token and not token:
                # Secret rotation or invalid ciphertext: clear stale token safely.
                current_app.logger.warning("Cleared undecryptable GitHub OAuth token during profile scan.")
                stored_token = ""
            try:
                result = analyze_github_profile(username, token=token)
                db.execute(
                    "INSERT INTO github_connections(user_id, github_username, encrypted_token, profile_json, repos_json, summary_json, last_synced_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
                    "ON CONFLICT(user_id) DO UPDATE SET github_username=excluded.github_username, "
                    "encrypted_token=excluded.encrypted_token, "
                    "profile_json=excluded.profile_json, repos_json=excluded.repos_json, "
                    "summary_json=excluded.summary_json, last_synced_at=CURRENT_TIMESTAMP",
                    (
                        g.user["id"],
                        result["profile"]["login"],
                        stored_token,
                        json.dumps(result["profile"]),
                        json.dumps(result["repos"]),
                        json.dumps(result["summary"]),
                    ),
                )
                db.commit()
                log_activity(g.user["id"], f"Synced public GitHub portfolio (@{result['profile']['login']}).")
                flash("GitHub portfolio analyzed successfully.", "success")
            except GitHubIntegrationError as exc:
                flash(str(exc), "error")
            return redirect(url_for("v2.github_portfolio"))

    row = db.execute(
        "SELECT github_username, encrypted_token, profile_json, repos_json, summary_json, last_synced_at "
        "FROM github_connections WHERE user_id=?",
        (g.user["id"],),
    ).fetchone()
    connection = None
    if row:
        try:
            connection = {
                "username": row["github_username"],
                "oauth_connected": bool(row["encrypted_token"]),
                "profile": json.loads(row["profile_json"] or "{}"),
                "repos": json.loads(row["repos_json"] or "[]"),
                "summary": json.loads(row["summary_json"] or "{}"),
                "last_synced_at": row["last_synced_at"],
            }
        except json.JSONDecodeError:
            connection = None
    return render_template(
        "github_portfolio.html",
        connection=connection,
        oauth_configured=oauth_configured,
    )


@v2.get("/auth/github")
@v2_student_required
def github_oauth_start():
    client_id = current_app.config.get("GITHUB_CLIENT_ID", "")
    if not client_id or not current_app.config.get("GITHUB_CLIENT_SECRET"):
        flash("GitHub OAuth is not configured on the server. Use public username scan instead.", "info")
        return redirect(url_for("v2.github_portfolio"))
    state = secrets.token_urlsafe(24)
    session["github_oauth_state"] = state
    params = urlencode(
        {
            "client_id": client_id,
            "scope": "read:user",
            "state": state,
            "redirect_uri": url_for("v2.github_oauth_callback", _external=True),
        }
    )
    return redirect(f"https://github.com/login/oauth/authorize?{params}")


@v2.get("/auth/github/callback")
@v2_student_required
def github_oauth_callback():
    expected_state = session.pop("github_oauth_state", None)
    received_state = request.args.get("state", "")
    code = request.args.get("code", "")
    if not expected_state or not secrets.compare_digest(expected_state, received_state) or not code:
        flash("Invalid GitHub OAuth state. Please try again.", "error")
        return redirect(url_for("v2.github_portfolio"))

    client_id = current_app.config.get("GITHUB_CLIENT_ID", "")
    client_secret = current_app.config.get("GITHUB_CLIENT_SECRET", "")
    token_req = Request(
        "https://github.com/login/oauth/access_token",
        data=urlencode({"client_id": client_id, "client_secret": client_secret, "code": code}).encode("utf-8"),
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(token_req, timeout=12) as resp:
            tok_data = json.loads(resp.read(50_000).decode("utf-8"))
        access_token = tok_data.get("access_token", "")
        if not access_token:
            raise ValueError("Missing access token.")
        user_req = Request(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json", "User-Agent": "StudentPulseAI/2.0"},
        )
        with urlopen(user_req, timeout=12) as uresp:
            gh_user = json.loads(uresp.read(50_000).decode("utf-8"))
        username = gh_user.get("login", "")
        analysis = analyze_github_profile(username, token=access_token, use_cache=False)
        enc_tok = encrypt_token(access_token)
        db = get_db()
        db.execute(
            "INSERT INTO github_connections(user_id, github_username, encrypted_token, profile_json, repos_json, summary_json, last_synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(user_id) DO UPDATE SET github_username=excluded.github_username, "
            "encrypted_token=excluded.encrypted_token, profile_json=excluded.profile_json, "
            "repos_json=excluded.repos_json, summary_json=excluded.summary_json, last_synced_at=CURRENT_TIMESTAMP",
            (
                g.user["id"], username, enc_tok,
                json.dumps(analysis["profile"]), json.dumps(analysis["repos"]), json.dumps(analysis["summary"]),
            ),
        )
        db.commit()
        flash(f"Connected GitHub account @{username} via OAuth.", "success")
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, GitHubIntegrationError, json.JSONDecodeError):
        flash("GitHub OAuth connection failed. Please try again or use public username scan.", "error")
    return redirect(url_for("v2.github_portfolio"))


# ── Phase 5: Smart Learning ──────────────────────────────────────────────────

@v2.route("/learning")
@v2_student_required
def learning():
    analysis = analyze_readiness(g.user["id"])
    curated = recommend_curated_resources(analysis["skills"])
    progress_rows = get_db().execute(
        "SELECT * FROM learning_progress WHERE user_id=? ORDER BY updated_at DESC",
        (g.user["id"],),
    ).fetchall()
    progress_by_key = {row["resource_key"]: row["status"] for row in progress_rows}
    completed_items = [dict(r) for r in progress_rows if r["status"] == "completed"]
    saved_items = [dict(r) for r in progress_rows if r["status"] in {"saved", "in_progress"}]

    yt_query = (request.args.get("q") or "").strip()
    yt_result = None
    if yt_query:
        yt_result = search_youtube_learning(yt_query)

    return render_template(
        "learning.html",
        analysis=analysis,
        curated=curated,
        progress_by_key=progress_by_key,
        completed_items=completed_items,
        saved_items=saved_items,
        yt_query=yt_query,
        yt_result=yt_result,
        youtube_configured=bool(current_app.config.get("YOUTUBE_API_KEY")),
    )


@v2.post("/learning/progress")
@v2_student_required
def learning_progress_update():
    resource_key = (request.form.get("resource_key") or "").strip()[:120]
    title = (request.form.get("title") or "").strip()[:160]
    provider = (request.form.get("provider") or "").strip()[:100]
    url = _safe_url(request.form.get("url") or "")
    skill_name = (request.form.get("skill_name") or "").strip()[:80]
    resource_type = (request.form.get("resource_type") or "course").strip()[:40]
    source = (request.form.get("source") or "curated").strip()[:40]
    status = (request.form.get("status") or "saved").strip().lower()

    if not resource_key or not title or url is None or status not in LEARNING_STATUSES:
        flash("Provide valid learning resource details.", "error")
        return redirect(url_for("v2.learning"))

    db = get_db()
    db.execute(
        "INSERT INTO learning_progress(user_id, resource_key, title, provider, url, skill_name, resource_type, status, source, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
        "ON CONFLICT(user_id, resource_key) DO UPDATE SET status=excluded.status, updated_at=CURRENT_TIMESTAMP",
        (g.user["id"], resource_key, title, provider, url, skill_name, resource_type, status, source),
    )
    db.commit()
    if status == "completed":
        log_activity(g.user["id"], f"Marked learning resource completed: {title}.")
    flash(f"Updated learning status: {status.replace('_', ' ').title()}.", "success")
    return redirect(url_for("v2.learning"))


# ── Phase 6: Job & Internship Discovery & Application Tracker ────────────────

@v2.route("/jobs")
@v2_student_required
def jobs_board():
    db = get_db()
    query = (request.args.get("q") or "").strip()[:80]
    location = (request.args.get("location") or "").strip()[:60]
    remote_only = request.args.get("remote") == "1"
    run_search = request.args.get("search") == "1" or bool(query or location or remote_only)

    student_skills = [
        r["name"]
        for r in db.execute("SELECT name FROM skills WHERE user_id=? ORDER BY name", (g.user["id"],)).fetchall()
    ]
    discovery = None
    if run_search:
        discovery = discover_opportunities(
            query=query,
            location=location,
            remote_only=remote_only,
            student_skills=student_skills,
        )

    tracked = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM job_applications WHERE user_id=? ORDER BY "
            "CASE WHEN deadline<>'' THEN 0 ELSE 1 END, deadline ASC, id DESC",
            (g.user["id"],),
        ).fetchall()
    ]
    today_iso = date.today().isoformat()
    upcoming_deadlines = [
        t for t in tracked if t["deadline"] and t["deadline"] >= today_iso and t["status"] not in {"offer", "rejected"}
    ]
    return render_template(
        "jobs.html",
        query=query,
        location=location,
        remote_only=remote_only,
        discovery=discovery,
        tracked=tracked,
        upcoming_deadlines=upcoming_deadlines,
        statuses=JOB_STATUSES,
        today=today_iso,
        adzuna_configured=bool(
            current_app.config.get("ADZUNA_APP_ID") and current_app.config.get("ADZUNA_APP_KEY")
        ),
    )


@v2.post("/jobs/track")
@v2_student_required
def jobs_track():
    title = (request.form.get("title") or "").strip()[:140]
    company = (request.form.get("company") or "").strip()[:120]
    location = (request.form.get("location") or "").strip()[:100]
    remote_flag = 1 if request.form.get("remote") == "1" else 0
    apply_url = _safe_url(request.form.get("apply_url") or "")
    source = (request.form.get("source") or "manual").strip()[:40]
    external_id = (request.form.get("external_id") or "").strip()[:120]
    status = (request.form.get("status") or "saved").strip().lower()
    deadline = (request.form.get("deadline") or "").strip()[:10]
    notes = (request.form.get("notes") or "").strip()[:500]
    matched_raw = (request.form.get("matched_skills") or "[]").strip()

    if not title or apply_url is None or status not in JOB_STATUSES:
        flash("Enter a valid role title, http(s) URL, and status.", "error")
        return redirect(url_for("v2.jobs_board"))
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError:
            flash("Deadline must be a valid YYYY-MM-DD date.", "error")
            return redirect(url_for("v2.jobs_board"))
    try:
        parsed_skills = json.loads(matched_raw)
        matched_json = json.dumps(parsed_skills if isinstance(parsed_skills, list) else [])
    except json.JSONDecodeError:
        matched_json = "[]"

    db = get_db()
    db.execute(
        "INSERT INTO job_applications(user_id, external_id, source, title, company, location, "
        "remote_flag, apply_url, matched_skills_json, status, deadline, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            g.user["id"], external_id, source, title, company, location,
            remote_flag, apply_url, matched_json, status, deadline, notes,
        ),
    )
    db.commit()
    log_activity(g.user["id"], f"Tracked opportunity: {title} ({status}).")
    flash("Opportunity saved to your application tracker.", "success")
    return redirect(url_for("v2.jobs_board"))


@v2.post("/jobs/<int:app_id>/status")
@v2_student_required
def jobs_update_status(app_id):
    status = (request.form.get("status") or "").strip().lower()
    deadline = (request.form.get("deadline") or "").strip()[:10]
    notes = (request.form.get("notes") or "").strip()[:500]
    if status not in JOB_STATUSES:
        flash("Choose a valid application status.", "error")
        return redirect(url_for("v2.jobs_board"))
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError:
            flash("Invalid deadline date.", "error")
            return redirect(url_for("v2.jobs_board"))
    db = get_db()
    row = db.execute("SELECT id FROM job_applications WHERE id=? AND user_id=?", (app_id, g.user["id"])).fetchone()
    if not row:
        abort(404)
    db.execute(
        "UPDATE job_applications SET status=?, deadline=?, notes=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?",
        (status, deadline, notes, app_id, g.user["id"]),
    )
    db.commit()
    flash("Application status updated.", "success")
    return redirect(url_for("v2.jobs_board"))


@v2.post("/jobs/<int:app_id>/delete")
@v2_student_required
def jobs_delete(app_id):
    db = get_db()
    row = db.execute("SELECT id FROM job_applications WHERE id=? AND user_id=?", (app_id, g.user["id"])).fetchone()
    if not row:
        abort(404)
    db.execute("DELETE FROM job_applications WHERE id=? AND user_id=?", (app_id, g.user["id"]))
    db.commit()
    flash("Removed opportunity from tracker.", "info")
    return redirect(url_for("v2.jobs_board"))


# ── Phase 7: Placement Officer Intelligence ──────────────────────────────────

@v2.get("/placement")
@placement_officer_required
def placement_dashboard():
    role_filter = (request.args.get("role") or "").strip()
    try:
        min_readiness = max(0, min(100, int(request.args.get("min_readiness") or "0")))
    except ValueError:
        min_readiness = 0
    data = placement_dashboard_data(g.user["id"], role_filter=role_filter, min_readiness=min_readiness)
    return render_template(
        "placement.html",
        data=data,
        roles=list(ROLE_SKILLS.keys()),
        role_filter=role_filter,
        min_readiness=min_readiness,
    )


@v2.get("/placement/export.csv")
@placement_officer_required
def placement_export_csv():
    data = placement_dashboard_data(g.user["id"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Student Name", "Email", "Degree", "Target Graduation",
        "Career Goal", "Readiness (%)", "Assessments", "Avg Score (%)",
        "Projects", "Active Applications", "Overdue Tasks", "Missing Skills",
    ])
    for s in data["students"]:
        writer.writerow([
            _csv_safe(s["name"]),
            _csv_safe(s["email"]),
            _csv_safe(s["degree"]),
            _csv_safe(s["target_graduation"]),
            _csv_safe(s["career_goal"]),
            s["readiness"],
            s["assessment_count"],
            "" if s["assessment_avg"] is None else s["assessment_avg"],
            s["project_count"],
            s["active_applications"],
            s["overdue_tasks"],
            _csv_safe("; ".join(s["missing_skills"])),
        ])
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=studentpulse_placement_batch.csv"},
    )
