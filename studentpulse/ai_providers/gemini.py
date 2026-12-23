import re
import time

from flask import current_app

from .base import (
    AIConfigurationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIResponse,
    AIServiceError,
    DEFAULT_MAX_OUTPUT_TOKENS,
    MAX_OUTPUT_TOKENS_LIMIT,
    MAX_PROMPT_CHARS,
    MAX_PROVIDER_CONTENT_CHARS,
    parse_retry_after,
    sanitize_prompt_text,
    valid_secret,
)

DEFAULT_GEMINI_MODEL = "gemini-helium"


def _extract_status_and_headers(exc):
    status = getattr(exc, "code", None)
    if not isinstance(status, int):
        status = getattr(exc, "status_code", None)
    raw_response = getattr(exc, "raw_response", None) or getattr(exc, "response", None)
    headers = getattr(raw_response, "headers", None)
    if not isinstance(status, int) and raw_response is not None:
        raw_status = getattr(raw_response, "status_code", None)
        if isinstance(raw_status, int):
            status = raw_status
    return status, headers


def _build_prompt(messages):
    if not isinstance(messages, list) or not messages:
        raise AIServiceError("Invalid prompt payload.")
    system_parts = []
    conversation_parts = []
    non_system = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role", "user")
        content = sanitize_prompt_text(msg.get("content", ""), max_length=8000)
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        else:
            non_system.append(content)
            label = "Assistant" if role == "assistant" else "Student"
            conversation_parts.append(f"{label}:\n{content}")
    if not non_system:
        raise AIServiceError("Prompt content cannot be empty.")
    prompt_input = non_system[0] if len(non_system) == 1 else "\n\n".join(conversation_parts)
    if len(prompt_input) > MAX_PROMPT_CHARS:
        raise AIServiceError("Your request is too long for AI processing. Shorten it and try again.")
    system_instruction = "\n\n".join(system_parts)[:6000].strip()
    return system_instruction, prompt_input


def _classify_error(exc):
    exc_name = type(exc).__name__.casefold()
    exc_text = str(exc).casefold()
    status, headers = _extract_status_and_headers(exc)
    retry_after = parse_retry_after(headers)

    if (
        isinstance(exc, TimeoutError)
        or "timeout" in exc_name
        or "deadline_exceeded" in exc_text
        or "timed out" in exc_text
    ):
        return AIProviderTimeoutError(
            "Google Gemini took too long to respond. Please try again.",
            error_code="timeout",
        )
    if (
        status == 429
        or "resource_exhausted" in exc_text
        or "rate limit" in exc_text
        or "quota" in exc_text
    ):
        return AIProviderRateLimitError(
            "Google Gemini rate limit or quota was reached. Please wait briefly and try again.",
            retry_after=retry_after,
            error_code="rate_limit",
        )
    if (
        status in {401, 403}
        or "api_key_invalid" in exc_text
        or "api key not valid" in exc_text
        or "permission_denied" in exc_text
        or "unauthorized" in exc_text
    ):
        return AIConfigurationError(
            "Gemini API authentication failed. Check the server configuration.",
            error_code="auth_error",
        )
    if isinstance(status, int) and status >= 500:
        return AIProviderUnavailableError(
            "Google Gemini is temporarily unavailable. Please try again shortly.",
            error_code="unavailable",
        )
    if isinstance(status, int) and status in {400, 404}:
        return AIServiceError(
            "Google Gemini could not process this request with the configured model. Check server settings.",
            error_code="invalid_request",
        )
    if isinstance(exc, OSError) or any(
        token in exc_name for token in ("connecterror", "requesterror", "networkerror", "noresponseerror")
    ):
        return AIProviderUnavailableError(
            "Could not reach Google Gemini. Please check your connection and try again.",
            error_code="network_error",
        )
    return AIServiceError(
        "Google Gemini could not complete the request right now. Please try again.",
        error_code="provider_error",
    )


def call_gemini(messages, *, response_schema=None, max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS):
    api_key = current_app.config.get("GEMINI_API_KEY", "")
    if not valid_secret(api_key):
        raise AIConfigurationError(
            "Google Gemini is not configured. Set GEMINI_API_KEY on the server.",
            error_code="missing_key",
        )
    model = str(current_app.config.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL).strip()
    timeout = current_app.config.get(
        "GEMINI_TIMEOUT_SECONDS", current_app.config.get("AI_TIMEOUT_SECONDS", 30)
    )
    if (
        not model
        or len(model) > 100
        or not re.fullmatch(r"[A-Za-z0-9._-]+", model)
        or not isinstance(timeout, int)
        or isinstance(timeout, bool)
        or not 1 <= timeout <= 120
    ):
        raise AIConfigurationError(
            "Gemini configuration is incomplete or invalid.",
            error_code="invalid_config",
        )
    if (
        not isinstance(max_output_tokens, int)
        or isinstance(max_output_tokens, bool)
        or not 64 <= max_output_tokens <= MAX_OUTPUT_TOKENS_LIMIT
    ):
        max_output_tokens = DEFAULT_MAX_OUTPUT_TOKENS

    system_instruction, prompt_input = _build_prompt(messages)
    try:
        from google import genai
    except ImportError as exc:
        raise AIConfigurationError(
            "The official Google Gemini SDK is not installed on the server.",
            error_code="sdk_missing",
        ) from exc

    create_kwargs = {
        "model": model,
        "input": prompt_input,
        "store": False,
        "generation_config": {"max_output_tokens": max_output_tokens},
        "timeout": timeout,
    }
    if system_instruction:
        create_kwargs["system_instruction"] = system_instruction
    if response_schema is not None:
        create_kwargs["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": response_schema,
        }

    http_options = {"timeout": timeout * 1000, "retry_options": {"attempts": 1}}
    t0 = time.monotonic()
    try:
        with genai.Client(api_key=api_key.strip(), http_options=http_options) as client:
            interaction = client.interactions.create(**create_kwargs)
    except AIServiceError:
        raise
    except Exception as exc:
        classified = _classify_error(exc)
        current_app.logger.warning("Gemini API error (%s).", classified.error_code or type(exc).__name__)
        raise classified from exc

    latency_ms = int((time.monotonic() - t0) * 1000)
    status_value = getattr(interaction, "status", None)
    if status_value is not None and str(status_value).casefold() in {"failed", "cancelled", "incomplete"}:
        raise AIServiceError("Google Gemini returned an incomplete response. Please try again.", error_code="incomplete_response")

    content = getattr(interaction, "output_text", None)
    if not isinstance(content, str) or not content.strip():
        raise AIServiceError("Google Gemini returned an empty or malformed response. Please try again.", error_code="malformed_response")

    text = content.strip()
    if len(text) > MAX_PROVIDER_CONTENT_CHARS or any(ord(ch) < 32 and ch not in "\t\r\n" for ch in text):
        raise AIServiceError("Google Gemini returned an invalid response. Please try again.", error_code="malformed_response")

    usage = getattr(interaction, "usage", None)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0) if usage is not None else 0
    return AIResponse(text=text, provider="gemini", model=model, total_tokens=total_tokens, latency_ms=latency_ms)
