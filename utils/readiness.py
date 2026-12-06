from typing import Dict, List


COMMON_TECH_SKILLS = {
    "python", "java", "c", "c++", "javascript", "typescript", "sql", "mysql",
    "postgresql", "mongodb", "flask", "django", "spring", "spring boot", "react",
    "angular", "node", "node.js", "html", "css", "bootstrap", "git", "docker",
    "kubernetes", "aws", "azure", "linux", "rest", "api", "data structures",
    "algorithms", "machine learning", "data analysis", "pandas", "numpy",
    "selenium", "testing", "ci/cd", "embedded c", "iot", "autocad", "solidworks",
    "go", "golang", "microservices", "cloud",
}


def compute_readiness_score(profile, applications=None, opportunities=None) -> Dict:
    """
    Compute a deterministic 0-100 Placement Readiness Scorecard across 5 pillars:
    1. Academic CGPA (25 pts)
    2. Backlog Clearance (20 pts)
    3. Resume Verification (20 pts)
    4. Technical Skills Breadth (20 pts)
    5. Campus Drive Activity (15 pts)
    """
    applications = applications or []
    opportunities = opportunities or []

    # 1. CGPA Score (25 pts)
    cgpa = max(0.0, min(10.0, float(profile.cgpa or 0.0)))
    cgpa_pts = round((cgpa / 10.0) * 25.0, 1)

    # 2. Backlogs Score (20 pts)
    backlogs = int(profile.active_backlogs or 0)
    if backlogs == 0:
        backlog_pts = 20.0
    elif backlogs == 1:
        backlog_pts = 10.0
    else:
        backlog_pts = 0.0

    # 3. Resume Score (20 pts)
    has_resume = bool(profile.resume_filename)
    resume_pts = 20.0 if has_resume else 0.0

    # 4. Skills Breadth (20 pts — 4 pts per distinct skill up to 5 skills)
    raw_skills = [s.strip() for s in (profile.skills or "").split(",") if s.strip()]
    unique_skills = []
    seen = set()
    for sk in raw_skills:
        low = sk.lower()
        if low not in seen:
            seen.add(low)
            unique_skills.append(sk)
    matched_known = [s for s in unique_skills if s.lower() in COMMON_TECH_SKILLS]
    effective_skill_count = len(unique_skills)
    skills_pts = float(min(effective_skill_count, 5) * 4)

    # 5. Drive Activity & Outcomes (15 pts)
    app_count = len(applications)
    progressed = sum(
        1 for a in applications if a.status in {"Shortlisted", "Interview Scheduled", "Selected"}
    )
    activity_pts = float(min(app_count, 3) * 3 + min(progressed, 2) * 3)
    activity_pts = min(15.0, activity_pts)

    total_score = int(round(cgpa_pts + backlog_pts + resume_pts + skills_pts + activity_pts))
    total_score = max(0, min(100, total_score))

    if total_score >= 80:
        grade_label = "Placement Ready"
        badge_class = "bg-success"
    elif total_score >= 60:
        grade_label = "Competitive"
        badge_class = "bg-primary"
    elif total_score >= 40:
        grade_label = "Needs Attention"
        badge_class = "bg-warning text-dark"
    else:
        grade_label = "Action Required"
        badge_class = "bg-danger"

    breakdown = [
        {
            "label": "Academic CGPA",
            "score": round(cgpa_pts, 1),
            "max": 25,
            "pct": int((cgpa_pts / 25.0) * 100),
            "color": "bg-primary",
            "detail": f"CGPA {cgpa:.2f} / 10.00",
        },
        {
            "label": "Backlog Clearance",
            "score": int(backlog_pts),
            "max": 20,
            "pct": int((backlog_pts / 20.0) * 100),
            "color": "bg-success" if backlogs == 0 else ("bg-warning" if backlogs == 1 else "bg-danger"),
            "detail": f"{backlogs} active backlog(s)",
        },
        {
            "label": "Resume Readiness",
            "score": int(resume_pts),
            "max": 20,
            "pct": 100 if has_resume else 0,
            "color": "bg-success" if has_resume else "bg-danger",
            "detail": "Verified file uploaded" if has_resume else "Not uploaded yet",
        },
        {
            "label": "Technical Skills",
            "score": int(skills_pts),
            "max": 20,
            "pct": int((skills_pts / 20.0) * 100),
            "color": "bg-info",
            "detail": f"{effective_skill_count} skill(s) listed ({len(matched_known)} core tech)",
        },
        {
            "label": "Drive Engagement",
            "score": int(activity_pts),
            "max": 15,
            "pct": int((activity_pts / 15.0) * 100),
            "color": "bg-indigo" if False else "bg-primary",
            "detail": f"{app_count} application(s), {progressed} shortlisted/progressed",
        },
    ]

    recommendations: List[str] = []
    if not has_resume:
        recommendations.append("Upload a .pdf or .docx resume to unlock eligibility and gain +20 readiness points.")
    if backlogs > 0:
        recommendations.append(
            f"Clear your {backlogs} active backlog(s) to unlock strict 0-backlog product & Dream drives (+{int(20 - backlog_pts)} pts)."
        )
    if effective_skill_count < 5:
        needed = 5 - effective_skill_count
        recommendations.append(
            f"Add {needed} more verified technical skill(s) (e.g., Git, REST APIs, Cloud, DSA) to maximize your skills score."
        )
    if cgpa < 7.5:
        recommendations.append(
            "Target CGPA ≥ 7.50 to qualify for higher-tier FinTech and Dream placement drives."
        )
    if app_count == 0 and has_resume:
        recommendations.append("Apply to eligible open drives in the Opportunities feed to boost drive engagement.")
    if not recommendations:
        recommendations.append("Strong profile! Keep tailoring your resume and track upcoming interview rounds.")

    return {
        "total_score": total_score,
        "grade_label": grade_label,
        "badge_class": badge_class,
        "breakdown": breakdown,
        "recommendations": recommendations,
        "skill_count": effective_skill_count,
    }
