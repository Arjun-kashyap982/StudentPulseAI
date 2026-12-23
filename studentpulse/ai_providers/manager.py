import time
from urllib.parse import urlsplit

from flask import current_app, g

from ..db import get_db
from .base import (
    AIConfigurationError,
    AIResponse,
    AIServiceError,
    DEFAULT_MAX_OUTPUT_TOKENS,
    valid_secret,
)
from .gemini import DEFAULT_GEMINI_MODEL, call_gemini
from .openai_compat import call_openai_compatible

SUPPORTED_PROVIDER_NAMES = ("gemini", "groq", "openrouter", "ollama", "openai_compatible")
DEFAULT_PROVIDER_ORDER = ("gemini", "groq", "openrouter", "ollama", "openai_compatible")

PROVIDER_SPECS = {
    "gemini": {
        "label": "Google Gemini",
        "key_env": "GEMINI_API_KEY",
        "policy_note": "Uses official google-genai SDK with store=False. Free-tier terms vary by account; verify Google AI Studio policies.",
    },
    "groq": {
        "label": "Groq",
        "key_env": "GROQ_API_KEY",
        "policy_note": "OpenAI-compatible API. Free tier has org-level RPM/RPD/TPM caps; verify current limits in Groq Console.",
    },
    "openrouter": {
        "label": "OpenRouter",
        "key_env": "OPENROUTER_API_KEY",
        "policy_note": "Free (:free) models are rate-limited (50 RPD default, 1,000 RPD after $10 credit). Underlying provider retention policies vary; enable training opt-out in OpenRouter privacy settings.",
    },
    "ollama": {
        "label": "Ollama (Local)",
        "key_env": "OLLAMA_BASE_URL",
        "policy_note": "Runs locally on your machine with zero cloud cost. Not reachable from Vercel serverless without a separate hosted endpoint.",
    },
    "openai_compatible": {
        "label": "OpenAI-compatible",
        "key_env": "AI_API_KEY",
        "policy_note": "Legacy custom OpenAI-compatible Chat Completions endpoint.",
    },
}


def _provider_order():
    raw = str(current_app.config.get("AI_PROVIDER_ORDER", "") or "").strip()
    if not raw:
        return list(DEFAULT_PROVIDER_ORDER)
    order = []
    for token in raw.split(","):
        name = token.strip().lower()
        if name == "legacy":
            name = "openai_compatible"
        if name in SUPPORTED_PROVIDER_NAMES and name not in order:
            order.append(name)
    return order or list(DEFAULT_PROVIDER_ORDER)


def _legacy_label():
    base_url = str(current_app.config.get("AI_BASE_URL", "") or "").strip()
    try:
        host = (urlsplit(base_url).hostname or "").lower()
    except ValueError:
        host = ""
    if "generativelanguage.googleapis.com" in host:
        return "Google Gemini (OpenAI-compatible)"
    if "api.openai.com" in host:
        return "OpenAI"
    if "api.groq.com" in host:
        return "Groq"
    if "openrouter.ai" in host:
        return "OpenRouter"
    return f"OpenAI-compatible ({host})" if host else "OpenAI-compatible"


def _provider_config(name):
    cfg = current_app.config
    timeout = cfg.get("AI_TIMEOUT_SECONDS", 30)
    if name == "gemini":
        configured = valid_secret(cfg.get("GEMINI_API_KEY", ""))
        return {
            "name": "gemini",
            "configured": configured,
            "provider_label": "Google Gemini",
            "model": str(cfg.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL).strip(),
            "timeout": cfg.get("GEMINI_TIMEOUT_SECONDS", timeout),
            "policy_note": PROVIDER_SPECS["gemini"]["policy_note"],
        }
    if name == "groq":
        configured = valid_secret(cfg.get("GROQ_API_KEY", ""))
        return {
            "name": "groq",
            "configured": configured,
            "provider_label": "Groq",
            "model": str(cfg.get("GROQ_MODEL", "llama-3.3-70b-versatile") or "").strip(),
            "base_url": str(cfg.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1") or "").strip(),
            "timeout": timeout,
            "policy_note": PROVIDER_SPECS["groq"]["policy_note"],
        }
    if name == "openrouter":
        model = str(cfg.get("OPENROUTER_MODEL", "") or "").strip()
        configured = valid_secret(cfg.get("OPENROUTER_API_KEY", "")) and bool(model)
        return {
            "name": "openrouter",
            "configured": configured,
            "provider_label": "OpenRouter",
            "model": model,
            "base_url": str(cfg.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1") or "").strip(),
            "timeout": timeout,
            "policy_note": PROVIDER_SPECS["openrouter"]["policy_note"],
        }
    if name == "ollama":
        base_url = str(cfg.get("OLLAMA_BASE_URL", "") or "").strip()
        model = str(cfg.get("OLLAMA_MODEL", "") or "").strip()
        enabled = bool(cfg.get("OLLAMA_ENABLED", False)) or bool(base_url and model)
        # Never expose unconfigured localhost unless explicitly enabled.
        return {
            "name": "ollama",
            "configured": enabled and bool(base_url and model),
            "provider_label": "Ollama (Local)",
            "model": model,
            "base_url": base_url or "http://127.0.0.1:11434/v1",
            "timeout": timeout,
            "policy_note": PROVIDER_SPECS["ollama"]["policy_note"],
        }
    if name == "openai_compatible":
        configured = valid_secret(cfg.get("AI_API_KEY", ""))
        return {
            "name": "openai_compatible",
            "configured": configured,
            "provider_label": _legacy_label(),
            "model": str(cfg.get("AI_MODEL", "") or "").strip(),
            "base_url": str(cfg.get("AI_BASE_URL", "") or "").strip(),
            "timeout": timeout,
            "policy_note": PROVIDER_SPECS["openai_compatible"]["policy_note"],
        }
    return {"name": name, "configured": False, "provider_label": name, "model": "", "timeout": timeout}


def get_provider_statuses():
    """Return safe, non-secret status rows for all supported providers in priority order."""
    statuses = []
    for name in _provider_order():
        info = _provider_config(name)
        statuses.append(
            {
                "name": info["name"],
                "provider_label": info["provider_label"],
                "configured": bool(info["configured"]),
                "model": info["model"] if info["configured"] else "",
                "policy_note": info.get("policy_note", ""),
            }
        )
    return statuses


def active_provider_name():
    for name in _provider_order():
        if _provider_config(name)["configured"]:
            return name
    return None


def has_configured_provider():
    return active_provider_name() is not None


def _invoke_single(name, messages, *, response_schema=None, max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS, urlopen_fn=None):
    info = _provider_config(name)
    if not info["configured"]:
        raise AIConfigurationError(f"{info['provider_label']} is not configured.", error_code="missing_key")
    if name == "gemini":
        return call_gemini(messages, response_schema=response_schema, max_output_tokens=max_output_tokens)
    cfg = current_app.config
    if name == "groq":
        return call_openai_compatible(
            provider_name="groq",
            provider_label="Groq",
            api_key=cfg.get("GROQ_API_KEY", ""),
            base_url=info["base_url"],
            model=info["model"],
            timeout=info["timeout"],
            messages=messages,
            max_output_tokens=max_output_tokens,
            urlopen_fn=urlopen_fn,
        )
    if name == "openrouter":
        extra_headers = {"X-Title": "StudentPulse AI"}
        return call_openai_compatible(
            provider_name="openrouter",
            provider_label="OpenRouter",
            api_key=cfg.get("OPENROUTER_API_KEY", ""),
            base_url=info["base_url"],
            model=info["model"],
            timeout=info["timeout"],
            messages=messages,
            extra_headers=extra_headers,
            max_output_tokens=max_output_tokens,
            urlopen_fn=urlopen_fn,
        )
    if name == "ollama":
        return call_openai_compatible(
            provider_name="ollama",
            provider_label="Ollama (Local)",
            api_key="",
            base_url=info["base_url"],
            model=info["model"],
            timeout=info["timeout"],
            messages=messages,
            require_api_key=False,
            max_output_tokens=max_output_tokens,
            urlopen_fn=urlopen_fn,
        )
    return call_openai_compatible(
        provider_name="openai_compatible",
        provider_label=info["provider_label"],
        api_key=cfg.get("AI_API_KEY", ""),
        base_url=info["base_url"],
        model=info["model"],
        timeout=info["timeout"],
        messages=messages,
        max_output_tokens=max_output_tokens,
        urlopen_fn=urlopen_fn,
    )


def log_ai_usage(provider, model, feature, input_chars, output_chars, total_tokens, status, error_code="", latency_ms=0):
    """Persist privacy-safe AI usage metadata (never stores prompts, replies, or keys)."""
    try:
        user = getattr(g, "user", None)
        user_id = user["id"] if user else None
        db = get_db()
        db.execute(
            "INSERT INTO ai_usage_logs(user_id, provider, model, feature, input_chars, output_chars, "
            "total_tokens, status, error_code, latency_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                str(provider)[:40],
                str(model)[:100],
                str(feature)[:60],
                max(0, int(input_chars)),
                max(0, int(output_chars)),
                max(0, int(total_tokens)),
                str(status)[:20],
                str(error_code)[:40],
                max(0, int(latency_ms)),
            ),
        )
        db.commit()
    except Exception:
        # Telemetry must never break a student's request.
        current_app.logger.debug("Skipped AI usage logging due to database error.")


def is_cross_provider_fallback_enabled():
    """Return True only when cross-provider failover is explicitly enabled."""
    raw = current_app.config.get("AI_ALLOW_CROSS_PROVIDER_FALLBACK", False)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {"1", "true", "yes"}
    return bool(raw)


def complete_with_fallback(
    messages,
    *,
    feature="general",
    response_schema=None,
    max_output_tokens=DEFAULT_MAX_OUTPUT_TOKENS,
    allow_provider_fallback=None,
    urlopen_fn=None,
):
    """Call configured primary provider; only fail over to other providers if explicitly allowed.

    Each provider is tried at most once (`attempts=1`, zero retry loops). When
    `AI_ALLOW_CROSS_PROVIDER_FALLBACK` is disabled (default `0`), a failure on the
    primary provider raises immediately so callers use the local rules-based fallback
    without sending data to any secondary external provider.
    """
    configured_order = [n for n in _provider_order() if _provider_config(n)["configured"]]
    if not configured_order:
        raise AIConfigurationError(
            "No AI provider is configured. Set GEMINI_API_KEY (or GROQ_API_KEY / OPENROUTER_API_KEY / OLLAMA_BASE_URL) on the server.",
            error_code="missing_key",
        )
    if allow_provider_fallback is None:
        allow_provider_fallback = is_cross_provider_fallback_enabled()
    else:
        allow_provider_fallback = bool(allow_provider_fallback)

    input_chars = sum(len(str(m.get("content", ""))) for m in messages if isinstance(m, dict))
    candidates = configured_order if allow_provider_fallback else configured_order[:1]
    last_error = None

    for idx, name in enumerate(candidates):
        t0 = time.monotonic()
        try:
            response = _invoke_single(
                name,
                messages,
                response_schema=response_schema,
                max_output_tokens=max_output_tokens,
                urlopen_fn=urlopen_fn,
            )
            log_ai_usage(
                provider=response.provider,
                model=response.model,
                feature=feature,
                input_chars=input_chars,
                output_chars=len(response.text),
                total_tokens=response.total_tokens,
                status="ok",
                latency_ms=response.latency_ms or int((time.monotonic() - t0) * 1000),
            )
            return response
        except AIServiceError as exc:
            last_error = exc
            info = _provider_config(name)
            log_ai_usage(
                provider=name,
                model=info["model"],
                feature=feature,
                input_chars=input_chars,
                output_chars=0,
                total_tokens=0,
                status="error",
                error_code=exc.error_code or type(exc).__name__,
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
            if idx < len(candidates) - 1:
                current_app.logger.info("AI provider %s failed; trying next configured provider.", name)
                continue
            raise
    raise last_error or AIConfigurationError("No AI provider succeeded.", error_code="missing_key")


def check_provider_health(provider_name):
    """Return a non-destructive configuration & connectivity readiness snapshot (zero paid calls)."""
    info = _provider_config(provider_name)
    if provider_name == "openrouter":
        has_key = valid_secret(current_app.config.get("OPENROUTER_API_KEY", ""))
        if not has_key:
            return {"name": "openrouter", "provider_label": "OpenRouter", "status": "unconfigured", "model": ""}
        if not info["model"]:
            return {"name": "openrouter", "provider_label": "OpenRouter", "status": "missing_model", "model": ""}
        return {"name": "openrouter", "provider_label": "OpenRouter", "status": "configured", "model": info["model"]}
    if not info["configured"]:
        return {"name": provider_name, "provider_label": info["provider_label"], "status": "unconfigured", "model": ""}
    if provider_name == "gemini":
        try:
            import google.genai  # noqa: F401
            return {"name": "gemini", "provider_label": "Google Gemini", "status": "configured", "model": info["model"]}
        except ImportError:
            return {"name": "gemini", "provider_label": "Google Gemini", "status": "sdk_missing", "model": info["model"]}
    return {"name": provider_name, "provider_label": info["provider_label"], "status": "configured", "model": info["model"]}


def get_usage_summary(user_id=None, limit_days=30):
    """Return safe aggregate token/call statistics without any prompt/response text."""
    from datetime import date, timedelta

    since = (date.today() - timedelta(days=max(1, int(limit_days)))).isoformat()
    db = get_db()
    if user_id is not None:
        rows = db.execute(
            "SELECT provider, status, COUNT(*) AS calls, SUM(total_tokens) AS tokens, "
            "AVG(latency_ms) AS avg_latency_ms FROM ai_usage_logs "
            "WHERE user_id=? AND date(created_at)>=? GROUP BY provider, status ORDER BY calls DESC",
            (user_id, since),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT provider, status, COUNT(*) AS calls, SUM(total_tokens) AS tokens, "
            "AVG(latency_ms) AS avg_latency_ms FROM ai_usage_logs "
            "WHERE date(created_at)>=? GROUP BY provider, status ORDER BY calls DESC",
            (since,),
        ).fetchall()
    total_calls = sum(int(r["calls"] or 0) for r in rows)
    total_tokens = sum(int(r["tokens"] or 0) for r in rows)
    ok_calls = sum(int(r["calls"] or 0) for r in rows if r["status"] == "ok")
    return {
        "days": limit_days,
        "total_calls": total_calls,
        "ok_calls": ok_calls,
        "error_calls": total_calls - ok_calls,
        "total_tokens": total_tokens,
        "breakdown": [
            {
                "provider": r["provider"],
                "status": r["status"],
                "calls": int(r["calls"] or 0),
                "tokens": int(r["tokens"] or 0),
                "avg_latency_ms": round(float(r["avg_latency_ms"] or 0)),
            }
            for r in rows
        ],
    }
