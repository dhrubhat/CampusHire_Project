from datetime import datetime, timedelta
from typing import Tuple, Optional


def _parse_result_deadline(raw: str, fallback_date) -> datetime:
    cleaned = (raw or "").strip()
    if cleaned:
        for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(cleaned, fmt)
            except ValueError:
                continue
    return datetime.combine(fallback_date + timedelta(days=7), datetime.min.time().replace(hour=18, minute=0))
from flask import Request
from campushire.extensions import db
from campushire.models import Company, Opportunity
from utils.policy import infer_drive_tier, parse_ctc_lpa


def create_opportunity_from_form(req: Request, company: Company) -> Tuple[Optional[Opportunity], str]:
    """Validate and persist a new Opportunity for a given Company."""
    title = req.form.get("title", "").strip()
    drive_type = req.form.get("drive_type", "Internship").strip()
    drive_type = drive_type if drive_type in {"Internship", "Placement"} else "Internship"
    ctc_or_stipend = req.form.get("ctc_or_stipend", "").strip()
    eligible_branches = req.form.get("eligible_branches", "ALL").strip().upper() or "ALL"
    description = req.form.get("description", "").strip() or "Campus recruitment drive."
    deadline_raw = req.form.get("deadline", "").strip()
    explicit_tier = req.form.get("drive_tier", "").strip()
    ctc_lpa_raw = req.form.get("ctc_lpa", "").strip()

    try:
        min_cgpa = float(req.form.get("min_cgpa", 0))
        max_backlogs = int(req.form.get("max_backlogs", 0))
        eligible_grad_year = int(req.form.get("eligible_grad_year", 2026))
        deadline = datetime.strptime(deadline_raw, "%Y-%m-%d").date()
        ctc_lpa = float(ctc_lpa_raw) if ctc_lpa_raw else parse_ctc_lpa(ctc_or_stipend)
    except ValueError:
        return None, "Please provide valid numeric criteria and a valid deadline date."

    if not all([title, ctc_or_stipend]):
        return None, "Role title and package/stipend are required."

    if not (0.0 <= min_cgpa <= 10.0) or max_backlogs < 0 or ctc_lpa < 0:
        return None, "Min CGPA must be between 0.0 and 10.0, and Max Backlogs / CTC cannot be negative."

    drive_tier = infer_drive_tier(drive_type, ctc_lpa, explicit_tier)

    result_deadline = _parse_result_deadline(req.form.get("result_deadline", ""), deadline)

    opp = Opportunity(
        company_id=company.id,
        title=title,
        drive_type=drive_type,
        drive_tier=drive_tier,
        ctc_or_stipend=ctc_or_stipend,
        ctc_lpa=ctc_lpa,
        description=description,
        min_cgpa=min_cgpa,
        eligible_branches=eligible_branches,
        eligible_grad_year=eligible_grad_year,
        max_backlogs=max_backlogs,
        deadline=deadline,
        result_deadline=result_deadline,
        is_open=True,
    )
    db.session.add(opp)
    db.session.commit()
    return opp, f"Drive published: {company.name} — {opp.title}"


def update_opportunity_from_form(req: Request, opp: Opportunity) -> Tuple[bool, str]:
    """Validate and update an existing Opportunity."""
    title = req.form.get("title", opp.title).strip()
    drive_type = req.form.get("drive_type", opp.drive_type).strip()
    drive_type = drive_type if drive_type in {"Internship", "Placement"} else opp.drive_type
    ctc_or_stipend = req.form.get("ctc_or_stipend", opp.ctc_or_stipend).strip()
    eligible_branches = req.form.get("eligible_branches", opp.eligible_branches).strip().upper() or "ALL"
    description = req.form.get("description", opp.description).strip()
    explicit_tier = req.form.get("drive_tier", "").strip()
    ctc_lpa_raw = req.form.get("ctc_lpa", "").strip()

    try:
        min_cgpa = float(req.form.get("min_cgpa", opp.min_cgpa))
        max_backlogs = int(req.form.get("max_backlogs", opp.max_backlogs))
        eligible_grad_year = int(req.form.get("eligible_grad_year", opp.eligible_grad_year))
        deadline = datetime.strptime(req.form.get("deadline", ""), "%Y-%m-%d").date()
        if ctc_lpa_raw:
            ctc_lpa = float(ctc_lpa_raw)
        else:
            parsed = parse_ctc_lpa(ctc_or_stipend)
            ctc_lpa = parsed if parsed > 0 else (opp.ctc_lpa or 0.0)
    except ValueError:
        return False, "Invalid numeric criteria or deadline date."

    if not all([title, ctc_or_stipend]):
        return False, "Role title and package/stipend are required."

    if not (0.0 <= min_cgpa <= 10.0) or max_backlogs < 0 or ctc_lpa < 0:
        return False, "Min CGPA must be between 0.0 and 10.0, and Max Backlogs / CTC cannot be negative."

    opp.title = title
    opp.drive_type = drive_type
    opp.ctc_or_stipend = ctc_or_stipend
    opp.ctc_lpa = ctc_lpa
    opp.drive_tier = infer_drive_tier(drive_type, ctc_lpa, explicit_tier)
    opp.eligible_branches = eligible_branches
    opp.description = description
    opp.min_cgpa = min_cgpa
    opp.max_backlogs = max_backlogs
    opp.eligible_grad_year = eligible_grad_year
    opp.deadline = deadline
    if req.form.get("result_deadline", "").strip():
        opp.result_deadline = _parse_result_deadline(req.form.get("result_deadline", ""), deadline)
    db.session.commit()
    return True, "Drive details updated."
