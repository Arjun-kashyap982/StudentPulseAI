from datetime import date, timedelta
import json
import re

from .db import ROLE_DESCRIPTIONS, ROLE_SKILLS, get_db


LEVEL_LABELS = {1: "Beginner", 2: "Intermediate", 3: "Advanced"}

ROLE_PREREQUISITES = {
    "Software Developer": [
        ("Python", "API Development"),
        ("SQL", "API Development"),
        ("Python", "Testing"),
        ("Data Structures", "Testing"),
        ("Git", "API Development"),
    ],
    "Data Analyst": [
        ("SQL", "Data Visualization"),
        ("Python", "Data Cleaning"),
        ("Statistics", "Data Visualization"),
        ("Excel", "Data Visualization"),
    ],
    "Python Developer": [
        ("Python", "Object-Oriented Programming"),
        ("SQL", "API Development"),
        ("Object-Oriented Programming", "Testing"),
        ("Git", "API Development"),
    ],
    "Web Developer": [
        ("HTML/CSS", "JavaScript"),
        ("JavaScript", "API Development"),
        ("Git", "Testing"),
    ],
    "AI/ML Engineer": [
        ("Python", "Machine Learning"),
        ("Statistics", "Machine Learning"),
        ("Data Cleaning", "Machine Learning"),
        ("SQL", "Data Cleaning"),
    ],
}


def _decode_json_list(value):
    try:
        items = json.loads(value or "[]")
    except (json.JSONDecodeError, TypeError):
        return []
    return [item for item in items if isinstance(item, str)]


def _mentions_skill(text, skill_name):
    return bool(
        re.search(
            rf"(?<!\w){re.escape(skill_name.casefold())}(?!\w)",
            (text or "").casefold(),
        )
    )


def _recommended_skill_activity(name, level, review_due=False, target_level=None):
    if review_due:
        return f"Run a 25-minute spaced repetition drill on {name} and log today's practice."
    if level == 0:
        return f"Start with core {name} fundamentals and complete one guided mini-exercise."
    if level == 1:
        return f"Build a focused feature using {name} and document it in your portfolio."
    if level == 2 and (target_level is None or target_level >= 3):
        return f"Tackle edge cases, testing, or system design patterns in {name}."
    return f"Reinforce {name} through real project application or peer code review."


def get_profile(user_id):
    return get_db().execute(
        "SELECT u.name, u.email, u.role, u.created_at AS joined_at, p.* "
        "FROM users u JOIN profiles p ON p.user_id=u.id WHERE u.id=?",
        (user_id,),
    ).fetchone()


def profile_completeness(profile):
    fields = [
        ("Career direction", bool(profile["career_goal"])),
        ("Education", bool(profile["degree"] or profile["college"])),
        ("Professional summary", bool(profile["professional_summary"])),
        ("Interests", bool(profile["interests"])),
        ("GitHub or LinkedIn", bool(profile["github_url"] or profile["linkedin_url"])),
    ]
    complete = sum(done for _label, done in fields)
    return {
        "percent": round(complete / len(fields) * 100),
        "complete": complete,
        "total": len(fields),
        "fields": fields,
    }


def career_explorer(user_id):
    db = get_db()
    profile = get_profile(user_id)
    skill_rows = db.execute(
        "SELECT name, level FROM skills WHERE user_id=?", (user_id,)
    ).fetchall()
    current = {row["name"].casefold(): row["level"] for row in skill_rows}
    careers = []
    for role, description in ROLE_DESCRIPTIONS.items():
        requirements = []
        scores = []
        for name, target, reason in ROLE_SKILLS[role]:
            level = current.get(name.casefold(), 0)
            score = min(level / target, 1) * 100 if target else 0
            scores.append(score)
            requirements.append(
                {
                    "name": name,
                    "target": target,
                    "target_label": LEVEL_LABELS[target],
                    "level": level,
                    "level_label": LEVEL_LABELS.get(level, "Not added"),
                    "score": round(score),
                    "reason": reason,
                }
            )
        careers.append(
            {
                "name": role,
                "description": description,
                "match": round(sum(scores) / len(scores)) if scores else 0,
                "matched_skills": sum(item["level"] > 0 for item in requirements),
                "required_skills": len(requirements),
                "selected": profile["career_goal"] == role,
                "requirements": requirements,
                "dependencies": ROLE_PREREQUISITES.get(role, []),
            }
        )
    careers.sort(key=lambda item: (not item["selected"], -item["match"], item["name"]))
    return careers


def skill_management_data(user_id):
    db = get_db()
    analysis = analyze_readiness(user_id)
    role_skills = {item["name"].casefold(): item for item in analysis["skills"]}
    skill_rows = db.execute(
        "SELECT * FROM skills WHERE user_id=? ORDER BY name COLLATE NOCASE", (user_id,)
    ).fetchall()
    projects = db.execute(
        "SELECT id, name, technologies, skill_names, status FROM projects WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    certifications = db.execute(
        "SELECT id, name, issuer, skill_names FROM certifications WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    # Prefetch history and assessments in bulk to avoid N+1 queries per skill.
    history_by_skill = {}
    for h_row in db.execute(
        "SELECT skill_id, level, recorded_at FROM skill_history WHERE user_id=? "
        "ORDER BY recorded_at DESC, id DESC",
        (user_id,),
    ).fetchall():
        bucket = history_by_skill.setdefault(h_row["skill_id"], [])
        if len(bucket) < 8:
            bucket.append({"level": h_row["level"], "recorded_at": h_row["recorded_at"]})

    assessments_by_skill = {}
    for a_row in db.execute(
        "SELECT title, skill_name, score, confidence, taken_on FROM assessments "
        "WHERE user_id=? AND skill_name<>'' ORDER BY taken_on DESC, id DESC",
        (user_id,),
    ).fetchall():
        key = a_row["skill_name"].casefold()
        bucket = assessments_by_skill.setdefault(key, [])
        if len(bucket) < 4:
            bucket.append(
                {
                    "title": a_row["title"],
                    "score": a_row["score"],
                    "confidence": a_row["confidence"],
                    "taken_on": a_row["taken_on"],
                }
            )

    skills = []
    today = date.today()
    for row in skill_rows:
        history_list = history_by_skill.get(row["id"], [])
        assessment_list = assessments_by_skill.get(row["name"].casefold(), [])
        last_practiced = row["last_practiced_on"]
        days_since_practice = None
        if last_practiced:
            try:
                days_since_practice = (today - date.fromisoformat(last_practiced)).days
            except ValueError:
                days_since_practice = None
        review_due = days_since_practice is not None and days_since_practice >= 14
        if days_since_practice is None:
            retention_status = "Unlogged"
        elif days_since_practice >= 30:
            retention_status = "At Risk"
        elif days_since_practice >= 14:
            retention_status = "Review Due"
        elif days_since_practice >= 7:
            retention_status = "Active"
        else:
            retention_status = "Fresh"

        linked_projects = [
            {"id": p["id"], "name": p["name"], "status": p["status"]}
            for p in projects
            if row["name"].casefold() in [s.casefold() for s in _decode_json_list(p["skill_names"])]
            or _mentions_skill(p["technologies"], row["name"])
        ]
        linked_certs = [
            {"id": c["id"], "name": c["name"], "issuer": c["issuer"]}
            for c in certifications
            if row["name"].casefold() in [s.casefold() for s in _decode_json_list(c["skill_names"])]
            or _mentions_skill(f"{c['name']} {c['issuer']}", row["name"])
        ]
        role_match = role_skills.get(row["name"].casefold())
        target_level = role_match["target"] if role_match else None
        improvement_delta = (
            history_list[0]["level"] - history_list[-1]["level"]
            if len(history_list) >= 2
            else 0
        )
        evidence_backed = bool(linked_projects or linked_certs or assessment_list or (row["evidence"] or "").strip())
        skills.append(
            {
                **dict(row),
                "role_match": role_match,
                "history": history_list,
                "improvement_delta": improvement_delta,
                "assessments": assessment_list,
                "linked_projects": linked_projects,
                "linked_certifications": linked_certs,
                "evidence_backed": evidence_backed,
                "verification_label": "Evidence-backed (self-linked)" if evidence_backed else "Self-reported only",
                "days_since_practice": days_since_practice,
                "review_due": review_due,
                "retention_status": retention_status,
                "recommended_activity": _recommended_skill_activity(
                    row["name"], row["level"], review_due, target_level
                ),
            }
        )
    return skills


def analyze_readiness(user_id):
    db = get_db()
    profile = get_profile(user_id)
    role = profile["career_goal"] if profile else ""
    requirements = db.execute(
        "SELECT skill_name, target_level, explanation FROM role_skills WHERE role=? ORDER BY skill_name",
        (role,),
    ).fetchall()
    student_skills = db.execute(
        "SELECT name, level, evidence, last_practiced_on FROM skills WHERE user_id=?", (user_id,)
    ).fetchall()
    by_name = {row["name"].casefold(): row for row in student_skills}
    analysis = []
    for requirement in requirements:
        current = by_name.get(requirement["skill_name"].casefold())
        level = current["level"] if current else 0
        target = requirement["target_level"]
        status = "Strong" if level >= target else "Developing" if level else "Missing"
        priority = "High" if not level and target >= 2 else "Medium"
        analysis.append(
            {
                "name": requirement["skill_name"],
                "target": target,
                "target_label": LEVEL_LABELS[target],
                "level": level,
                "level_label": LEVEL_LABELS.get(level, "Not added"),
                "status": status,
                "priority": priority,
                "explanation": requirement["explanation"],
                "evidence": current["evidence"] if current else "",
                "last_practiced_on": current["last_practiced_on"] if current else "",
                "score": min(level / target, 1) * 100 if target else 0,
            }
        )
    readiness = round(sum(item["score"] for item in analysis) / len(analysis)) if analysis else 0
    return {"role": role, "skills": analysis, "readiness": readiness}


def career_advisor_response(user_id, question):
    """Create deterministic career guidance from the signed-in student's saved data."""
    profile = get_profile(user_id)
    analysis = analyze_readiness(user_id)
    goal = (profile["career_goal"] or "").strip()
    gaps = [item for item in analysis["skills"] if item["status"] != "Strong"]
    gaps.sort(key=lambda item: (item["priority"] != "High", item["score"], item["name"].casefold()))

    mentioned_gap = next(
        (item for item in gaps if _mentions_skill(question, item["name"])),
        None,
    )
    focus = mentioned_gap or (gaps[0] if gaps else None)
    role_label = goal or "your chosen career path"
    gap_summary = (
        ", ".join(
            f"{item['name']} ({item['level_label']} → {item['target_label']})"
            for item in gaps[:3]
        )
        if gaps
        else "no remaining role-skill gaps are recorded"
    )
    if goal:
        context = (
            f"Your current target is **{role_label}** with **{analysis['readiness']}%** "
            f"recorded readiness. "
            f"{('Your highest-priority gaps are ' + gap_summary + '.') if gaps else 'Your saved role skills currently meet their targets.'}"
        )
    else:
        context = (
            "You have not selected a career goal, so role-specific readiness and skill gaps "
            "are not available. Choose a goal to get role-matched guidance."
        )
    normalized = question.casefold()
    has_resume_term = bool(re.search(r"\b(ats|cv)\b", normalized))

    if any(term in normalized for term in ("resume", "résumé")) or has_resume_term:
        projects = get_db().execute(
            "SELECT COUNT(*) AS count FROM projects WHERE user_id=?", (user_id,)
        ).fetchone()["count"]
        credentials = get_db().execute(
            "SELECT COUNT(*) AS count FROM certifications WHERE user_id=?", (user_id,)
        ).fetchone()["count"]
        education = f" List your {profile['degree']} education." if profile["degree"] else ""
        evidence = (
            f"You have {projects} saved project(s) and {credentials} certification(s); "
            "prioritize the most relevant items and state your individual contribution."
            if projects or credentials
            else "Add a project with a concrete result so your resume shows evidence, not only skills."
        )
        guidance = (
            f"**Resume guidance for {role_label}**\n\n{context}\n\n"
            f"- Put your target role and strongest relevant skills near the top.{education}\n"
            f"- {evidence}\n"
            "- Use concise accomplishment bullets: action, tools used, and a measurable or verifiable result.\n"
            "- Match wording to the role description honestly; do not list skills you have not practiced."
        )
    elif any(term in normalized for term in ("interview", "mock question", "technical question")):
        focus_name = focus["name"] if focus else "a core skill for your target role"
        guidance = (
            f"**Interview preparation for {role_label}**\n\n{context}\n\n"
            f"- Practice explaining one project decision involving **{focus_name}**; describe the problem, your approach, and trade-offs.\n"
            f"- Sample question: “How would you apply {focus_name} to solve a practical problem, and how would you test your solution?”\n"
            "- Structure experience answers with Situation, Task, Action, and Result, then rehearse them aloud.\n"
            "- After each practice answer, note one strength and one specific improvement."
        )
    elif any(term in normalized for term in ("placement", "job search", "job application", "internship", "recruiter", "campus hiring")):
        focus_name = focus["name"] if focus else "your strongest role skill"
        guidance = (
            f"**Placement preparation for {role_label}**\n\n{context}\n\n"
            f"- Prioritize one focused practice session for **{focus_name}** and connect it to a project example.\n"
            "- Keep a concise role-matched resume, a 60-second introduction, and links to work you can explain.\n"
            "- Practice aptitude, communication, and technical questions; track applications and follow-up dates.\n"
            "- Review each posting's requirements and apply only where your current evidence is relevant."
        )
    elif any(term in normalized for term in ("skill", "gap", "practice", "learn", "improve", "readiness", "study", "priority")):
        if focus:
            if focus["level"] == 0:
                action = f"Start with the fundamentals of {focus['name']} and complete one guided exercise."
            elif focus["level"] == 1:
                action = f"Build a small feature with {focus['name']} and record what you learned."
            else:
                action = f"Practice advanced {focus['name']} scenarios, edge cases, and testing."
            guidance = (
                f"**Personalized skill guidance for {role_label}**\n\n{context}\n\n"
                f"Start with **{focus['name']}**: {action} Then update your saved skill level after you have evidence of progress."
            )
        elif not goal:
            guidance = (
                "**Personalized skill guidance**\n\n"
                "Choose a career goal in Career Goals to compare your saved skills with a specific role. "
                "Until then, choose one skill you want to strengthen, practice it in a small project, and record your progress."
            )
        else:
            guidance = (
                f"**Personalized skill guidance for {role_label}**\n\n{context}\n\n"
                "Your saved role skills meet their current targets. Maintain them with a small project, review, or interview practice."
            )
    else:
        if focus:
            next_step = f"Your next focused step is **{focus['name']}**: {_recommended_skill_activity(focus['name'], focus['level'])}"
        else:
            next_step = "Keep your role skills current with portfolio work and regular interview practice."
        guidance = (
            f"**Career guidance for {role_label}**\n\n{context}\n\n"
            f"{next_step}\n\n"
            "You can ask for skill suggestions, placement preparation, resume guidance, or interview practice."
        )

    return f"**Career Advisor · rules-based guidance**\n\n{guidance}"


def skill_gap_graph_data(user_id, analysis=None):
    """Build interactive skill dependency graph nodes and edges from role requirements."""
    analysis = analysis or analyze_readiness(user_id)
    role = analysis["role"]
    if not role:
        return {"nodes": [], "edges": []}
    dependencies = ROLE_PREREQUISITES.get(role, [])
    proof = evidence_map(user_id, analysis)
    proof_by_name = {item["name"]: item for item in proof["skills"]}

    prereq_map = {}
    unlock_map = {}
    for src, dst in dependencies:
        prereq_map.setdefault(dst, []).append(src)
        unlock_map.setdefault(src, []).append(dst)

    # Compute tier depth (0 = root foundation, 1 = middle, 2 = advanced/applied)
    tiers = {}
    skills_by_name = {item["name"]: item for item in analysis["skills"]}
    for name in skills_by_name:
        if not prereq_map.get(name):
            tiers[name] = 0
    for _ in range(len(skills_by_name)):
        for src, dst in dependencies:
            if src in tiers:
                tiers[dst] = max(tiers.get(dst, 1), min(tiers[src] + 1, 2))
    for name in skills_by_name:
        tiers.setdefault(name, 1)

    nodes = []
    for item in analysis["skills"]:
        name = item["name"]
        sources = proof_by_name.get(name, {}).get("sources", [])
        nodes.append(
            {
                "name": name,
                "level": item["level"],
                "level_label": item["level_label"],
                "target": item["target"],
                "target_label": item["target_label"],
                "status": item["status"],
                "priority": item["priority"],
                "score": round(item["score"]),
                "explanation": item["explanation"],
                "evidence": item["evidence"],
                "tier": tiers[name],
                "prerequisites": prereq_map.get(name, []),
                "unlocks": unlock_map.get(name, []),
                "sources": sources,
                "recommended_activity": _recommended_skill_activity(
                    name, item["level"], target_level=item["target"]
                ),
            }
        )
    edges = [
        {
            "from": src,
            "to": dst,
            "ready": (skills_by_name.get(src, {}).get("level", 0) >= 1),
        }
        for src, dst in dependencies
        if src in skills_by_name and dst in skills_by_name
    ]
    return {"nodes": nodes, "edges": edges}


def recommendations(user_id, analysis=None):
    db = get_db()
    analysis = analysis or analyze_readiness(user_id)
    profile = get_profile(user_id)
    completed_tasks = {
        row["skill_name"].casefold(): row["count"]
        for row in db.execute(
            "SELECT skill_name, COUNT(*) AS count FROM tasks "
            "WHERE user_id=? AND completed=1 GROUP BY skill_name",
            (user_id,),
        ).fetchall()
    }
    recommendations_list = []
    for item in sorted(
        (skill for skill in analysis["skills"] if skill["status"] != "Strong"),
        key=lambda skill: (skill["level"] > 0, skill["priority"] != "High", skill["name"]),
    )[:5]:
        completed_for_skill = completed_tasks.get(item["name"].casefold(), 0)
        if completed_for_skill:
            action = "Apply it in a small project"
        elif item["level"] > 0:
            action = (
                "Build a small project"
                if db.execute("SELECT 1 FROM projects WHERE user_id=? LIMIT 1", (user_id,)).fetchone()
                else "Try a guided practice exercise"
            )
        else:
            action = "Try a guided practice exercise"
        activity_reason = (
            f"You have completed {completed_for_skill} growth-plan task(s) connected to this skill; "
            if completed_for_skill
            else ""
        )
        recommendations_list.append(
            {
                "title": f"Strengthen {item['name']}",
                "description": (
                    f"{action} that uses {item['name']}, then add your work as evidence. "
                    f"{item['explanation']}"
                ),
                "skill": item["name"],
                "priority": item["priority"],
                "minutes": 90 if item["level"] else 60,
                "reason": (
                    f"{activity_reason}"
                    f"{item['name']} is required for {profile['career_goal']} at "
                    f"{item['target_label']} level; your recorded level is {item['level_label']}."
                ),
                "resource": f"https://www.google.com/search?q={item['name'].replace(' ', '+')}+beginner+tutorial",
                "source": "Rules-based",
            }
        )
    projects = db.execute(
        "SELECT COUNT(*) AS count FROM projects WHERE user_id=?", (user_id,)
    ).fetchone()["count"]
    if projects == 0:
        recommendations_list.append(
            {
                "title": "Create your first portfolio project",
                "description": "Build a focused project connected to your career goal and document what you learned.",
                "skill": "Project evidence",
                "priority": "Medium",
                "minutes": 180,
                "reason": "Projects provide practical evidence that supports your skill profile.",
                "resource": "",
                "source": "Rules-based",
            }
        )
    return recommendations_list[:5]


def evidence_map(user_id, analysis=None):
    """Link role skills to profile notes and portfolio text that mentions them."""
    db = get_db()
    analysis = analysis or analyze_readiness(user_id)
    projects = db.execute(
        "SELECT name, technologies, skill_names FROM projects WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    certifications = db.execute(
        "SELECT name, issuer, skill_names FROM certifications WHERE user_id=? ORDER BY id DESC",
        (user_id,),
    ).fetchall()

    mapped_skills = []
    for skill in analysis["skills"]:
        sources = []
        if skill["evidence"].strip():
            sources.append({"type": "Skill note", "label": "Profile evidence"})
        for project in projects:
            if _mentions_skill(f"{project['technologies']} {project['skill_names']}", skill["name"]):
                sources.append({"type": "Project", "label": project["name"]})
        for certificate in certifications:
            if _mentions_skill(
                f"{certificate['name']} {certificate['issuer']} {certificate['skill_names']}",
                skill["name"],
            ):
                sources.append({"type": "Certification", "label": certificate["name"]})
        mapped_skills.append(
            {
                "name": skill["name"],
                "status": skill["status"],
                "source_count": len(sources),
                "sources": sources,
                "covered": bool(sources),
            }
        )

    total = len(mapped_skills)
    covered = sum(item["covered"] for item in mapped_skills)
    return {
        "skills": mapped_skills,
        "covered": covered,
        "total": total,
        "coverage_percent": round(covered / total * 100) if total else 0,
    }


def evidence_relationship_graph(user_id, analysis=None):
    """Build node-link relationship data connecting skills, projects, certifications, and assessments."""
    db = get_db()
    analysis = analysis or analyze_readiness(user_id)
    projects = db.execute(
        "SELECT id, name, technologies, skill_names, status FROM projects WHERE user_id=? ORDER BY id DESC LIMIT 8",
        (user_id,),
    ).fetchall()
    certifications = db.execute(
        "SELECT id, name, issuer, skill_names FROM certifications WHERE user_id=? ORDER BY id DESC LIMIT 8",
        (user_id,),
    ).fetchall()
    assessments = db.execute(
        "SELECT id, title, skill_name, score FROM assessments WHERE user_id=? AND skill_name<>'' ORDER BY taken_on DESC LIMIT 10",
        (user_id,),
    ).fetchall()
    skill_rows = db.execute(
        "SELECT name, level FROM skills WHERE user_id=? ORDER BY name COLLATE NOCASE",
        (user_id,),
    ).fetchall()

    skill_names = sorted({item["name"] for item in analysis["skills"]} | {row["name"] for row in skill_rows})
    if not skill_names:
        return {"skills": [], "artifacts": [], "links": []}

    artifacts = []
    links = []

    for proj in projects:
        art_id = f"proj-{proj['id']}"
        artifacts.append({"id": art_id, "type": "Project", "label": proj["name"], "meta": proj["status"]})
        linked = set(_decode_json_list(proj["skill_names"]))
        for s_name in skill_names:
            if s_name in linked or _mentions_skill(proj["technologies"], s_name):
                links.append({"skill": s_name, "artifact": art_id, "type": "Project"})

    for cert in certifications:
        art_id = f"cert-{cert['id']}"
        artifacts.append({"id": art_id, "type": "Certification", "label": cert["name"], "meta": cert["issuer"] or "Credential"})
        linked = set(_decode_json_list(cert["skill_names"]))
        for s_name in skill_names:
            if s_name in linked or _mentions_skill(f"{cert['name']} {cert['issuer']}", s_name):
                links.append({"skill": s_name, "artifact": art_id, "type": "Certification"})

    for assess in assessments:
        art_id = f"assess-{assess['id']}"
        artifacts.append({"id": art_id, "type": "Assessment", "label": assess["title"], "meta": f"{assess['score']}%"})
        for s_name in skill_names:
            if s_name.casefold() == assess["skill_name"].casefold():
                links.append({"skill": s_name, "artifact": art_id, "type": "Assessment"})

    skills_payload = []
    role_by_name = {item["name"].casefold(): item for item in analysis["skills"]}
    saved_by_name = {row["name"].casefold(): row["level"] for row in skill_rows}
    for s_name in skill_names[:10]:
        role_info = role_by_name.get(s_name.casefold())
        skills_payload.append(
            {
                "name": s_name,
                "status": role_info["status"] if role_info else "Recorded",
                "level": saved_by_name.get(s_name.casefold(), 0),
                "link_count": sum(1 for link in links if link["skill"] == s_name),
            }
        )

    return {"skills": skills_payload, "artifacts": artifacts, "links": links}


def study_streak_and_calendar(user_id):
    """Compute real consecutive study/activity streak and 14-day calendar grid."""
    db = get_db()
    today = date.today()
    window_start = today - timedelta(days=89)
    active_dates = set()

    for row in db.execute(
        "SELECT DISTINCT completed_at AS d FROM tasks WHERE user_id=? AND completed=1 AND completed_at IS NOT NULL AND completed_at>=?",
        (user_id, window_start.isoformat()),
    ).fetchall():
        if row["d"]:
            active_dates.add(row["d"])
    for row in db.execute(
        "SELECT DISTINCT taken_on AS d FROM assessments WHERE user_id=? AND taken_on>=?",
        (user_id, window_start.isoformat()),
    ).fetchall():
        if row["d"]:
            active_dates.add(row["d"])
    for row in db.execute(
        "SELECT DISTINCT last_practiced_on AS d FROM skills WHERE user_id=? AND last_practiced_on<>'' AND last_practiced_on>=?",
        (user_id, window_start.isoformat()),
    ).fetchall():
        if row["d"]:
            active_dates.add(row["d"])
    for row in db.execute(
        "SELECT DISTINCT date(created_at) AS d FROM activities WHERE user_id=? AND date(created_at)>=?",
        (user_id, window_start.isoformat()),
    ).fetchall():
        if row["d"]:
            active_dates.add(row["d"])

    # Current streak: consecutive days ending today or yesterday
    current_streak = 0
    cursor_day = today if today.isoformat() in active_dates else today - timedelta(days=1)
    while cursor_day.isoformat() in active_dates:
        current_streak += 1
        cursor_day -= timedelta(days=1)

    longest_streak = 0
    running = 0
    for offset in range(90):
        day_str = (window_start + timedelta(days=offset)).isoformat()
        if day_str in active_dates:
            running += 1
            longest_streak = max(longest_streak, running)
        else:
            running = 0

    due_rows = db.execute(
        "SELECT id, title, priority, due_date, completed FROM tasks "
        "WHERE user_id=? AND due_date BETWEEN ? AND ? ORDER BY due_date, id",
        (user_id, today.isoformat(), (today + timedelta(days=13)).isoformat()),
    ).fetchall()
    due_by_date = {}
    for row in due_rows:
        due_by_date.setdefault(row["due_date"], []).append(dict(row))

    calendar_days = []
    for offset in range(14):
        day = today + timedelta(days=offset)
        iso = day.isoformat()
        calendar_days.append(
            {
                "date": iso,
                "weekday": day.strftime("%a"),
                "day_num": day.strftime("%d"),
                "month": day.strftime("%b"),
                "is_today": offset == 0,
                "tasks": due_by_date.get(iso, []),
            }
        )

    week_start = (today - timedelta(days=6)).isoformat()
    weekly_completed = db.execute(
        "SELECT COUNT(*) AS count FROM tasks WHERE user_id=? AND completed=1 AND completed_at BETWEEN ? AND ?",
        (user_id, week_start, today.isoformat()),
    ).fetchone()["count"]

    return {
        "current": current_streak,
        "longest": longest_streak,
        "weekly_completed": weekly_completed,
        "active_days_30": sum(
            1
            for offset in range(30)
            if (today - timedelta(days=offset)).isoformat() in active_dates
        ),
        "calendar_days": calendar_days,
    }


def confidence_calibration(user_id, assessments=None):
    """Compare self-reported confidence against actual assessment scores."""
    db = get_db()
    if assessments is None:
        assessments = [
            dict(row)
            for row in db.execute(
                "SELECT id, title, category, skill_name, score, confidence, taken_on "
                "FROM assessments WHERE user_id=? ORDER BY taken_on DESC, id DESC",
                (user_id,),
            ).fetchall()
        ]
    if not assessments:
        return {
            "has_data": False,
            "avg_score": None,
            "avg_confidence": None,
            "overall_gap": None,
            "status": "No data",
            "summary": "Record assessments with pre-result confidence estimates to unlock calibration analysis.",
            "items": [],
        }

    avg_score = round(sum(a["score"] for a in assessments) / len(assessments))
    avg_conf = round(sum(a["confidence"] for a in assessments) / len(assessments))
    overall_gap = avg_conf - avg_score
    if overall_gap > 10:
        status = "Overconfident"
        summary = f"Self-reported confidence averages {overall_gap} pts above actual assessment scores. Focus on blind-spot drills and timed self-testing."
    elif overall_gap < -10:
        status = "Underconfident"
        summary = f"You score {abs(overall_gap)} pts higher than your confidence predicts. Trust your fundamentals and log evidence to reinforce self-belief."
    else:
        status = "Well-Calibrated"
        summary = "Your confidence estimates align closely with your recorded scores (within ±10 pts)."

    items = []
    for a in assessments[:8]:
        gap = a["confidence"] - a["score"]
        label = "Overconfident" if gap > 10 else "Underconfident" if gap < -10 else "Calibrated"
        items.append(
            {
                "title": a["title"],
                "skill_name": a["skill_name"] or a["category"],
                "score": a["score"],
                "confidence": a["confidence"],
                "gap": gap,
                "label": label,
                "taken_on": a["taken_on"],
            }
        )

    return {
        "has_data": True,
        "avg_score": avg_score,
        "avg_confidence": avg_conf,
        "overall_gap": overall_gap,
        "status": status,
        "summary": summary,
        "items": items,
    }


def retention_monitor(user_id):
    """Evaluate skill practice recency and surface revision schedule."""
    db = get_db()
    today = date.today()
    rows = db.execute(
        "SELECT id, name, level, last_practiced_on FROM skills WHERE user_id=? ORDER BY name COLLATE NOCASE",
        (user_id,),
    ).fetchall()
    items = []
    for row in rows:
        days_since = None
        if row["last_practiced_on"]:
            try:
                days_since = (today - date.fromisoformat(row["last_practiced_on"])).days
            except ValueError:
                days_since = None
        if days_since is None:
            status = "Unlogged"
            urgency = 2
            next_review = "Log baseline practice"
        elif days_since >= 30:
            status = "At Risk"
            urgency = 0
            next_review = "Revision overdue"
        elif days_since >= 14:
            status = "Review Due"
            urgency = 1
            next_review = "Review recommended now"
        elif days_since >= 7:
            status = "Active"
            urgency = 3
            next_review = f"Review in {14 - days_since}d"
        else:
            status = "Fresh"
            urgency = 4
            next_review = f"Review in {14 - days_since}d"
        items.append(
            {
                "id": row["id"],
                "name": row["name"],
                "level": row["level"],
                "level_label": LEVEL_LABELS.get(row["level"], "Beginner"),
                "last_practiced_on": row["last_practiced_on"],
                "days_since": days_since,
                "status": status,
                "urgency": urgency,
                "next_review": next_review,
            }
        )
    items.sort(key=lambda item: (item["urgency"], -(item["days_since"] or 0), item["name"].casefold()))
    due_count = sum(1 for item in items if item["status"] in {"At Risk", "Review Due"})
    fresh_count = sum(1 for item in items if item["status"] in {"Fresh", "Active"})
    health_percent = round(fresh_count / len(items) * 100) if items else 0
    return {
        "items": items,
        "total": len(items),
        "due_count": due_count,
        "fresh_count": fresh_count,
        "health_percent": health_percent,
    }


def career_journey_timeline(user_id, limit=20):
    """Assemble real career milestones across profile, skills, projects, certifications, and assessments."""
    db = get_db()
    milestones = []

    for row in db.execute(
        "SELECT s.name, h.level, date(h.recorded_at) AS d FROM skill_history h "
        "JOIN skills s ON s.id=h.skill_id WHERE h.user_id=? ORDER BY h.recorded_at DESC LIMIT 12",
        (user_id,),
    ).fetchall():
        milestones.append(
            {
                "type": "skill",
                "title": f"{row['name']} reached {LEVEL_LABELS.get(row['level'], 'Level ' + str(row['level']))}",
                "subtitle": "Skill progression",
                "date": row["d"] or "",
            }
        )

    for row in db.execute(
        "SELECT name, technologies, completion_date, status FROM projects WHERE user_id=? ORDER BY id DESC LIMIT 8",
        (user_id,),
    ).fetchall():
        milestones.append(
            {
                "type": "project",
                "title": f"Project: {row['name']}",
                "subtitle": f"{row['status']} · {row['technologies'] or 'Portfolio work'}",
                "date": row["completion_date"] or "In progress",
            }
        )

    for row in db.execute(
        "SELECT name, issuer, issue_date FROM certifications WHERE user_id=? ORDER BY id DESC LIMIT 8",
        (user_id,),
    ).fetchall():
        milestones.append(
            {
                "type": "certification",
                "title": f"Earned {row['name']}",
                "subtitle": row["issuer"] or "Verified credential",
                "date": row["issue_date"] or "Recorded",
            }
        )

    for row in db.execute(
        "SELECT title, category, score, taken_on FROM assessments WHERE user_id=? ORDER BY taken_on DESC, id DESC LIMIT 8",
        (user_id,),
    ).fetchall():
        milestones.append(
            {
                "type": "assessment",
                "title": f"{row['title']} ({row['score']}%)",
                "subtitle": f"{row['category']} assessment",
                "date": row["taken_on"],
            }
        )

    for row in db.execute(
        "SELECT title, skill_name, completed_at FROM tasks WHERE user_id=? AND completed=1 AND completed_at IS NOT NULL ORDER BY completed_at DESC LIMIT 8",
        (user_id,),
    ).fetchall():
        milestones.append(
            {
                "type": "task",
                "title": f"Completed: {row['title']}",
                "subtitle": row["skill_name"] or "Growth plan",
                "date": row["completed_at"],
            }
        )

    milestones.sort(key=lambda item: item["date"] if re.match(r"^\d{4}-\d{2}-\d{2}$", item["date"]) else "0000-00-00", reverse=True)
    return milestones[:limit]


def intervention_engine(user_id, context=None):
    """Smart Intervention Engine: deterministic diagnostics recommending actionable next steps."""
    db = get_db()
    analysis = context["analysis"] if context and "analysis" in context else analyze_readiness(user_id)
    today = date.today().isoformat()
    overdue_count = db.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE user_id=? AND completed=0 AND due_date<>'' AND due_date<?",
        (user_id, today),
    ).fetchone()["c"]
    retention = retention_monitor(user_id)
    calibration = confidence_calibration(user_id)
    proof = context["evidence_map"] if context and "evidence_map" in context else evidence_map(user_id, analysis)

    interventions = []
    if not analysis["role"]:
        interventions.append(
            {
                "severity": "high",
                "category": "Direction",
                "title": "Select a target career role",
                "reason": "Readiness scoring, gap mapping, and adaptive growth tasks require a target pathway.",
                "action_label": "Explore career roles",
                "action_endpoint": "main.career",
            }
        )
    if overdue_count:
        interventions.append(
            {
                "severity": "high",
                "category": "Schedule",
                "title": f"{overdue_count} overdue growth task{'s' if overdue_count != 1 else ''}",
                "reason": "Rescheduling or completing past-due tasks keeps your weekly momentum realistic.",
                "action_label": "Review growth plan",
                "action_endpoint": "main.growth_plan",
            }
        )
    missing_high = [s["name"] for s in analysis["skills"] if s["status"] == "Missing" and s["priority"] == "High"]
    if missing_high:
        interventions.append(
            {
                "severity": "high",
                "category": "Skill Gap",
                "title": f"Close critical missing skill: {missing_high[0]}",
                "reason": f"{len(missing_high)} high-priority skill(s) for {analysis['role']} are not yet recorded.",
                "action_label": "Inspect skill map",
                "action_endpoint": "main.gap_analysis",
            }
        )
    if retention["due_count"]:
        due_names = ", ".join(item["name"] for item in retention["items"] if item["status"] in {"At Risk", "Review Due"})[:60]
        interventions.append(
            {
                "severity": "medium",
                "category": "Retention",
                "title": f"{retention['due_count']} skill{'s' if retention['due_count'] != 1 else ''} due for revision",
                "reason": f"Practice recency has lapsed on {due_names}. Log a quick refresher session.",
                "action_label": "Practice skills",
                "action_endpoint": "main.skills",
            }
        )
    if calibration["has_data"] and calibration["status"] in {"Overconfident", "Underconfident"}:
        interventions.append(
            {
                "severity": "medium",
                "category": "Calibration",
                "title": f"Confidence calibration: {calibration['status']}",
                "reason": calibration["summary"],
                "action_label": "View calibration",
                "action_endpoint": "main.analytics",
            }
        )
    if proof["total"] and proof["coverage_percent"] < 50:
        interventions.append(
            {
                "severity": "info",
                "category": "Portfolio Proof",
                "title": "Strengthen portfolio evidence coverage",
                "reason": f"Only {proof['covered']} of {proof['total']} target skills are linked to projects or credentials.",
                "action_label": "Link project evidence",
                "action_endpoint": "main.projects",
            }
        )
    return interventions[:5]


def next_best_action(user_id, context=None):
    """Compute the single highest-impact recommended next action."""
    interventions = intervention_engine(user_id, context)
    if interventions:
        top = interventions[0]
        return {
            "title": top["title"],
            "reason": top["reason"],
            "category": top["category"],
            "severity": top["severity"],
            "action_label": top["action_label"],
            "action_endpoint": top["action_endpoint"],
        }
    recs = recommendations(user_id)
    if recs:
        rec = recs[0]
        return {
            "title": rec["title"],
            "reason": rec["reason"],
            "category": f"{rec['minutes']} min focus",
            "severity": "info",
            "action_label": "Open skills",
            "action_endpoint": "main.skills",
        }
    return {
        "title": "Log a new assessment or portfolio project",
        "reason": "Your core pathway skills are in good shape. Keep documenting practical evidence.",
        "category": "Momentum",
        "severity": "info",
        "action_label": "Add project",
        "action_endpoint": "main.projects",
    }


def build_digital_twin(user_id, data=None):
    """Build a unified Student Digital Twin snapshot from verified account records."""
    db = get_db()
    analysis = data["analysis"] if data and "analysis" in data else analyze_readiness(user_id)
    proof = data["evidence_map"] if data and "evidence_map" in data else evidence_map(user_id, analysis)
    retention = retention_monitor(user_id)
    calibration = confidence_calibration(user_id)
    task_progress = data["task_progress"] if data and "task_progress" in data else 0

    readiness = analysis["readiness"]
    evidence_pct = proof["coverage_percent"]
    if readiness >= 85 and evidence_pct >= 60:
        tier = "Standout"
    elif readiness >= 70:
        tier = "Job-Ready"
    elif readiness >= 40:
        tier = "Emerging"
    else:
        tier = "Foundation"

    dimensions = [
        {"label": "Role Readiness", "value": readiness},
        {"label": "Portfolio Proof", "value": evidence_pct},
        {"label": "Plan Momentum", "value": task_progress},
        {"label": "Retention Health", "value": retention["health_percent"]},
    ]
    if calibration["avg_score"] is not None:
        dimensions.append({"label": "Assessment Avg", "value": calibration["avg_score"]})

    strongest = max(dimensions, key=lambda d: d["value"]) if dimensions else None
    growth = min(dimensions, key=lambda d: d["value"]) if dimensions else None
    skill_count = db.execute("SELECT COUNT(*) AS c FROM skills WHERE user_id=?", (user_id,)).fetchone()["c"]
    return {
        "tier": tier,
        "role": analysis["role"] or "Undeclared",
        "readiness": readiness,
        "skill_count": skill_count,
        "calibration_status": calibration["status"],
        "retention_health": retention["health_percent"],
        "dimensions": dimensions,
        "strongest_pillar": strongest,
        "growth_opportunity": growth,
    }


def adapt_growth_plan(user_id):
    """Automatically propose and insert targeted adaptive tasks based on real gaps, low scores, and stale skills."""
    db = get_db()
    profile = get_profile(user_id)
    role = profile["career_goal"] if profile else ""
    analysis = analyze_readiness(user_id)
    existing_open = {
        row["title"].casefold()
        for row in db.execute(
            "SELECT title FROM tasks WHERE user_id=? AND completed=0", (user_id,)
        ).fetchall()
    }
    retention = retention_monitor(user_id)
    assessments = db.execute(
        "SELECT skill_name, score FROM assessments WHERE user_id=? AND skill_name<>'' ORDER BY taken_on DESC, id DESC",
        (user_id,),
    ).fetchall()

    candidates = []
    # 1. Low assessment score (<65)
    seen_low = set()
    for a in assessments:
        key = a["skill_name"].casefold()
        if a["score"] < 65 and key not in seen_low:
            seen_low.add(key)
            candidates.append(
                {
                    "title": f"Remediate {a['skill_name']} fundamentals (assessment {a['score']}%)",
                    "description": f"Targeted revision after scoring {a['score']}% on {a['skill_name']}. Rework missed problems and log a follow-up check.",
                    "skill_name": a["skill_name"],
                    "priority": "High",
                    "estimated_minutes": 75,
                    "due_date": (date.today() + timedelta(days=3)).isoformat(),
                }
            )
    # 2. Stale skills due for retention review
    for item in retention["items"]:
        if item["status"] in {"At Risk", "Review Due"}:
            candidates.append(
                {
                    "title": f"Spaced-repetition refresher: {item['name']}",
                    "description": f"Last practiced {item['days_since']} days ago. Complete a short coding or concept drill and mark practiced.",
                    "skill_name": item["name"],
                    "priority": "Medium",
                    "estimated_minutes": 35,
                    "due_date": (date.today() + timedelta(days=2)).isoformat(),
                }
            )
    # 3. Missing high-priority role skills
    for item in analysis["skills"]:
        if item["status"] == "Missing":
            candidates.append(
                {
                    "title": f"Start {item['name']} foundation module",
                    "description": f"Required for {role} at {item['target_label']} level. {item['explanation']}",
                    "skill_name": item["name"],
                    "priority": item["priority"],
                    "estimated_minutes": 60,
                    "due_date": (date.today() + timedelta(days=5)).isoformat(),
                }
            )

    added = []
    for task in candidates:
        if task["title"].casefold() in existing_open:
            continue
        db.execute(
            "INSERT INTO tasks(user_id, role, title, description, skill_name, priority, estimated_minutes, due_date, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'adaptive')",
            (
                user_id,
                role,
                task["title"],
                task["description"],
                task["skill_name"],
                task["priority"],
                task["estimated_minutes"],
                task["due_date"],
            ),
        )
        added.append(task)
        existing_open.add(task["title"].casefold())
        if len(added) >= 3:
            break
    if added:
        db.commit()
    return added


def dashboard_data(user_id):
    db = get_db()
    profile = get_profile(user_id)
    analysis = analyze_readiness(user_id)
    tasks = db.execute(
        "SELECT * FROM tasks WHERE user_id=? ORDER BY completed, id DESC", (user_id,)
    ).fetchall()
    completed = sum(row["completed"] for row in tasks)
    recent = db.execute(
        "SELECT message, created_at FROM activities WHERE user_id=? ORDER BY id DESC LIMIT 5",
        (user_id,),
    ).fetchall()
    skill_count = db.execute(
        "SELECT COUNT(*) AS count FROM skills WHERE user_id=?", (user_id,)
    ).fetchone()["count"]
    project_count = db.execute(
        "SELECT COUNT(*) AS count FROM projects WHERE user_id=?", (user_id,)
    ).fetchone()["count"]
    certificate_count = db.execute(
        "SELECT COUNT(*) AS count FROM certifications WHERE user_id=?", (user_id,)
    ).fetchone()["count"]
    today = date.today()
    week_start = today - timedelta(days=6)
    weekly_rows = db.execute(
        "SELECT completed_at, COUNT(*) AS count FROM tasks "
        "WHERE user_id=? AND completed=1 AND completed_at BETWEEN ? AND ? "
        "GROUP BY completed_at",
        (user_id, week_start.isoformat(), today.isoformat()),
    ).fetchall()
    weekly_counts = {row["completed_at"]: row["count"] for row in weekly_rows}
    weekly_activity = [
        {
            "date": (week_start + timedelta(days=offset)).isoformat(),
            "label": (week_start + timedelta(days=offset)).strftime("%a"),
            "completed": weekly_counts.get((week_start + timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(7)
    ]
    upcoming_tasks = db.execute(
        "SELECT id, title, due_date, skill_name FROM tasks "
        "WHERE user_id=? AND completed=0 AND due_date>=? "
        "ORDER BY due_date, id LIMIT 5",
        (user_id, today.isoformat()),
    ).fetchall()
    overdue_tasks = db.execute(
        "SELECT id, title, due_date, skill_name FROM tasks "
        "WHERE user_id=? AND completed=0 AND due_date<>'' AND due_date<? "
        "ORDER BY due_date, id LIMIT 5",
        (user_id, today.isoformat()),
    ).fetchall()
    today_priorities = db.execute(
        "SELECT id, title, skill_name, priority, due_date FROM tasks WHERE user_id=? AND completed=0 "
        "ORDER BY CASE WHEN due_date<>'' AND due_date<? THEN 0 "
        "WHEN due_date=? THEN 1 ELSE 2 END, "
        "CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, "
        "CASE WHEN due_date='' THEN 1 ELSE 0 END, due_date, id LIMIT 3",
        (user_id, today.isoformat(), today.isoformat()),
    ).fetchall()
    assessment_rows = db.execute(
        "SELECT skill_name, score FROM assessments WHERE user_id=? AND skill_name<>'' "
        "ORDER BY taken_on, id",
        (user_id,),
    ).fetchall()
    assessment_history = {}
    for row in assessment_rows:
        key = row["skill_name"].casefold()
        history = assessment_history.setdefault(key, {"skill": row["skill_name"], "scores": []})
        history["scores"].append(row["score"])
    performance_changes = []
    for history in assessment_history.values():
        if len(history["scores"]) >= 2:
            change = history["scores"][-1] - history["scores"][0]
            performance_changes.append(
                {
                    "skill": history["skill"],
                    "first": history["scores"][0],
                    "latest": history["scores"][-1],
                    "change": change,
                }
            )
    performance_changes.sort(key=lambda item: (-item["change"], item["skill"].casefold()))
    achievements = [
        {
            "title": "First skill",
            "description": "Recorded a skill",
            "hint": "Add a skill to unlock",
            "endpoint": "main.skills",
            "unlocked": skill_count >= 1,
        },
        {
            "title": "Skill builder",
            "description": "Recorded 5 or more skills",
            "hint": f"Add {max(0, 5 - skill_count)} more skill(s) to unlock",
            "endpoint": "main.skills" if skill_count < 5 else "main.gap_analysis",
            "unlocked": skill_count >= 5,
        },
        {
            "title": "First milestone",
            "description": "Completed a growth task",
            "hint": "Complete a growth task to unlock",
            "endpoint": "main.growth_plan",
            "unlocked": completed >= 1,
        },
        {
            "title": "Project creator",
            "description": "Added portfolio evidence",
            "hint": "Add a project to unlock",
            "endpoint": "main.projects",
            "unlocked": project_count >= 1,
        },
        {
            "title": "Certified learner",
            "description": "Added a certification",
            "hint": "Add a certification to unlock",
            "endpoint": "main.certifications",
            "unlocked": certificate_count >= 1,
        },
    ]
    retention_reviews = []
    for skill in db.execute(
        "SELECT id, name, level, last_practiced_on FROM skills "
        "WHERE user_id=? AND last_practiced_on<>'' ORDER BY last_practiced_on",
        (user_id,),
    ).fetchall():
        try:
            days_since = (today - date.fromisoformat(skill["last_practiced_on"])).days
        except ValueError:
            continue
        if days_since >= 14:
            retention_reviews.append(
                {"id": skill["id"], "name": skill["name"], "level": skill["level"], "days_since": days_since}
            )
    retention_reviews.sort(key=lambda item: (-item["days_since"], item["name"].casefold()))

    feedback_rows = db.execute(
        "SELECT f.*, u.name AS faculty_name FROM faculty_feedback f "
        "JOIN users u ON u.id=f.faculty_id WHERE f.student_id=? ORDER BY f.id DESC LIMIT 4",
        (user_id,),
    ).fetchall()

    proof = evidence_map(user_id, analysis)
    task_progress = round(completed / len(tasks) * 100) if tasks else 0
    needs_onboarding = (not analysis["role"]) or (skill_count == 0)
    base = {
        "profile": profile,
        "profile_completeness": profile_completeness(profile),
        "needs_onboarding": needs_onboarding,
        "analysis": analysis,
        "evidence_map": proof,
        "recommendations": recommendations(user_id, analysis),
        "tasks": tasks,
        "completed": completed,
        "pending": len(tasks) - completed,
        "task_progress": task_progress,
        "recent": recent,
        "skill_count": skill_count,
        "project_count": project_count,
        "certificate_count": certificate_count,
        "weekly_activity": weekly_activity,
        "weekly_completed": sum(day["completed"] for day in weekly_activity),
        "weekly_goal": profile["weekly_task_goal"],
        "weekly_progress": min(
            round(sum(day["completed"] for day in weekly_activity) / profile["weekly_task_goal"] * 100),
            100,
        ),
        "upcoming_tasks": upcoming_tasks,
        "overdue_tasks": overdue_tasks,
        "today_priorities": today_priorities,
        "performance_changes": performance_changes[:3],
        "achievements": achievements,
        "retention_reviews": retention_reviews[:5],
        "faculty_feedback": [dict(row) for row in feedback_rows],
    }
    base["streak"] = study_streak_and_calendar(user_id)
    base["digital_twin"] = build_digital_twin(user_id, base)
    base["interventions"] = intervention_engine(user_id, base)
    base["next_action"] = next_best_action(user_id, base)
    return base


def analytics_data(user_id, period="12w"):
    """Build account-scoped chart data from saved skills, tasks, and assessments."""
    db = get_db()
    data = dashboard_data(user_id)
    today = date.today()
    period_days = {"30d": 30, "12w": 84, "90d": 90, "6m": 183, "12m": 365}
    if period not in period_days:
        period = "12w"
    period_start = today - timedelta(days=period_days[period] - 1)
    analysis = data["analysis"]
    profile = data["profile"]

    if analysis["skills"]:
        skill_metrics = [
            {
                "name": item["name"],
                "level": item["level"],
                "current_level": item["level_label"],
                "target_level": item["target_label"],
                "score": round(item["score"]),
                "status": item["status"],
            }
            for item in analysis["skills"]
        ]
    else:
        skill_metrics = [
            {
                "name": row["name"],
                "level": row["level"],
                "current_level": LEVEL_LABELS[row["level"]],
                "target_level": "Advanced",
                "score": round(row["level"] / 3 * 100),
                "status": "Recorded",
            }
            for row in db.execute(
                "SELECT name, level FROM skills WHERE user_id=? ORDER BY name",
                (user_id,),
            ).fetchall()
        ]

    assessments = [
        dict(row)
        for row in db.execute(
            "SELECT id, title, category, skill_name, score, confidence, taken_on "
            "FROM assessments WHERE user_id=? AND taken_on>=? AND taken_on<=? "
            "ORDER BY taken_on, id",
            (user_id, period_start.isoformat(), today.isoformat()),
        ).fetchall()
    ]
    assessment_count = len(assessments)
    assessment_average = (
        round(sum(item["score"] for item in assessments) / assessment_count)
        if assessment_count
        else None
    )
    confidence_average = (
        round(sum(item["confidence"] for item in assessments) / assessment_count)
        if assessment_count
        else None
    )
    assessment_change = None
    if assessment_count >= 2:
        comparable_results = [
            item for item in assessments if item["category"] == assessments[-1]["category"]
        ]
    else:
        comparable_results = []
    if len(comparable_results) >= 2:
        assessment_change = {
            "category": assessments[-1]["category"],
            "initial_score": comparable_results[0]["score"],
            "recent_score": comparable_results[-1]["score"],
            "change": comparable_results[-1]["score"] - comparable_results[0]["score"],
        }

    by_category = {}
    for item in assessments:
        by_category.setdefault(item["category"], []).append(item["score"])
    category_averages = {
        category: round(sum(scores) / len(scores)) for category, scores in by_category.items()
    }

    def shift_month(first_day, offset):
        month_index = first_day.year * 12 + first_day.month - 1 + offset
        return date(month_index // 12, month_index % 12 + 1, 1)

    period_months = {"30d": 2, "12w": 3, "90d": 4, "6m": 6, "12m": 12}[period]
    month_start = shift_month(today.replace(day=1), -(period_months - 1))
    monthly_rows = db.execute(
        "SELECT SUBSTR(taken_on, 1, 7) AS month, AVG(score) AS average, "
        "COUNT(*) AS count FROM assessments WHERE user_id=? AND taken_on>=? AND taken_on<=? "
        "GROUP BY SUBSTR(taken_on, 1, 7) ORDER BY month",
        (user_id, period_start.isoformat(), today.isoformat()),
    ).fetchall()
    monthly_values = {row["month"]: row for row in monthly_rows}
    monthly_assessments = []
    month_keys = []
    for offset in range(period_months):
        month = shift_month(month_start, offset)
        key = month.strftime("%Y-%m")
        month_keys.append(key)
        row = monthly_values.get(key)
        monthly_assessments.append(
            {
                "month": key,
                "label": month.strftime("%b %Y"),
                "average": round(row["average"]) if row else None,
                "count": row["count"] if row else 0,
            }
        )
    monthly_category_rows = db.execute(
        "SELECT SUBSTR(taken_on, 1, 7) AS month, category, AVG(score) AS average "
        "FROM assessments WHERE user_id=? AND taken_on>=? AND taken_on<=? "
        "GROUP BY SUBSTR(taken_on, 1, 7), category ORDER BY category, month",
        (user_id, period_start.isoformat(), today.isoformat()),
    ).fetchall()
    monthly_category_values = {
        (row["category"], row["month"]): round(row["average"]) for row in monthly_category_rows
    }
    monthly_category_series = [
        {
            "category": category,
            "scores": [monthly_category_values.get((category, key)) for key in month_keys],
        }
        for category in sorted(by_category)
    ]

    skill_history = {}
    for item in assessments:
        skill_name = item["skill_name"].strip()
        if skill_name:
            skill_history.setdefault(skill_name.casefold(), {"name": skill_name, "scores": []})[
                "scores"
            ].append(item["score"])
    skill_trends = []
    for history in skill_history.values():
        if len(history["scores"]) < 2:
            continue
        first_score, recent_score = history["scores"][0], history["scores"][-1]
        skill_trends.append(
            {
                "skill": history["name"],
                "initial_score": first_score,
                "recent_score": recent_score,
                "change": recent_score - first_score,
                "direction": "improved"
                if recent_score > first_score
                else "declined"
                if recent_score < first_score
                else "steady",
            }
        )
    skill_trends.sort(key=lambda item: (item["change"], item["skill"].casefold()), reverse=True)

    rankable_skills = sorted(skill_metrics, key=lambda item: (item["score"], item["name"].casefold()))
    strongest = next((item for item in reversed(rankable_skills) if item["level"]), None)
    weakest = rankable_skills[0] if rankable_skills else None

    activity_days = period_days[period]
    activity_start = today - timedelta(days=activity_days - 1)
    activity_rows = db.execute(
        "SELECT date(created_at) AS activity_date, COUNT(*) AS count FROM activities "
        "WHERE user_id=? AND date(created_at)>=? AND date(created_at)<=? "
        "GROUP BY date(created_at)",
        (user_id, activity_start.isoformat(), today.isoformat()),
    ).fetchall()
    activity_counts = {row["activity_date"]: row["count"] for row in activity_rows}
    activity_heatmap = []
    for offset in range(activity_days):
        day = activity_start + timedelta(days=offset)
        count = activity_counts.get(day.isoformat(), 0)
        activity_heatmap.append(
            {
                "date": day.isoformat(),
                "label": day.strftime("%a, %b %d"),
                "count": count,
                "intensity": min(count, 4),
            }
        )

    week_start = today - timedelta(days=6)
    week_rows = db.execute(
        "SELECT date(created_at) AS activity_date, COUNT(*) AS count FROM activities "
        "WHERE user_id=? AND date(created_at)>=? AND date(created_at)<=? "
        "GROUP BY date(created_at)",
        (user_id, week_start.isoformat(), today.isoformat()),
    ).fetchall()
    week_counts = {row["activity_date"]: row["count"] for row in week_rows}
    recorded_activity = [
        {
            "date": (week_start + timedelta(days=offset)).isoformat(),
            "label": (week_start + timedelta(days=offset)).strftime("%a"),
            "count": week_counts.get((week_start + timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(7)
    ]
    timeline_rows = db.execute(
        "SELECT message, created_at FROM activities WHERE user_id=? AND date(created_at)>=? "
        "AND date(created_at)<=? ORDER BY created_at DESC, id DESC LIMIT 12",
        (user_id, period_start.isoformat(), today.isoformat()),
    ).fetchall()

    breakdown = [
        {"label": "Technical skills", "value": analysis["readiness"] if analysis["role"] else None},
        {"label": "Aptitude", "value": category_averages.get("Aptitude")},
        {"label": "Communication", "value": category_averages.get("Communication")},
        {"label": "Portfolio evidence", "value": data["evidence_map"]["coverage_percent"] if data["evidence_map"]["total"] else None},
        {"label": "Learning plan", "value": data["task_progress"] if data["tasks"] else None},
        {"label": "Resume", "value": category_averages.get("Resume")},
        {"label": "Interview", "value": category_averages.get("Interview")},
    ]

    skill_distribution = {
        "Strong": sum(1 for item in skill_metrics if item["status"] == "Strong"),
        "Developing": sum(1 for item in skill_metrics if item["status"] in {"Developing", "Recorded"}),
        "Missing": sum(1 for item in skill_metrics if item["status"] == "Missing"),
    }

    data.update(
        {
            "skill_metrics": skill_metrics,
            "skill_distribution": skill_distribution,
            "assessments": assessments,
            "assessment_count": assessment_count,
            "assessment_average": assessment_average,
            "assessment_change": assessment_change,
            "confidence_average": confidence_average,
            "calibration": confidence_calibration(user_id, assessments),
            "retention": retention_monitor(user_id),
            "evidence_graph": evidence_relationship_graph(user_id, analysis),
            "journey_milestones": career_journey_timeline(user_id),
            "category_averages": category_averages,
            "monthly_assessments": monthly_assessments,
            "monthly_category_series": monthly_category_series,
            "assessment_chart": assessments[-8:],
            "skill_trends": skill_trends,
            "strongest_skill": strongest,
            "weakest_skill": weakest,
            "activity_heatmap": activity_heatmap,
            "recorded_activity": recorded_activity,
            "career_breakdown": breakdown,
            "weekly_goal": profile["weekly_task_goal"],
            "period": period,
            "period_label": {"30d": "30 days", "12w": "12 weeks", "90d": "90 days", "6m": "6 months", "12m": "12 months"}[period],
            "period_start": period_start.isoformat(),
            "period_days": period_days[period],
            "period_options": [("30d", "30 days"), ("12w", "12 weeks"), ("90d", "90 days"), ("6m", "6 months"), ("12m", "12 months")],
            "progress_timeline": [dict(row) for row in timeline_rows],
        }
    )
    return data


def faculty_has_student_access(faculty_id, student_id):
    db = get_db()
    return db.execute(
        "SELECT 1 FROM faculty_student_assignments a "
        "JOIN users f ON f.id=a.faculty_id AND f.role='faculty' "
        "JOIN users s ON s.id=a.student_id AND s.role='student' "
        "WHERE a.faculty_id=? AND a.student_id=?",
        (faculty_id, student_id),
    ).fetchone() is not None


def compare_roles(user_id, role_a, role_b):
    """Compare two career pathways side-by-side against the student's saved skills."""
    if role_a not in ROLE_SKILLS or role_b not in ROLE_SKILLS:
        return None
    db = get_db()
    skill_rows = db.execute(
        "SELECT name, level FROM skills WHERE user_id=?", (user_id,)
    ).fetchall()
    current = {row["name"].casefold(): int(row["level"]) for row in skill_rows}

    def summarize(role):
        reqs = ROLE_SKILLS[role]
        items = []
        scores = []
        for name, target, why in reqs:
            lvl = current.get(name.casefold(), 0)
            score = round(min(lvl / target, 1) * 100) if target else 0
            scores.append(score)
            items.append(
                {
                    "name": name,
                    "current_level": LEVEL_LABELS.get(lvl, "Not added"),
                    "target_level": LEVEL_LABELS[target],
                    "level": lvl,
                    "target": target,
                    "score": score,
                    "status": "Strong" if lvl >= target else ("Developing" if lvl else "Missing"),
                    "reason": why,
                }
            )
        return {
            "role": role,
            "description": ROLE_DESCRIPTIONS[role],
            "readiness": round(sum(scores) / len(scores)) if scores else 0,
            "skills": items,
            "skill_names": {name for name, _t, _w in reqs},
        }

    left = summarize(role_a)
    right = summarize(role_b)
    shared = sorted(left["skill_names"] & right["skill_names"])
    only_a = sorted(left["skill_names"] - right["skill_names"])
    only_b = sorted(right["skill_names"] - left["skill_names"])
    return {
        "role_a": {k: v for k, v in left.items() if k != "skill_names"},
        "role_b": {k: v for k, v in right.items() if k != "skill_names"},
        "shared_skills": shared,
        "only_in_a": only_a,
        "only_in_b": only_b,
        "readiness_gap": left["readiness"] - right["readiness"],
    }


def faculty_dashboard_data(faculty_id):
    """Aggregate class-wise student analytics for assigned students only (no N+1 loops)."""
    db = get_db()
    students_rows = db.execute(
        "SELECT u.id, u.name, u.email, u.created_at, p.college, p.degree, p.year_semester, p.career_goal, p.weekly_task_goal "
        "FROM faculty_student_assignments a "
        "JOIN users f ON f.id=a.faculty_id AND f.role='faculty' "
        "JOIN users u ON u.id=a.student_id AND u.role='student' "
        "JOIN profiles p ON p.user_id=u.id "
        "WHERE a.faculty_id=? ORDER BY u.name COLLATE NOCASE",
        (faculty_id,),
    ).fetchall()

    today = date.today()
    today_iso = today.isoformat()
    student_ids = [row["id"] for row in students_rows]
    if not student_ids:
        return {
            "students": [],
            "support_queue": [],
            "total_students": 0,
            "avg_readiness": 0,
            "support_count": 0,
            "total_projects": 0,
            "role_distribution": [],
            "readiness_buckets": {"0-39%": 0, "40-69%": 0, "70-100%": 0},
            "top_gaps": [],
            "assessment_trends": [],
        }

    placeholders = ",".join("?" for _ in student_ids)

    # Bulk-load role requirements, skills, assessment stats, task counts, and project counts.
    role_req_map = {}
    for r in db.execute("SELECT role, skill_name, target_level FROM role_skills").fetchall():
        role_req_map.setdefault(r["role"], []).append((r["skill_name"], int(r["target_level"])))

    skills_by_student = {}
    for s in db.execute(
        f"SELECT user_id, name, level, last_practiced_on FROM skills WHERE user_id IN ({placeholders})",
        tuple(student_ids),
    ).fetchall():
        skills_by_student.setdefault(s["user_id"], []).append(s)

    assess_by_student = {
        r["user_id"]: (r["count"], round(r["avg_score"]) if r["avg_score"] is not None else None)
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS count, AVG(score) AS avg_score FROM assessments "
            f"WHERE user_id IN ({placeholders}) GROUP BY user_id",
            tuple(student_ids),
        ).fetchall()
    }

    task_stats_by_student = {}
    for r in db.execute(
        f"SELECT user_id, completed, due_date FROM tasks WHERE user_id IN ({placeholders})",
        tuple(student_ids),
    ).fetchall():
        st = task_stats_by_student.setdefault(r["user_id"], {"open": 0, "done": 0, "overdue": 0})
        if r["completed"]:
            st["done"] += 1
        else:
            st["open"] += 1
            if r["due_date"] and r["due_date"] < today_iso:
                st["overdue"] += 1

    projects_by_student = {
        r["user_id"]: r["c"]
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS c FROM projects WHERE user_id IN ({placeholders}) GROUP BY user_id",
            tuple(student_ids),
        ).fetchall()
    }

    students = []
    role_counts = {}
    missing_skill_counts = {}
    readiness_buckets = {"0-39%": 0, "40-69%": 0, "70-100%": 0}

    for row in students_rows:
        sid = row["id"]
        role = row["career_goal"] or "Undeclared"
        role_counts[role] = role_counts.get(role, 0) + 1

        st_skills = skills_by_student.get(sid, [])
        by_name = {sk["name"].casefold(): int(sk["level"]) for sk in st_skills}
        reqs = role_req_map.get(row["career_goal"], [])
        if reqs:
            scores = []
            for sname, target in reqs:
                lvl = by_name.get(sname.casefold(), 0)
                if lvl == 0:
                    missing_skill_counts[sname] = missing_skill_counts.get(sname, 0) + 1
                scores.append(min(lvl / target, 1) * 100 if target else 0)
            readiness = round(sum(scores) / len(scores))
        else:
            readiness = 0

        if readiness < 40:
            readiness_buckets["0-39%"] += 1
        elif readiness < 70:
            readiness_buckets["40-69%"] += 1
        else:
            readiness_buckets["70-100%"] += 1

        assess_count, avg_score = assess_by_student.get(sid, (0, None))
        t_stats = task_stats_by_student.get(sid, {"open": 0, "done": 0, "overdue": 0})
        overdue = t_stats["overdue"]
        open_tasks = t_stats["open"]
        completed_tasks = t_stats["done"]
        project_count = projects_by_student.get(sid, 0)

        retention_due = 0
        for sk in st_skills:
            if sk["last_practiced_on"]:
                try:
                    if (today - date.fromisoformat(sk["last_practiced_on"])).days >= 14:
                        retention_due += 1
                except ValueError:
                    pass

        support_reasons = []
        if not row["career_goal"]:
            support_reasons.append("No career goal set")
        elif readiness < 45:
            support_reasons.append(f"Low readiness ({readiness}%)")
        if overdue > 0:
            support_reasons.append(f"{overdue} overdue task(s)")
        if avg_score is not None and avg_score < 60:
            support_reasons.append(f"Low assessment avg ({avg_score}%)")
        if retention_due >= 2:
            support_reasons.append(f"{retention_due} skills need review")

        students.append(
            {
                "id": sid,
                "name": row["name"],
                "email": row["email"],
                "college": row["college"],
                "degree": row["degree"],
                "year_semester": row["year_semester"],
                "career_goal": row["career_goal"],
                "readiness": readiness,
                "assessment_count": assess_count,
                "assessment_avg": avg_score,
                "overdue_tasks": overdue,
                "open_tasks": open_tasks,
                "completed_tasks": completed_tasks,
                "project_count": project_count,
                "retention_due": retention_due,
                "needs_support": bool(support_reasons),
                "support_reasons": support_reasons,
            }
        )

    # SECURITY FIX: scope monthly cohort trend STRICTLY to students assigned to this faculty member.
    monthly_cohort = db.execute(
        "SELECT SUBSTR(a.taken_on, 1, 7) AS month, AVG(a.score) AS avg_score, COUNT(*) AS count "
        "FROM assessments a "
        "JOIN users u ON u.id=a.user_id AND u.role='student' "
        "JOIN faculty_student_assignments fsa ON fsa.student_id=u.id AND fsa.faculty_id=? "
        "GROUP BY SUBSTR(a.taken_on, 1, 7) ORDER BY month DESC LIMIT 6",
        (faculty_id,),
    ).fetchall()
    assessment_trend_points = [
        {"month": r["month"], "avg_score": round(r["avg_score"]), "count": r["count"]}
        for r in reversed(monthly_cohort)
    ]

    top_gaps = sorted(missing_skill_counts.items(), key=lambda x: (-x[1], x[0]))[:8]
    total_students = len(students)
    avg_readiness = round(sum(s["readiness"] for s in students) / total_students) if total_students else 0
    support_queue = [s for s in students if s["needs_support"]]
    support_queue.sort(key=lambda s: (-len(s["support_reasons"]), s["readiness"]))

    return {
        "students": students,
        "support_queue": support_queue,
        "total_students": total_students,
        "avg_readiness": avg_readiness,
        "support_count": len(support_queue),
        "total_projects": sum(s["project_count"] for s in students),
        "role_distribution": [{"role": k, "count": v} for k, v in sorted(role_counts.items(), key=lambda x: -x[1])],
        "readiness_buckets": readiness_buckets,
        "top_gaps": [{"skill": k, "count": v} for k, v in top_gaps],
        "assessment_trends": assessment_trend_points,
    }


def faculty_student_detail(faculty_id, student_id):
    """Build complete individual student report for authorized faculty view."""
    db = get_db()
    if not faculty_has_student_access(faculty_id, student_id):
        return None
    user = db.execute("SELECT id, name, email, role FROM users WHERE id=? AND role='student'", (student_id,)).fetchone()
    if not user:
        return None
    data = analytics_data(student_id, "12w")
    projects = [
        {**dict(row), "selected_skill_names": _decode_json_list(row["skill_names"])}
        for row in db.execute("SELECT * FROM projects WHERE user_id=? ORDER BY id DESC", (student_id,)).fetchall()
    ]
    certifications = [
        {**dict(row), "selected_skill_names": _decode_json_list(row["skill_names"])}
        for row in db.execute("SELECT * FROM certifications WHERE user_id=? ORDER BY id DESC", (student_id,)).fetchall()
    ]
    feedback = [
        dict(row)
        for row in db.execute(
            "SELECT f.*, u.name AS faculty_name FROM faculty_feedback f "
            "JOIN users u ON u.id=f.faculty_id WHERE f.student_id=? ORDER BY f.id DESC",
            (student_id,),
        ).fetchall()
    ]
    data.update(
        {
            "student": dict(user),
            "projects": projects,
            "certifications": certifications,
            "feedback_history": feedback,
            "skills_detailed": skill_management_data(student_id),
        }
    )
    return data


def student_public_portfolio(user_id):
    """Return read-only public portfolio ONLY when student has opted in via public_portfolio=1."""
    db = get_db()
    profile = get_profile(user_id)
    if not profile or profile["role"] != "student" or not profile["public_portfolio"]:
        return None
    analysis = analyze_readiness(user_id)
    skills = db.execute(
        "SELECT name, level FROM skills WHERE user_id=? ORDER BY level DESC, name COLLATE NOCASE",
        (user_id,),
    ).fetchall()
    projects = [
        {**dict(row), "selected_skill_names": _decode_json_list(row["skill_names"])}
        for row in db.execute(
            "SELECT name, description, technologies, link, demo_link, image_url, skill_names, completion_date, status "
            "FROM projects WHERE user_id=? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    ]
    certifications = [
        {**dict(row), "selected_skill_names": _decode_json_list(row["skill_names"])}
        for row in db.execute(
            "SELECT name, issuer, issue_date, link, skill_names FROM certifications WHERE user_id=? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    ]
    return {
        "profile": dict(profile),
        "analysis": analysis,
        "skills": [{"name": r["name"], "level_label": LEVEL_LABELS[r["level"]]} for r in skills],
        "projects": projects,
        "certifications": certifications,
    }
