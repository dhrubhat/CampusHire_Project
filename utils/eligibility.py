from datetime import date
from typing import Dict, List, Tuple

from utils.policy import evaluate_offer_policy


def evaluate_eligibility(profile, opportunity) -> Tuple[bool, List[Dict]]:
    """
    Eligibility Gap & 'Why-Not-Eligible' Explainer + Offer-Cap Policy Check.
    Compares a StudentProfile against an Opportunity's criteria and returns
    (is_eligible, list_of_per_rule_checks).
    """
    checks: List[Dict] = []

    # 1. CGPA check
    if profile.cgpa >= opportunity.min_cgpa:
        checks.append({
            "rule": "CGPA",
            "passed": True,
            "detail": f"Your CGPA: {profile.cgpa:.2f} / {opportunity.min_cgpa:.2f} required — Passed",
        })
    else:
        gap = opportunity.min_cgpa - profile.cgpa
        checks.append({
            "rule": "CGPA",
            "passed": False,
            "detail": f"Your CGPA: {profile.cgpa:.2f} / {opportunity.min_cgpa:.2f} required — Short by {gap:.2f}",
        })

    # 2. Branch check
    allowed_raw = (opportunity.eligible_branches or "ALL").strip().upper()
    allowed_list = [b.strip() for b in allowed_raw.split(",") if b.strip()]
    student_branch = (profile.branch or "").strip().upper()
    branch_ok = ("ALL" in allowed_list) or (student_branch in allowed_list)
    if branch_ok:
        checks.append({
            "rule": "Branch",
            "passed": True,
            "detail": f"Your Branch: {student_branch} (Allowed: {allowed_raw}) — Passed",
        })
    else:
        checks.append({
            "rule": "Branch",
            "passed": False,
            "detail": f"Your Branch: {student_branch} (Allowed: {allowed_raw}) — Branch not eligible",
        })

    # 3. Active Backlogs check
    if profile.active_backlogs <= opportunity.max_backlogs:
        checks.append({
            "rule": "Active Backlogs",
            "passed": True,
            "detail": f"Your Backlogs: {profile.active_backlogs} / {opportunity.max_backlogs} max allowed — Passed",
        })
    else:
        excess = profile.active_backlogs - opportunity.max_backlogs
        checks.append({
            "rule": "Active Backlogs",
            "passed": False,
            "detail": f"Your Backlogs: {profile.active_backlogs} / {opportunity.max_backlogs} max allowed — Exceeds by {excess}",
        })

    # 4. Graduation Year check
    if profile.graduation_year == opportunity.eligible_grad_year:
        checks.append({
            "rule": "Graduation Year",
            "passed": True,
            "detail": f"Your Year: {profile.graduation_year} / {opportunity.eligible_grad_year} required — Passed",
        })
    else:
        checks.append({
            "rule": "Graduation Year",
            "passed": False,
            "detail": f"Your Year: {profile.graduation_year} / {opportunity.eligible_grad_year} required — Year mismatch",
        })

    # 5. Resume check
    if profile.resume_filename:
        checks.append({
            "rule": "Resume",
            "passed": True,
            "detail": f"{profile.resume_filename} uploaded — Passed",
        })
    else:
        checks.append({
            "rule": "Resume",
            "passed": False,
            "detail": "No resume uploaded (.pdf / .docx required in Profile)",
        })

    # 6. Deadline check
    if opportunity.deadline >= date.today():
        checks.append({
            "rule": "Deadline",
            "passed": True,
            "detail": f"Open until {opportunity.deadline.strftime('%Y-%m-%d')} — Passed",
        })
    else:
        checks.append({
            "rule": "Deadline",
            "passed": False,
            "detail": f"Deadline passed on {opportunity.deadline.strftime('%Y-%m-%d')}",
        })

    # 7. Automated Offer-Cap & Dream-Company Policy check
    _, policy_check = evaluate_offer_policy(profile, opportunity)
    checks.append(policy_check)

    is_eligible = all(item["passed"] for item in checks)
    return is_eligible, checks
