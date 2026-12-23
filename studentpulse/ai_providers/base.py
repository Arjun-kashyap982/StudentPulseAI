from dataclasses import dataclass


class AIServiceError(Exception):
    status_code = 502

    def __init__(self, message, retry_after=None, error_code=None):
        super().__init__(message)
        self.retry_after = retry_after
        self.error_code = error_code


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
MAX_PROMPT_CHARS = 16_000
DEFAULT_MAX_OUTPUT_TOKENS = 1800
MAX_OUTPUT_TOKENS_LIMIT = 4096


@dataclass(frozen=True)
class AIResponse:
    text: str
    provider: str
    model: str
    total_tokens: int = 0
    latency_ms: int = 0


def valid_secret(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and not any(char in value for char in "\r\n")
    )


def sanitize_prompt_text(text, max_length=MAX_PROMPT_CHARS):
    """Strip unsafe control characters and enforce maximum prompt length."""
    if not isinstance(text, str):
        return ""
    cleaned = "".join(
        ch for ch in text if ord(ch) >= 32 or ch in "\t\r\n"
    ).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned


def parse_retry_after(headers):
    if not headers:
        return None
    raw = None
    try:
        raw = headers.get("Retry-After") or headers.get("retry-after")
    except AttributeError:
        raw = None
    if isinstance(raw, str) and raw.strip().isdigit():
        return min(int(raw.strip()), 3600)
    return None
