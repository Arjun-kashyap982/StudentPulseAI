"""Phase 6: Legitimate public Job & Internship Discovery APIs.

Supported sources (strictly respecting terms, attribution, and caching):
- Remotive public API (remote jobs, 24h delay, cached >=30m to stay well below 2 req/min, mandatory attribution link)
- Arbeitnow public API (EU/UK job board, no key required, fair use + attribution link)
- Optional Adzuna API (`ADZUNA_APP_ID` + `ADZUNA_APP_KEY`, India/global, attribution link)

Never fabricates job listings, salary data, or company partnerships.
"""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from flask import current_app

from . import get_cached, set_cached


def _safe_http_url(value):
    """Return URL only if it uses an explicit http or https scheme with a valid host."""
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return text
    return ""


def _score_skill_match(title, description, student_skills):
    text = f"{title or ''} {description or ''}".casefold()
    matched = []
    for sk in student_skills:
        if sk and re.search(rf"(?<!\w){re.escape(sk.casefold())}(?!\w)", text):
            matched.append(sk)
    return matched


def _fetch_json(url, timeout=10, urlopen_fn=None):
    req = Request(url, headers={"User-Agent": "StudentPulseAI/2.0 (student career tool)"}, method="GET")
    opener = urlopen_fn or urlopen
    with opener(req, timeout=timeout) as resp:
        return json.loads(resp.read(600_000).decode("utf-8"))


def fetch_remotive_jobs(query="", limit=15, *, use_cache=True, urlopen_fn=None):
    cache_key = f"jobs:remotive:{(query or '').strip().casefold()[:50]}"
    if use_cache:
        cached = get_cached(cache_key)
        if cached is not None:
            return cached
    qs = urlencode({"search": query.strip()[:80]}) if query.strip() else ""
    url = f"https://remotive.com/api/remote-jobs?{qs}" if qs else "https://remotive.com/api/remote-jobs"
    data = _fetch_json(url, urlopen_fn=urlopen_fn)
    out = []
    for item in (data.get("jobs") or [])[:limit]:
        safe_url = _safe_http_url(item.get("url")) if isinstance(item, dict) else ""
        if not isinstance(item, dict) or not item.get("title") or not safe_url:
            continue
        out.append(
            {
                "external_id": f"remotive:{item.get('id', '')}",
                "source": "Remotive",
                "attribution_url": "https://remotive.com",
                "title": str(item.get("title", ""))[:140],
                "company": str(item.get("company_name", ""))[:120],
                "location": str(item.get("candidate_required_location", "Remote"))[:100],
                "remote": True,
                "apply_url": safe_url,
                "published_at": str(item.get("publication_date", ""))[:10],
                "description_excerpt": re.sub(r"<[^>]+>", " ", str(item.get("description", "")))[:260].strip(),
            }
        )
    if use_cache and out:
        # Remotive asks for polite polling; cache 30 minutes.
        set_cached(cache_key, out, source="remotive", ttl_seconds=1800)
    return out


def fetch_arbeitnow_jobs(query="", limit=15, *, use_cache=True, urlopen_fn=None):
    cache_key = "jobs:arbeitnow:latest"
    raw_list = get_cached(cache_key) if use_cache else None
    if raw_list is None:
        data = _fetch_json("https://www.arbeitnow.com/api/job-board-api", urlopen_fn=urlopen_fn)
        raw_list = []
        for item in (data.get("data") or [])[:50]:
            safe_url = _safe_http_url(item.get("url")) if isinstance(item, dict) else ""
            if not isinstance(item, dict) or not item.get("title") or not safe_url:
                continue
            raw_list.append(
                {
                    "external_id": f"arbeitnow:{item.get('slug', '')}",
                    "source": "Arbeitnow",
                    "attribution_url": "https://www.arbeitnow.com",
                    "title": str(item.get("title", ""))[:140],
                    "company": str(item.get("company_name", ""))[:120],
                    "location": str(item.get("location", ""))[:100],
                    "remote": bool(item.get("remote")),
                    "apply_url": safe_url,
                    "published_at": "",
                    "description_excerpt": re.sub(r"<[^>]+>", " ", str(item.get("description", "")))[:260].strip(),
                }
            )
        if use_cache and raw_list:
            set_cached(cache_key, raw_list, source="arbeitnow", ttl_seconds=1800)
    q = (query or "").strip().casefold()
    filtered = [
        item for item in raw_list
        if not q or q in item["title"].casefold() or q in item["description_excerpt"].casefold() or q in item["company"].casefold()
    ]
    return filtered[:limit]


def fetch_adzuna_jobs(query="", location="", limit=12, *, use_cache=True, urlopen_fn=None):
    app_id = str(current_app.config.get("ADZUNA_APP_ID", "") or "").strip()
    app_key = str(current_app.config.get("ADZUNA_APP_KEY", "") or "").strip()
    country = str(current_app.config.get("ADZUNA_COUNTRY", "in") or "in").strip().lower()
    if not app_id or not app_key or not re.fullmatch(r"[a-z]{2}", country):
        return []
    cache_key = f"jobs:adzuna:{country}:{(query or '').casefold()[:30]}:{(location or '').casefold()[:20]}"
    if use_cache:
        cached = get_cached(cache_key)
        if cached is not None:
            return cached
    params = {"app_id": app_id, "app_key": app_key, "results_per_page": max(1, min(limit, 20))}
    if query.strip():
        params["what"] = query.strip()[:80]
    if location.strip():
        params["where"] = location.strip()[:60]
    data = _fetch_json(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1?{urlencode(params)}", urlopen_fn=urlopen_fn)
    out = []
    for item in (data.get("results") or [])[:limit]:
        safe_url = _safe_http_url(item.get("redirect_url")) if isinstance(item, dict) else ""
        if not isinstance(item, dict) or not item.get("title") or not safe_url:
            continue
        company = (item.get("company") or {}).get("display_name", "")
        loc = (item.get("location") or {}).get("display_name", "")
        out.append(
            {
                "external_id": f"adzuna:{item.get('id', '')}",
                "source": "Adzuna",
                "attribution_url": "https://www.adzuna.com",
                "title": str(item.get("title", ""))[:140],
                "company": str(company)[:120],
                "location": str(loc)[:100],
                "remote": "remote" in str(loc).casefold() or "remote" in str(item.get("title", "")).casefold(),
                "apply_url": safe_url,
                "published_at": str(item.get("created", ""))[:10],
                "description_excerpt": str(item.get("description", ""))[:260].strip(),
            }
        )
    if use_cache and out:
        set_cached(cache_key, out, source="adzuna", ttl_seconds=1800)
    return out


def discover_opportunities(query="", location="", remote_only=False, student_skills=None, *, urlopen_fn=None):
    """Aggregate real listings across permitted public APIs with honest error reporting."""
    skills = list(student_skills or [])
    items = []
    errors = []
    sources_used = []

    for label, fn in (
        ("Remotive", lambda: fetch_remotive_jobs(query, urlopen_fn=urlopen_fn)),
        ("Arbeitnow", lambda: fetch_arbeitnow_jobs(query, urlopen_fn=urlopen_fn)),
        ("Adzuna", lambda: fetch_adzuna_jobs(query, location, urlopen_fn=urlopen_fn)),
    ):
        try:
            batch = fn()
            if batch:
                sources_used.append(label)
                items.extend(batch)
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError):
            errors.append(f"{label} could not be reached right now.")

    loc_q = (location or "").strip().casefold()
    results = []
    for item in items:
        if remote_only and not item["remote"]:
            continue
        if loc_q and loc_q not in item["location"].casefold():
            continue
        matched = _score_skill_match(item["title"], item["description_excerpt"], skills)
        results.append({**item, "matched_skills": matched, "match_count": len(matched)})

    results.sort(key=lambda r: (-r["match_count"], r["title"].casefold()))
    return {
        "jobs": results[:30],
        "sources_used": sources_used,
        "errors": errors,
        "adzuna_configured": bool(
            current_app.config.get("ADZUNA_APP_ID") and current_app.config.get("ADZUNA_APP_KEY")
        ),
    }
