"""Phase 4: Official GitHub REST API & optional OAuth portfolio analyzer.

Security guarantees:
- NEVER asks students for GitHub passwords.
- Uses public GitHub REST API (`60 req/hr` unauthenticated) or user-authorized OAuth token (`5,000 req/hr`).
- Encrypts OAuth tokens at rest using Fernet when `cryptography` is available.
"""

import base64
import hashlib
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app

from . import get_cached, set_cached

GITHUB_API_BASE = "https://api.github.com"
USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


class GitHubIntegrationError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def _fernet_key():
    raw_secret = (
        current_app.config.get("GITHUB_TOKEN_ENCRYPTION_KEY", "")
        or current_app.config.get("SECRET_KEY", "")
    )
    digest = hashlib.sha256(str(raw_secret).encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_token(token):
    if not token:
        return ""
    try:
        from cryptography.fernet import Fernet
        return "fernet:" + Fernet(_fernet_key()).encrypt(token.encode("utf-8")).decode("ascii")
    except Exception:
        # Refuse to persist plaintext tokens if encryption is unavailable.
        raise GitHubIntegrationError("Token encryption is unavailable on the server.", status_code=500)


def _safe_http_url(url, fallback=""):
    """Allow only absolute http/https URLs from external API payloads."""
    from urllib.parse import urlparse

    text = str(url or "").strip()
    if not text:
        return fallback
    parsed = urlparse(text)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return text
    return fallback


def decrypt_token(stored):
    if not stored or not isinstance(stored, str):
        return ""
    if not stored.startswith("fernet:"):
        current_app.logger.warning("Ignoring non-Fernet GitHub token record.")
        return ""
    try:
        from cryptography.fernet import Fernet
        return Fernet(_fernet_key()).decrypt(stored[7:].encode("ascii")).decode("utf-8")
    except Exception:
        current_app.logger.warning("Failed to decrypt stored GitHub OAuth token (key rotated or corrupted).")
        return ""


def _github_get(path, token="", timeout=12, urlopen_fn=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "StudentPulseAI/2.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(f"{GITHUB_API_BASE}{path}", headers=headers, method="GET")
    opener = urlopen_fn or urlopen
    try:
        with opener(req, timeout=timeout) as resp:
            return json.loads(resp.read(500_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 404:
            raise GitHubIntegrationError("GitHub username or repository was not found.", status_code=404) from exc
        if exc.code == 403:
            raise GitHubIntegrationError("GitHub API rate limit reached. Try again later or connect via GitHub OAuth.", status_code=503) from exc
        if exc.code == 401:
            raise GitHubIntegrationError("GitHub authorization expired. Please reconnect your account.", status_code=401) from exc
        raise GitHubIntegrationError("GitHub API returned an error. Please try again later.", status_code=502) from exc
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise GitHubIntegrationError("Could not reach GitHub API right now.", status_code=503) from exc


def score_readme_quality(readme_text, repo_meta):
    """Evaluate repository documentation quality with transparent deterministic checks."""
    text = readme_text or ""
    lower = text.casefold()
    checks = [
        ("Repository description", bool((repo_meta.get("description") or "").strip())),
        ("README present (>100 chars)", len(text.strip()) >= 100),
        ("Setup / install instructions", any(k in lower for k in ("install", "setup", "getting started", "pip ", "npm "))),
        ("Usage / run instructions", any(k in lower for k in ("usage", "how to run", "example", "python ", "flask "))),
        ("License or topics", bool(repo_meta.get("license") or repo_meta.get("topics"))),
    ]
    passed = sum(1 for _lbl, ok in checks if ok)
    return {
        "score": round(passed / len(checks) * 100),
        "passed": passed,
        "total": len(checks),
        "checks": [{"label": lbl, "passed": ok} for lbl, ok in checks],
    }


def analyze_github_profile(username, token="", *, use_cache=True, urlopen_fn=None):
    """Fetch and analyze a GitHub profile's public repositories (no passwords ever collected)."""
    clean_username = (username or "").strip().lstrip("@")
    if not USERNAME_RE.fullmatch(clean_username):
        raise GitHubIntegrationError("Enter a valid GitHub username (letters, numbers, hyphens).", status_code=400)

    cache_key = f"github:public:{clean_username.casefold()}"
    if use_cache and not token:
        cached = get_cached(cache_key)
        if cached:
            return {**cached, "cached": True}

    profile_raw = _github_get(f"/users/{clean_username}", token=token, urlopen_fn=urlopen_fn)
    repos_raw = _github_get(
        f"/users/{clean_username}/repos?sort=updated&per_page=15&type=owner",
        token=token,
        urlopen_fn=urlopen_fn,
    )
    if not isinstance(repos_raw, list):
        repos_raw = []

    language_counts = {}
    total_stars = 0
    total_forks = 0
    analyzed_repos = []

    # Check README quality on top 3 most recently updated non-fork repos to respect rate limits.
    readme_checked = 0
    for repo in repos_raw:
        if not isinstance(repo, dict):
            continue
        lang = repo.get("language") or ""
        if lang:
            language_counts[lang] = language_counts.get(lang, 0) + 1
        stars = int(repo.get("stargazers_count") or 0)
        forks = int(repo.get("forks_count") or 0)
        total_stars += stars
        total_forks += forks

        readme_score = None
        if not repo.get("fork") and readme_checked < 3 and repo.get("name"):
            readme_checked += 1
            try:
                readme_meta = _github_get(
                    f"/repos/{clean_username}/{repo['name']}/readme",
                    token=token,
                    urlopen_fn=urlopen_fn,
                )
                encoded = readme_meta.get("content", "") if isinstance(readme_meta, dict) else ""
                decoded = base64.b64decode(encoded).decode("utf-8", errors="ignore") if encoded else ""
                readme_score = score_readme_quality(decoded, repo)
            except GitHubIntegrationError:
                readme_score = score_readme_quality("", repo)

        analyzed_repos.append(
            {
                "name": repo.get("name", ""),
                "description": (repo.get("description") or "")[:200],
                "url": _safe_http_url(repo.get("html_url", "")),
                "language": lang,
                "stars": stars,
                "forks": forks,
                "topics": (repo.get("topics") or [])[:6],
                "is_fork": bool(repo.get("fork")),
                "updated_at": (repo.get("updated_at") or "")[:10],
                "has_license": bool(repo.get("license")),
                "readme_quality": readme_score,
            }
        )

    languages = [
        {"language": lang, "count": count}
        for lang, count in sorted(language_counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    non_fork_count = sum(1 for r in analyzed_repos if not r["is_fork"])
    recs = []
    if non_fork_count < 3:
        recs.append("Publish at least 3 original non-fork repositories connected to your target career role.")
    if any(r["readme_quality"] and r["readme_quality"]["score"] < 60 for r in analyzed_repos):
        recs.append("Improve README quality on your top repositories with setup steps, usage examples, and a clear description.")
    if not any(r["topics"] for r in analyzed_repos):
        recs.append("Add GitHub topic tags so recruiters and mentors can discover your tech stack quickly.")
    if not any(r["description"] for r in analyzed_repos):
        recs.append("Add one-line descriptions to your active repositories.")
    if not recs:
        recs.append("Your public GitHub portfolio looks well-structured — consider pinning your strongest project.")

    payload = {
        "profile": {
            "login": profile_raw.get("login", clean_username),
            "name": profile_raw.get("name") or clean_username,
            "avatar_url": _safe_http_url(profile_raw.get("avatar_url", "")),
            "html_url": _safe_http_url(profile_raw.get("html_url", ""), f"https://github.com/{clean_username}"),
            "bio": (profile_raw.get("bio") or "")[:240],
            "public_repos": int(profile_raw.get("public_repos") or 0),
            "followers": int(profile_raw.get("followers") or 0),
        },
        "repos": analyzed_repos,
        "summary": {
            "analyzed_count": len(analyzed_repos),
            "original_repos": non_fork_count,
            "total_stars": total_stars,
            "total_forks": total_forks,
            "languages": languages[:8],
            "recommendations": recs,
            "source_label": "Official GitHub REST API (public data)" if not token else "Official GitHub REST API (OAuth authorized)",
        },
        "cached": False,
    }
    if use_cache and not token:
        set_cached(cache_key, payload, source="github", ttl_seconds=1800)
    return payload
