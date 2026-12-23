import sqlite3
from datetime import date, timedelta
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

from .database import open_database


ROLE_SKILLS = {
    "Software Developer": [
        ("Python", 2, "Builds problem-solving and application development foundations."),
        ("Data Structures", 2, "Helps select efficient ways to organize and process data."),
        ("Git", 2, "Supports collaboration and safe version control."),
        ("SQL", 2, "Most applications need reliable data storage and retrieval."),
        ("Testing", 2, "Improves reliability and makes changes safer."),
        ("API Development", 2, "Connects applications to services and other systems."),
    ],
    "Data Analyst": [
        ("SQL", 2, "Retrieves and combines data for analysis."),
        ("Python", 2, "Automates analysis and data preparation."),
        ("Data Visualization", 2, "Communicates findings clearly to stakeholders."),
        ("Statistics", 2, "Helps distinguish meaningful patterns from noise."),
        ("Excel", 2, "Remains common for exploration and business reporting."),
        ("Data Cleaning", 2, "Reliable analysis depends on usable input data."),
    ],
    "Python Developer": [
        ("Python", 3, "The core language used to build Python applications."),
        ("Object-Oriented Programming", 2, "Helps structure maintainable applications."),
        ("SQL", 2, "Many Python services read and write persistent data."),
        ("Testing", 2, "Protects behavior as a codebase evolves."),
        ("Git", 2, "Tracks changes and supports team development."),
        ("API Development", 2, "Enables Python applications to expose useful services."),
    ],
    "Web Developer": [
        ("HTML/CSS", 2, "Creates the structure and presentation of web pages."),
        ("JavaScript", 2, "Adds interactive behavior in the browser."),
        ("API Development", 2, "Connects user interfaces to application data."),
        ("Git", 2, "Supports collaboration and dependable releases."),
        ("SQL", 1, "Useful for data-backed web applications."),
        ("Testing", 1, "Catches regressions in interactive experiences."),
    ],
    "AI/ML Engineer": [
        ("Python", 3, "The primary language in many machine-learning workflows."),
        ("Statistics", 2, "Supports sound model evaluation and interpretation."),
        ("Machine Learning", 2, "Core methods for learning patterns from data."),
        ("Data Cleaning", 2, "Model quality depends on the quality of its input data."),
        ("SQL", 1, "Often needed to source and prepare training data."),
        ("Git", 2, "Makes experiments and code changes traceable."),
    ],
}

ROLE_DESCRIPTIONS = {
    "Software Developer": "Design, build, test, and maintain software applications.",
    "Data Analyst": "Turn structured data into clear insights and decisions.",
    "Python Developer": "Build maintainable tools, services, and applications with Python.",
    "Web Developer": "Create accessible, responsive, data-backed web experiences.",
    "AI/ML Engineer": "Prepare data and build, evaluate, and integrate machine-learning systems.",
}


def get_db():
    if "db" not in g:
        database_path = current_app.config["DATABASE"]
        g.db = open_database(database_path)
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _init_postgres_db(db):
    db.execute('CREATE EXTENSION IF NOT EXISTS citext')
    statements = (
        """
        CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            email CITEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            email_verified INTEGER NOT NULL DEFAULT 1 CHECK(email_verified IN (0, 1)),
            session_version BIGINT NOT NULL DEFAULT 1 CHECK(session_version >= 1),
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS profiles (
            user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            college TEXT NOT NULL DEFAULT '',
            degree TEXT NOT NULL DEFAULT '',
            year_semester TEXT NOT NULL DEFAULT '',
            career_goal TEXT NOT NULL DEFAULT '',
            programming_languages TEXT NOT NULL DEFAULT '',
            interests TEXT NOT NULL DEFAULT '',
            experience TEXT NOT NULL DEFAULT '',
            professional_summary TEXT NOT NULL DEFAULT '',
            github_url TEXT NOT NULL DEFAULT '',
            linkedin_url TEXT NOT NULL DEFAULT '',
            weekly_task_goal INTEGER NOT NULL DEFAULT 3 CHECK(weekly_task_goal BETWEEN 1 AND 20),
            public_portfolio INTEGER NOT NULL DEFAULT 0 CHECK(public_portfolio IN (0, 1)),
            portfolio_headline TEXT NOT NULL DEFAULT '',
            target_graduation TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS role_skills (
            role TEXT NOT NULL,
            skill_name CITEXT NOT NULL,
            target_level INTEGER NOT NULL CHECK(target_level BETWEEN 1 AND 3),
            explanation TEXT NOT NULL,
            PRIMARY KEY(role, skill_name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS skills (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name CITEXT NOT NULL,
            level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3),
            evidence TEXT NOT NULL DEFAULT '',
            last_practiced_on TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            UNIQUE(user_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS skill_history (
            id BIGSERIAL PRIMARY KEY,
            skill_id BIGINT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3),
            recorded_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            UNIQUE(skill_id, level, recorded_at)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS projects (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            technologies TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            demo_link TEXT NOT NULL DEFAULT '',
            image_url TEXT NOT NULL DEFAULT '',
            skill_names TEXT NOT NULL DEFAULT '',
            completion_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Completed',
            mentor_feedback TEXT NOT NULL DEFAULT '',
            feedback_by TEXT NOT NULL DEFAULT '',
            feedback_at TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS certifications (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issue_date TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            skill_names TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS assessments (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            skill_name CITEXT NOT NULL DEFAULT '',
            score INTEGER NOT NULL CHECK(score BETWEEN 0 AND 100),
            confidence INTEGER NOT NULL CHECK(confidence BETWEEN 0 AND 100),
            taken_on TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            skill_name TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'Medium',
            estimated_minutes INTEGER NOT NULL DEFAULT 60,
            completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0, 1)),
            due_date TEXT NOT NULL DEFAULT '',
            assigned_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
            source TEXT NOT NULL DEFAULT 'student',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            completed_at TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS activities (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ai_messages (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL DEFAULT 'default',
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS faculty_feedback (
            id BIGSERIAL PRIMARY KEY,
            student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            faculty_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            feedback_type TEXT NOT NULL DEFAULT 'General',
            target_title TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS account_tokens (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL CHECK(purpose IN ('email_verification', 'password_reset')),
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS faculty_student_assignments (
            faculty_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            student_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            assigned_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            PRIMARY KEY (faculty_id, student_id),
            CHECK (faculty_id <> student_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS mock_interviews (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT '',
            skill_focus TEXT NOT NULL DEFAULT '',
            difficulty TEXT NOT NULL DEFAULT 'Intermediate',
            question TEXT NOT NULL,
            student_answer TEXT NOT NULL DEFAULT '',
            ai_feedback TEXT NOT NULL DEFAULT '',
            score INTEGER CHECK(score BETWEEN 0 AND 100),
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            feature TEXT NOT NULL DEFAULT 'general',
            input_chars INTEGER NOT NULL DEFAULT 0,
            output_chars INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ok',
            error_code TEXT NOT NULL DEFAULT '',
            latency_ms INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS resumes (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT 'Primary Resume',
            target_role TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            education_text TEXT NOT NULL DEFAULT '',
            skills_text TEXT NOT NULL DEFAULT '',
            experience_text TEXT NOT NULL DEFAULT '',
            projects_text TEXT NOT NULL DEFAULT '',
            certifications_text TEXT NOT NULL DEFAULT '',
            links_text TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS github_connections (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            github_username TEXT NOT NULL DEFAULT '',
            encrypted_token TEXT NOT NULL DEFAULT '',
            profile_json TEXT NOT NULL DEFAULT '{}',
            repos_json TEXT NOT NULL DEFAULT '[]',
            summary_json TEXT NOT NULL DEFAULT '{}',
            last_synced_at TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS learning_progress (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            resource_key TEXT NOT NULL,
            title TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            skill_name TEXT NOT NULL DEFAULT '',
            resource_type TEXT NOT NULL DEFAULT 'course',
            status TEXT NOT NULL DEFAULT 'saved' CHECK(status IN ('saved', 'in_progress', 'completed')),
            source TEXT NOT NULL DEFAULT 'curated',
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            UNIQUE(user_id, resource_key)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS api_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_applications (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_id TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'manual',
            title TEXT NOT NULL,
            company TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            remote_flag INTEGER NOT NULL DEFAULT 0 CHECK(remote_flag IN (0, 1)),
            apply_url TEXT NOT NULL DEFAULT '',
            matched_skills_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'saved' CHECK(status IN ('saved', 'applied', 'interview', 'offer', 'rejected')),
            deadline TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS placement_batch_access (
            officer_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            department TEXT NOT NULL DEFAULT '*',
            graduation_year TEXT NOT NULL DEFAULT '*',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text),
            PRIMARY KEY (officer_id, department, graduation_year)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date ON ai_usage_logs(user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_resumes_user ON resumes(user_id, id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_learning_progress_user ON learning_progress(user_id, status)",
        "CREATE INDEX IF NOT EXISTS idx_job_applications_user ON job_applications(user_id, status, id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_placement_batch_officer ON placement_batch_access(officer_id)",
        "CREATE INDEX IF NOT EXISTS idx_skill_history_user_date ON skill_history(user_id, recorded_at, skill_id)",
        "CREATE INDEX IF NOT EXISTS idx_assessments_user_date ON assessments(user_id, taken_on, id)",
        "CREATE INDEX IF NOT EXISTS idx_ai_messages_user_session ON ai_messages(user_id, session_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_faculty_feedback_student ON faculty_feedback(student_id, id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_account_tokens_user_purpose ON account_tokens(user_id, purpose, consumed_at)",
        "CREATE INDEX IF NOT EXISTS idx_faculty_student_assignments_student "
        "ON faculty_student_assignments(student_id, faculty_id)",
        "CREATE INDEX IF NOT EXISTS idx_mock_interviews_user ON mock_interviews(user_id, id DESC)",
    )
    for statement in statements:
        db.execute(statement)
    additive_migrations = (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'student'",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER NOT NULL DEFAULT 1 CHECK(email_verified IN (0, 1))",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS session_version BIGINT NOT NULL DEFAULT 1 CHECK(session_version >= 1)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS professional_summary TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS github_url TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS linkedin_url TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS weekly_task_goal INTEGER NOT NULL DEFAULT 3",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS public_portfolio INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS portfolio_headline TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS target_graduation TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE skills ADD COLUMN IF NOT EXISTS last_practiced_on TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS demo_link TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS image_url TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS skill_names TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'Completed'",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS mentor_feedback TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS feedback_by TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS feedback_at TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE certifications ADD COLUMN IF NOT EXISTS skill_names TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS due_date TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS assigned_by BIGINT REFERENCES users(id) ON DELETE SET NULL",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'student'",
    )
    for statement in additive_migrations:
        db.execute(statement)
    for role, skills in ROLE_SKILLS.items():
        db.executemany(
            "INSERT OR IGNORE INTO role_skills(role, skill_name, target_level, explanation) "
            "VALUES (?, ?, ?, ?)",
            [(role, name, target, explanation) for name, target, explanation in skills],
        )
    db.commit()


def init_db():
    db = get_db()
    if getattr(db, "backend", "sqlite") == "postgresql":
        _init_postgres_db(db)
        return
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            email_verified INTEGER NOT NULL DEFAULT 1 CHECK(email_verified IN (0, 1)),
            session_version INTEGER NOT NULL DEFAULT 1 CHECK(session_version >= 1),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS profiles (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            college TEXT NOT NULL DEFAULT '',
            degree TEXT NOT NULL DEFAULT '',
            year_semester TEXT NOT NULL DEFAULT '',
            career_goal TEXT NOT NULL DEFAULT '',
            programming_languages TEXT NOT NULL DEFAULT '',
            interests TEXT NOT NULL DEFAULT '',
            experience TEXT NOT NULL DEFAULT '',
            professional_summary TEXT NOT NULL DEFAULT '',
            github_url TEXT NOT NULL DEFAULT '',
            linkedin_url TEXT NOT NULL DEFAULT '',
            weekly_task_goal INTEGER NOT NULL DEFAULT 3 CHECK(weekly_task_goal BETWEEN 1 AND 20),
            public_portfolio INTEGER NOT NULL DEFAULT 0 CHECK(public_portfolio IN (0, 1)),
            portfolio_headline TEXT NOT NULL DEFAULT '',
            target_graduation TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS role_skills (
            role TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            target_level INTEGER NOT NULL CHECK(target_level BETWEEN 1 AND 3),
            explanation TEXT NOT NULL,
            PRIMARY KEY(role, skill_name)
        );
        CREATE TABLE IF NOT EXISTS skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3),
            evidence TEXT NOT NULL DEFAULT '',
            last_practiced_on TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, name COLLATE NOCASE)
        );
        CREATE TABLE IF NOT EXISTS skill_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            level INTEGER NOT NULL CHECK(level BETWEEN 1 AND 3),
            recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(skill_id, level, recorded_at)
        );
        CREATE INDEX IF NOT EXISTS idx_skill_history_user_date
            ON skill_history(user_id, recorded_at, skill_id);
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            technologies TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            demo_link TEXT NOT NULL DEFAULT '',
            image_url TEXT NOT NULL DEFAULT '',
            skill_names TEXT NOT NULL DEFAULT '',
            completion_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Completed',
            mentor_feedback TEXT NOT NULL DEFAULT '',
            feedback_by TEXT NOT NULL DEFAULT '',
            feedback_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS certifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issue_date TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            skill_names TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            skill_name TEXT NOT NULL DEFAULT '',
            score INTEGER NOT NULL CHECK(score BETWEEN 0 AND 100),
            confidence INTEGER NOT NULL CHECK(confidence BETWEEN 0 AND 100),
            taken_on TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_assessments_user_date
            ON assessments(user_id, taken_on, id);
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            skill_name TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'Medium',
            estimated_minutes INTEGER NOT NULL DEFAULT 60,
            completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0, 1)),
            due_date TEXT NOT NULL DEFAULT '',
            assigned_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            source TEXT NOT NULL DEFAULT 'student',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL DEFAULT 'default',
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_ai_messages_user_session
            ON ai_messages(user_id, session_id, id);
        CREATE TABLE IF NOT EXISTS faculty_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            faculty_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            feedback_type TEXT NOT NULL DEFAULT 'General',
            target_title TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_faculty_feedback_student
            ON faculty_feedback(student_id, id DESC);
        CREATE TABLE IF NOT EXISTS account_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL CHECK(purpose IN ('email_verification', 'password_reset')),
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            consumed_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_account_tokens_user_purpose
            ON account_tokens(user_id, purpose, consumed_at);
        CREATE TABLE IF NOT EXISTS faculty_student_assignments (
            faculty_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (faculty_id, student_id),
            CHECK (faculty_id <> student_id)
        );
        CREATE INDEX IF NOT EXISTS idx_faculty_student_assignments_student
            ON faculty_student_assignments(student_id, faculty_id);
        CREATE TABLE IF NOT EXISTS mock_interviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT '',
            skill_focus TEXT NOT NULL DEFAULT '',
            difficulty TEXT NOT NULL DEFAULT 'Intermediate',
            question TEXT NOT NULL,
            student_answer TEXT NOT NULL DEFAULT '',
            ai_feedback TEXT NOT NULL DEFAULT '',
            score INTEGER CHECK(score BETWEEN 0 AND 100),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_mock_interviews_user
            ON mock_interviews(user_id, id DESC);
        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            feature TEXT NOT NULL DEFAULT 'general',
            input_chars INTEGER NOT NULL DEFAULT 0,
            output_chars INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ok',
            error_code TEXT NOT NULL DEFAULT '',
            latency_ms INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date
            ON ai_usage_logs(user_id, created_at DESC);
        CREATE TABLE IF NOT EXISTS resumes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT 'Primary Resume',
            target_role TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            education_text TEXT NOT NULL DEFAULT '',
            skills_text TEXT NOT NULL DEFAULT '',
            experience_text TEXT NOT NULL DEFAULT '',
            projects_text TEXT NOT NULL DEFAULT '',
            certifications_text TEXT NOT NULL DEFAULT '',
            links_text TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_resumes_user
            ON resumes(user_id, id DESC);
        CREATE TABLE IF NOT EXISTS github_connections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            github_username TEXT NOT NULL DEFAULT '',
            encrypted_token TEXT NOT NULL DEFAULT '',
            profile_json TEXT NOT NULL DEFAULT '{}',
            repos_json TEXT NOT NULL DEFAULT '[]',
            summary_json TEXT NOT NULL DEFAULT '{}',
            last_synced_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS learning_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            resource_key TEXT NOT NULL,
            title TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            skill_name TEXT NOT NULL DEFAULT '',
            resource_type TEXT NOT NULL DEFAULT 'course',
            status TEXT NOT NULL DEFAULT 'saved' CHECK(status IN ('saved', 'in_progress', 'completed')),
            source TEXT NOT NULL DEFAULT 'curated',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, resource_key)
        );
        CREATE INDEX IF NOT EXISTS idx_learning_progress_user
            ON learning_progress(user_id, status);
        CREATE TABLE IF NOT EXISTS api_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_id TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'manual',
            title TEXT NOT NULL,
            company TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            remote_flag INTEGER NOT NULL DEFAULT 0 CHECK(remote_flag IN (0, 1)),
            apply_url TEXT NOT NULL DEFAULT '',
            matched_skills_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'saved' CHECK(status IN ('saved', 'applied', 'interview', 'offer', 'rejected')),
            deadline TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_job_applications_user
            ON job_applications(user_id, status, id DESC);
        CREATE TABLE IF NOT EXISTS placement_batch_access (
            officer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            department TEXT NOT NULL DEFAULT '*',
            graduation_year TEXT NOT NULL DEFAULT '*',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (officer_id, department, graduation_year)
        );
        CREATE INDEX IF NOT EXISTS idx_placement_batch_officer
            ON placement_batch_access(officer_id);
        """
    )
    user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
    if "role" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'student'")
    if "email_verified" not in user_columns:
        db.execute(
            "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1 "
            "CHECK(email_verified IN (0, 1))"
        )
    if "session_version" not in user_columns:
        db.execute(
            "ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1 "
            "CHECK(session_version >= 1)"
        )
    profile_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(profiles)").fetchall()
    }
    if "programming_languages" not in profile_columns:
        db.execute(
            "ALTER TABLE profiles ADD COLUMN programming_languages TEXT NOT NULL DEFAULT ''"
        )
    if "weekly_task_goal" not in profile_columns:
        db.execute(
            "ALTER TABLE profiles ADD COLUMN weekly_task_goal INTEGER NOT NULL DEFAULT 3 "
            "CHECK(weekly_task_goal BETWEEN 1 AND 20)"
        )
    profile_additions = {
        "professional_summary": "TEXT NOT NULL DEFAULT ''",
        "github_url": "TEXT NOT NULL DEFAULT ''",
        "linkedin_url": "TEXT NOT NULL DEFAULT ''",
        "public_portfolio": "INTEGER NOT NULL DEFAULT 0 CHECK(public_portfolio IN (0, 1))",
        "portfolio_headline": "TEXT NOT NULL DEFAULT ''",
        "target_graduation": "TEXT NOT NULL DEFAULT ''",
    }
    for column, definition in profile_additions.items():
        if column not in profile_columns:
            db.execute(f"ALTER TABLE profiles ADD COLUMN {column} {definition}")
    skill_columns = {row["name"] for row in db.execute("PRAGMA table_info(skills)").fetchall()}
    if "last_practiced_on" not in skill_columns:
        db.execute("ALTER TABLE skills ADD COLUMN last_practiced_on TEXT NOT NULL DEFAULT ''")
    project_columns = {row["name"] for row in db.execute("PRAGMA table_info(projects)").fetchall()}
    project_additions = {
        "demo_link": "TEXT NOT NULL DEFAULT ''",
        "image_url": "TEXT NOT NULL DEFAULT ''",
        "skill_names": "TEXT NOT NULL DEFAULT ''",
        "status": "TEXT NOT NULL DEFAULT 'Completed'",
        "mentor_feedback": "TEXT NOT NULL DEFAULT ''",
        "feedback_by": "TEXT NOT NULL DEFAULT ''",
        "feedback_at": "TEXT NOT NULL DEFAULT ''",
    }
    for column, definition in project_additions.items():
        if column not in project_columns:
            db.execute(f"ALTER TABLE projects ADD COLUMN {column} {definition}")
    certification_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(certifications)").fetchall()
    }
    if "skill_names" not in certification_columns:
        db.execute("ALTER TABLE certifications ADD COLUMN skill_names TEXT NOT NULL DEFAULT ''")
    task_columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)").fetchall()}
    if "due_date" not in task_columns:
        db.execute("ALTER TABLE tasks ADD COLUMN due_date TEXT NOT NULL DEFAULT ''")
    if "assigned_by" not in task_columns:
        db.execute("ALTER TABLE tasks ADD COLUMN assigned_by INTEGER REFERENCES users(id) ON DELETE SET NULL")
    if "source" not in task_columns:
        db.execute("ALTER TABLE tasks ADD COLUMN source TEXT NOT NULL DEFAULT 'student'")
    db.execute(
        "INSERT OR IGNORE INTO skill_history(skill_id, user_id, level, recorded_at) "
        "SELECT s.id, s.user_id, s.level, COALESCE(NULLIF(s.updated_at, ''), CURRENT_TIMESTAMP) "
        "FROM skills s WHERE NOT EXISTS "
        "(SELECT 1 FROM skill_history h WHERE h.skill_id=s.id)"
    )
    for role, skills in ROLE_SKILLS.items():
        db.executemany(
            "INSERT OR IGNORE INTO role_skills(role, skill_name, target_level, explanation) "
            "VALUES (?, ?, ?, ?)",
            [(role, name, target, explanation) for name, target, explanation in skills],
        )
    db.commit()


def log_activity(user_id, message):
    db = get_db()
    db.execute("INSERT INTO activities(user_id, message) VALUES (?, ?)", (user_id, message))
    db.commit()


def purge_expired_ai_messages(retention_days, today=None):
    if retention_days <= 0:
        return 0
    cutoff_date = (today or date.today()) - timedelta(days=retention_days)
    cursor = get_db().execute(
        "DELETE FROM ai_messages WHERE SUBSTR(created_at, 1, 10) < ?",
        (cutoff_date.isoformat(),),
    )
    get_db().commit()
    return cursor.rowcount


def create_growth_plan(user_id, role):
    db = get_db()
    existing = db.execute(
        "SELECT COUNT(*) AS count FROM tasks WHERE user_id = ? AND role = ?",
        (user_id, role),
    ).fetchone()["count"]
    if existing:
        return
    requirements = db.execute(
        "SELECT skill_name FROM role_skills WHERE role = ? ORDER BY target_level DESC",
        (role,),
    ).fetchall()
    starter_tasks = [
        ("Review the fundamentals", "Study core concepts and make a short summary.", 60),
        ("Complete a focused practice set", "Solve small exercises and record what you learned.", 90),
        ("Build a portfolio mini-project", "Apply the skill in a small project and document the result.", 180),
    ]
    for index, (title, description, minutes) in enumerate(starter_tasks):
        skill = requirements[min(index, len(requirements) - 1)]["skill_name"]
        db.execute(
            "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, role, title, description, skill, "High" if index == 0 else "Medium", minutes),
        )
    db.commit()


def seed_demo(reset=False):
    db = get_db()
    faculty_email = "faculty@studentpulse.ai"
    faculty_user = db.execute("SELECT id FROM users WHERE email = ?", (faculty_email,)).fetchone()
    if not faculty_user:
        cursor = db.execute(
            "INSERT INTO users(name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("Dr. Meera Nair (Faculty)", faculty_email, generate_password_hash("Faculty1234!"), "faculty"),
        )
        faculty_id = cursor.lastrowid
        db.execute(
            "INSERT INTO profiles(user_id, college, degree, professional_summary) VALUES (?, ?, ?, ?)",
            (
                faculty_id,
                "Northstar Institute of Technology",
                "Department of Computer Applications",
                "Faculty advisor overseeing career readiness, project reviews, and student growth interventions.",
            ),
        )
        db.commit()

    email = "demo@studentpulse.ai"
    user = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if user and not reset:
        return
    if user:
        user_id = user["id"]
        for table in (
            "activities",
            "tasks",
            "skills",
            "projects",
            "certifications",
            "assessments",
            "ai_messages",
            "mock_interviews",
        ):
            db.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM faculty_feedback WHERE student_id = ?", (user_id,))
        db.execute(
            "UPDATE users SET name=?, password_hash=? WHERE id=?",
            ("Aarav Sharma (Demo)", generate_password_hash("Demo1234!"), user_id),
        )
        db.execute(
            "UPDATE profiles SET college='', degree='', year_semester='', career_goal='', "
            "interests='', experience='', professional_summary='', github_url='', linkedin_url='', "
            "programming_languages='', weekly_task_goal=3, public_portfolio=0, "
            "portfolio_headline='', target_graduation='' WHERE user_id = ?",
            (user_id,),
        )
    else:
        cursor = db.execute(
            "INSERT INTO users(name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("Aarav Sharma (Demo)", email, generate_password_hash("Demo1234!"), "student"),
        )
        user_id = cursor.lastrowid
        db.execute("INSERT INTO profiles(user_id) VALUES (?)", (user_id,))
    db.execute(
        "UPDATE profiles SET college=?, degree=?, year_semester=?, career_goal=?, "
        "programming_languages=?, interests=?, experience=?, professional_summary=?, target_graduation=? "
        "WHERE user_id=?",
        (
            "Northstar Institute of Technology",
            "MCA",
            "Year 2 · Semester 3",
            "Software Developer",
            "Python, JavaScript",
            "Open-source, product design, problem solving",
            "Student developer; completed academic and personal projects.",
            "MCA candidate building full-stack web applications and sharpening testing and API skills.",
            "May 2027",
            user_id,
        ),
    )
    today = date.today()
    sample_skills = [
        ("Python", 2, "Built a Flask student task tracker.", (today - timedelta(days=3)).isoformat()),
        ("Git", 2, "Used branches and commits for class projects.", (today - timedelta(days=6)).isoformat()),
        ("SQL", 1, "Designed SQLite tables for a coursework project.", (today - timedelta(days=18)).isoformat()),
        ("HTML/CSS", 2, "Created responsive pages for a portfolio.", (today - timedelta(days=4)).isoformat()),
        ("JavaScript", 1, "Added form validation and small UI interactions.", (today - timedelta(days=15)).isoformat()),
        ("Data Structures", 1, "Practiced arrays, stacks, and basic complexity.", (today - timedelta(days=21)).isoformat()),
    ]
    db.executemany(
        "INSERT INTO skills(user_id, name, level, evidence, last_practiced_on) VALUES (?, ?, ?, ?, ?)",
        [(user_id, *skill) for skill in sample_skills],
    )
    db.execute(
        "INSERT OR IGNORE INTO skill_history(skill_id, user_id, level, recorded_at) "
        "SELECT id, user_id, level, updated_at FROM skills WHERE user_id=?",
        (user_id,),
    )
    db.executemany(
        "INSERT INTO projects(user_id, name, description, technologies, link, skill_names, completion_date, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                user_id,
                "Campus Event Planner",
                "A small tool for browsing and organizing student events.",
                "Python, Flask, SQLite",
                "https://example.com/campus-event-planner",
                '["Python", "SQL"]',
                (today - timedelta(days=70)).isoformat(),
                "Completed",
            ),
            (
                user_id,
                "Personal Portfolio",
                "Responsive portfolio to present coursework and project notes.",
                "HTML, CSS, JavaScript",
                "https://example.com/aarav-portfolio",
                '["HTML/CSS", "JavaScript", "Git"]',
                (today - timedelta(days=35)).isoformat(),
                "Completed",
            ),
        ],
    )
    db.execute(
        "INSERT INTO certifications(user_id, name, issuer, issue_date, link, skill_names) VALUES (?, ?, ?, ?, ?, ?)",
        (
            user_id,
            "Python Essentials",
            "Open Learning Academy (sample)",
            (today - timedelta(days=50)).isoformat(),
            "https://example.com/sample-certificate",
            '["Python"]',
        ),
    )
    create_growth_plan(user_id, "Software Developer")
    task_ids = db.execute(
        "SELECT id FROM tasks WHERE user_id=? ORDER BY id LIMIT 3", (user_id,)
    ).fetchall()
    if task_ids:
        db.execute(
            "UPDATE tasks SET completed=1, completed_at=? WHERE id=?",
            (today.isoformat(), task_ids[0]["id"]),
        )
    for message in (
        "Demo profile and Software Developer goal set up.",
        "Added Campus Event Planner to project evidence.",
        "Completed a focused skill review.",
    ):
        db.execute("INSERT INTO activities(user_id, message) VALUES (?, ?)", (user_id, message))
    db.commit()
