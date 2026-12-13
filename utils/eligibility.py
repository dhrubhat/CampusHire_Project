from datetime import date
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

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
            "expected": f">= {opportunity.min_cgpa:.2f}",
            "actual": f"{profile.cgpa:.2f}",
            "detail": f"Your CGPA: {profile.cgpa:.2f} / {opportunity.min_cgpa:.2f} required — Passed",
        })
    else:
        gap = opportunity.min_cgpa - profile.cgpa
        checks.append({
            "rule": "CGPA",
            "passed": False,
            "expected": f">= {opportunity.min_cgpa:.2f}",
            "actual": f"{profile.cgpa:.2f}",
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
            "expected": allowed_raw,
            "actual": student_branch,
            "detail": f"Your Branch: {student_branch} (Allowed: {allowed_raw}) — Passed",
        })
    else:
        checks.append({
            "rule": "Branch",
            "passed": False,
            "expected": allowed_raw,
            "actual": student_branch,
            "detail": f"Your Branch: {student_branch} (Allowed: {allowed_raw}) — Branch not eligible",
        })

    # 3. Active Backlogs check
    if profile.active_backlogs <= opportunity.max_backlogs:
        checks.append({
            "rule": "Active Backlogs",
            "passed": True,
            "expected": f"<= {opportunity.max_backlogs}",
            "actual": f"{profile.active_backlogs}",
            "detail": f"Your Backlogs: {profile.active_backlogs} / {opportunity.max_backlogs} max allowed — Passed",
        })
    else:
        excess = profile.active_backlogs - opportunity.max_backlogs
        checks.append({
            "rule": "Active Backlogs",
            "passed": False,
            "expected": f"<= {opportunity.max_backlogs}",
            "actual": f"{profile.active_backlogs}",
            "detail": f"Your Backlogs: {profile.active_backlogs} / {opportunity.max_backlogs} max allowed — Exceeds by {excess}",
        })

    # 4. Graduation Year check
    if profile.graduation_year == opportunity.eligible_grad_year:
        checks.append({
            "rule": "Graduation Year",
            "passed": True,
            "expected": f"{opportunity.eligible_grad_year}",
            "actual": f"{profile.graduation_year}",
            "detail": f"Your Year: {profile.graduation_year} / {opportunity.eligible_grad_year} required — Passed",
        })
    else:
        checks.append({
            "rule": "Graduation Year",
            "passed": False,
            "expected": f"{opportunity.eligible_grad_year}",
            "actual": f"{profile.graduation_year}",
            "detail": f"Your Year: {profile.graduation_year} / {opportunity.eligible_grad_year} required — Year mismatch",
        })

    # 5. Resume check
    if profile.resume_filename:
        checks.append({
            "rule": "Resume",
            "passed": True,
            "expected": "Uploaded",
            "actual": profile.resume_filename,
            "detail": f"{profile.resume_filename} uploaded — Passed",
        })
    else:
        checks.append({
            "rule": "Resume",
            "passed": False,
            "expected": "Uploaded",
            "actual": "Missing",
            "detail": "No resume uploaded (.pdf / .docx required in Profile)",
        })

    # 6. Deadline check
    if opportunity.deadline >= date.today():
        checks.append({
            "rule": "Deadline",
            "passed": True,
            "expected": f">= {date.today().strftime('%Y-%m-%d')}",
            "actual": opportunity.deadline.strftime('%Y-%m-%d'),
            "detail": f"Open until {opportunity.deadline.strftime('%Y-%m-%d')} — Passed",
        })
    else:
        checks.append({
            "rule": "Deadline",
            "passed": False,
            "expected": f">= {date.today().strftime('%Y-%m-%d')}",
            "actual": opportunity.deadline.strftime('%Y-%m-%d'),
            "detail": f"Deadline passed on {opportunity.deadline.strftime('%Y-%m-%d')}",
        })

    # 7. Automated Offer-Cap & Dream-Company Policy check
    _, policy_check = evaluate_offer_policy(profile, opportunity)
    checks.append(policy_check)

    is_eligible = all(item["passed"] for item in checks)
    return is_eligible, checks


def evaluate_eligibility_structured(profile, opportunity) -> Dict[str, Any]:
    """Structured eligibility result: {eligible: bool, reasons: [{rule, expected, actual, passed, detail}]}."""
    eligible, reasons = evaluate_eligibility(profile, opportunity)
    return {"eligible": eligible, "reasons": reasons}


def simulate(
    student,
    overrides: Optional[Dict[str, Any]] = None,
    opportunities: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """
    Read-only What-If Eligibility Simulator.
    Re-runs eligibility using overridden values (e.g. cgpa, active_backlogs, branch, graduation_year)
    without mutating the student model or persisting anything to the database.
    """
    from models import Opportunity

    overrides = overrides or {}
    if opportunities is None:
        opportunities = Opportunity.query.filter_by(is_open=True).order_by(Opportunity.deadline.asc()).all()

    sim_profile = SimpleNamespace(
        id=student.id,
        cgpa=float(overrides.get("cgpa", student.cgpa)),
        branch=str(overrides.get("branch", student.branch)),
        active_backlogs=int(overrides.get("active_backlogs", student.active_backlogs)),
        graduation_year=int(overrides.get("graduation_year", student.graduation_year)),
        resume_filename=overrides.get("resume_filename", student.resume_filename) or "simulated_resume.pdf",
    )

    currently_eligible = []
    simulated_eligible = []
    unlocked = []

    for opp in opportunities:
        curr_ok, _ = evaluate_eligibility(student, opp)
        sim_ok, sim_reasons = evaluate_eligibility(sim_profile, opp)
        if curr_ok:
            currently_eligible.append(opp)
        if sim_ok:
            simulated_eligible.append(opp)
        if not curr_ok and sim_ok:
            unlocked.append({"opportunity": opp, "reasons": sim_reasons})

    return {
        "overrides": {
            "cgpa": sim_profile.cgpa,
            "active_backlogs": sim_profile.active_backlogs,
            "branch": sim_profile.branch,
            "graduation_year": sim_profile.graduation_year,
        },
        "currently_eligible": currently_eligible,
        "simulated_eligible": simulated_eligible,
        "unlocked": unlocked,
    }
