import json
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from studentpulse import create_app


class StudentPulseQAAuditTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.temp_dir.name, "qa_test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "qa-test-secret",
                "DATABASE": self.database,
                "AI_API_KEY": "",
                "WTF_CSRF_ENABLED": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login_demo(self, client=None):
        client = client or self.client
        return client.post(
            "/login",
            data={"email": "demo@studentpulse.ai", "password": "Demo1234!"},
            follow_redirects=False,
        )

    def login_faculty(self, client=None):
        client = client or self.client
        return client.post(
            "/login",
            data={"email": "faculty@studentpulse.ai", "password": "Faculty1234!"},
            follow_redirects=False,
        )

    def test_all_public_and_authenticated_routes_and_methods(self):
        # Public routes
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/login").status_code, 200)
        self.assertEqual(self.client.get("/register").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/openapi.json").status_code, 200)
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/nonexistent-route").status_code, 404)

        # Protected routes redirect when unauthenticated
        protected_pages = (
            "/dashboard",
            "/profile",
            "/career",
            "/skills",
            "/gap-analysis",
            "/ai-coach",
            "/growth-plan",
            "/projects",
            "/certifications",
            "/assessments",
            "/analytics",
            "/mock-interview",
            "/api-docs",
            "/architecture",
            "/settings",
            "/faculty",
            "/faculty/students/1",
            "/faculty/export/cohort.csv",
            "/faculty/students/1/export.csv",
        )
        for path in protected_pages:
            with self.subTest(unauth_path=path):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 302)
                self.assertIn("/login", res.headers["Location"])

        # Student authenticated pages
        self.login_demo()
        self.assertEqual(self.client.get("/").status_code, 302)
        student_pages = (
            "/dashboard",
            "/profile",
            "/career",
            "/skills",
            "/gap-analysis",
            "/ai-coach",
            "/growth-plan",
            "/projects",
            "/certifications",
            "/assessments",
            "/analytics",
            "/mock-interview",
            "/api-docs",
            "/architecture",
            "/settings",
        )
        for path in student_pages:
            with self.subTest(student_path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        # Analytics window periods including invalid fallback
        for period in ("30d", "12w", "90d", "6m", "12m", "invalid"):
            with self.subTest(period=period):
                self.assertEqual(self.client.get(f"/analytics?period={period}").status_code, 200)

        # Logout clears session
        self.assertEqual(self.client.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

    def test_role_permissions_and_unsupported_placement_role(self):
        # Reject unsupported placement/admin roles on registration
        for invalid_role in ("placement", "admin"):
            res = self.client.post(
                "/register",
                data={
                    "name": "Placement User",
                    "email": f"{invalid_role}@example.test",
                    "password": "strong-pass-1",
                    "role": invalid_role,
                },
                follow_redirects=True,
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"Choose a valid account role", res.data)

        # Student cannot access any faculty endpoint
        self.login_demo()
        for method, path in (
            ("get", "/faculty"),
            ("get", "/faculty/students/1"),
            ("get", "/faculty/export/cohort.csv"),
            ("get", "/faculty/students/1/export.csv"),
            ("post", "/faculty/students/1/feedback"),
            ("post", "/faculty/students/1/assign-task"),
        ):
            with self.subTest(student_forbidden=path):
                res = getattr(self.client, method)(path)
                self.assertEqual(res.status_code, 403)

        # Faculty login redirects to /faculty on / and /dashboard
        faculty_client = self.app.test_client()
        login_res = self.login_faculty(faculty_client)
        self.assertEqual(login_res.status_code, 302)
        self.assertIn("/faculty", login_res.headers["Location"])
        self.assertIn("/faculty", faculty_client.get("/").headers["Location"])
        self.assertIn("/faculty", faculty_client.get("/dashboard").headers["Location"])

        # Faculty cannot inspect another faculty account as a student report
        with self.app.app_context():
            from studentpulse.db import get_db

            faculty_id = get_db().execute(
                "SELECT id FROM users WHERE email='faculty@studentpulse.ai'"
            ).fetchone()["id"]
        self.assertEqual(faculty_client.get(f"/faculty/students/{faculty_id}").status_code, 404)
        self.assertEqual(faculty_client.get(f"/faculty/students/{faculty_id}/export.csv").status_code, 404)

    def test_all_rest_v1_and_ai_api_endpoints_auth_and_csrf_json_errors(self):
        api_get_routes = (
            "/api/v1/readiness",
            "/api/v1/portfolio",
            "/api/v1/roadmap",
            "/api/v1/analytics",
            "/api/v1/digital-twin",
        )
        api_post_routes = (
            "/api/ai/chat",
            "/api/ai/growth-plan",
            "/api/ai/analytics-insights",
            "/api/ai/mock-interview/question",
            "/api/ai/mock-interview/evaluate",
        )
        for path in api_get_routes:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 401)
            self.assertIn("error", res.json)
        for path in api_post_routes:
            res = self.client.post(path, json={})
            self.assertEqual(res.status_code, 401)
            self.assertIn("error", res.json)

        self.login_demo()
        for path in api_get_routes:
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200)
            self.assertIsInstance(res.json, dict)

        # Non-dict JSON payloads on mock interview routes return 400 cleanly instead of 500
        self.app.config["AI_API_KEY"] = "test-key"
        for path in ("/api/ai/mock-interview/question", "/api/ai/mock-interview/evaluate"):
            res = self.client.post(path, json=["unexpected", "list"])
            self.assertEqual(res.status_code, 400)
            self.assertIn("JSON object", res.json["error"])

        # Missing CSRF returns 400 JSON on /api/* when CSRF is enabled
        self.app.config["TESTING"] = False
        self.app.config["WTF_CSRF_ENABLED"] = True
        csrf_res = self.client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(csrf_res.status_code, 400)
        self.assertIn("error", csrf_res.json)

        # 404 on /api/* returns JSON
        not_found = self.client.get("/api/v1/does-not-exist")
        self.assertEqual(not_found.status_code, 404)
        self.assertIn("error", not_found.json)

    def test_error_handling_for_malformed_form_inputs_never_returns_500(self):
        self.login_demo()
        # Non-integer task_id in growth_plan actions
        for action in ("toggle", "edit", "delete"):
            res = self.client.post("/growth-plan", data={"action": action, "task_id": "not-an-int"})
            self.assertEqual(res.status_code, 400)

        # Non-integer skill_id/project_id/certificate_id/assessment_id
        self.assertEqual(
            self.client.post("/skills", data={"action": "practice", "skill_id": "abc"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/projects", data={"action": "edit", "project_id": "abc", "name": "X"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/certifications", data={"action": "edit", "certificate_id": "abc", "name": "X"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/assessments", data={"action": "edit", "assessment_id": "abc", "title": "X"}).status_code,
            200,
        )

        # Faculty oversized feedback (>1000 chars) flashes error instead of 500
        with self.app.app_context():
            from studentpulse.db import get_db

            demo_id = get_db().execute(
                "SELECT id FROM users WHERE email='demo@studentpulse.ai'"
            ).fetchone()["id"]
        faculty_client = self.app.test_client()
        self.login_faculty(faculty_client)
        fb_res = faculty_client.post(
            f"/faculty/students/{demo_id}/feedback",
            data={"feedback_type": "General", "message": "x" * 1005},
            follow_redirects=True,
        )
        self.assertEqual(fb_res.status_code, 200)
        self.assertIn(b"1000 characters or fewer", fb_res.data)

    def test_llm_upstream_failures_and_fenced_json_handling(self):
        self.login_demo()
        self.app.config["AI_API_KEY"] = "test-key"

        # Upstream URLError -> 502 JSON
        with patch("studentpulse.ai.urlopen", side_effect=URLError("offline")):
            res = self.client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Help"}]})
            self.assertEqual(res.status_code, 502)
            self.assertIn("could not be reached", res.json["error"])

        # Upstream HTTPError -> 502 JSON
        err = HTTPError("https://api.example/v1/chat/completions", 429, "Too Many Requests", {}, None)
        with patch("studentpulse.ai.urlopen", side_effect=err):
            res = self.client.post("/api/ai/analytics-insights")
            self.assertEqual(res.status_code, 502)
            self.assertIn("could not complete", res.json["error"])

        # Fenced markdown JSON from LLM for mock interview evaluation
        fenced = (
            "```json\n"
            '{"score": 91, "strengths": "Clear logic", "improvements": "Mention edge cases", "feedback": "Great job"}\n'
            "```"
        )
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"choices": [{"message": {"content": fenced}}]}).encode("utf-8")
        with patch("studentpulse.ai.urlopen", return_value=response):
            ev = self.client.post(
                "/api/ai/mock-interview/evaluate",
                json={"question": "What is a REST API?", "answer": "Stateless HTTP endpoints.", "record_assessment": False},
            )
        self.assertEqual(ev.status_code, 201)
        self.assertEqual(ev.json["score"], 91)

    def test_csv_formula_injection_protection_and_password_change_and_demo_reset(self):
        # Register a student with formula-like name
        student_client = self.app.test_client()
        student_client.post(
            "/register",
            data={"name": "=CMD()", "email": "formula@example.test", "password": "Password123!"},
        )
        student_client.post(
            "/projects",
            data={"name": "+Project", "technologies": "Python"},
        )
        faculty_client = self.app.test_client()
        self.login_faculty(faculty_client)
        cohort_csv = faculty_client.get("/faculty/export/cohort.csv")
        self.assertEqual(cohort_csv.status_code, 200)
        self.assertIn(b"'=CMD()", cohort_csv.data)

        with self.app.app_context():
            from studentpulse.db import get_db

            sid = get_db().execute("SELECT id FROM users WHERE email='formula@example.test'").fetchone()["id"]
        student_csv = faculty_client.get(f"/faculty/students/{sid}/export.csv")
        self.assertEqual(student_csv.status_code, 200)
        self.assertIn(b"'=CMD()", student_csv.data)

        # Password change flow
        bad_pw = student_client.post(
            "/settings",
            data={"action": "password", "current_password": "wrong", "new_password": "NewPassword123!"},
            follow_redirects=True,
        )
        self.assertIn(b"Current password did not match", bad_pw.data)

        ok_pw = student_client.post(
            "/settings",
            data={"action": "password", "current_password": "Password123!", "new_password": "NewPassword123!"},
            follow_redirects=True,
        )
        self.assertIn(b"Password changed", ok_pw.data)
        student_client.post("/logout")
        self.assertIn(
            b"incorrect",
            student_client.post("/login", data={"email": "formula@example.test", "password": "Password123!"}).data,
        )
        self.assertEqual(
            student_client.post(
                "/login",
                data={"email": "formula@example.test", "password": "NewPassword123!"},
            ).status_code,
            302,
        )

        # Non-demo account cannot trigger demo reset
        denied = student_client.post("/settings", data={"action": "reset_demo"}, follow_redirects=True)
        self.assertIn(b"only available from the demo account", denied.data)

        # Demo reset clears mock_interviews too
        self.login_demo()
        self.app.config["AI_API_KEY"] = "test-key"
        with patch(
            "studentpulse.routes.request_completion",
            return_value='{"score":80,"strengths":"Good","improvements":"More detail","feedback":"Nice"}',
        ):
            self.client.post(
                "/api/ai/mock-interview/evaluate",
                json={"question": "Explain Python GIL internals", "answer": "Global Interpreter Lock"},
            )
        self.assertIn(b"Explain Python GIL internals", self.client.get("/mock-interview").data)
        self.client.post("/settings", data={"action": "reset_demo"})
        self.assertNotIn(b"Explain Python GIL internals", self.client.get("/mock-interview").data)

    def test_existing_user_data_preserved_on_app_startup(self):
        # Verify create_app against an existing populated DB does not overwrite existing user data
        custom_db = os.path.join(self.temp_dir.name, "preserved.sqlite3")
        with open(self.database, "rb") as src, open(custom_db, "wb") as dst:
            dst.write(src.read())

        conn = sqlite3.connect(custom_db)
        conn.execute("UPDATE users SET name='Arjun kashyap' WHERE email='demo@studentpulse.ai'")
        conn.execute(
            "INSERT INTO users(name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("arjun", "arjunkashyap95200@gmail.com", "hash", "student"),
        )
        conn.commit()
        conn.close()

        restarted = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "qa-test-secret",
                "DATABASE": custom_db,
                "WTF_CSRF_ENABLED": False,
            }
        )
        with restarted.app_context():
            from studentpulse.db import get_db

            users = get_db().execute("SELECT name, email FROM users ORDER BY id").fetchall()
        emails_to_names = {row["email"]: row["name"] for row in users}
        self.assertEqual(emails_to_names["demo@studentpulse.ai"], "Arjun kashyap")
        self.assertEqual(emails_to_names["arjunkashyap95200@gmail.com"], "arjun")

    def test_faculty_redirected_from_student_only_pages_and_invalid_actions_rejected(self):
        faculty_client = self.app.test_client()
        self.login_faculty(faculty_client)
        for path in (
            "/profile",
            "/career",
            "/skills",
            "/gap-analysis",
            "/ai-coach",
            "/growth-plan",
            "/projects",
            "/certifications",
            "/assessments",
            "/analytics",
            "/mock-interview",
        ):
            with self.subTest(faculty_redirect_path=path):
                res = faculty_client.get(path)
                self.assertEqual(res.status_code, 302)
                self.assertIn("/faculty", res.headers["Location"])

        # Faculty can still access shared developer/settings views
        for path in ("/api-docs", "/architecture", "/settings"):
            self.assertEqual(faculty_client.get(path).status_code, 200)

        # Invalid action on /projects and /certifications does not create records
        self.login_demo()
        proj_res = self.client.post(
            "/projects",
            data={"action": "invalid", "name": "Should Not Exist"},
            follow_redirects=True,
        )
        self.assertIn(b"Choose a valid project action", proj_res.data)
        self.assertNotIn(b"Should Not Exist", self.client.get("/projects").data)

        cert_res = self.client.post(
            "/certifications",
            data={"action": "invalid", "name": "Cert Should Not Exist"},
            follow_redirects=True,
        )
        self.assertIn(b"Choose a valid certification action", cert_res.data)
        self.assertNotIn(b"Cert Should Not Exist", self.client.get("/certifications").data)

    def test_ui_hidden_css_rule_mock_interview_dom_sync_and_filter_empty_states(self):
        css_text = Path("static/css/style.css").read_text(encoding="utf-8")
        self.assertIn("[hidden] {\n  display: none !important;\n}", css_text)

        self.login_demo()
        mock_html = self.client.get("/mock-interview").data
        self.assertIn(b"mockHistoryList", mock_html)
        self.assertIn(b"mockSessionsCount", mock_html)
        self.assertIn(b"mockSavedCount", mock_html)

        self.assertIn(b"data-filter-empty", self.client.get("/career").data)
        self.assertIn(b"data-filter-empty", self.client.get("/analytics").data)
        faculty_client = self.app.test_client()
        self.login_faculty(faculty_client)
        self.assertIn(b"data-filter-empty", faculty_client.get("/faculty").data)


if __name__ == "__main__":
    unittest.main()
