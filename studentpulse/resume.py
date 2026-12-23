"""Phase 3: Resume Builder, honest ATS-style checklist analyzer, JD matcher, and coding practice."""

import re

from .db import ROLE_SKILLS, get_db

ACTION_VERBS = (
    "built", "developed", "implemented", "designed", "created", "automated",
    "optimized", "reduced", "improved", "deployed", "tested", "architected",
    "led", "collaborated", "migrated", "integrated", "analyzed", "launched",
)

CODING_PRACTICE_TRACKS = {
    "Python": [
        {"topic": "Lists, dicts, sets & comprehensions", "difficulty": "Beginner", "resource": "https://docs.python.org/3/tutorial/datastructures.html"},
        {"topic": "Generators, iterators & context managers", "difficulty": "Intermediate", "resource": "https://docs.python.org/3/howto/functional.html"},
        {"topic": "Unit testing with unittest / pytest", "difficulty": "Intermediate", "resource": "https://docs.python.org/3/library/unittest.html"},
    ],
    "Data Structures": [
        {"topic": "Arrays, strings, stacks & queues", "difficulty": "Beginner", "resource": "https://cp-algorithms.com/"},
        {"topic": "Hash maps, sliding window & two pointers", "difficulty": "Intermediate", "resource": "https://neetcode.io/roadmap"},
        {"topic": "Trees, graphs, heaps & dynamic programming", "difficulty": "Advanced", "resource": "https://neetcode.io/roadmap"},
    ],
    "SQL": [
        {"topic": "SELECT, WHERE, GROUP BY & JOINs", "difficulty": "Beginner", "resource": "https://sqlbolt.com/"},
        {"topic": "Subqueries, CTEs & window functions", "difficulty": "Intermediate", "resource": "https://www.postgresql.org/docs/current/tutorial-window.html"},
        {"topic": "Indexing, EXPLAIN plans & normalization", "difficulty": "Advanced", "resource": "https://use-the-index-luke.com/"},
    ],
    "API Development": [
        {"topic": "HTTP methods, status codes & REST design", "difficulty": "Beginner", "resource": "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status"},
        {"topic": "Input validation, auth & error handling", "difficulty": "Intermediate", "resource": "https://flask.palletsprojects.com/"},
    ],
    "JavaScript": [
        {"topic": "ES6+, async/await & DOM events", "difficulty": "Beginner", "resource": "https://javascript.info/"},
        {"topic": "Fetch API, state & accessibility", "difficulty": "Intermediate", "resource": "https://developer.mozilla.org/en-US/docs/Learn"},
    ],
    "Machine Learning": [
        {"topic": "Train/test split, metrics & baseline models", "difficulty": "Beginner", "resource": "https://scikit-learn.org/stable/getting_started.html"},
        {"topic": "Feature engineering & cross-validation", "difficulty": "Intermediate", "resource": "https://www.kaggle.com/learn"},
    ],
}

COMMON_TECH_TERMS = (
    "python", "java", "javascript", "typescript", "sql", "postgresql", "mysql", "sqlite",
    "mongodb", "redis", "flask", "django", "fastapi", "node.js", "react", "html", "css",
    "git", "github", "docker", "linux", "rest", "api", "testing", "pytest", "unittest",
    "ci/cd", "aws", "azure", "gcp", "data structures", "algorithms", "oop",
    "machine learning", "statistics", "pandas", "numpy", "excel", "power bi", "tableau",
)


def _extract_tokens(text):
    lower = (text or "").casefold()
    found = set()
    for term in COMMON_TECH_TERMS:
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", lower):
            found.add(term)
    return found


def build_resume_prefill(user_id):
    """Build a non-destructive starter draft from the student's saved records."""
    db = get_db()
    user = db.execute("SELECT name, email FROM users WHERE id=?", (user_id,)).fetchone()
    profile = db.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    skills = [r["name"] for r in db.execute("SELECT name FROM skills WHERE user_id=? ORDER BY level DESC, name", (user_id,)).fetchall()]
    projects = db.execute("SELECT name, description, technologies, status FROM projects WHERE user_id=? ORDER BY id DESC LIMIT 6", (user_id,)).fetchall()
    certs = db.execute("SELECT name, issuer, issue_date FROM certifications WHERE user_id=? ORDER BY id DESC LIMIT 6", (user_id,)).fetchall()

    edu_parts = []
    if profile:
        if profile["degree"]:
            edu_parts.append(profile["degree"])
        if profile["college"]:
            edu_parts.append(profile["college"])
        if profile["year_semester"]:
            edu_parts.append(profile["year_semester"])
        if profile["target_graduation"]:
            edu_parts.append(f"Expected {profile['target_graduation']}")

    proj_lines = [
        f"{p['name']} ({p['status']}) — {p['technologies'] or 'Tools not listed'}\n{p['description'] or ''}".strip()
        for p in projects
    ]
    cert_lines = [
        f"{c['name']}" + (f" — {c['issuer']}" if c["issuer"] else "") + (f" ({c['issue_date']})" if c["issue_date"] else "")
        for c in certs
    ]
    links = "\n".join(x for x in (profile["github_url"] if profile else "", profile["linkedin_url"] if profile else "") if x)

    return {
        "title": f"{(profile['career_goal'] if profile else '') or 'Software'} Resume",
        "target_role": (profile["career_goal"] if profile else "") or "",
        "summary": (profile["professional_summary"] if profile else "") or "",
        "education_text": " | ".join(edu_parts),
        "skills_text": ", ".join(skills),
        "experience_text": (profile["experience"] if profile else "") or "",
        "projects_text": "\n\n".join(proj_lines),
        "certifications_text": "\n".join(cert_lines),
        "links_text": links,
        "display_name": user["name"] if user else "",
        "display_email": user["email"] if user else "",
    }


def analyze_resume_ats_style(resume_dict):
    """Deterministic ATS-style quality checklist. Explicitly NOT an employer ATS score."""
    summary = (resume_dict.get("summary") or "").strip()
    edu = (resume_dict.get("education_text") or "").strip()
    skills = (resume_dict.get("skills_text") or "").strip()
    exp = (resume_dict.get("experience_text") or "").strip()
    projects = (resume_dict.get("projects_text") or "").strip()
    certs = (resume_dict.get("certifications_text") or "").strip()
    links = (resume_dict.get("links_text") or "").strip()
    target_role = (resume_dict.get("target_role") or "").strip()

    full_text = "\n".join([summary, edu, skills, exp, projects, certs]).strip()
    word_count = len(full_text.split())
    lower_full = full_text.casefold()

    checks = []
    score = 0

    def add_check(label, passed, points, hint):
        nonlocal score
        if passed:
            score += points
        checks.append({"label": label, "passed": bool(passed), "points": points, "hint": hint})

    add_check("Clear summary / objective", len(summary) >= 40, 10, "Write 2–3 concise lines highlighting your target role and strengths.")
    add_check("Education section included", bool(edu), 10, "Include degree, institution, and expected graduation.")
    skill_items = [s.strip() for s in re.split(r"[,;\n]+", skills) if s.strip()]
    add_check("Focused skills list (5+ items)", len(skill_items) >= 5, 15, "List at least 5 real skills you can defend in an interview.")
    add_check("Projects or experience evidence", len(projects) >= 40 or len(exp) >= 40, 20, "Add concrete project outcomes or experience bullets.")
    action_hits = [v for v in ACTION_VERBS if re.search(rf"\b{v}\b", lower_full)]
    add_check("Action verbs used (3+)", len(action_hits) >= 3, 10, "Start bullets with strong verbs like Built, Implemented, Optimized, Tested.")
    has_metrics = bool(re.search(r"\b\d+\s*(%|x|\+|ms|s|users|tests|apis|endpoints|queries|records|hours|days|projects)\b", lower_full))
    add_check("Measurable impact / numbers", has_metrics, 10, "Quantify scope where honest (e.g. '12 tests', '30% faster', '5 endpoints').")
    add_check("Portfolio / profile links", bool(re.search(r"https?://", links)), 5, "Add your GitHub or LinkedIn URL.")
    add_check("Appropriate length (120–700 words)", 120 <= word_count <= 700, 10, f"Current word count is {word_count}; aim for 1–2 concise pages.")

    role_reqs = [name for name, _t, _w in ROLE_SKILLS.get(target_role, [])]
    if role_reqs:
        matched_role = [name for name in role_reqs if name.casefold() in lower_full]
        missing_role = [name for name in role_reqs if name.casefold() not in lower_full]
        ratio = len(matched_role) / len(role_reqs)
        role_pts = round(ratio * 10)
        score += role_pts
        checks.append(
            {
                "label": f"Target role keywords ({len(matched_role)}/{len(role_reqs)} for {target_role})",
                "passed": ratio >= 0.6,
                "points": 10,
                "hint": ("Missing: " + ", ".join(missing_role)) if missing_role else "All core role keywords appear in your draft.",
            }
        )
    else:
        matched_role, missing_role = [], []
        score += 5
        checks.append(
            {
                "label": "Target role selected",
                "passed": False,
                "points": 10,
                "hint": "Select a target role to check role-specific keyword coverage.",
            }
        )

    return {
        "estimate_score": min(100, score),
        "word_count": word_count,
        "action_verbs_found": action_hits[:8],
        "matched_role_skills": matched_role,
        "missing_role_skills": missing_role,
        "checks": checks,
        "disclaimer": "Automated ATS-style heuristic estimate based on formatting, action verbs, and keyword coverage — NOT an actual employer ATS result.",
    }


def match_job_description(resume_text, jd_text, saved_skills=None):
    """Compare a pasted job description against resume text and saved skills deterministically."""
    jd_clean = (jd_text or "").strip()[:8000]
    if not jd_clean:
        return None
    jd_terms = _extract_tokens(jd_clean)
    candidate_text = f"{resume_text or ''} {' '.join(saved_skills or [])}"
    candidate_terms = _extract_tokens(candidate_text)

    if not jd_terms:
        return {
            "match_percent": None,
            "matched_keywords": [],
            "missing_keywords": [],
            "note": "No standard technical keywords were detected in the pasted job description. Review requirements manually.",
            "disclaimer": "Keyword-overlap estimate only — not an employer ATS decision or hiring prediction.",
        }

    matched = sorted(jd_terms & candidate_terms)
    missing = sorted(jd_terms - candidate_terms)
    match_pct = round(len(matched) / len(jd_terms) * 100)
    return {
        "match_percent": match_pct,
        "matched_keywords": matched,
        "missing_keywords": missing,
        "note": f"Matched {len(matched)} of {len(jd_terms)} detected technical keyword(s) from the job description.",
        "disclaimer": "Keyword-overlap estimate only — not an employer ATS decision or hiring prediction.",
    }


def coding_practice_recommendations(role, analysis_skills):
    """Map the student's actual skill gaps to curated official practice topics."""
    gap_names = [s["name"] for s in analysis_skills if s["status"] != "Strong"]
    ordered_skills = gap_names + [s["name"] for s in analysis_skills if s["status"] == "Strong"]
    if not ordered_skills:
        ordered_skills = ["Python", "Data Structures", "SQL"]

    recs = []
    seen = set()
    for skill in ordered_skills:
        if skill in CODING_PRACTICE_TRACKS and skill not in seen:
            seen.add(skill)
            recs.append(
                {
                    "skill": skill,
                    "is_gap": skill in gap_names,
                    "items": CODING_PRACTICE_TRACKS[skill],
                }
            )
    if not recs:
        for skill in ("Data Structures", "Python", "SQL"):
            recs.append({"skill": skill, "is_gap": False, "items": CODING_PRACTICE_TRACKS[skill]})
    return recs[:4]
