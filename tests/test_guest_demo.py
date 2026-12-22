import os
import tempfile
import unittest

from studentpulse import create_app
from studentpulse.db import get_db


class GuestDemoModeTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.temp_dir.name, "guest_test.sqlite3")
        # Simulate Vercel production defaults: SEED_DEMO_DATA=False, strict security.
        self.app = create_app(
            {
                "TESTING": True,
                "APP_ENV": "production",
                "SECRET_KEY": "p" * 48,
                "DATABASE": self.database,
                "SEED_DEMO_DATA": False,
                "ALLOW_FACULTY_REGISTRATION": False,
                "WTF_CSRF_ENABLED": False,
                "SESSION_COOKIE_SECURE": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_homepage_opens_welcome_entry_page_with_one_click_demo(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"StudentPulse", res.data)
        self.assertIn(b"Your Journey.", res.data)
        self.assertIn(b"Your Skills.", res.data)
        self.assertIn(b"Your Future.", res.data)
        self.assertIn(b"Start Your Journey", res.data)
        self.assertIn(b'href="/demo/dashboard"', res.data)
        self.assertIn(b"welcome-hero.svg", res.data)
        self.assertNotIn(b"<form", res.data)
        self.assertNotIn(b"API Explorer", res.data)
        self.assertNotIn(b"System Architecture", res.data)
        self.assertNotIn(b"demo@studentpulse.ai", res.data)

        # Clicking "Start Your Journey" opens the read-only guest dashboard directly without login
        dash = self.client.get("/demo/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertNotIn(b"guest-demo-bar", dash.data)
        self.assertNotIn(b"demo-banner", dash.data)
        self.assertIn(b"Read-only Guest Demo", dash.data)
        self.assertIn(b'data-guest-mode="true"', dash.data)
        self.assertIn(b"Aarav Sharma", dash.data)
        self.assertIn(b'href="/demo/skills"', dash.data)
        self.assertIn(b'href="/demo/faculty"', dash.data)
        self.assertNotIn(b"Demo1234!", dash.data)
        self.assertNotIn(b"Faculty1234!", dash.data)

    def test_all_guest_student_and_faculty_pages_and_apis_work(self):
        pages = (
            "/demo",
            "/demo/dashboard",
            "/demo/profile",
            "/demo/career",
            "/demo/skills",
            "/demo/gap-analysis",
            "/demo/projects",
            "/demo/certifications",
            "/demo/assessments",
            "/demo/growth-plan",
            "/demo/analytics",
            "/demo/analytics?period=4w",
            "/demo/analytics?period=all",
            "/demo/career-advisor",
            "/demo/mock-interview",
            "/demo/faculty",
            "/demo/faculty/students/1",
            "/demo/faculty/students/2",
            "/demo/faculty/students/3",
            "/demo/architecture",
            "/demo/api-docs",
            "/landing",
        )
        for path in pages:
            with self.subTest(guest_page=path):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200, f"{path} returned {res.status_code}")
                self.assertNotIn(b"guest-demo-bar", res.data)
                self.assertIn(b"Read-only Guest Demo", res.data) if path != "/landing" else None

        # Unknown sample student ID returns 404
        self.assertEqual(self.client.get("/demo/faculty/students/999").status_code, 404)

        # Read-only guest sample API endpoints return valid JSON
        for ep in (
            "/demo/api/v1/readiness",
            "/demo/api/v1/portfolio",
            "/demo/api/v1/roadmap",
            "/demo/api/v1/analytics",
            "/demo/api/v1/digital-twin",
        ):
            with self.subTest(guest_api=ep):
                res = self.client.get(ep)
                self.assertEqual(res.status_code, 200)
                self.assertTrue(res.get_json()["guest_demo"])

        # What-If simulator is rendered with sample data
        analytics_html = self.client.get("/demo/analytics").data
        self.assertIn(b'id="simulatedGauge"', analytics_html)
        self.assertIn(b"data-sim-skill", analytics_html)

        # Guest projects, certifications, and profile must not contain fake example.com links
        for sample_page in ("/demo/projects", "/demo/certifications", "/demo/profile"):
            self.assertNotIn(b"example.com", self.client.get(sample_page).data)

        # Gap analysis inspector JS links & faculty showcase export links stay inside /demo/*
        gap_html = self.client.get("/demo/gap-analysis").data
        self.assertIn(b'"/demo/projects"', gap_html)
        self.assertIn(b'"/demo/certifications"', gap_html)
        self.assertIn(b'"/demo/skills"', gap_html)
        faculty_html = self.client.get("/demo/faculty").data
        self.assertNotIn(b'href="/faculty/export/cohort.csv"', faculty_html)
        self.assertNotIn(b"Download Cohort CSV", faculty_html)
        student_report_html = self.client.get("/demo/faculty/students/1").data
        self.assertNotIn(b"/export.csv", student_report_html)
        self.assertNotIn(b"Export Student CSV", student_report_html)
        # Verify API Explorer and System Architecture are absent across ALL guest pages
        for guest_page in (
            "/demo/dashboard",
            "/demo/skills",
            "/demo/gap-analysis",
            "/demo/growth-plan",
            "/demo/analytics",
            "/demo/projects",
            "/demo/certifications",
            "/demo/assessments",
            "/demo/career-advisor",
            "/demo/faculty",
            "/demo/faculty/students/1",
        ):
            pdata = self.client.get(guest_page).data
            self.assertNotIn(b'href="/demo/api-docs"', pdata, f"API Explorer leaked on {guest_page}")
            self.assertNotIn(b'href="/demo/architecture"', pdata, f"Architecture leaked on {guest_page}")
            self.assertNotIn(b"API Explorer", pdata, f"API Explorer text leaked on {guest_page}")
            self.assertNotIn(b"System Architecture", pdata, f"Architecture text leaked on {guest_page}")
        home_data = self.client.get("/demo/dashboard").data
        self.assertNotIn(b'href="/demo/mock-interview"', home_data)
        self.assertIn(b"Currently unavailable in Guest Demo Mode", self.client.get("/demo/mock-interview").data)

        # Guest Demo HTML must omit write controls & modals and offer sign-in prompts
        guest_write_checks = {
            "/demo/dashboard": (b"Log practice", b"Log assessment"),
            "/demo/skills": (b"data-modal-open=\"#addSkillModal\"", b"Delete skill", b"Mark practiced today"),
            "/demo/projects": (b"data-modal-open=\"#addProjectModal\"", b"Delete project", b"Edit project"),
            "/demo/certifications": (b"data-modal-open=\"#addCertModal\"", b"Delete certification", b"Save credential"),
            "/demo/assessments": (b"data-modal-open=\"#addAssessmentModal\"", b"Delete assessment", b"Edit result"),
            "/demo/growth-plan": (b"Auto-adapt plan from performance", b"Edit task", b"Add a task"),
            "/demo/profile": (b"data-modal-open=\"#editProfileModal\"", b"Edit profile details"),
            "/demo/career": (b"Save career goal", b"<form method=\"post\">"),
            "/demo/faculty/students/1": (b"Send mentor feedback", b"Assign task to student"),
        }
        for path, forbidden in guest_write_checks.items():
            body = self.client.get(path).data
            for token in forbidden:
                self.assertNotIn(token, body, f"Write control {token!r} leaked on {path}")
        # Career cards must remain explorable in guest mode (outside any POST form)
        self.assertIn(b"careerRoleGrid", self.client.get("/demo/career").data)
        self.assertIn(b"Sign in to save career goal", self.client.get("/demo/career").data)
        self.assertIn(b"Sign in as faculty", self.client.get("/demo/faculty").data)
        self.assertIn(b"Sign in as faculty", self.client.get("/demo/faculty/students/1").data)

        # Guest CSS must hide mutation controls without touching authenticated views
        css_data = self.client.get("/static/css/style.css").data
        self.assertIn(b'body[data-guest-mode="true"] [data-modal-open]', css_data)
        self.assertIn(b'body[data-guest-mode="true"] form:not([method="get"]):not(#aiChatForm)', css_data)
        self.assertIn(b"spRingSweep", css_data)
        self.assertIn(b"prefers-reduced-motion", css_data)

    def test_guest_mode_blocks_writes_and_never_touches_real_database(self):
        # Insert a real private user to confirm guest mode never leaks or modifies it.
        with self.app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO users(name, email, password_hash, role, email_verified) "
                "VALUES (?, ?, ?, 'student', 1)",
                ("Private Real Student", "private@college.test", "scrypt:dummy"),
            )
            db.commit()

        # Confirm guest pages never reveal private user data
        for path in ("/", "/demo/dashboard", "/demo/faculty", "/demo/faculty/students/1", "/demo/api/v1/readiness"):
            res = self.client.get(path)
            self.assertNotIn(b"Private Real Student", res.data)
            self.assertNotIn(b"private@college.test", res.data)

        # Confirm all guest page routes reject mutating HTTP methods (405)
        for path in ("/demo/skills", "/demo/projects", "/demo/certifications", "/demo/assessments", "/demo/growth-plan", "/demo/faculty"):
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                with self.subTest(path=path, method=method):
                    res = self.client.open(path, method=method)
                    self.assertEqual(res.status_code, 405)

        # Stateless Career Advisor chat works without writing to the real database
        res = self.client.post(
            "/demo/api/chat",
            json={"messages": [{"role": "user", "content": "What skill should I learn next?"}]},
        )
        self.assertEqual(res.status_code, 200)
        payload = res.get_json()
        self.assertTrue(payload.get("answer"))
        self.assertTrue(payload.get("read_only"))

        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM skills").fetchone()[0], 0)

    def test_guest_readiness_and_ai_labels_are_consistent_across_pages(self):
        import re

        api_readiness = self.client.get("/demo/api/v1/readiness").get_json()["readiness"]
        home_html = self.client.get("/demo/dashboard").get_data(as_text=True)
        # Dashboard must server-render the real readiness score, never hardcoded 0%.
        match = re.search(rf'data-counter="{api_readiness}">(\d+)<small>%</small>', home_html)
        self.assertIsNotNone(match, "Dashboard readiness counter did not match API readiness")
        self.assertEqual(int(match.group(1)), api_readiness)

        gap_html = self.client.get("/demo/gap-analysis").get_data(as_text=True)
        self.assertIn(f"<strong>{api_readiness}%</strong>", gap_html)

        analytics_html = self.client.get("/demo/analytics").get_data(as_text=True)
        self.assertIn(f'id="simulatedReadiness">{api_readiness}%</strong>', analytics_html)
        self.assertIn("Provider-generated insights are currently unavailable", analytics_html)
        self.assertNotIn("AI_API_KEY", analytics_html)

        faculty_html = self.client.get("/demo/faculty").get_data(as_text=True)
        self.assertIn(f"<strong>{api_readiness}%</strong>", faculty_html)

        faculty_detail = self.client.get("/demo/faculty/students/1").get_data(as_text=True)
        self.assertIn(f"{api_readiness}%", faculty_detail)

        # Unconfigured AI roadmap CTA button must be hidden on Growth Plan.
        growth_html = self.client.get("/demo/growth-plan").get_data(as_text=True)
        self.assertNotIn("Generate AI roadmap", growth_html)
        self.assertIn("AI roadmap generator unavailable", growth_html)
        self.assertIn("AI insights unavailable", home_html)

    def test_private_routes_remain_protected_for_guests(self):
        # Visiting guest demo must NOT authenticate the visitor for private routes.
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/demo/faculty").status_code, 200)

        for path in ("/dashboard", "/profile", "/skills", "/assessments", "/growth-plan", "/analytics", "/settings", "/faculty", "/faculty/students/1"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 302)
            self.assertIn("/login", res.headers["Location"])

        for api_path in ("/api/v1/readiness", "/api/v1/portfolio", "/api/v1/roadmap", "/api/v1/analytics", "/api/v1/digital-twin"):
            res = self.client.get(api_path)
            self.assertEqual(res.status_code, 401)


if __name__ == "__main__":
    unittest.main()
