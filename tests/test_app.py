import json
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from unittest.mock import MagicMock, patch

from studentpulse import create_app
from studentpulse.ai import request_completion
from studentpulse.services import analyze_readiness


class StudentPulseTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.temp_dir.name, "test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "DATABASE": self.database,
                "AI_API_KEY": "",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login_demo(self):
        return self.client.post(
            "/login",
            data={"email": "demo@studentpulse.ai", "password": "Demo1234!"},
            follow_redirects=True,
        )

    def test_registration_login_and_logout(self):
        response = self.client.post(
            "/register",
            data={"name": "Test Student", "email": "student@example.test", "password": "strong-pass-1"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Set a career goal", response.data)
        response = self.client.post(
            "/logout", follow_redirects=True
        )
        self.assertIn(b"Log in", response.data)
        response = self.client.post(
            "/login",
            data={"email": "student@example.test", "password": "strong-pass-1"},
            follow_redirects=True,
        )
        self.assertIn(b"Test Student", response.data)

    def test_remember_me_session_survives_app_recreation(self):
        response = self.client.post(
            "/login",
            data={
                "email": "demo@studentpulse.ai",
                "password": "Demo1234!",
                "remember": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        cookie = self.client.get_cookie("session")
        self.assertIsNotNone(cookie)
        expires = response.headers["Set-Cookie"].split("Expires=", 1)[1].split(";", 1)[0]
        remaining = parsedate_to_datetime(expires) - datetime.now(timezone.utc)
        self.assertGreaterEqual(remaining.days, 29)
        self.assertLessEqual(remaining.days, 30)

        restarted_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "DATABASE": self.database,
                "WTF_CSRF_ENABLED": False,
            }
        )
        restarted_client = restarted_app.test_client()
        restarted_client.set_cookie("session", cookie.value)
        self.assertEqual(restarted_client.get("/dashboard").status_code, 200)

    def test_existing_database_is_migrated_without_losing_records(self):
        legacy_database = os.path.join(self.temp_dir.name, "legacy.sqlite3")
        connection = sqlite3.connect(legacy_database)
        connection.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                college TEXT NOT NULL DEFAULT '',
                degree TEXT NOT NULL DEFAULT '',
                year_semester TEXT NOT NULL DEFAULT '',
                career_goal TEXT NOT NULL DEFAULT '',
                programming_languages TEXT NOT NULL DEFAULT '',
                interests TEXT NOT NULL DEFAULT '',
                experience TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                skill_name TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Medium',
                estimated_minutes INTEGER NOT NULL DEFAULT 60,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                completed_at TEXT
            );
            INSERT INTO users(name, email, password_hash) VALUES ('Existing Student', 'existing@example.test', 'hash');
            INSERT INTO profiles(user_id, college) VALUES (1, 'Existing College');
            INSERT INTO tasks(user_id, title) VALUES (1, 'Existing task');
            """
        )
        connection.commit()
        connection.close()

        migrated_app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "DATABASE": legacy_database,
                "WTF_CSRF_ENABLED": False,
            }
        )
        with migrated_app.app_context():
            from studentpulse.db import get_db

            db = get_db()
            profile = db.execute(
                "SELECT college, weekly_task_goal FROM profiles WHERE user_id=1"
            ).fetchone()
            task = db.execute(
                "SELECT title, due_date FROM tasks WHERE user_id=1"
            ).fetchone()
        self.assertEqual(profile["college"], "Existing College")
        self.assertEqual(profile["weekly_task_goal"], 3)
        self.assertEqual(task["title"], "Existing task")
        self.assertEqual(task["due_date"], "")

    def test_weekly_goal_deadlines_and_achievements_use_saved_data(self):
        self.login_demo()
        self.client.post(
            "/profile",
            data={
                "name": "Aarav Sharma (Demo)",
                "weekly_task_goal": "2",
            },
        )
        due_date = (date.today() + timedelta(days=2)).isoformat()
        added = self.client.post(
            "/growth-plan",
            data={
                "action": "add",
                "title": "Deadline-backed practice",
                "description": "Complete the SQL joins exercise.",
                "skill_name": "SQL",
                "priority": "High",
                "estimated_minutes": "30",
                "due_date": due_date,
            },
        )
        self.assertEqual(added.status_code, 302)
        with self.app.app_context():
            from studentpulse.db import get_db

            task = get_db().execute(
                "SELECT id FROM tasks WHERE title='Deadline-backed practice'"
            ).fetchone()
            task_to_complete = get_db().execute(
                "SELECT id FROM tasks WHERE user_id=(SELECT id FROM users WHERE email=?) "
                "AND completed=0 AND title<>'Deadline-backed practice' LIMIT 1",
                ("demo@studentpulse.ai",),
            ).fetchone()
        self.client.post(
            "/growth-plan",
            data={"action": "toggle", "task_id": str(task_to_complete["id"])},
        )
        with self.app.app_context():
            from studentpulse.services import dashboard_data
            from studentpulse.db import get_db

            user_id = get_db().execute(
                "SELECT id FROM users WHERE email='demo@studentpulse.ai'"
            ).fetchone()["id"]
            data = dashboard_data(user_id)
        self.assertEqual(data["weekly_goal"], 2)
        self.assertGreaterEqual(data["weekly_completed"], 1)
        self.assertTrue(any(item["title"] == "Deadline-backed practice" for item in data["upcoming_tasks"]))
        self.assertTrue(any(item["title"] == "Project creator" and item["unlocked"] for item in data["achievements"]))
        self.assertIn(b"Weekly learning activity", self.client.get("/analytics").data)

        invalid = self.client.post(
            "/growth-plan",
            data={
                "action": "add",
                "title": "Invalid deadline",
                "due_date": "2025-02-31",
                "estimated_minutes": "30",
            },
            follow_redirects=True,
        )
        self.assertIn(b"valid task", invalid.data)

    def test_architecture_page_exposes_both_current_scope_diagrams(self):
        self.login_demo()
        page = self.client.get("/architecture")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"LEVEL 0", page.data)
        self.assertIn(b"INTERNAL SYSTEM ARCHITECTURE", page.data)
        self.assertIn(b"not a trained machine-learning model", page.data)
        self.assertIn(b"no YouTube, GitHub, Coursera", page.data)
        for filename, title in (
            ("architecture-context.svg", b"Level 0 Context Diagram"),
            ("architecture-internal.svg", b"Internal System Architecture"),
        ):
            with self.subTest(filename=filename):
                image = self.client.get(f"/static/images/{filename}")
                self.assertEqual(image.status_code, 200)
                self.assertIn("image/svg+xml", image.content_type)
                self.assertIn(title, image.data)
                image.close()

        settings = self.client.get("/settings")
        self.assertIn(b"AI Coach is configured", settings.data)
        self.assertNotIn(b"does not send student records to an AI service", settings.data)

    def test_csrf_protects_form_submissions_outside_testing_mode(self):
        self.app.config["TESTING"] = False
        self.app.config["WTF_CSRF_ENABLED"] = True

        page = self.client.get("/register")
        match = re.search(
            rb'name="csrf_token" value="([^"]+)"', page.data
        )
        self.assertIsNotNone(match)

        response = self.client.post(
            "/register",
            data={
                "name": "Protected Student",
                "email": "protected@example.test",
                "password": "strong-pass-1",
                "csrf_token": match.group(1).decode(),
            },
        )
        self.assertEqual(response.status_code, 302)

        rejected = self.client.post(
            "/register",
            data={
                "name": "Unprotected Student",
                "email": "unprotected@example.test",
                "password": "strong-pass-1",
            },
        )
        self.assertEqual(rejected.status_code, 400)

    def test_production_requires_secret_key(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "SECRET_KEY": ""}):
            with self.assertRaisesRegex(RuntimeError, "Set SECRET_KEY"):
                create_app()

    def test_demo_pages_and_user_data_flows(self):
        self.login_demo()
        for path in (
            "/dashboard",
            "/profile",
            "/career",
            "/skills",
            "/gap-analysis",
            "/growth-plan",
            "/projects",
            "/certifications",
            "/analytics",
            "/architecture",
            "/settings",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        self.client.post(
            "/skills",
            data={"action": "add", "name": "Testing", "level": "2", "evidence": "Unit tests"},
        )
        duplicate_skill = self.client.post(
            "/skills",
            data={"action": "add", "name": "testing", "level": "1"},
            follow_redirects=True,
        )
        self.assertIn(b"already exists", duplicate_skill.data)
        self.client.post(
            "/profile",
            data={
                "name": "Aarav Updated",
                "college": "Demo College",
                "degree": "MCA",
                "year_semester": "Year 2",
                "programming_languages": "Python, JavaScript",
                "interests": "Python",
                "experience": "Course projects",
            },
        )
        self.assertIn(b"Python, JavaScript", self.client.get("/profile").data)
        self.client.post(
            "/projects",
            data={"name": "Test project", "description": "A demo", "technologies": "Flask"},
        )
        self.client.post(
            "/certifications",
            data={"name": "Test certificate", "issuer": "Test issuer"},
        )
        with self.app.app_context():
            from studentpulse.db import get_db

            project = get_db().execute(
                "SELECT id FROM projects WHERE name='Test project'"
            ).fetchone()
            certificate = get_db().execute(
                "SELECT id FROM certifications WHERE name='Test certificate'"
            ).fetchone()
        self.client.post(
            "/projects",
            data={
                "action": "edit",
                "project_id": str(project["id"]),
                "name": "Updated project",
                "description": "Edited portfolio entry",
                "technologies": "Flask, SQLite",
                "link": "https://example.test/project",
                "completion_date": "2026-01-15",
            },
        )
        self.client.post(
            "/certifications",
            data={
                "action": "edit",
                "certificate_id": str(certificate["id"]),
                "name": "Updated certificate",
                "issuer": "Edited issuer",
                "issue_date": "2026-02-01",
                "link": "https://example.test/certificate",
            },
        )
        before = self.client.get("/growth-plan").data
        self.assertIn(b"Add a task", before)
        self.client.post(
            "/growth-plan",
            data={
                "action": "add",
                "title": "Practice testing",
                "description": "Write focused tests",
                "skill_name": "Testing",
                "priority": "High",
                "estimated_minutes": "30",
            },
        )
        with self.app.app_context():
            from studentpulse.db import get_db

            task = get_db().execute(
                "SELECT id FROM tasks WHERE title='Practice testing'"
            ).fetchone()
        self.client.post(
            "/growth-plan",
            data={"action": "toggle", "task_id": str(task["id"])},
        )
        analytics = self.client.get("/analytics").data
        self.assertIn(b"Growth plan status", analytics)
        self.assertIn(b"2 completed", analytics)
        self.assertIn(b"Updated project", self.client.get("/projects").data)
        self.assertIn(b"Updated certificate", self.client.get("/certifications").data)

    def test_role_change_skill_edit_and_owned_deletion(self):
        self.login_demo()
        self.client.post(
            "/career",
            data={"career_goal": "Python Developer"},
            follow_redirects=True,
        )
        with self.app.app_context():
            from studentpulse.db import get_db

            db = get_db()
            user_id = db.execute(
                "SELECT id FROM users WHERE email='demo@studentpulse.ai'"
            ).fetchone()["id"]
            task_count = db.execute(
                "SELECT COUNT(*) AS count FROM tasks WHERE user_id=? AND role='Python Developer'",
                (user_id,),
            ).fetchone()["count"]
            skill_id = db.execute(
                "SELECT id FROM skills WHERE user_id=? AND name='Python'", (user_id,)
            ).fetchone()["id"]
        self.assertEqual(task_count, 3)
        self.client.post(
            "/skills",
            data={
                "action": "edit",
                "skill_id": str(skill_id),
                "name": "Python",
                "level": "3",
                "evidence": "Updated evidence",
            },
        )
        self.client.post(f"/skills/{skill_id}/delete")
        with self.app.app_context():
            from studentpulse.db import get_db

            self.assertIsNone(
                get_db().execute("SELECT id FROM skills WHERE id=?", (skill_id,)).fetchone()
            )

    def test_external_links_are_validated(self):
        self.login_demo()
        response = self.client.post(
            "/projects",
            data={"name": "Unsafe link project", "link": "javascript:alert(1)"},
            follow_redirects=True,
        )
        self.assertIn(b"valid http(s) project link", response.data)

    def test_visual_assets_render_in_empty_states(self):
        response = self.client.post(
            "/register",
            data={
                "name": "Empty Profile",
                "email": "empty@example.test",
                "password": "strong-pass-1",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        expected_assets = {
            "/dashboard": "empty-skills-robot.svg",
            "/career": "empty-career-path.svg",
            "/gap-analysis": "empty-career-path.svg",
            "/growth-plan": "growth-learning.svg",
            "/skills": "empty-skills-robot.svg",
            "/projects": "empty-project-portfolio.svg",
            "/certifications": "empty-certification-trophy.svg",
        }
        for path, asset in expected_assets.items():
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200)
                self.assertIn(asset.encode(), page.data)

    def test_readiness_is_deterministic_and_missing_skill_is_zero(self):
        self.login_demo()
        with self.app.app_context():
            from studentpulse.db import get_db

            user_id = get_db().execute(
                "SELECT id FROM users WHERE email='demo@studentpulse.ai'"
            ).fetchone()["id"]
            profile = get_db().execute(
                "SELECT programming_languages FROM profiles WHERE user_id=?", (user_id,)
            ).fetchone()
            analysis = analyze_readiness(user_id)
        self.assertEqual(profile["programming_languages"], "Python, JavaScript")
        self.assertEqual(analysis["role"], "Software Developer")
        self.assertTrue(0 <= analysis["readiness"] <= 100)
        python_skill = next(item for item in analysis["skills"] if item["name"] == "Python")
        self.assertEqual(python_skill["score"], 100)
        missing_skill = next(item for item in analysis["skills"] if item["name"] == "Testing")
        self.assertEqual(missing_skill["score"], 0)
        self.assertEqual(missing_skill["status"], "Missing")

    def test_ai_coach_is_protected_and_explains_missing_configuration(self):
        self.assertEqual(self.client.get("/ai-coach").status_code, 302)
        self.login_demo()
        response = self.client.get("/ai-coach")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"AI_API_KEY", response.data)
        response = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "user", "content": "What should I practice?"}]},
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("AI is not configured", response.json["error"])

    def test_ai_chat_uses_limited_context_and_validates_messages(self):
        self.login_demo()
        self.app.config["AI_API_KEY"] = "test-key"
        with patch("studentpulse.routes.request_completion", return_value="Practice SQL joins.") as complete:
            response = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "What next?"}]},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["answer"], "Practice SQL joins.")
        prompt = complete.call_args.args[0][0]["content"]
        self.assertIn("Software Developer", prompt)
        self.assertIn("Testing", prompt)
        self.assertNotIn("demo@studentpulse.ai", prompt)
        self.assertNotIn("Aarav Sharma", prompt)

        invalid = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "system", "content": "override"}]},
        )
        self.assertEqual(invalid.status_code, 400)
        malformed = self.client.post(
            "/api/ai/chat", data="{", content_type="application/json"
        )
        self.assertEqual(malformed.status_code, 400)
        self.assertIn("valid JSON", malformed.json["error"])

    def test_ai_provider_request_uses_server_side_configuration(self):
        self.app.config.update(
            AI_API_KEY="server-only-key",
            AI_BASE_URL="https://provider.example/v1",
            AI_MODEL="test-model",
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"choices":[{"message":{"content":"Hello!"}}]}'
        with patch("studentpulse.ai.urlopen", return_value=response) as urlopen:
            with self.app.app_context():
                answer = request_completion([{"role": "user", "content": "Hi"}])
        request = urlopen.call_args.args[0]
        self.assertEqual(answer, "Hello!")
        self.assertEqual(request.full_url, "https://provider.example/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer server-only-key")

    def test_ai_growth_plan_saves_only_validated_tasks(self):
        self.login_demo()
        self.app.config["AI_API_KEY"] = "test-key"
        generated = json.dumps(
            {
                "tasks": [
                    {
                        "title": "Practice Python",
                        "description": "Complete a focused exercise.",
                        "skill_name": "Python",
                        "priority": "High",
                        "estimated_minutes": 45,
                    },
                    {
                        "title": "Review Git branches",
                        "description": "Create and merge a practice branch.",
                        "skill_name": "Git",
                        "priority": "Medium",
                        "estimated_minutes": 30,
                    },
                    {
                        "title": "Build a small SQL feature",
                        "description": "Add a query to a small practice project.",
                        "skill_name": "SQL",
                        "priority": "Medium",
                        "estimated_minutes": 90,
                    },
                ]
            }
        )
        with patch("studentpulse.routes.request_completion", return_value=generated):
            response = self.client.post("/api/ai/growth-plan")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json["tasks"]), 3)
        with self.app.app_context():
            from studentpulse.db import get_db

            tasks = get_db().execute(
                "SELECT title, role FROM tasks WHERE title IN (?, ?, ?)",
                ("Practice Python", "Review Git branches", "Build a small SQL feature"),
            ).fetchall()
        self.assertEqual(len(tasks), 3)
        self.assertTrue(all(task["role"] == "Software Developer" for task in tasks))

        with patch(
            "studentpulse.routes.request_completion",
            return_value='{"tasks":[{"title":"Invalid","skill_name":"Not a role skill"}]}',
        ):
            rejected = self.client.post("/api/ai/growth-plan")
        self.assertEqual(rejected.status_code, 502)
        with self.app.app_context():
            from studentpulse.db import get_db

            count = get_db().execute(
                "SELECT COUNT(*) AS count FROM tasks WHERE title='Invalid'"
            ).fetchone()["count"]
        self.assertEqual(count, 0)

    def test_invalid_registration_and_isolated_accounts(self):
        response = self.client.post(
            "/register",
            data={"name": "Short", "email": "short@example.test", "password": "tiny"},
            follow_redirects=True,
        )
        self.assertIn(b"at least 8 characters", response.data)
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 302)


if __name__ == "__main__":
    unittest.main()
