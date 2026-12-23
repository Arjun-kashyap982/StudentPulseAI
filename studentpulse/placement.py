"""Phase 7: Placement Officer intelligence & batch-scoped analytics (zero N+1 loops)."""

from datetime import date

from .db import get_db


def _normalize_batch_token(value):
    """Collapse whitespace and casefold a batch identifier for exact comparison."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).casefold()


def _is_valid_grant_token(token):
    """Reject blank, whitespace-only, or wildcard batch tokens."""
    return bool(token) and "*" not in token


def _authorized_students(officer_id):
    """Return ONLY students matching exact, explicit batch grants for this placement officer."""
    db = get_db()
    raw_grants = db.execute(
        "SELECT department, graduation_year FROM placement_batch_access WHERE officer_id=?",
        (officer_id,),
    ).fetchall()
    if not raw_grants:
        return [], []

    valid_grants = []
    normalized_grants = []
    for grant in raw_grants:
        g_dept = _normalize_batch_token(grant["department"])
        g_grad = _normalize_batch_token(grant["graduation_year"])
        if not _is_valid_grant_token(g_dept) or not _is_valid_grant_token(g_grad):
            continue
        valid_grants.append(dict(grant))
        normalized_grants.append((g_dept, g_grad))

    if not normalized_grants:
        return [], []

    all_students = db.execute(
        "SELECT u.id, u.name, u.email, p.college, p.degree, p.year_semester, "
        "p.target_graduation, p.career_goal, p.weekly_task_goal "
        "FROM users u JOIN profiles p ON p.user_id=u.id "
        "WHERE u.role='student' ORDER BY u.name COLLATE NOCASE"
    ).fetchall()

    authorized = []
    for s in all_students:
        deg = _normalize_batch_token(s["degree"])
        grad = _normalize_batch_token(s["target_graduation"])
        if not deg or not grad:
            continue
        if any(deg == g_dept and grad == g_grad for g_dept, g_grad in normalized_grants):
            authorized.append(s)
    return authorized, valid_grants


def placement_dashboard_data(officer_id, role_filter="", min_readiness=0):
    """Aggregate batch-level readiness, skill gaps, trends, and role-wise student matching."""
    db = get_db()
    students_rows, grants = _authorized_students(officer_id)
    if not students_rows:
        return {
            "grants": grants,
            "total_students": 0,
            "avg_readiness": 0,
            "ready_count": 0,
            "needs_support_count": 0,
            "role_distribution": [],
            "readiness_buckets": {"0-39%": 0, "40-69%": 0, "70-100%": 0},
            "top_gaps": [],
            "readiness_trends": [],
            "students": [],
            "matched_students": [],
            "mentoring_recommendations": [],
        }

    ids = [r["id"] for r in students_rows]
    placeholders = ",".join("?" for _ in ids)
    today_iso = date.today().isoformat()

    role_reqs = {}
    for r in db.execute("SELECT role, skill_name, target_level FROM role_skills").fetchall():
        role_reqs.setdefault(r["role"], []).append((r["skill_name"], int(r["target_level"])))

    skills_by_uid = {}
    for s in db.execute(
        f"SELECT user_id, name, level FROM skills WHERE user_id IN ({placeholders})",
        tuple(ids),
    ).fetchall():
        skills_by_uid.setdefault(s["user_id"], {})[s["name"].casefold()] = int(s["level"])

    assess_by_uid = {
        r["user_id"]: (r["cnt"], round(r["avg_s"]) if r["avg_s"] is not None else None)
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS cnt, AVG(score) AS avg_s FROM assessments "
            f"WHERE user_id IN ({placeholders}) GROUP BY user_id",
            tuple(ids),
        ).fetchall()
    }

    overdue_by_uid = {
        r["user_id"]: r["cnt"]
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS cnt FROM tasks "
            f"WHERE user_id IN ({placeholders}) AND completed=0 AND due_date<>'' AND due_date<? "
            f"GROUP BY user_id",
            (*ids, today_iso),
        ).fetchall()
    }

    projects_by_uid = {
        r["user_id"]: r["cnt"]
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS cnt FROM projects WHERE user_id IN ({placeholders}) GROUP BY user_id",
            tuple(ids),
        ).fetchall()
    }

    jobs_by_uid = {
        r["user_id"]: r["cnt"]
        for r in db.execute(
            f"SELECT user_id, COUNT(*) AS cnt FROM job_applications "
            f"WHERE user_id IN ({placeholders}) AND status IN ('applied', 'interview', 'offer') "
            f"GROUP BY user_id",
            tuple(ids),
        ).fetchall()
    }

    role_counts = {}
    gap_counts = {}
    buckets = {"0-39%": 0, "40-69%": 0, "70-100%": 0}
    students = []

    for row in students_rows:
        uid = row["id"]
        role = row["career_goal"] or "Undeclared"
        role_counts[role] = role_counts.get(role, 0) + 1
        by_name = skills_by_uid.get(uid, {})
        reqs = role_reqs.get(row["career_goal"], [])
        missing = []
        if reqs:
            scores = []
            for sname, target in reqs:
                lvl = by_name.get(sname.casefold(), 0)
                if lvl == 0:
                    gap_counts[sname] = gap_counts.get(sname, 0) + 1
                    missing.append(sname)
                scores.append(min(lvl / target, 1) * 100 if target else 0)
            readiness = round(sum(scores) / len(scores))
        else:
            readiness = 0

        if readiness < 40:
            buckets["0-39%"] += 1
        elif readiness < 70:
            buckets["40-69%"] += 1
        else:
            buckets["70-100%"] += 1

        a_cnt, a_avg = assess_by_uid.get(uid, (0, None))
        students.append(
            {
                "id": uid,
                "name": row["name"],
                "email": row["email"],
                "degree": row["degree"] or "—",
                "target_graduation": row["target_graduation"] or "—",
                "career_goal": role,
                "readiness": readiness,
                "assessment_count": a_cnt,
                "assessment_avg": a_avg,
                "project_count": projects_by_uid.get(uid, 0),
                "active_applications": jobs_by_uid.get(uid, 0),
                "overdue_tasks": overdue_by_uid.get(uid, 0),
                "missing_skills": missing,
            }
        )

    trend_rows = db.execute(
        f"SELECT SUBSTR(taken_on, 1, 7) AS month, AVG(score) AS avg_score, COUNT(*) AS count "
        f"FROM assessments WHERE user_id IN ({placeholders}) "
        f"GROUP BY SUBSTR(taken_on, 1, 7) ORDER BY month DESC LIMIT 6",
        tuple(ids),
    ).fetchall()
    readiness_trends = [
        {"month": r["month"], "avg_score": round(r["avg_score"]), "count": r["count"]}
        for r in reversed(trend_rows)
    ]

    top_gaps = [{"skill": k, "count": v} for k, v in sorted(gap_counts.items(), key=lambda x: (-x[1], x[0]))[:8]]
    rf = (role_filter or "").strip().casefold()
    matched = [
        s for s in students
        if (not rf or rf in s["career_goal"].casefold()) and s["readiness"] >= max(0, int(min_readiness or 0))
    ]
    matched.sort(key=lambda s: (-s["readiness"], s["name"].casefold()))

    mentoring_recs = []
    if top_gaps:
        mentoring_recs.append(f"Schedule a batch workshop on {top_gaps[0]['skill']} ({top_gaps[0]['count']} student(s) missing this skill).")
    undeclared = role_counts.get("Undeclared", 0)
    if undeclared:
        mentoring_recs.append(f"Follow up with {undeclared} student(s) who have not declared a target career pathway yet.")
    low_ready = buckets["0-39%"]
    if low_ready:
        mentoring_recs.append(f"Prioritize 1-on-1 mentoring for {low_ready} student(s) below 40% readiness.")
    if not mentoring_recs:
        mentoring_recs.append("Batch readiness signals look healthy — focus on mock interviews and active job applications.")

    total = len(students)
    return {
        "grants": grants,
        "total_students": total,
        "avg_readiness": round(sum(s["readiness"] for s in students) / total) if total else 0,
        "ready_count": buckets["70-100%"],
        "needs_support_count": buckets["0-39%"],
        "role_distribution": [{"role": k, "count": v} for k, v in sorted(role_counts.items(), key=lambda x: -x[1])],
        "readiness_buckets": buckets,
        "top_gaps": top_gaps,
        "readiness_trends": readiness_trends,
        "students": students,
        "matched_students": matched,
        "mentoring_recommendations": mentoring_recs,
    }
