import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


class AIServiceError(Exception):
    status_code = 502


class AIConfigurationError(AIServiceError):
    status_code = 503


def request_completion(messages):
    api_key = current_app.config["AI_API_KEY"]
    if not api_key:
        raise AIConfigurationError(
            "AI is not configured. Set AI_API_KEY on the server to enable AI features."
        )

    endpoint = f"{current_app.config['AI_BASE_URL'].rstrip('/')}/chat/completions"
    payload = {
        "model": current_app.config["AI_MODEL"],
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 1200,
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=30) as response:
            response_body = response.read(1_000_001)
    except HTTPError as exc:
        current_app.logger.warning("AI provider returned HTTP %s.", exc.code)
        raise AIServiceError("The AI provider could not complete the request. Please try again.") from exc
    except (URLError, TimeoutError) as exc:
        current_app.logger.warning("AI provider request failed.")
        raise AIServiceError("The AI service could not be reached. Please try again.") from exc

    if len(response_body) > 1_000_000:
        current_app.logger.error("AI provider response exceeded the size limit.")
        raise AIServiceError("The AI provider returned an invalid response. Please try again.")

    try:
        result = json.loads(response_body.decode("utf-8"))
        content = result["choices"][0]["message"]["content"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        current_app.logger.error("AI provider returned an invalid response.")
        raise AIServiceError("The AI provider returned an invalid response. Please try again.") from exc

    if not isinstance(content, str) or not content.strip():
        current_app.logger.error("AI provider returned an empty response.")
        raise AIServiceError("The AI provider returned an empty response. Please try again.")
    return content.strip()


def parse_growth_tasks(content, allowed_skills):
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    try:
        result = json.loads(cleaned)
        tasks = result["tasks"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI generated an invalid growth plan. Please try again.") from exc

    if not isinstance(tasks, list) or not 3 <= len(tasks) <= 5:
        raise AIServiceError("The AI generated an invalid growth plan. Please try again.")

    skills_by_casefold = {skill.casefold(): skill for skill in allowed_skills}
    validated = []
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
            or len(description.strip()) > 500
            or not isinstance(skill_name, str)
            or skill_name.casefold() not in skills_by_casefold
            or priority not in {"High", "Medium", "Low"}
            or not isinstance(minutes, int)
            or isinstance(minutes, bool)
            or not 5 <= minutes <= 1440
        ):
            raise AIServiceError("The AI generated an invalid growth plan. Please try again.")

        validated.append(
            {
                "title": title.strip(),
                "description": description.strip(),
                "skill_name": skills_by_casefold[skill_name.casefold()],
                "priority": priority,
                "estimated_minutes": minutes,
            }
        )
    return validated


def parse_interview_evaluation(content):
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    try:
        result = json.loads(cleaned)
        score = result["score"]
        strengths = result.get("strengths", "")
        improvements = result.get("improvements", "")
        feedback = result["feedback"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AIServiceError("The AI returned an invalid interview evaluation. Please try again.") from exc

    if (
        not isinstance(score, int)
        or isinstance(score, bool)
        or not 0 <= score <= 100
        or not isinstance(feedback, str)
        or not feedback.strip()
    ):
        raise AIServiceError("The AI returned an invalid interview evaluation. Please try again.")

    return {
        "score": score,
        "strengths": str(strengths).strip()[:600],
        "improvements": str(improvements).strip()[:600],
        "feedback": feedback.strip()[:1500],
    }
