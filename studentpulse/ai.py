import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import current_app


from .ai_providers.base import (
    AIConfigurationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIServiceError,
    DEFAULT_MAX_OUTPUT_TOKENS,
    MAX_OUTPUT_TOKENS_LIMIT,
    MAX_PROMPT_CHARS,
    MAX_PROVIDER_CONTENT_CHARS,
    MAX_PROVIDER_RESPONSE_BYTES,
    parse_retry_after as _parse_retry_after,
    sanitize_prompt_text,
    valid_secret as _valid_secret,
)
from .ai_providers.gemini import (
    DEFAULT_GEMINI_MODEL,
    _build_prompt as _extract_gemini_messages,
    _classify_error as _classify_gemini_error,
    _extract_status_and_headers as _extract_gemini_status_and_headers,
    call_gemini,
)

# Structured JSON schemas compatible with Gemini Interactions API `response_format`.
# Avoid minLength/maxLength/minProperties/maxProperties since Gemini ignores those;
# all length and semantic constraints are strictly validated in Python parsers below.
GROWTH_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "tasks": {
            "type": "array",
            "minItems": 3,
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "skill_name": {"type": "string"},
                    "priority": {"type": "string", "enum": ["High", "Medium", "Low"]},
                    "estimated_minutes": {"type": "integer"},
                    "week": {"type": "string"},
                    "day_hint": {"type": "string"},
                    "milestone": {"type": "string"},
                    "rationale": {"type": "string"},
                },
                "required": [
                    "title",
                    "description",
                    "skill_name",
                    "priority",
                    "estimated_minutes",
                ],
            },
        }
    },
    "required": ["tasks"],
}

ANALYTICS_INSIGHTS_SCHEMA = {
    "type": "object",
    "properties": {
        "insights": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {"type": "string"},
        }
    },
    "required": ["insights"],
}

INTERVIEW_EVALUATION_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "rubric": {
            "type": "object",
            "properties": {
                "relevance": {"type": "integer"},
                "correctness": {"type": "integer"},
                "clarity": {"type": "integer"},
                "completeness": {"type": "integer"},
            },
            "required": ["relevance", "correctness", "clarity", "completeness"],
        },
        "strengths": {"type": "string"},
        "weaknesses": {"type": "string"},
        "improvements": {"type": "string"},
        "feedback": {"type": "string"},
        "sample_answer": {"type": "string"},
        "follow_up_question": {"type": "string"},
        "topics_to_practice": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["score", "strengths", "weaknesses", "improvements", "feedback"],
}

INTERVIEW_SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "overall_readiness": {"type": "string"},
        "summary": {"type": "string"},
        "strengths": {"type": "string"},
        "weak_areas": {"type": "string"},
        "recommended_topics": {
            "type": "array",
            "items": {"type": "string"},
        },
        "next_step": {"type": "string"},
    },
    "required": [
        "overall_readiness",
        "summary",
        "strengths",
        "weak_areas",
        "recommended_topics",
        "next_step",
    ],
}


def active_ai_provider():
    """Return active provider name ('gemini', 'groq', 'openrouter', 'ollama', 'openai_compatible') or None."""
    from .ai_providers import active_provider_name

    return active_provider_name()


def has_active_ai_provider():
    return active_ai_provider() is not None


def request_gemini_completion(
    messages,
    *,
    response_schema=None,
    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
):
    """Compatibility wrapper delegating directly to ai_providers.gemini.call_gemini."""
    return call_gemini(
        messages,
        response_schema=response_schema,
        max_output_tokens=max_output_tokens,
    ).text


def request_completion(
    messages,
    *,
    response_schema=None,
    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
    feature="general",
):
    """Send a completion request across configured providers (Gemini → Groq → OpenRouter → Ollama → legacy)."""
    from .ai_providers import complete_with_fallback

    provider = active_ai_provider()
    if provider == "gemini":
        return complete_with_fallback(
            messages,
            feature=feature,
            response_schema=response_schema,
            max_output_tokens=max_output_tokens,
            urlopen_fn=urlopen,
        ).text
    if provider in {"groq", "openrouter", "ollama", "openai_compatible"}:
        return complete_with_fallback(
            messages,
            feature=feature,
            response_schema=None,
            max_output_tokens=max_output_tokens,
            urlopen_fn=urlopen,
        ).text
    raise AIConfigurationError(
        "AI is not configured. Set GEMINI_API_KEY (or GROQ_API_KEY / OPENROUTER_API_KEY / OLLAMA_BASE_URL / AI_API_KEY) on the server to enable AI features.",
        error_code="missing_key",
    )


def validate_generated_text(content, label, max_length, min_length=1):
    if not isinstance(content, str):
        raise AIServiceError(f"The AI returned an invalid {label}. Please try again.")
    text = content.strip()
    if (
        not min_length <= len(text) <= max_length
        or any(ord(char) < 32 and char not in "\t\r\n" for char in text)
    ):
        raise AIServiceError(f"The AI returned an invalid {label}. Please try again.")
    return text


def _strip_json_fence(content):
    if not isinstance(content, str):
        raise TypeError("AI response content must be text.")
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    return cleaned


def _clean_optional_text(value, max_length):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError("Expected text field.")
    text = value.strip()
    if len(text) > max_length or any(ord(ch) < 32 and ch not in "\t\r\n" for ch in text):
        text = text[:max_length].strip()
    return text


def parse_growth_tasks(content, allowed_skills):
    try:
        result = json.loads(_strip_json_fence(content))
        if not isinstance(result, dict):
            raise TypeError
        tasks = result["tasks"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI generated an invalid growth plan. Please try again.") from exc

    if not isinstance(tasks, list) or not 3 <= len(tasks) <= 5:
        raise AIServiceError("The AI generated an invalid growth plan. Please try again.")

    skills_by_casefold = {skill.strip().casefold(): skill.strip() for skill in allowed_skills}
    validated = []
    seen_titles = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise AIServiceError("The AI generated an invalid growth plan. Please try again.")
        title = task.get("title")
        description = task.get("description")
        skill_name = task.get("skill_name")
        priority = task.get("priority")
        minutes = task.get("estimated_minutes")

        if (
            not isinstance(title, str)
            or not title.strip()
            or len(title.strip()) > 120
            or not isinstance(description, str)
            or not description.strip()
            or len(description.strip()) > 500
            or not isinstance(skill_name, str)
            or skill_name.strip().casefold() not in skills_by_casefold
            or not isinstance(priority, str)
            or priority not in {"High", "Medium", "Low"}
            or not isinstance(minutes, int)
            or isinstance(minutes, bool)
            or not 5 <= minutes <= 1440
        ):
            raise AIServiceError("The AI generated an invalid growth plan. Please try again.")
        normalized_title = title.strip().casefold()
        if normalized_title in seen_titles:
            raise AIServiceError("The AI generated a duplicate growth-plan task. Please try again.")
        seen_titles.add(normalized_title)

        try:
            week = _clean_optional_text(task.get("week"), 40)
            day_hint = _clean_optional_text(task.get("day_hint"), 40)
            milestone = _clean_optional_text(task.get("milestone"), 180)
            rationale = _clean_optional_text(task.get("rationale"), 240)
        except TypeError as exc:
            raise AIServiceError("The AI generated an invalid growth plan. Please try again.") from exc

        validated.append(
            {
                "title": title.strip(),
                "description": description.strip(),
                "skill_name": skills_by_casefold[skill_name.strip().casefold()],
                "priority": priority,
                "estimated_minutes": minutes,
                "week": week,
                "day_hint": day_hint,
                "milestone": milestone,
                "rationale": rationale,
            }
        )
    return validated


def parse_analytics_insights(content):
    try:
        result = json.loads(_strip_json_fence(content))
        if not isinstance(result, dict):
            raise TypeError
        insights = result["insights"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI returned an invalid analytics summary. Please try again.") from exc

    if (
        not isinstance(insights, list)
        or len(insights) != 3
        or any(
            not isinstance(item, str)
            or not item.strip()
            or len(item.strip()) > 500
            for item in insights
        )
    ):
        raise AIServiceError("The AI returned an invalid analytics summary. Please try again.")
    return "\n".join(f"- {item.strip()}" for item in insights)


def ai_provider_status():
    """Return safe, non-secret status metadata for the active AI provider."""
    from .ai_providers import get_provider_statuses, is_cross_provider_fallback_enabled

    statuses = get_provider_statuses()
    cross_fallback = is_cross_provider_fallback_enabled()
    active = next((s for s in statuses if s["configured"]), None)
    if active:
        return {
            "configured": True,
            "provider": active["name"],
            "provider_label": active["provider_label"],
            "model": active["model"],
            "cross_provider_fallback_enabled": cross_fallback,
            "providers": statuses,
        }
    return {
        "configured": False,
        "provider": "rules_based",
        "provider_label": "Not configured",
        "model": "",
        "cross_provider_fallback_enabled": cross_fallback,
        "providers": statuses,
    }


def parse_interview_evaluation(content):
    try:
        result = json.loads(_strip_json_fence(content))
        if not isinstance(result, dict):
            raise TypeError
        score = result["score"]
        strengths = result.get("strengths", "")
        weaknesses = result.get("weaknesses", "")
        improvements = result.get("improvements", "")
        feedback = result["feedback"]
        sample_answer = result.get("sample_answer", "")
        follow_up_question = result.get("follow_up_question", "")
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI returned an invalid interview evaluation. Please try again.") from exc

    if (
        not isinstance(score, int)
        or isinstance(score, bool)
        or not 0 <= score <= 100
        or not isinstance(strengths, str)
        or len(strengths.strip()) > 600
        or not isinstance(weaknesses, str)
        or len(weaknesses.strip()) > 600
        or not isinstance(improvements, str)
        or len(improvements.strip()) > 600
        or not isinstance(feedback, str)
        or not feedback.strip()
        or len(feedback.strip()) > 1500
        or not isinstance(sample_answer, str)
        or len(sample_answer.strip()) > 1500
        or not isinstance(follow_up_question, str)
        or len(follow_up_question.strip()) > 500
    ):
        raise AIServiceError("The AI returned an invalid interview evaluation. Please try again.")

    rubric = None
    raw_rubric = result.get("rubric")
    if isinstance(raw_rubric, dict):
        parsed_rubric = {}
        valid_rubric = True
        for dimension in ("relevance", "correctness", "clarity", "completeness"):
            val = raw_rubric.get(dimension)
            if isinstance(val, int) and not isinstance(val, bool) and 0 <= val <= 100:
                parsed_rubric[dimension] = val
            else:
                valid_rubric = False
                break
        if valid_rubric:
            rubric = parsed_rubric

    topics_to_practice = []
    raw_topics = result.get("topics_to_practice")
    if isinstance(raw_topics, list):
        for item in raw_topics[:6]:
            if isinstance(item, str) and item.strip():
                topics_to_practice.append(item.strip()[:80])

    return {
        "score": score,
        "score_out_of_10": round(score / 10, 1),
        "rubric": rubric,
        "strengths": strengths.strip(),
        "weaknesses": weaknesses.strip(),
        "improvements": improvements.strip(),
        "feedback": feedback.strip(),
        "sample_answer": sample_answer.strip(),
        "follow_up_question": follow_up_question.strip(),
        "topics_to_practice": topics_to_practice,
    }


def parse_interview_summary(content):
    try:
        result = json.loads(_strip_json_fence(content))
        if not isinstance(result, dict):
            raise TypeError
        overall_readiness = result["overall_readiness"]
        summary = result["summary"]
        strengths = result["strengths"]
        weak_areas = result["weak_areas"]
        recommended_topics = result["recommended_topics"]
        next_step = result["next_step"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI returned an invalid interview summary. Please try again.") from exc

    if (
        not isinstance(overall_readiness, str)
        or not overall_readiness.strip()
        or len(overall_readiness.strip()) > 80
        or not isinstance(summary, str)
        or not summary.strip()
        or len(summary.strip()) > 1000
        or not isinstance(strengths, str)
        or not strengths.strip()
        or len(strengths.strip()) > 600
        or not isinstance(weak_areas, str)
        or not weak_areas.strip()
        or len(weak_areas.strip()) > 600
        or not isinstance(recommended_topics, list)
        or not 1 <= len(recommended_topics) <= 6
        or any(not isinstance(item, str) or not item.strip() or len(item.strip()) > 80 for item in recommended_topics)
        or not isinstance(next_step, str)
        or not next_step.strip()
        or len(next_step.strip()) > 400
    ):
        raise AIServiceError("The AI returned an invalid interview summary. Please try again.")

    return {
        "overall_readiness": overall_readiness.strip(),
        "summary": summary.strip(),
        "strengths": strengths.strip(),
        "weak_areas": weak_areas.strip(),
        "recommended_topics": [item.strip() for item in recommended_topics],
        "next_step": next_step.strip(),
    }


def rules_based_interview_summary(sessions, role):
    """Build a deterministic performance summary from saved mock interview records."""
    scored = [s for s in sessions if s["score"] is not None]
    role_label = role or "Software Developer"
    if not scored:
        return {
            "overall_readiness": "Not enough data yet",
            "summary": (
                f"No scored mock interviews are recorded for {role_label} yet. "
                "Complete at least one practice response to unlock a trend summary."
            ),
            "strengths": "No scored answers recorded yet.",
            "weak_areas": "No weak areas identified until you submit a practice answer.",
            "recommended_topics": [f"Core {role_label} fundamentals", "STAR behavioral structure"],
            "next_step": "Generate one Beginner or Intermediate question and submit a structured answer.",
        }

    avg_score = round(sum(int(s["score"]) for s in scored) / len(scored))
    best_score = max(int(s["score"]) for s in scored)
    by_focus = {}
    for s in scored:
        focus = (s["skill_focus"] or "General").strip()
        by_focus.setdefault(focus, []).append(int(s["score"]))
    averages = sorted(
        ((focus, round(sum(vals) / len(vals))) for focus, vals in by_focus.items()),
        key=lambda item: item[1],
    )
    weak_focus = [f"{name} ({score}%)" for name, score in averages[:2] if score < 75]
    strong_focus = [f"{name} ({score}%)" for name, score in reversed(averages) if score >= 75][:2]

    if avg_score >= 80:
        readiness = "Strong progress"
    elif avg_score >= 60:
        readiness = "Developing steadily"
    else:
        readiness = "Needs focused practice"

    topics = [name for name, score in averages[:3] if score < 80] or [averages[0][0]]
    return {
        "overall_readiness": readiness,
        "summary": (
            f"Across {len(scored)} scored mock interview(s) for {role_label}, your average score is "
            f"{avg_score}% (best: {best_score}%). This summary is generated by in-app rules."
        ),
        "strengths": (
            f"Strongest recorded areas: {', '.join(strong_focus)}."
            if strong_focus
            else f"Consistent practice recorded across {len(scored)} session(s); best score {best_score}%."
        ),
        "weak_areas": (
            f"Lower average scores in: {', '.join(weak_focus)}."
            if weak_focus
            else "No recurring low-scoring areas recorded yet. Try raising the difficulty to Advanced."
        ),
        "recommended_topics": topics[:4],
        "next_step": f"Practice one {topics[0]} question focusing on trade-offs, clarity, and a concrete project example.",
    }
