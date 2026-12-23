import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

from studentpulse import create_app
from studentpulse.ai import (
    AIConfigurationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIServiceError,
    active_ai_provider,
    ai_provider_status,
    request_completion,
)
from studentpulse.db import get_db


def _make_fake_genai_module(create_side_effect=None, output_text="Hello from Gemini", status="completed"):
    """Build an in-memory mock of `google.genai` so tests never touch the network."""
    fake_interaction = types.SimpleNamespace(output_text=output_text, status=status)
    create_mock = MagicMock()
    if create_side_effect is not None:
        create_mock.side_effect = create_side_effect
    else:
        create_mock.return_value = fake_interaction

    fake_client = MagicMock()
    fake_client.interactions.create = create_mock
    fake_client.__enter__.return_value = fake_client
    fake_client.__exit__.return_value = False

    client_cls = MagicMock(return_value=fake_client)
    genai_mod = types.ModuleType("google.genai")
    genai_mod.Client = client_cls

    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_mod
    return google_pkg, genai_mod, client_cls, create_mock


class FakeGeminiHTTPError(Exception):
    def __init__(self, message, code=400, headers=None):
        super().__init__(message)
        self.code = code
        self.raw_response = types.SimpleNamespace(status_code=code, headers=headers or {})


class GeminiIntegrationTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = os.path.join(self.temp_dir.name, "gemini_test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "gemini-unit-test-secret",
                "DATABASE": self.database,
                "GEMINI_API_KEY": "",
                "GEMINI_MODEL": "gemini-helium",
                "GEMINI_TIMEOUT_SECONDS": 25,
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

    def _patch_genai(self, **kwargs):
        google_pkg, genai_mod, client_cls, create_mock = _make_fake_genai_module(**kwargs)
        patcher = patch.dict(sys.modules, {"google": google_pkg, "google.genai": genai_mod})
        return patcher, client_cls, create_mock

    def test_missing_api_key_reports_unconfigured_and_uses_rules_based_mode(self):
        with self.app.app_context():
            self.assertIsNone(active_ai_provider())
            status = ai_provider_status()
            self.assertFalse(status["configured"])
            self.assertEqual(status["provider"], "rules_based")
            with self.assertRaises(AIConfigurationError):
                request_completion([{"role": "user", "content": "Hello"}])

        self.login_demo()
        advisor = self.client.get("/career-advisor")
        self.assertEqual(advisor.status_code, 200)
        self.assertIn(b"Rule-based mode", advisor.data)
        self.assertNotIn(b"GEMINI_API_KEY", advisor.data)

        chat = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "user", "content": "What should I learn next?"}]},
        )
        self.assertEqual(chat.status_code, 200)
        self.assertEqual(chat.json["source"], "rules_based")
        self.assertFalse(chat.json["fallback"])
        self.assertIn("Software Developer", chat.json["answer"])

        # Settings page documents GEMINI_API_KEY without exposing any value
        settings = self.client.get("/settings")
        self.assertIn(b"GEMINI_API_KEY", settings.data)
        self.assertIn(b"Not configured", settings.data)

    def test_valid_gemini_sdk_call_uses_store_false_no_retries_and_no_deprecated_params(self):
        self.app.config["GEMINI_API_KEY"] = "secret-gemini-test-key-xyz"
        patcher, client_cls, create_mock = self._patch_genai(output_text="Grounded Gemini response")
        with patcher, self.app.app_context():
            self.assertEqual(active_ai_provider(), "gemini")
            status = ai_provider_status()
            self.assertTrue(status["configured"])
            self.assertEqual(status["provider"], "gemini")
            self.assertEqual(status["provider_label"], "Google Gemini")
            self.assertEqual(status["model"], "gemini-helium")
            self.assertNotIn("secret-gemini-test-key-xyz", json.dumps(status))

            answer = request_completion(
                [
                    {"role": "system", "content": "Be concise."},
                    {"role": "user", "content": "Suggest a Python exercise.\x00"},
                ],
                max_output_tokens=600,
            )

        self.assertEqual(answer, "Grounded Gemini response")
        init_kwargs = client_cls.call_args.kwargs
        self.assertEqual(init_kwargs["api_key"], "secret-gemini-test-key-xyz")
        self.assertEqual(init_kwargs["http_options"]["timeout"], 25_000)
        self.assertEqual(init_kwargs["http_options"]["retry_options"], {"attempts": 1})

        call_kwargs = create_mock.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-helium")
        self.assertIs(call_kwargs["store"], False)
        self.assertEqual(call_kwargs["system_instruction"], "Be concise.")
        self.assertEqual(call_kwargs["input"], "Suggest a Python exercise.")
        self.assertEqual(call_kwargs["generation_config"], {"max_output_tokens": 600})
        self.assertNotIn("temperature", call_kwargs["generation_config"])
        self.assertNotIn("top_p", call_kwargs["generation_config"])
        self.assertNotIn("top_k", call_kwargs["generation_config"])
        self.assertEqual(create_mock.call_count, 1)

    def test_gemini_error_classification_invalid_key_timeout_ratelimit_network_and_malformed(self):
        self.app.config["GEMINI_API_KEY"] = "never-leak-this-gemini-key"
        cases = [
            (FakeGeminiHTTPError("API_KEY_INVALID", code=401), AIConfigurationError, 503, None),
            (FakeGeminiHTTPError("PERMISSION_DENIED", code=403), AIConfigurationError, 503, None),
            (TimeoutError("deadline exceeded"), AIProviderTimeoutError, 504, None),
            (FakeGeminiHTTPError("RESOURCE_EXHAUSTED", code=429, headers={"Retry-After": "12"}), AIProviderRateLimitError, 503, 12),
            (FakeGeminiHTTPError("Service unavailable", code=503), AIProviderUnavailableError, 503, None),
            (OSError("network down"), AIProviderUnavailableError, 503, None),
        ]
        for exc, expected_cls, expected_status, expected_retry in cases:
            with self.subTest(exc=type(exc).__name__, msg=str(exc)):
                patcher, _c, _m = self._patch_genai(create_side_effect=exc)
                with patcher, self.app.app_context():
                    with self.assertRaises(expected_cls) as ctx:
                        request_completion([{"role": "user", "content": "Hi"}])
                    self.assertEqual(ctx.exception.status_code, expected_status)
                    self.assertEqual(ctx.exception.retry_after, expected_retry)
                    self.assertNotIn("never-leak-this-gemini-key", str(ctx.exception))

        for bad_kwargs in (
            {"output_text": ""},
            {"output_text": None},
            {"output_text": "partial", "status": "failed"},
            {"output_text": "partial", "status": "incomplete"},
            {"output_text": "bad\x07control"},
        ):
            with self.subTest(bad_response=bad_kwargs):
                patcher, _c, _m = self._patch_genai(**bad_kwargs)
                with patcher, self.app.app_context():
                    with self.assertRaises(AIServiceError):
                        request_completion([{"role": "user", "content": "Hi"}])

    def test_career_advisor_gemini_context_grounding_and_fallback(self):
        self.app.config["GEMINI_API_KEY"] = "secret-advisor-key"
        self.login_demo()

        # Verify UI shows Gemini badge without leaking the key
        page = self.client.get("/career-advisor")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Google Gemini", page.data)
        self.assertIn(b"gemini-helium", page.data)
        self.assertNotIn(b"secret-advisor-key", page.data)
        self.assertNotIn(b"GEMINI_API_KEY", page.data)

        # Successful Gemini call sends privacy-minimized context and keeps conversation turns
        patcher, _c, create_mock = self._patch_genai(
            output_text="### Roadmap\n- Practice **SQL** joins using your saved project."
        )
        with patcher:
            res = self.client.post(
                "/api/ai/chat",
                json={
                    "session_id": "gemini-chat-1",
                    "messages": [
                        {"role": "user", "content": "I am an MCA student."},
                        {"role": "assistant", "content": "Great! What role are you targeting?"},
                        {"role": "user", "content": "Give me a roadmap for my skill gaps."},
                    ],
                },
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json["source"], "gemini")
        self.assertEqual(res.json["provider_label"], "Google Gemini")
        self.assertEqual(res.json["model"], "gemini-helium")
        self.assertFalse(res.json["fallback"])
        self.assertTrue(res.json["persisted"])

        kwargs = create_mock.call_args.kwargs
        self.assertIn("Never invent student achievements, certifications", kwargs["system_instruction"])
        self.assertNotIn("demo@studentpulse.ai", kwargs["input"])
        self.assertNotIn("Aarav Sharma", kwargs["input"])
        self.assertIn("I am an MCA student.", kwargs["input"])
        self.assertIn("Give me a roadmap for my skill gaps.", kwargs["input"])
        self.assertNotIn("secret-advisor-key", res.get_data(as_text=True))

        # On Gemini failure (429), Career Advisor falls back safely without writing duplicate DB rows
        with self.app.app_context():
            before_count = get_db().execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0]
        rate_err = FakeGeminiHTTPError("RESOURCE_EXHAUSTED", code=429, headers={"Retry-After": "9"})
        patcher_fail, _c, _m = self._patch_genai(create_side_effect=rate_err)
        with patcher_fail:
            fb_res = self.client.post(
                "/api/ai/chat",
                json={
                    "session_id": "gemini-chat-1",
                    "messages": [{"role": "user", "content": "What skill should I practice first?"}],
                },
            )
        self.assertEqual(fb_res.status_code, 200)
        self.assertTrue(fb_res.json["fallback"])
        self.assertEqual(fb_res.json["source"], "rules_fallback")
        self.assertFalse(fb_res.json["persisted"])
        self.assertEqual(fb_res.headers["Retry-After"], "9")
        self.assertIn("rate limit", fb_res.json["warning"].lower())
        self.assertIn("rules-based", fb_res.json["answer"].lower())
        with self.app.app_context():
            after_count = get_db().execute("SELECT COUNT(*) FROM ai_messages").fetchone()[0]
        self.assertEqual(before_count, after_count)

        # Explicit allow_fallback=False returns upstream HTTP status directly
        patcher_strict, _c, _m = self._patch_genai(create_side_effect=TimeoutError())
        with patcher_strict:
            strict_res = self.client.post(
                "/api/ai/chat",
                json={
                    "allow_fallback": False,
                    "messages": [{"role": "user", "content": "Help?"}],
                },
            )
        self.assertEqual(strict_res.status_code, 504)

    def test_mock_interview_behavioral_rubric_and_summary(self):
        self.app.config["GEMINI_API_KEY"] = "secret-interview-key"
        self.login_demo()

        # Question generation supports Behavioral + Advanced
        patcher_q, _c, create_q = self._patch_genai(
            output_text="Tell me about a time you resolved a technical disagreement in a team project."
        )
        with patcher_q:
            q_res = self.client.post(
                "/api/ai/mock-interview/question",
                json={"category": "Behavioral", "difficulty": "Advanced", "skill_focus": "Python"},
            )
        self.assertEqual(q_res.status_code, 200)
        self.assertEqual(q_res.json["source"], "gemini")
        self.assertEqual(q_res.json["category"], "Behavioral")
        self.assertEqual(q_res.json["difficulty"], "Advanced")
        self.assertIn("Behavioral", create_q.call_args.kwargs["system_instruction"])

        # Answer evaluation uses structured response_format schema and returns rubric + topics
        eval_json = json.dumps(
            {
                "score": 82,
                "rubric": {
                    "relevance": 85,
                    "correctness": 80,
                    "clarity": 84,
                    "completeness": 78,
                },
                "strengths": "Used clear STAR framing and focused on outcomes.",
                "weaknesses": "Could quantify the project impact more clearly.",
                "improvements": "Mention how you validated the agreed solution.",
                "feedback": "Strong behavioral response with concrete ownership.",
                "sample_answer": "One possible approach is to state the trade-off, prototype both options briefly, and share metrics.",
                "follow_up_question": "What would you do differently if the deadline were halved?",
                "topics_to_practice": ["STAR metrics", "Conflict resolution"],
            }
        )
        patcher_e, _c, create_e = self._patch_genai(output_text=eval_json)
        with patcher_e:
            ev_res = self.client.post(
                "/api/ai/mock-interview/evaluate",
                json={
                    "category": "Behavioral",
                    "difficulty": "Advanced",
                    "skill_focus": "Python",
                    "question": "Tell me about a time you resolved a technical disagreement.",
                    "answer": "We compared benchmarks on our API endpoints and agreed on the simpler query.",
                    "record_assessment": False,
                },
            )
        self.assertEqual(ev_res.status_code, 201)
        self.assertEqual(ev_res.json["source"], "gemini")
        self.assertEqual(ev_res.json["rubric"]["clarity"], 84)
        self.assertEqual(ev_res.json["topics_to_practice"], ["STAR metrics", "Conflict resolution"])
        self.assertEqual(create_e.call_args.kwargs["response_format"]["mime_type"], "application/json")
        self.assertNotIn("secret-interview-key", ev_res.get_data(as_text=True))

        # Final performance summary via Gemini
        summary_json = json.dumps(
            {
                "overall_readiness": "Strong progress",
                "summary": "Your latest behavioral answer scored 82% with clear structure.",
                "strengths": "Clear ownership and STAR structure.",
                "weak_areas": "Quantifying measurable project impact.",
                "recommended_topics": ["STAR metrics", "Testing trade-offs"],
                "next_step": "Practice one Technical question and include measurable results.",
            }
        )
        patcher_s, _c, _m = self._patch_genai(output_text=summary_json)
        with patcher_s:
            sum_res = self.client.post("/api/ai/mock-interview/summary", json={})
        self.assertEqual(sum_res.status_code, 200)
        self.assertEqual(sum_res.json["source"], "gemini")
        self.assertEqual(sum_res.json["overall_readiness"], "Strong progress")
        self.assertIn("STAR metrics", sum_res.json["recommended_topics"])

        # Summary fallback when Gemini fails
        patcher_sf, _c, _m = self._patch_genai(create_side_effect=FakeGeminiHTTPError("down", code=503))
        with patcher_sf:
            sum_fb = self.client.post("/api/ai/mock-interview/summary", json={})
        self.assertEqual(sum_fb.status_code, 200)
        self.assertTrue(sum_fb.json["fallback"])
        self.assertEqual(sum_fb.json["source"], "rules_fallback")
        self.assertIn("82%", sum_fb.json["summary"])

    def test_growth_plan_weekly_focus_preserves_existing_tasks_and_analytics_insights(self):
        self.app.config["GEMINI_API_KEY"] = "secret-growth-key"
        self.login_demo()

        with self.app.app_context():
            db = get_db()
            existing_before = db.execute(
                "SELECT id, title, completed FROM tasks ORDER BY id"
            ).fetchall()
            self.assertGreater(len(existing_before), 0)

        plan_json = json.dumps(
            {
                "tasks": [
                    {
                        "title": "Write unit tests for Flask routes",
                        "description": "Add pytest tests covering success and error paths.",
                        "skill_name": "Testing",
                        "priority": "High",
                        "estimated_minutes": 60,
                        "week": "Week 1",
                        "day_hint": "Mon-Tue",
                        "milestone": "5 passing route tests",
                        "rationale": "Testing is currently a missing role skill.",
                    },
                    {
                        "title": "Build REST CRUD endpoint",
                        "description": "Implement GET/POST/DELETE with input validation.",
                        "skill_name": "API Development",
                        "priority": "High",
                        "estimated_minutes": 90,
                        "week": "Week 1",
                        "day_hint": "Wed-Thu",
                        "milestone": "Working validated endpoint",
                        "rationale": "Directly supports Software Developer readiness.",
                    },
                    {
                        "title": "Review SQL joins and indexes",
                        "description": "Practice 5 query optimization drills.",
                        "skill_name": "SQL",
                        "priority": "Medium",
                        "estimated_minutes": 45,
                        "week": "Week 1",
                        "day_hint": "Fri",
                        "milestone": "Documented query notes",
                        "rationale": "Reinforces backend data retrieval.",
                    },
                ]
            }
        )
        patcher_gp, _c, create_gp = self._patch_genai(output_text=plan_json)
        with patcher_gp:
            gp_res = self.client.post("/api/ai/growth-plan", json={"focus": "weekly"})
        self.assertEqual(gp_res.status_code, 201)
        self.assertEqual(gp_res.json["source"], "gemini")
        self.assertEqual(len(gp_res.json["tasks"]), 3)
        self.assertEqual(gp_res.json["tasks"][0]["week"], "Week 1")
        self.assertEqual(create_gp.call_args.kwargs["response_format"]["mime_type"], "application/json")

        # Existing tasks and completion flags are completely preserved
        with self.app.app_context():
            db = get_db()
            existing_after = [
                tuple(row)
                for row in db.execute("SELECT id, title, completed FROM tasks WHERE id <= ?", (existing_before[-1]["id"],)).fetchall()
            ]
            self.assertEqual([tuple(r) for r in existing_before], existing_after)
            total_ai = db.execute("SELECT COUNT(*) FROM tasks WHERE source='ai'").fetchone()[0]
            self.assertEqual(total_ai, 3)

        # Analytics insights via Gemini structured JSON
        insight_json = json.dumps(
            {
                "insights": [
                    "Python aligns with target level for Software Developer.",
                    "Testing and API Development are your top skill gaps.",
                    "Add assessment results to track progress over time.",
                ]
            }
        )
        patcher_an, _c, _m = self._patch_genai(output_text=insight_json)
        with patcher_an:
            an_res = self.client.post("/api/ai/analytics-insights")
        self.assertEqual(an_res.status_code, 200)
        self.assertEqual(an_res.json["source"], "gemini")
        self.assertIn("Testing and API Development", an_res.json["insight"])

    def test_guest_demo_and_faculty_rbac_remain_enforced_with_gemini_enabled(self):
        self.app.config["GEMINI_API_KEY"] = "secret-rbac-key"
        patcher, _c, create_mock = self._patch_genai(output_text="Should never be called")
        with patcher:
            # Guest demo chat stays stateless & rules-based, never calls Gemini
            guest_chat = self.client.post(
                "/demo/api/chat",
                json={"messages": [{"role": "user", "content": "Help me"}]},
            )
            self.assertEqual(guest_chat.status_code, 200)
            self.assertEqual(guest_chat.json["source"], "rules_based")
            self.assertTrue(guest_chat.json["read_only"])

            # Unauthenticated calls remain blocked
            self.assertEqual(self.client.post("/api/ai/mock-interview/summary").status_code, 401)
            self.assertEqual(self.client.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}).status_code, 401)

            # Faculty cannot call student-only AI advisor or mock-interview summary
            fac = self.app.test_client()
            self.login_faculty(fac)
            self.assertEqual(
                fac.post("/api/ai/chat", json={"messages": [{"role": "user", "content": "Hi"}]}).status_code,
                403,
            )
            self.assertEqual(fac.post("/api/ai/mock-interview/summary").status_code, 403)
            create_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
