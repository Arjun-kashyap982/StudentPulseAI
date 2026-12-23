import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import current_app

from .base import (
    AIConfigurationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIResponse,
    AIServiceError,
    DEFAULT_MAX_OUTPUT_TOKENS,
    MAX_PROVIDER_CONTENT_CHARS,
    MAX_PROVIDER_RESPONSE_BYTES,
    parse_retry_after,
    valid_secret,
)


def call_openai_compatible(
    *,
    provider_name,
    provider_label,
    api_key,
    base_url,
    model,
    timeout,
    messages,
    require_api_key=True,
    extra_headers=None,
    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
    urlopen_fn=None,
):
    """Call an OpenAI-compatible `/chat/completions` endpoint (Groq, OpenRouter, Ollama, or custom)."""
    if require_api_key and not valid_secret(api_key):
        raise AIConfigurationError(
            f"{provider_label} is not configured. Check the server API key setting.",
            error_code="missing_key",
        )
    try:
        parsed = urlsplit(base_url) if isinstance(base_url, str) else None
        has_creds = bool(parsed and (parsed.username or parsed.password))
    except ValueError:
        parsed = None
        has_creds = False
    if (
        parsed is None
        or parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or has_creds
        or any(ch in base_url for ch in "\r\n")
        or parsed.query
        or parsed.fragment
        or not isinstance(model, str)
        or not model.strip()
        or not isinstance(timeout, int)
        or isinstance(timeout, bool)
        or not 1 <= timeout <= 120
    ):
        raise AIConfigurationError(
            f"{provider_label} configuration is incomplete or invalid.",
            error_code="invalid_config",
        )

    endpoint = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model.strip(),
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": min(max_output_tokens, 2048),
    }
    headers = {"Content-Type": "application/json"}
    if valid_secret(api_key):
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    if isinstance(extra_headers, dict):
        headers.update(extra_headers)

    try:
        req = Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
    except (TypeError, ValueError) as exc:
        raise AIConfigurationError(
            f"{provider_label} request configuration is invalid.",
            error_code="invalid_config",
        ) from exc

    opener = urlopen_fn or urlopen
    t0 = time.monotonic()
    try:
        with opener(req, timeout=timeout) as resp:
            body = resp.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        current_app.logger.warning("%s returned HTTP %s.", provider_label, exc.code)
        if exc.code == 429:
            raise AIProviderRateLimitError(
                f"{provider_label} is temporarily rate-limiting requests. Please retry shortly.",
                retry_after=parse_retry_after(exc.headers),
                error_code="rate_limit",
            ) from exc
        if exc.code in {401, 403}:
            raise AIConfigurationError(
                f"{provider_label} authentication failed. Check the server configuration.",
                error_code="auth_error",
            ) from exc
        if exc.code >= 500:
            raise AIProviderUnavailableError(
                f"{provider_label} is temporarily unavailable. Please try again shortly.",
                error_code="unavailable",
            ) from exc
        raise AIServiceError(
            f"{provider_label} could not complete the request. Please try again.",
            error_code="invalid_request",
        ) from exc
    except TimeoutError as exc:
        raise AIProviderTimeoutError(
            f"{provider_label} took too long to respond. Please try again.",
            error_code="timeout",
        ) from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise AIProviderTimeoutError(
                f"{provider_label} took too long to respond. Please try again.",
                error_code="timeout",
            ) from exc
        raise AIServiceError(
            f"{provider_label} could not be reached. Please try again.",
            error_code="network_error",
        ) from exc
    except OSError as exc:
        raise AIServiceError(
            f"{provider_label} could not be reached. Please try again.",
            error_code="network_error",
        ) from exc

    latency_ms = int((time.monotonic() - t0) * 1000)
    if not isinstance(body, (bytes, bytearray)) or len(body) > MAX_PROVIDER_RESPONSE_BYTES:
        raise AIServiceError(f"{provider_label} returned an invalid response.", error_code="malformed_response")

    try:
        result = json.loads(body.decode("utf-8"))
        choice = result["choices"][0]
        content = choice["message"]["content"]
        finish_reason = choice.get("finish_reason")
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AIServiceError(f"{provider_label} returned an invalid response.", error_code="malformed_response") from exc

    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > MAX_PROVIDER_CONTENT_CHARS
        or finish_reason not in (None, "stop", "end_turn")
    ):
        raise AIServiceError(f"{provider_label} returned an incomplete or invalid response.", error_code="malformed_response")

    usage = result.get("usage") if isinstance(result, dict) else None
    total_tokens = int(usage.get("total_tokens", 0) or 0) if isinstance(usage, dict) else 0
    return AIResponse(
        text=content.strip(),
        provider=provider_name,
        model=model.strip(),
        total_tokens=total_tokens,
        latency_ms=latency_ms,
    )
