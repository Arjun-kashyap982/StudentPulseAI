import json
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


class AIServiceError(Exception):
    status_code = 502

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


class AIConfigurationError(AIServiceError):
    status_code = 503


class AIProviderRateLimitError(AIServiceError):
    status_code = 503


class AIProviderTimeoutError(AIServiceError):
    status_code = 504


class AIProviderUnavailableError(AIServiceError):
    status_code = 503


MAX_PROVIDER_RESPONSE_BYTES = 1_000_000
MAX_PROVIDER_CONTENT_CHARS = 20_000


def request_completion(messages):
    api_key = current_app.config.get("AI_API_KEY", "")
    if (
        not isinstance(api_key, str)
        or not api_key.strip()
        or any(char in api_key for char in "\r\n")
    ):
        raise AIConfigurationError(
            "AI is not configured. Set AI_API_KEY on the server to enable AI features."
        )

    base_url = current_app.config.get("AI_BASE_URL", "")
    model = current_app.config.get("AI_MODEL", "")
    timeout = current_app.config.get("AI_TIMEOUT_SECONDS", 30)
    try:
        parsed_base_url = urlsplit(base_url) if isinstance(base_url, str) else None
        has_url_credentials = bool(
            parsed_base_url and (parsed_base_url.username or parsed_base_url.password)
        )
    except ValueError:
        parsed_base_url = None
        has_url_credentials = False
    if (
        parsed_base_url is None
        or parsed_base_url.scheme not in {"http", "https"}
        or not parsed_base_url.netloc
        or has_url_credentials
        or any(char in base_url for char in "\r\n")
        or parsed_base_url.query
        or parsed_base_url.fragment
        or not isinstance(model, str)
        or not model.strip()
        or not isinstance(timeout, int)
        or isinstance(timeout, bool)
        or not 1 <= timeout <= 120
    ):
        raise AIConfigurationError(
            "AI provider settings are incomplete or invalid. Check the server configuration."
        )

    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model.strip(),
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 1200,
    }
    try:
        request = Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
    except (TypeError, ValueError) as exc:
        raise AIConfigurationError(
            "AI provider settings are incomplete or invalid. Check the server configuration."
        ) from exc

    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        current_app.logger.warning("AI provider returned HTTP %s.", exc.code)
        if exc.code == 429:
            retry_after = None
            raw_retry_after = exc.headers.get("Retry-After") if exc.headers else None
            if isinstance(raw_retry_after, str) and raw_retry_after.isdigit():
                retry_after = min(int(raw_retry_after), 3600)
            raise AIProviderRateLimitError(
                "The AI provider is temporarily rate-limiting requests. Please retry shortly.",
                retry_after=retry_after,
            ) from exc
        if exc.code in {401, 403}:
            raise AIConfigurationError(
                "AI provider authentication failed. Check the server configuration."
            ) from exc
        if exc.code >= 500:
            raise AIProviderUnavailableError(
                "The AI provider is temporarily unavailable. Please try again shortly."
            ) from exc
        raise AIServiceError("The AI provider could not complete the request. Please try again.") from exc
    except TimeoutError as exc:
        current_app.logger.warning("AI provider request timed out.")
        raise AIProviderTimeoutError(
            "The AI provider took too long to respond. Please try again."
        ) from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            current_app.logger.warning("AI provider request timed out.")
            raise AIProviderTimeoutError(
                "The AI provider took too long to respond. Please try again."
            ) from exc
        current_app.logger.warning("AI provider request failed.")
        raise AIServiceError("The AI service could not be reached. Please try again.") from exc
    except OSError as exc:
        current_app.logger.warning("AI provider request failed.")
        raise AIServiceError("The AI service could not be reached. Please try again.") from exc

    if (
        not isinstance(response_body, (bytes, bytearray))
        or len(response_body) > MAX_PROVIDER_RESPONSE_BYTES
    ):
        current_app.logger.error("AI provider response exceeded the size limit.")
        raise AIServiceError("The AI provider returned an invalid response. Please try again.")

    try:
        result = json.loads(response_body.decode("utf-8"))
        choice = result["choices"][0]
        content = choice["message"]["content"]
        finish_reason = choice.get("finish_reason")
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError, AttributeError) as exc:
        current_app.logger.error("AI provider returned an invalid response.")
        raise AIServiceError("The AI provider returned an invalid response. Please try again.") from exc

    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > MAX_PROVIDER_CONTENT_CHARS
        or finish_reason not in (None, "stop", "end_turn")
    ):
        current_app.logger.error("AI provider returned incomplete or invalid content.")
        raise AIServiceError("The AI provider returned an incomplete or invalid response. Please try again.")
    return content.strip()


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

        validated.append(
            {
                "title": title.strip(),
                "description": description.strip(),
                "skill_name": skills_by_casefold[skill_name.strip().casefold()],
                "priority": priority,
                "estimated_minutes": minutes,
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
    """Return safe, non-secret status metadata for the configured AI provider."""
    api_key = current_app.config.get("AI_API_KEY", "")
    configured = (
        isinstance(api_key, str)
        and bool(api_key.strip())
        and not any(ch in api_key for ch in "\r\n")
    )
    base_url = str(current_app.config.get("AI_BASE_URL", "") or "").strip()
    model = str(current_app.config.get("AI_MODEL", "") or "").strip()
    host = ""
    try:
        host = (urlsplit(base_url).hostname or "").lower()
    except ValueError:
        host = ""
    if "generativelanguage.googleapis.com" in host:
        provider_label = "Google Gemini (OpenAI-compatible)"
    elif "api.openai.com" in host:
        provider_label = "OpenAI"
    elif "api.groq.com" in host:
        provider_label = "Groq"
    elif host:
        provider_label = f"OpenAI-compatible ({host})"
    else:
        provider_label = "Unconfigured"
    return {
        "configured": configured,
        "provider_label": provider_label if configured else "Not configured",
        "model": model if configured else "",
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

    return {
        "score": score,
        "score_out_of_10": round(score / 10, 1),
        "strengths": strengths.strip(),
        "weaknesses": weaknesses.strip(),
        "improvements": improvements.strip(),
        "feedback": feedback.strip(),
        "sample_answer": sample_answer.strip(),
        "follow_up_question": follow_up_question.strip(),
    }
