import os
import re
import secrets
from datetime import date, timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, g, jsonify, request
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from .db import close_db, get_db, init_db, seed_demo
from .routes import main


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    if not os.environ.get("VERCEL"):
        load_dotenv(project_root / ".env")
    app_environment = os.environ.get("APP_ENV", "development").lower()
    secret_key = os.environ.get("SECRET_KEY")
    if (
        (not secret_key or secret_key == "replace-with-a-long-random-secret")
        and app_environment != "production"
        and test_config is None
        and not os.environ.get("VERCEL")
    ):
        secret_key = secrets.token_hex(32)
        env_file = project_root / ".env"
        existing_env = env_file.read_text(encoding="utf-8") if env_file.exists() else ""
        env_lines = existing_env.splitlines()
        for index, line in enumerate(env_lines):
            if line.startswith("SECRET_KEY="):
                env_lines[index] = f"SECRET_KEY={secret_key}"
                break
        else:
            env_lines.append(f"SECRET_KEY={secret_key}")
        env_file.write_text("\n".join(env_lines) + "\n", encoding="utf-8")
        os.environ["SECRET_KEY"] = secret_key
    default_database = (
        "/tmp/studentpulse.sqlite3"
        if os.environ.get("VERCEL")
        else str(Path(project_root / "instance" / "studentpulse.sqlite3"))
    )
    if app_environment == "production":
        if not secret_key or secret_key == "replace-with-a-long-random-secret":
            raise RuntimeError("Set SECRET_KEY before starting StudentPulse AI in production.")
        if len(secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters in production.")

    seed_demo_data = os.environ.get(
        "SEED_DEMO_DATA", "0" if app_environment == "production" else "1"
    ).strip().lower() in {"1", "true", "yes"}
    allow_faculty_registration = os.environ.get(
        "ALLOW_FACULTY_REGISTRATION",
        "0" if app_environment == "production" else "1",
    ).strip().lower() in {"1", "true", "yes"}

    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
    )
    app.config.from_mapping(
        SECRET_KEY=secret_key or "dev-key-change-before-deployment",
        DATABASE=os.environ.get(
            "DATABASE_PATH", default_database
        ),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        AI_API_KEY=os.environ.get("AI_API_KEY", ""),
        AI_BASE_URL=os.environ.get("AI_BASE_URL", "https://api.openai.com/v1"),
        AI_MODEL=os.environ.get("AI_MODEL", "gpt-4o-mini"),
        DEBUG=app_environment != "production" and os.environ.get("FLASK_DEBUG", "0") == "1",
        SEED_DEMO_DATA=seed_demo_data,
        ALLOW_FACULTY_REGISTRATION=allow_faculty_registration,
        TRUSTED_HOSTS=[
            host.strip()
            for host in os.environ.get("TRUSTED_HOSTS", "").split(",")
            if host.strip()
        ] or None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=app_environment == "production",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_REFRESH_EACH_REQUEST=False,
        WTF_CSRF_ENABLED=True,
    )
    if test_config:
        app.config.update(test_config)
    if not os.environ.get("VERCEL"):
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    CSRFProtect(app)
    app.register_blueprint(main)
    app.teardown_appcontext(close_db)

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if app_environment == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000"
            )
        return response

    @app.get("/healthz")
    def health_check():
        get_db().execute("SELECT 1").fetchone()
        return jsonify(status="ok")

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        if request.path.startswith("/api/"):
            return jsonify(error=exc.description or "CSRF token missing or invalid."), 400
        return exc.get_response()

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc):
        if request.path.startswith("/api/"):
            return jsonify(error=exc.description or "Request error."), exc.code
        return exc.get_response()

    @app.context_processor
    def inject_workspace_alerts():
        user = getattr(g, "user", None)
        if user is None:
            return {}
        today = date.today().isoformat()
        horizon = (date.today() + timedelta(days=7)).isoformat()
        db = get_db()
        due_tasks = db.execute(
            "SELECT id, title, due_date FROM tasks WHERE user_id=? AND completed=0 "
            "AND due_date<>'' AND due_date<=? ORDER BY due_date, id LIMIT 6",
            (user["id"], horizon),
        ).fetchall()
        feedback_count = db.execute(
            "SELECT COUNT(*) AS c FROM faculty_feedback WHERE student_id=?",
            (user["id"],),
        ).fetchone()["c"]
        return {
            "shell_alerts": due_tasks,
            "shell_alert_count": len(due_tasks),
            "shell_feedback_count": feedback_count,
            "shell_today": today,
        }

    with app.app_context():
        init_db()
        if app.config["SEED_DEMO_DATA"]:
            seed_demo()

    @app.cli.command("create-faculty")
    def create_faculty_command():
        """Create a faculty account using an interactive password prompt."""
        name = click.prompt("Faculty name").strip()
        email = click.prompt("Faculty email").strip().lower()
        password = click.prompt(
            "Password", hide_input=True, confirmation_prompt=True
        )
        if not name or len(name) > 80:
            raise click.ClickException("Name must contain 1 to 80 characters.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 254:
            raise click.ClickException("Enter a valid email address.")
        if len(password) < 12:
            raise click.ClickException("Faculty passwords must contain at least 12 characters.")

        db = get_db()
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            raise click.ClickException("An account with that email already exists.")
        cursor = db.execute(
            "INSERT INTO users(name, email, password_hash, role) VALUES (?, ?, ?, 'faculty')",
            (name, email, generate_password_hash(password)),
        )
        db.execute("INSERT INTO profiles(user_id) VALUES (?)", (cursor.lastrowid,))
        db.commit()
        click.echo(f"Faculty account created for {email}.")

    @app.cli.command("reset-demo")
    def reset_demo_command():
        """Restore the clearly labeled demo account and its sample data."""
        if not app.config["SEED_DEMO_DATA"]:
            raise click.ClickException(
                "Demo data is disabled. Set SEED_DEMO_DATA=1 only for a safe demo environment."
            )
        seed_demo(reset=True)
        click.echo("Demo account restored: demo@studentpulse.ai / Demo1234!")

    return app
