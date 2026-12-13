from datetime import datetime
from typing import Dict, List, Tuple
from flask import Request
from campushire.extensions import db
from campushire.models import Application, InterviewSchedule
from campushire.services.email_notifier import notify_interview_scheduled
from campushire.services.notification_service import notify_application_status_change
from utils.scheduler import detect_student_interview_clashes


def build_applicants_interview_context(applicants: List[Application]) -> Dict[int, List[InterviewSchedule]]:
    """Build interview schedule maps for applicant review tables."""
    interviews_by_app = {}
    for app_row in applicants:
        interviews_by_app[app_row.id] = (
            InterviewSchedule.query.filter_by(application_id=app_row.id)
            .order_by(InterviewSchedule.start_time.asc())
            .all()
        )
    return interviews_by_app


def schedule_interview_for_application(req: Request, application: Application) -> Tuple[bool, str]:
    """Schedule an interview with Interview Clash Detection."""
    round_name = req.form.get("round_name", "Technical Interview").strip() or "Technical Interview"
    date_str = req.form.get("interview_date", "").strip()
    start_str = req.form.get("start_time", "").strip()
    end_str = req.form.get("end_time", "").strip()
    venue = req.form.get("venue", "Placement Seminar Hall").strip() or "Placement Seminar Hall"
    notes = req.form.get("notes", "").strip()[:255]

    try:
        start_dt = datetime.strptime(f"{date_str} {start_str}", "%Y-%m-%d %H:%M")
        end_dt = datetime.strptime(f"{date_str} {end_str}", "%Y-%m-%d %H:%M")
    except ValueError:
        return False, "Please provide a valid interview date, start time, and end time."

    if end_dt <= start_dt:
        return False, "Interview end time must be after the start time."

    clashes = detect_student_interview_clashes(application.student_id, start_dt, end_dt)
    if clashes:
        c = clashes[0]
        conflict_company = c.application.opportunity.company.name
        return False, (
            f"Interview Clash Detected: {application.student.roll_no} already has an interview for "
            f"{conflict_company} ({c.round_name}) from {c.start_time.strftime('%H:%M')} to "
            f"{c.end_time.strftime('%H:%M')} on {c.start_time.strftime('%Y-%m-%d')} at {c.venue}."
        )

    sched = InterviewSchedule(
        application_id=application.id,
        round_name=round_name,
        start_time=start_dt,
        end_time=end_dt,
        venue=venue,
        notes=notes or None,
    )
    from flask_login import current_user
    from campushire.services.applicant_service import set_application_status

    db.session.add(sched)
    slot_summary = f"{round_name}: {start_dt.strftime('%Y-%m-%d %H:%M')}–{end_dt.strftime('%H:%M')} @ {venue}"
    note_text = (f"{slot_summary}" + (f" ({notes})" if notes else ""))[:255]
    actor_user = current_user if getattr(current_user, "is_authenticated", False) else None
    set_application_status(
        application,
        "Interview Scheduled",
        note=note_text,
        user=actor_user,
        actor_label=application.opportunity.company.name,
    )
    db.session.commit()
    notify_interview_scheduled(
        application.student.user,
        application.opportunity,
        round_name,
        start_dt,
        end_dt,
        venue,
    )
    return True, f"Scheduled {round_name} for {application.student.roll_no}: {slot_summary}."
    return True, f"Scheduled {round_name} for {application.student.roll_no} on {start_dt.strftime('%Y-%m-%d %H:%M')}."
