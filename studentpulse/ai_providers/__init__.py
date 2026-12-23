"""Provider-independent AI architecture for StudentPulse AI 2.0.

Supports ordered primary/fallback execution across:
- Google Gemini API (official `google-genai` Interactions API)
- Groq API (OpenAI-compatible endpoint)
- OpenRouter API (OpenAI-compatible endpoint; privacy/data-policy notes surfaced)
- Ollama (local self-hosted OpenAI-compatible endpoint)
- Legacy custom OpenAI-compatible endpoint (`AI_API_KEY` / `AI_BASE_URL` / `AI_MODEL`)
"""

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
    MAX_PROVIDER_RESPONSE_BYTES,
    sanitize_prompt_text,
    valid_secret,
)
from .manager import (
    active_provider_name,
    check_provider_health,
    complete_with_fallback,
    get_provider_statuses,
    get_usage_summary,
    has_configured_provider,
    is_cross_provider_fallback_enabled,
    log_ai_usage,
)

__all__ = [
    "AIConfigurationError",
    "AIProviderRateLimitError",
    "AIProviderTimeoutError",
    "AIProviderUnavailableError",
    "AIResponse",
    "AIServiceError",
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "MAX_OUTPUT_TOKENS_LIMIT",
    "MAX_PROMPT_CHARS",
    "MAX_PROVIDER_CONTENT_CHARS",
    "MAX_PROVIDER_RESPONSE_BYTES",
    "active_provider_name",
    "check_provider_health",
    "complete_with_fallback",
    "get_provider_statuses",
    "get_usage_summary",
    "has_configured_provider",
    "is_cross_provider_fallback_enabled",
    "log_ai_usage",
    "sanitize_prompt_text",
    "valid_secret",
]
