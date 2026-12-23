"""Phase 5: Smart Learning — curated free courses + quota-safe cached YouTube Data API v3 discovery.

Clearly distinguishes external recommendations from student-marked completed resources.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app

from . import get_cached, set_cached

# Stable, official, free educational resources (zero scraped or invented links).
CURATED_RESOURCES = [
    {"key": "py-official", "title": "The Python Tutorial", "provider": "Python Software Foundation", "url": "https://docs.python.org/3/tutorial/", "skill": "Python", "type": "docs", "level": "Beginner"},
    {"key": "py-flask", "title": "Flask Official Tutorial", "provider": "Pallets Projects", "url": "https://flask.palletsprojects.com/en/stable/tutorial/", "skill": "API Development", "type": "docs", "level": "Intermediate"},
    {"key": "cs50p", "title": "CS50's Introduction to Programming with Python", "provider": "Harvard OCW (Free)", "url": "https://cs50.harvard.edu/python/", "skill": "Python", "type": "course", "level": "Beginner"},
    {"key": "sqlbolt", "title": "SQLBolt Interactive Lessons", "provider": "SQLBolt (Free)", "url": "https://sqlbolt.com/", "skill": "SQL", "type": "course", "level": "Beginner"},
    {"key": "pg-tutorial", "title": "PostgreSQL Official Tutorial", "provider": "PostgreSQL Global Development Group", "url": "https://www.postgresql.org/docs/current/tutorial.html", "skill": "SQL", "type": "docs", "level": "Intermediate"},
    {"key": "mdn-web", "title": "MDN Learn Web Development", "provider": "MDN Web Docs (Free)", "url": "https://developer.mozilla.org/en-US/docs/Learn", "skill": "HTML/CSS", "type": "docs", "level": "Beginner"},
    {"key": "js-info", "title": "The Modern JavaScript Tutorial", "provider": "javascript.info (Free)", "url": "https://javascript.info/", "skill": "JavaScript", "type": "docs", "level": "Intermediate"},
    {"key": "pro-git", "title": "Pro Git Book (Free Online)", "provider": "git-scm.com", "url": "https://git-scm.com/book/en/v2", "skill": "Git", "type": "docs", "level": "Beginner"},
    {"key": "cp-algo", "title": "CP-Algorithms Reference", "provider": "cp-algorithms.com", "url": "https://cp-algorithms.com/", "skill": "Data Structures", "type": "docs", "level": "Intermediate"},
    {"key": "fcc-data", "title": "Data Analysis with Python", "provider": "freeCodeCamp (Free)", "url": "https://www.freecodecamp.org/learn/data-analysis-with-python/", "skill": "Data Cleaning", "type": "course", "level": "Beginner"},
    {"key": "kaggle-ml", "title": "Intro to Machine Learning", "provider": "Kaggle Learn (Free)", "url": "https://www.kaggle.com/learn/intro-to-machine-learning", "skill": "Machine Learning", "type": "course", "level": "Beginner"},
    {"key": "kaggle-viz", "title": "Data Visualization", "provider": "Kaggle Learn (Free)", "url": "https://www.kaggle.com/learn/data-visualization", "skill": "Data Visualization", "type": "course", "level": "Beginner"},
    {"key": "stat-openintro", "title": "OpenIntro Statistics (Free PDF)", "provider": "OpenIntro", "url": "https://www.openintro.org/book/os/", "skill": "Statistics", "type": "course", "level": "Intermediate"},
    {"key": "py-unittest", "title": "Python unittest Documentation", "provider": "Python Software Foundation", "url": "https://docs.python.org/3/library/unittest.html", "skill": "Testing", "type": "docs", "level": "Intermediate"},
    {"key": "realpy-oop", "title": "Python OOP Reference", "provider": "Python Docs — Classes", "url": "https://docs.python.org/3/tutorial/classes.html", "skill": "Object-Oriented Programming", "type": "docs", "level": "Intermediate"},
    {"key": "excel-ms", "title": "Excel Video Training", "provider": "Microsoft Support (Free)", "url": "https://support.microsoft.com/en-us/excel", "skill": "Excel", "type": "course", "level": "Beginner"},
]


def recommend_curated_resources(analysis_skills):
    """Order curated resources with the student's missing/developing role skills first."""
    gap_map = {s["name"].casefold(): s["status"] for s in analysis_skills if s["status"] != "Strong"}
    role_names = {s["name"].casefold() for s in analysis_skills}
    results = []
    for item in CURATED_RESOURCES:
        key = item["skill"].casefold()
        priority = 0 if key in gap_map and gap_map[key] == "Missing" else (1 if key in gap_map else (2 if key in role_names else 3))
        results.append(
            {
                **item,
                "matches_gap": key in gap_map,
                "gap_status": gap_map.get(key, "Optional"),
                "_priority": priority,
            }
        )
    results.sort(key=lambda r: (r["_priority"], r["level"], r["title"]))
    for r in results:
        r.pop("_priority", None)
    return results


def search_youtube_learning(query, max_results=6, *, use_cache=True, urlopen_fn=None):
    """Search YouTube Data API v3 with 24h DB caching to preserve the 100 search.list/day free quota."""
    api_key = str(current_app.config.get("YOUTUBE_API_KEY", "") or "").strip()
    if not api_key:
        return {
            "configured": False,
            "items": [],
            "note": "YouTube Data API v3 is not configured on the server. Curated official free resources remain available.",
        }
    clean_query = (query or "").strip()[:100]
    if not clean_query:
        return {"configured": True, "items": [], "note": "Enter a skill or topic to search."}

    cache_key = f"yt:search:{clean_query.casefold()}:{int(max_results)}"
    if use_cache:
        cached = get_cached(cache_key)
        if cached:
            return {**cached, "cached": True}

    params = urlencode(
        {
            "part": "snippet",
            "type": "video",
            "maxResults": max(1, min(int(max_results), 8)),
            "q": f"{clean_query} tutorial",
            "safeSearch": "strict",
            "key": api_key,
        }
    )
    req = Request(f"https://www.googleapis.com/youtube/v3/search?{params}", method="GET")
    opener = urlopen_fn or urlopen
    try:
        with opener(req, timeout=12) as resp:
            data = json.loads(resp.read(300_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 403:
            return {"configured": True, "items": [], "error": "YouTube API daily quota reached or key restricted. Try again tomorrow."}
        return {"configured": True, "items": [], "error": "YouTube search failed right now. Please try again shortly."}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {"configured": True, "items": [], "error": "Could not reach YouTube Data API right now."}

    items = []
    for entry in (data.get("items") or []):
        vid = (entry.get("id") or {}).get("videoId")
        snippet = entry.get("snippet") or {}
        if not vid:
            continue
        items.append(
            {
                "key": f"yt-{vid}",
                "title": (snippet.get("title") or "Untitled video")[:140],
                "provider": (snippet.get("channelTitle") or "YouTube")[:80],
                "url": f"https://www.youtube.com/watch?v={vid}",
                "skill": clean_query,
                "type": "video",
                "published_at": (snippet.get("publishedAt") or "")[:10],
            }
        )
    payload = {
        "configured": True,
        "items": items,
        "note": "Results from YouTube Data API v3 (cached 24h to conserve daily quota). Attribution: YouTube.",
        "cached": False,
    }
    if use_cache and items:
        set_cached(cache_key, payload, source="youtube", ttl_seconds=86400)
    return payload
