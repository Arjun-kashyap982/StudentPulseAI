import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

from studentpulse import create_app
from studentpulse.ai_providers import (
    AIConfigurationError,
    check_provider_health,
    complete_with_fallback,
    get_provider_statuses,
    get_usage_summary,
)
from studentpulse.db import get_db
from studentpulse.integrations.github import (
    analyze_github_profile,
    decrypt_token,
    encrypt_token,
    score_readme_quality,
)
from studentpulse.integrations.jobs import discover_opportunities
from studentpulse.integrations.learning import search_youtube_learning
from studentpulse.resume import analyze_resume_ats_style, match_job_description
from test_helpers import register_and_login


class _FakeResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self, _n=-1):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class StudentPulseV2TestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.temp_dir.name, "v2_test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "v2-test-secret-key-at-least-32-chars!!",
                "DATABASE": self.database,
                "GEMINI_API_KEY": "",
                "GROQ_API_KEY": "",
                "OPENROUTER_API_KEY": "",
                "OLLAMA_ENABLED": False,
                "OLLAMA_BASE_URL": "",
                "OLLAMA_MODEL": "",
                "AI_API_KEY": "",
                "YOUTUBE_API_KEY": "",
                "ADZUNA_APP_ID": "",
                "ADZUNA_APP_KEY": "",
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

    # ── P0 Security & RBAC Fixes ──────────────────────────────────────────────

    def test_p0_faculty_monthly_cohort_is_scoped_strictly_to_assigned_students(self):
        # Create an unassigned student with a distinctive assessment score.
        other = self.app.test_client()
        register_and_login(
            other,
            self.app,
            {"name": "Hidden Unassigned", "email": "hidden@example.test", "password": "Password123!"},
        )
        other.post(
            "/assessments",
            data={
                "title": "Secret Quiz",
                "category": "Technical",
                "skill_name": "",
                "score": "99",
                "confidence": "99",
                "taken_on": "2026-12-01",
            },
        )
        with self.app.app_context():
            from studentpulse.services import faculty_dashboard_data

            fac_id = get_db().execute(
                "SELECT id FROM users WHERE email='faculty@studentpulse.ai'"
            ).fetchone()["id"]
            cohort = faculty_dashboard_data(fac_id)
        # Unassigned faculty MUST NOT see Hidden Unassigned's monthly assessment average/count.
        self.assertEqual(cohort["total_students"], 0)
        self.assertEqual(cohort["assessment_trends"], [])

    def test_p0_faculty_blocked_from_all_student_ai_endpoints(self):
        self.login_faculty()
        for path, body in (
            ("/api/ai/chat", {"messages": [{"role": "user", "content": "Hi"}]}),
            ("/api/ai/growth-plan", {"focus": "gaps"}),
            ("/api/ai/analytics-insights", {}),
            ("/api/ai/mock-interview/question", {"category": "Technical", "difficulty": "Beginner"}),
            ("/api/ai/mock-interview/evaluate", {"question": "Q", "answer": "A"}),
            ("/api/ai/mock-interview/summary", {}),
        ):
            with self.subTest(path=path):
                res = self.client.post(path, json=body)
                self.assertEqual(res.status_code, 403)

    def test_p0_guest_analytics_supports_real_period_keys(self):
        for period in ("30d", "12w", "90d", "6m", "12m"):
            res = self.client.get(f"/demo/analytics?period={period}")
            self.assertEqual(res.status_code, 200)

    # ── Phase 1: Provider-Independent AI Manager ──────────────────────────────

    def test_phase1_provider_fallback_chain_and_usage_logging(self):
        self.app.config.update(
            GEMINI_API_KEY="bad-gemini-key",
            GROQ_API_KEY="good-groq-key",
            GROQ_MODEL="llama-3.3-70b-versatile",
            AI_PROVIDER_ORDER="gemini,groq,openrouter,ollama",
            AI_ALLOW_CROSS_PROVIDER_FALLBACK=True,
        )
        fake_genai = types.ModuleType("google.genai")
        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.__exit__.return_value = False
        fake_client.interactions.create.side_effect = TimeoutError("gemini timed out")
        fake_genai.Client = MagicMock(return_value=fake_client)
        google_pkg = types.ModuleType("google")
        google_pkg.genai = fake_genai

        groq_resp = _FakeResp(
            {
                "choices": [{"message": {"content": "Hello from Groq fallback!"}, "finish_reason": "stop"}],
                "usage": {"total_tokens": 42},
            }
        )
        with patch.dict(sys.modules, {"google": google_pkg, "google.genai": fake_genai}), self.app.app_context():
            resp = complete_with_fallback(
                [{"role": "user", "content": "Hi"}],
                feature="test_fallback",
                urlopen_fn=lambda _req, timeout=30: groq_resp,
            )
            self.assertEqual(resp.provider, "groq")
            self.assertEqual(resp.text, "Hello from Groq fallback!")
            self.assertEqual(resp.total_tokens, 42)
            usage = get_usage_summary(limit_days=7)
            self.assertEqual(usage["total_calls"], 2)
            self.assertEqual(usage["ok_calls"], 1)
            self.assertEqual(usage["error_calls"], 1)
            self.assertEqual(usage["total_tokens"], 42)

            statuses = get_provider_statuses()
            names = [s["name"] for s in statuses]
            self.assertEqual(names, ["gemini", "groq", "openrouter", "ollama"])
            self.assertNotIn("bad-gemini-key", json.dumps(statuses))
            self.assertNotIn("good-groq-key", json.dumps(statuses))
            self.assertEqual(check_provider_health("ollama")["status"], "unconfigured")

        # Health endpoint works for authenticated users and never leaks secrets
        self.login_demo()
        health = self.client.get("/api/ai/providers/health")
        self.assertEqual(health.status_code, 200)
        self.assertTrue(health.json["cross_provider_fallback_enabled"])
        self.assertNotIn("bad-gemini-key", health.get_data(as_text=True))
        self.assertNotIn("good-groq-key", health.get_data(as_text=True))

    def test_strict_privacy_guard_default_disabled_and_no_hidden_provider_calls(self):
        # Default must be False (strict privacy guard enabled by default)
        self.assertFalse(self.app.config["AI_ALLOW_CROSS_PROVIDER_FALLBACK"])

        self.app.config.update(
            GEMINI_API_KEY="primary-gemini-key",
            GROQ_API_KEY="secondary-groq-key",
            GROQ_MODEL="llama-3.3-70b-versatile",
            OPENROUTER_API_KEY="tertiary-openrouter-key",
            OPENROUTER_MODEL="meta-llama/llama-3.3-70b-instruct:free",
            OLLAMA_ENABLED=False,
            AI_PROVIDER_ORDER="gemini,groq,openrouter,ollama",
            AI_ALLOW_CROSS_PROVIDER_FALLBACK=False,
        )

        # 1. Gemini success: only Gemini is called; Groq/OpenRouter/Ollama never touched
        fake_genai_ok = types.ModuleType("google.genai")
        client_ok = MagicMock()
        client_ok.__enter__.return_value = client_ok
        client_ok.__exit__.return_value = False
        client_ok.interactions.create.return_value = types.SimpleNamespace(
            output_text="Gemini primary answer.",
            status="completed",
            usage=types.SimpleNamespace(total_tokens=19),
        )
        fake_genai_ok.Client = MagicMock(return_value=client_ok)
        google_ok = types.ModuleType("google")
        google_ok.genai = fake_genai_ok

        external_opener = MagicMock(side_effect=AssertionError("External fallback provider must NOT be called!"))
        self.login_demo()
        with patch.dict(sys.modules, {"google": google_ok, "google.genai": fake_genai_ok}), patch(
            "studentpulse.ai.urlopen", external_opener
        ):
            ok_chat = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "Suggest a Python project."}]},
            )
        self.assertEqual(ok_chat.status_code, 200)
        self.assertEqual(ok_chat.json["source"], "gemini")
        self.assertFalse(ok_chat.json["fallback"])
        self.assertEqual(client_ok.interactions.create.call_count, 1)
        external_opener.assert_not_called()

        # 2. Gemini failure with fallback DISABLED: immediately falls back to local rules; NO Groq/OpenRouter/Ollama call
        fake_genai_fail = types.ModuleType("google.genai")
        client_fail = MagicMock()
        client_fail.__enter__.return_value = client_fail
        client_fail.__exit__.return_value = False
        client_fail.interactions.create.side_effect = TimeoutError("gemini timeout")
        fake_genai_fail.Client = MagicMock(return_value=client_fail)
        google_fail = types.ModuleType("google")
        google_fail.genai = fake_genai_fail

        blocked_opener = MagicMock(side_effect=AssertionError("Cross-provider call violated privacy guard!"))
        with patch.dict(sys.modules, {"google": google_fail, "google.genai": fake_genai_fail}), patch(
            "studentpulse.ai.urlopen", blocked_opener
        ):
            fb_chat = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "What skill should I practice first?"}]},
            )
        self.assertEqual(fb_chat.status_code, 200)
        self.assertTrue(fb_chat.json["fallback"])
        self.assertEqual(fb_chat.json["source"], "rules_fallback")
        self.assertIn("rules-based", fb_chat.json["answer"].lower())
        self.assertEqual(client_fail.interactions.create.call_count, 1)
        blocked_opener.assert_not_called()

        # Settings & health endpoint accurately reflect disabled guard without exposing secrets
        health = self.client.get("/api/ai/providers/health")
        self.assertEqual(health.status_code, 200)
        self.assertFalse(health.json["cross_provider_fallback_enabled"])
        self.assertNotIn("primary-gemini-key", health.get_data(as_text=True))
        self.assertNotIn("secondary-groq-key", health.get_data(as_text=True))
        self.assertNotIn("tertiary-openrouter-key", health.get_data(as_text=True))
        settings = self.client.get("/settings")
        self.assertIn(b"AI_ALLOW_CROSS_PROVIDER_FALLBACK=0", settings.data)
        self.assertIn(b"Disabled", settings.data)

    def test_cross_provider_fallback_enabled_skips_unconfigured_and_uses_rules_when_all_fail(self):
        self.app.config.update(
            GEMINI_API_KEY="gemini-fail-key",
            GROQ_API_KEY="",  # unconfigured -> MUST be skipped
            OPENROUTER_API_KEY="openrouter-fail-key",
            OPENROUTER_MODEL="meta-llama/llama-3.3-70b-instruct:free",
            OLLAMA_ENABLED=False,  # unconfigured -> MUST be skipped
            AI_PROVIDER_ORDER="gemini,groq,openrouter,ollama",
            AI_ALLOW_CROSS_PROVIDER_FALLBACK=True,
        )
        fake_genai = types.ModuleType("google.genai")
        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.__exit__.return_value = False
        fake_client.interactions.create.side_effect = TimeoutError("gemini down")
        fake_genai.Client = MagicMock(return_value=fake_client)
        google_pkg = types.ModuleType("google")
        google_pkg.genai = fake_genai

        called_urls = []

        def fake_urlopen(req, timeout=30):
            called_urls.append(req.full_url)
            raise OSError("openrouter unreachable")

        self.login_demo()
        with patch.dict(sys.modules, {"google": google_pkg, "google.genai": fake_genai}), patch(
            "studentpulse.ai.urlopen", side_effect=fake_urlopen
        ):
            res = self.client.post(
                "/api/ai/chat",
                json={"messages": [{"role": "user", "content": "Help me with SQL."}]},
            )
        # Gemini attempted once, unconfigured Groq & Ollama skipped, OpenRouter attempted once, then local rules fallback
        self.assertEqual(fake_client.interactions.create.call_count, 1)
        self.assertEqual(len(called_urls), 1)
        self.assertIn("openrouter.ai", called_urls[0])
        self.assertNotIn("groq.com", called_urls[0])
        self.assertNotIn("11434", called_urls[0])
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["fallback"])
        self.assertEqual(res.json["source"], "rules_fallback")
        self.assertIn("rules-based", res.json["answer"].lower())

        # Telemetry recorded 1 Gemini error + 1 OpenRouter error (0 Groq/Ollama calls), no prompts/keys stored
        with self.app.app_context():
            usage = get_usage_summary(limit_days=7)
            self.assertEqual(usage["total_calls"], 2)
            self.assertEqual(usage["error_calls"], 2)
            providers_logged = {row["provider"] for row in usage["breakdown"]}
            self.assertEqual(providers_logged, {"gemini", "openrouter"})
            self.assertNotIn("Help me with SQL", json.dumps(usage))

    # ── Phase 2: Career Intelligence ──────────────────────────────────────────

    def test_phase2_role_comparison_endpoint(self):
        self.login_demo()
        res = self.client.get("/career/compare?role_a=Software+Developer&role_b=Data+Analyst")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json["role_a"]["role"], "Software Developer")
        self.assertEqual(res.json["role_b"]["role"], "Data Analyst")
        self.assertIn("Python", res.json["shared_skills"])
        self.assertIn("SQL", res.json["shared_skills"])

    # ── Phase 3: Resume Builder, ATS-Style & JD Matcher ───────────────────────

    def test_phase3_resume_builder_ats_checklist_and_jd_match(self):
        self.login_demo()
        page = self.client.get("/resume-builder")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"not</strong> an actual employer ATS result", page.data)

        saved = self.client.post(
            "/resume-builder",
            data={
                "action": "save",
                "title": "MCA Software Resume",
                "target_role": "Software Developer",
                "summary": "MCA student focused on Python backend engineering, SQL databases, and tested REST APIs.",
                "education_text": "MCA | KIET University | Expected 2027",
                "skills_text": "Python, SQL, Flask, Git, Testing, API Development, Data Structures",
                "projects_text": "Built StudentPulse AI with 12 tests and 5 endpoints. Designed normalized SQL schema and improved query speed by 30%.",
                "links_text": "https://github.com/Arjun-kashyap982",
            },
            follow_redirects=True,
        )
        self.assertEqual(saved.status_code, 200)
        self.assertIn(b"MCA Software Resume", saved.data)

        ats = analyze_resume_ats_style(
            {
                "summary": "MCA student building Python APIs and data tools with Flask.",
                "education_text": "MCA KIET",
                "skills_text": "Python, SQL, Git, Testing, Flask",
                "projects_text": "Built and tested 5 REST endpoints; optimized queries by 30%.",
                "links_text": "https://github.com/test",
                "target_role": "Software Developer",
            }
        )
        self.assertGreaterEqual(ats["estimate_score"], 70)
        self.assertIn("NOT an actual employer ATS", ats["disclaimer"])

        jd = self.client.post(
            "/api/resume/match-jd",
            json={"job_description": "Looking for Python, SQL, Flask, Docker, and Git experience."},
        )
        self.assertEqual(jd.status_code, 200)
        self.assertIn("python", jd.json["matched_keywords"])
        self.assertIn("docker", jd.json["missing_keywords"])

    # ── Phase 4: GitHub Portfolio Intelligence ────────────────────────────────

    def test_phase4_github_analyzer_token_encryption_and_no_password(self):
        with self.app.app_context():
            enc = encrypt_token("gho_dummy_token_123")
            self.assertTrue(enc.startswith("fernet:"))
            self.assertNotIn("gho_dummy_token_123", enc)
            self.assertEqual(decrypt_token(enc), "gho_dummy_token_123")

        def fake_gh(req, timeout=12):
            url = req.full_url
            if url.endswith("/users/octostudent"):
                return _FakeResp({"login": "octostudent", "name": "Octo", "public_repos": 2, "followers": 5})
            if "/repos?" in url:
                return _FakeResp(
                    [
                        {
                            "name": "student-api",
                            "description": "Flask REST API",
                            "html_url": "https://github.com/octostudent/student-api",
                            "language": "Python",
                            "stargazers_count": 4,
                            "forks_count": 1,
                            "topics": ["flask", "python"],
                            "fork": False,
                            "updated_at": "2026-12-01T00:00:00Z",
                            "license": {"key": "mit"},
                        }
                    ]
                )
            if url.endswith("/readme"):
                import base64
                txt = "# Student API\nInstall via pip install -r requirements.txt\nUsage: python app.py\n" * 3
                return _FakeResp({"content": base64.b64encode(txt.encode()).decode()})
            return _FakeResp({})

        with self.app.app_context():
            result = analyze_github_profile("octostudent", use_cache=False, urlopen_fn=fake_gh)
        self.assertEqual(result["profile"]["login"], "octostudent")
        self.assertEqual(result["summary"]["languages"][0]["language"], "Python")
        self.assertEqual(result["repos"][0]["readme_quality"]["score"], 100)

        self.login_demo()
        gh_page = self.client.get("/github-portfolio")
        self.assertEqual(gh_page.status_code, 200)
        self.assertNotIn(b'type="password"', gh_page.data)

    # ── Phase 5: Smart Learning ───────────────────────────────────────────────

    def test_phase5_smart_learning_progress_and_youtube_cache(self):
        self.login_demo()
        page = self.client.get("/learning")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Completed vs. Recommended", page.data)

        upd = self.client.post(
            "/learning/progress",
            data={
                "resource_key": "sqlbolt",
                "title": "SQLBolt Interactive Lessons",
                "provider": "SQLBolt (Free)",
                "url": "https://sqlbolt.com/",
                "skill_name": "SQL",
                "resource_type": "course",
                "source": "curated",
                "status": "completed",
            },
            follow_redirects=True,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertIn(b"Completed (self-marked)", upd.data)

        # YouTube unconfigured returns honest note; configured caches results in api_cache
        with self.app.app_context():
            unconf = search_youtube_learning("Flask")
            self.assertFalse(unconf["configured"])

        self.app.config["YOUTUBE_API_KEY"] = "fake-yt-key"
        calls = [0]

        def fake_yt(_req, timeout=12):
            calls[0] += 1
            return _FakeResp(
                {
                    "items": [
                        {
                            "id": {"videoId": "abc123"},
                            "snippet": {"title": "Flask Tutorial", "channelTitle": "TestDev", "publishedAt": "2026-01-01"},
                        }
                    ]
                }
            )

        with self.app.app_context():
            r1 = search_youtube_learning("Flask", urlopen_fn=fake_yt)
            r2 = search_youtube_learning("Flask", urlopen_fn=fake_yt)
        self.assertEqual(calls[0], 1)
        self.assertTrue(r2.get("cached"))
        self.assertEqual(r1["items"][0]["url"], "https://www.youtube.com/watch?v=abc123")

    # ── Phase 6: Jobs & Internship Discovery ──────────────────────────────────

    def test_phase6_jobs_discovery_attribution_and_manual_tracker(self):
        def fake_jobs(req, timeout=10):
            if "remotive.com" in req.full_url:
                return _FakeResp(
                    {
                        "jobs": [
                            {
                                "id": 101,
                                "title": "Python Backend Intern",
                                "company_name": "Acme Remote",
                                "candidate_required_location": "Worldwide",
                                "url": "https://remotive.com/remote-jobs/101",
                                "publication_date": "2026-12-10",
                                "description": "<p>Build Flask APIs with SQL and Python.</p>",
                            }
                        ]
                    }
                )
            return _FakeResp({"data": []})

        with self.app.app_context():
            disc = discover_opportunities(query="Python", student_skills=["Python", "SQL"], urlopen_fn=fake_jobs)
        self.assertEqual(disc["sources_used"], ["Remotive"])
        self.assertEqual(disc["jobs"][0]["attribution_url"], "https://remotive.com")
        self.assertIn("Python", disc["jobs"][0]["matched_skills"])

        # Manual tracker CRUD
        self.login_demo()
        add_res = self.client.post(
            "/jobs/track",
            data={
                "source": "manual",
                "title": "Software Engineer Intern",
                "company": "Real Corp",
                "location": "Noida",
                "apply_url": "https://careers.realcorp.example/apply",
                "status": "applied",
                "deadline": "2027-01-31",
            },
            follow_redirects=True,
        )
        self.assertEqual(add_res.status_code, 200)
        self.assertIn(b"Software Engineer Intern", add_res.data)
        with self.app.app_context():
            app_id = get_db().execute("SELECT id FROM job_applications WHERE title='Software Engineer Intern'").fetchone()["id"]
        self.client.post(f"/jobs/{app_id}/status", data={"status": "interview", "deadline": "2027-01-31", "notes": "Round 1"})
        self.assertIn(b"Interview", self.client.get("/jobs").data)
        self.client.post(f"/jobs/{app_id}/delete")

    # ── Phase 7: Placement Officer RBAC & Batch Scoping ───────────────────────

    def test_phase7_placement_officer_rbac_and_batch_isolation(self):
        # Create student A (MCA 2027) and student B (BTech 2028)
        s_a = self.app.test_client()
        register_and_login(s_a, self.app, {"name": "MCA Student", "email": "mca@example.test", "password": "Password123!"})
        s_a.post("/profile", data={"name": "MCA Student", "degree": "MCA", "target_graduation": "2027", "weekly_task_goal": "3"})
        s_a.post("/career", data={"career_goal": "Software Developer"})

        s_b = self.app.test_client()
        register_and_login(s_b, self.app, {"name": "BTech Student", "email": "btech@example.test", "password": "Password123!"})
        s_b.post("/profile", data={"name": "BTech Student", "degree": "BTech", "target_graduation": "2028", "weekly_task_goal": "3"})

        runner = self.app.test_cli_runner()
        created = runner.invoke(
            args=["create-placement-officer"],
            input="TPO Officer\ntpo@example.test\nOfficerStrong123!\nOfficerStrong123!\n",
        )
        self.assertEqual(created.exit_code, 0, created.output)
        granted = runner.invoke(
            args=["grant-batch-access", "--officer-email", "tpo@example.test", "--department", "MCA", "--graduation-year", "2027"]
        )
        self.assertEqual(granted.exit_code, 0, granted.output)

        # Student cannot access placement dashboard
        self.assertEqual(s_a.get("/placement").status_code, 403)
        # Faculty cannot access placement dashboard
        fac = self.app.test_client()
        self.login_faculty(fac)
        self.assertEqual(fac.get("/placement").status_code, 403)

        # Placement officer sees ONLY MCA 2027 student, NOT BTech 2028 student
        tpo = self.app.test_client()
        tpo_login = tpo.post("/login", data={"email": "tpo@example.test", "password": "OfficerStrong123!"}, follow_redirects=False)
        self.assertEqual(tpo_login.status_code, 302)
        self.assertIn("/placement", tpo_login.headers["Location"])

        dash = tpo.get("/placement")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"MCA Student", dash.data)
        self.assertNotIn(b"BTech Student", dash.data)

        csv_res = tpo.get("/placement/export.csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn(b"MCA Student", csv_res.data)
        self.assertNotIn(b"BTech Student", csv_res.data)

    # ── H1–H3 High-Priority Regression Tests ──────────────────────────────────

    def test_h1_placement_batch_access_strict_matching(self):
        # Create students representing exact match, whitespace variant, section suffix, partial year, and unauthorized dept
        students = [
            ("Exact Match", "exact@example.test", "MCA", "2027"),
            ("Case Space Variant", "variant@example.test", "  mca  ", "2027"),
            ("Section A", "mcaa@example.test", "MCA A", "2027"),
            ("Year 2026", "y2026@example.test", "MCA", "2026"),
            ("Other Dept", "btech27@example.test", "BTech", "2027"),
        ]
        for name, email, degree, grad in students:
            c = self.app.test_client()
            register_and_login(c, self.app, {"name": name, "email": email, "password": "Password123!"})
            c.post("/profile", data={"name": name, "degree": degree, "target_graduation": grad, "weekly_task_goal": "3"})

        runner = self.app.test_cli_runner()
        runner.invoke(
            args=["create-placement-officer"],
            input="Strict Officer\nstrict.tpo@example.test\nOfficerStrong123!\nOfficerStrong123!\n",
        )

        # CLI rejects blank, whitespace-only, and wildcard grants
        for bad_dept, bad_grad in (("", "2027"), ("   ", "2027"), ("MCA", ""), ("MCA", "   "), ("*", "2027"), ("MCA", "*"), ("MCA*", "2027"), ("MCA", "202*")):
            with self.subTest(bad_dept=bad_dept, bad_grad=bad_grad):
                res = runner.invoke(
                    args=["grant-batch-access", "--officer-email", "strict.tpo@example.test", "--department", bad_dept, "--graduation-year", bad_grad]
                )
                self.assertNotEqual(res.exit_code, 0)

        # Even if legacy blank/wildcard/partial rows exist directly in DB, _authorized_students rejects them
        with self.app.app_context():
            db = get_db()
            officer_id = db.execute("SELECT id FROM users WHERE email='strict.tpo@example.test'").fetchone()["id"]
            db.executemany(
                "INSERT OR IGNORE INTO placement_batch_access(officer_id, department, graduation_year) VALUES (?, ?, ?)",
                [
                    (officer_id, "", "2027"),
                    (officer_id, "   ", "2027"),
                    (officer_id, "*", "*"),
                    (officer_id, "MCA*", "2027"),
                    (officer_id, "MCA", "202*"),
                    (officer_id, "MC", "2027"),
                    (officer_id, "MCA", "202"),
                ],
            )
            db.commit()

        tpo = self.app.test_client()
        tpo.post("/login", data={"email": "strict.tpo@example.test", "password": "OfficerStrong123!"})
        dash_empty = tpo.get("/placement")
        self.assertEqual(dash_empty.status_code, 200)
        for name, _email, _deg, _grad in students:
            self.assertNotIn(name.encode(), dash_empty.data)

        # Grant exact ("MCA", "2027") via CLI
        ok_grant = runner.invoke(
            args=["grant-batch-access", "--officer-email", "strict.tpo@example.test", "--department", "MCA", "--graduation-year", "2027"]
        )
        self.assertEqual(ok_grant.exit_code, 0, ok_grant.output)

        dash = tpo.get("/placement")
        self.assertIn(b"Exact Match", dash.data)
        self.assertIn(b"Case Space Variant", dash.data)
        self.assertNotIn(b"Section A", dash.data)
        self.assertNotIn(b"Year 2026", dash.data)
        self.assertNotIn(b"Other Dept", dash.data)

        csv_out = tpo.get("/placement/export.csv").data
        self.assertIn(b"Exact Match", csv_out)
        self.assertIn(b"Case Space Variant", csv_out)
        self.assertNotIn(b"Section A", csv_out)
        self.assertNotIn(b"Year 2026", csv_out)
        self.assertNotIn(b"Other Dept", csv_out)

    def test_h2_ai_provider_labels_frontend_js(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("static/js/career_advisor.js", "static/js/mock_interview.js"):
            with open(os.path.join(repo_root, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertIn("AI_PROVIDER_SOURCES", src)
            for provider in ("gemini", "groq", "openrouter", "ollama", "openai_compatible"):
                self.assertIn(f'"{provider}"', src)
            self.assertIn("Rules-based fallback", src)

        # Verify backend returns accurate source/provider_label for each supported provider
        self.login_demo()
        for cfg_update, expected_source, expected_label in (
            ({"GROQ_API_KEY": "g-key", "GROQ_MODEL": "llama-3.3-70b-versatile", "AI_PROVIDER_ORDER": "groq"}, "groq", "Groq"),
            ({"OPENROUTER_API_KEY": "or-key", "OPENROUTER_MODEL": "meta-llama/test:free", "AI_PROVIDER_ORDER": "openrouter"}, "openrouter", "OpenRouter"),
            ({"OLLAMA_ENABLED": True, "OLLAMA_BASE_URL": "http://127.0.0.1:11434/v1", "OLLAMA_MODEL": "llama3.2", "AI_PROVIDER_ORDER": "ollama"}, "ollama", "Ollama (Local)"),
        ):
            with self.subTest(provider=expected_source):
                self.app.config.update(
                    GEMINI_API_KEY="", GROQ_API_KEY="", OPENROUTER_API_KEY="", OPENROUTER_MODEL="",
                    OLLAMA_ENABLED=False, OLLAMA_BASE_URL="", OLLAMA_MODEL="", AI_API_KEY="",
                )
                self.app.config.update(cfg_update)
                fake_resp = _FakeResp(
                    {"choices": [{"message": {"content": f"Response from {expected_label}!"}, "finish_reason": "stop"}], "usage": {"total_tokens": 12}}
                )
                with patch("studentpulse.ai.urlopen", return_value=fake_resp):
                    res = self.client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Suggest next skill."}]})
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json["source"], expected_source)
                self.assertEqual(res.json["provider_label"], expected_label)
                self.assertFalse(res.json["fallback"])

    def test_h3_openrouter_requires_api_key_and_model(self):
        # 1. Missing API key (model set) -> unconfigured & skipped
        self.app.config.update(OPENROUTER_API_KEY="", OPENROUTER_MODEL="meta-llama/test:free", AI_PROVIDER_ORDER="openrouter")
        with self.app.app_context():
            status = next(s for s in get_provider_statuses() if s["name"] == "openrouter")
            self.assertFalse(status["configured"])
            self.assertEqual(check_provider_health("openrouter")["status"], "unconfigured")
            with self.assertRaises(AIConfigurationError):
                complete_with_fallback([{"role": "user", "content": "Hi"}])

        # 2. API key set, model missing/blank -> NOT configured, health='missing_model', safely skipped
        for blank_model in ("", "   "):
            with self.subTest(blank_model=repr(blank_model)):
                self.app.config.update(
                    OPENROUTER_API_KEY="or-key-no-model",
                    OPENROUTER_MODEL=blank_model,
                    GROQ_API_KEY="",
                    AI_PROVIDER_ORDER="openrouter,groq",
                    AI_ALLOW_CROSS_PROVIDER_FALLBACK=False,
                )
                with self.app.app_context():
                    status = next(s for s in get_provider_statuses() if s["name"] == "openrouter")
                    self.assertFalse(status["configured"])
                    self.assertEqual(check_provider_health("openrouter")["status"], "missing_model")
                    with self.assertRaises(AIConfigurationError):
                        complete_with_fallback([{"role": "user", "content": "Hi"}])

        # 3. API key set + missing model -> skips OpenRouter and uses Groq when Groq is next configured provider
        self.app.config.update(
            OPENROUTER_API_KEY="or-key-no-model",
            OPENROUTER_MODEL="",
            GROQ_API_KEY="groq-key-ok",
            GROQ_MODEL="llama-3.3-70b-versatile",
            AI_PROVIDER_ORDER="openrouter,groq",
            AI_ALLOW_CROSS_PROVIDER_FALLBACK=False,
        )
        groq_resp = _FakeResp(
            {"choices": [{"message": {"content": "Answered by Groq."}, "finish_reason": "stop"}], "usage": {"total_tokens": 11}}
        )
        called_urls = []

        def fake_opener(req, timeout=30):
            called_urls.append(req.full_url)
            return groq_resp

        with self.app.app_context():
            resp = complete_with_fallback([{"role": "user", "content": "Hi"}], urlopen_fn=fake_opener)
        self.assertEqual(resp.provider, "groq")
        self.assertEqual(len(called_urls), 1)
        self.assertIn("groq.com", called_urls[0])
        self.assertNotIn("openrouter.ai", called_urls[0])

        # 4. Complete OpenRouter config (both valid key and non-empty model) -> configured & succeeds
        self.app.config.update(
            OPENROUTER_API_KEY="or-key-ok",
            OPENROUTER_MODEL="meta-llama/llama-3.3-70b-instruct:free",
            AI_PROVIDER_ORDER="openrouter",
        )
        or_resp = _FakeResp(
            {"choices": [{"message": {"content": "Answered by OpenRouter."}, "finish_reason": "stop"}], "usage": {"total_tokens": 15}}
        )
        with self.app.app_context():
            status = next(s for s in get_provider_statuses() if s["name"] == "openrouter")
            self.assertTrue(status["configured"])
            self.assertEqual(check_provider_health("openrouter")["status"], "configured")
            resp = complete_with_fallback([{"role": "user", "content": "Hi"}], urlopen_fn=lambda _r, timeout=30: or_resp)
        self.assertEqual(resp.provider, "openrouter")
        self.assertEqual(resp.text, "Answered by OpenRouter.")

    # ── M1–M7 & L1–L5 Regression Tests ────────────────────────────────────────

    def test_m1_ai_usage_telemetry_records_explicit_feature_labels(self):
        self.app.config.update(
            GEMINI_API_KEY="",
            GROQ_API_KEY="groq-test-key",
            GROQ_MODEL="llama-3.3-70b-versatile",
            AI_PROVIDER_ORDER="groq",
        )
        self.login_demo()
        with patch("studentpulse.ai.urlopen", return_value=_FakeResp({"choices": [{"message": {"content": "Focus on SQL joins first."}, "finish_reason": "stop"}], "usage": {"total_tokens": 10}})):
            self.client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Help"}]})
        with patch("studentpulse.ai.urlopen", return_value=_FakeResp({"choices": [{"message": {"content": json.dumps({"insights": ["Strength A", "Focus B", "Limit C"]})}, "finish_reason": "stop"}], "usage": {"total_tokens": 15}})):
            self.client.post("/api/ai/analytics-insights", json={})
        with patch("studentpulse.ai.urlopen", return_value=_FakeResp({"choices": [{"message": {"content": "Explain Python list vs tuple and trade-offs."}, "finish_reason": "stop"}], "usage": {"total_tokens": 12}})):
            self.client.post("/api/ai/mock-interview/question", json={"category": "Technical", "difficulty": "Beginner"})
        with self.app.app_context():
            rows = get_db().execute("SELECT feature FROM ai_usage_logs").fetchall()
            features = {r["feature"] for r in rows}
        self.assertIn("career_advisor", features)
        self.assertIn("analytics_insights", features)
        self.assertIn("mock_interview_question", features)
        self.assertNotIn("general", features)

    def test_m3_m4_l5_github_stale_token_and_external_url_scheme_allowlist(self):
        # M3: scanning a different username MUST NOT retain or send previous OAuth token
        self.login_demo()
        with self.app.app_context():
            db = get_db()
            uid = db.execute("SELECT id FROM users WHERE email='demo@studentpulse.ai'").fetchone()["id"]
            enc = encrypt_token("gho_alice_secret_tok")
            db.execute(
                "INSERT INTO github_connections(user_id, github_username, encrypted_token, profile_json, repos_json, summary_json) "
                "VALUES (?, 'alice', ?, '{}', '[]', '{}')",
                (uid, enc),
            )
            db.commit()

        seen_tokens = []

        def fake_analyze(username, token="", **kwargs):
            seen_tokens.append((username, token))
            return {
                "profile": {"login": username, "name": username, "avatar_url": "", "html_url": f"https://github.com/{username}", "bio": "", "public_repos": 0, "followers": 0},
                "repos": [],
                "summary": {"analyzed_count": 0, "original_repos": 0, "total_stars": 0, "total_forks": 0, "languages": [], "recommendations": [], "source_label": "Official GitHub REST API (public data)"},
            }

        with patch("studentpulse.v2_routes.analyze_github_profile", side_effect=fake_analyze):
            res = self.client.post("/github-portfolio", data={"action": "scan", "github_username": "bob"}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(seen_tokens, [("bob", "")])
        with self.app.app_context():
            row = get_db().execute("SELECT github_username, encrypted_token FROM github_connections WHERE user_id=?", (uid,)).fetchone()
            self.assertEqual(row["github_username"], "bob")
            self.assertEqual(row["encrypted_token"], "")

        # M3: decrypt_token returns "" safely on corrupted/rotated ciphertext
        with self.app.app_context():
            self.assertEqual(decrypt_token("fernet:not-valid-ciphertext"), "")
            self.assertEqual(decrypt_token("plaintext-legacy"), "")

        # M4 & L5: javascript: URLs stripped/rejected in jobs and GitHub helpers
        def fake_evil_jobs(req, timeout=10):
            return _FakeResp(
                {
                    "jobs": [
                        {"id": 1, "title": "Evil XSS Job", "url": "javascript:alert(1)", "company_name": "Bad"},
                        {"id": 2, "title": "Legit Job", "url": "https://remotive.com/remote-jobs/2", "company_name": "Good"},
                    ]
                }
            )

        with self.app.app_context():
            disc = discover_opportunities(urlopen_fn=fake_evil_jobs)
        titles = [j["title"] for j in disc["jobs"]]
        self.assertNotIn("Evil XSS Job", titles)
        self.assertIn("Legit Job", titles)

    def test_m6_l1_placement_officer_and_student_command_palette(self):
        # Student command palette includes v2 pages
        self.login_demo()
        stu_html = self.client.get("/dashboard").get_data(as_text=True)
        for label in ("Resume Builder &amp; JD Match", "Smart Learning Hub", "Jobs &amp; Internship Tracker", "GitHub Analyzer"):
            self.assertIn(label, stu_html)

        # Placement officer topbar & command palette exclude student links
        runner = self.app.test_cli_runner()
        runner.invoke(
            args=["create-placement-officer"],
            input="Nav Officer\nnav.tpo@example.test\nOfficerStrong123!\nOfficerStrong123!\n",
        )
        tpo = self.app.test_client()
        tpo.post("/login", data={"email": "nav.tpo@example.test", "password": "OfficerStrong123!"})
        tpo_html = tpo.get("/placement").get_data(as_text=True)
        self.assertIn("Batch Intelligence", tpo_html)
        self.assertIn("Export Batch CSV", tpo_html)
        self.assertNotIn("topbar-quick-cta", tpo_html)
        self.assertNotIn("Mock Interview Studio", tpo_html)
        self.assertNotIn("Resume Builder &amp; JD Match", tpo_html)


if __name__ == "__main__":
    unittest.main()
