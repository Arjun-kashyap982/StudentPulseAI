from datetime import date, timedelta

from .db import get_db


LEVEL_LABELS = {1: "Beginner", 2: "Intermediate", 3: "Advanced"}


def get_profile(user_id):
    return get_db().execute(
        "SELECT u.name, u.email, p.* FROM users u JOIN profiles p ON p.user_id=u.id WHERE u.id=?",
        (user_id,),
    ).fetchone()


def analyze_readiness(user_id):
    db = get_db()
    profile = get_profile(user_id)
    role = profile["career_goal"] if profile else ""
    requirements = db.execute(
        "SELECT skill_name, target_level, explanation FROM role_skills WHERE role=? ORDER BY skill_name",
        (role,),
    ).fetchall()
    student_skills = db.execute(
        "SELECT name, level, evidence FROM skills WHERE user_id=?", (user_id,)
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
                "score": min(level / target, 1) * 100 if target else 0,
            }
        )
    readiness = round(sum(item["score"] for item in analysis) / len(analysis)) if analysis else 0
    return {"role": role, "skills": analysis, "readiness": readiness}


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
            action = "Build a small project" if db.execute(
                "SELECT 1 FROM projects WHERE user_id=? LIMIT 1", (user_id,)
            ).fetchone() else "Try a guided practice exercise"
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
            "completed": weekly_counts.get(
                (week_start + timedelta(days=offset)).isoformat(), 0
            ),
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
    achievements = [
        {"title": "First skill", "description": "Recorded a skill", "unlocked": skill_count >= 1},
        {"title": "Skill builder", "description": "Recorded 5 or more skills", "unlocked": skill_count >= 5},
        {"title": "First milestone", "description": "Completed a growth task", "unlocked": completed >= 1},
        {"title": "Project creator", "description": "Added portfolio evidence", "unlocked": project_count >= 1},
        {"title": "Certified learner", "description": "Added a certification", "unlocked": certificate_count >= 1},
    ]
    return {
        "profile": profile,
        "analysis": analysis,
        "recommendations": recommendations(user_id, analysis),
        "tasks": tasks,
        "completed": completed,
        "pending": len(tasks) - completed,
        "task_progress": round(completed / len(tasks) * 100) if tasks else 0,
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
        "achievements": achievements,
    }
