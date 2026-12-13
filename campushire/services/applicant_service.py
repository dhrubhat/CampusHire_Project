from typing import List, Optional, Tuple
from flask import Request, url_for
from flask_login import current_user
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatusHistory,
    Opportunity,
    RecruiterProfile,
    ShortlistVersion,
    User,
    utcnow,
)
from campushire.services.audit_service import log_audit_event
from campushire.services.email_notifier import notify_status_updated
from campushire.services.notification_service import (
    create_notification,
    notify_application_status_change,
)
from utils.csv_importer import ALLOWED_STATUSES, process_shortlist_csv
from utils.validators import validate_shortlist_reason

FINAL_STATUSES = {"Selected", "Rejected", "Withdrawn"}


def set_application_status(
    application: Application,
    status: str,
    note: Optional[str] = None,
    user: Optional[User] = None,
    user_id: Optional[int] = None,
    actor_label: Optional[str] = None,
) -> ApplicationStatusHistory:
    """
    Single centralized helper for changing an application's status.
    Records ApplicationStatusHistory and emits an in-app notification.
    """
    old_status = application.status
    application.status = status
    if note is not None:
        cleaned_note = note.strip()[:255] or None
        application.remarks = cleaned_note
    else:
        cleaned_note = None

    actor_id = user.id if user else user_id
    history = ApplicationStatusHistory(
        application_id=application.id,
        status=status,
        note=cleaned_note,
        changed_by=actor_id,
    )
    db.session.add(history)
    notify_application_status_change(
        application, actor_label or application.opportunity.company.name
    )
    if user and getattr(user, "role", None) == "admin" and old_status != status:
        log_audit_event(
            user_id=user.id,
            action="status_override",
            entity="Application",
            entity_id=application.id,
            before={"status": old_status},
            after={"status": status, "note": cleaned_note},
        )
    if status == "Selected" and not application.offer:
        from campushire.models import Offer
        opp = application.opportunity
        db.session.add(
            Offer(
                application_id=application.id,
                tier=opp.drive_tier or "Regular",
                package=opp.ctc_or_stipend,
                ctc_lpa=opp.ctc_lpa or 0.0,
                status="Offered",
            )
        )
    return history


def update_application_status_service(
    req: Request,
    application: Application,
    actor_label: Optional[str] = None,
) -> Tuple[bool, str]:
    """Shared handler for updating an application's review stage, remarks, and notifying the student."""
    raw_status = req.form.get("status", "").strip().lower()
    canonical = ALLOWED_STATUSES.get(raw_status)
    if not canonical:
        return False, "Invalid status value."

    remarks = req.form.get("remarks")
    actor_user = current_user if getattr(current_user, "is_authenticated", False) else None
    set_application_status(
        application,
        canonical,
        note=remarks,
        user=actor_user,
        actor_label=actor_label,
    )
    db.session.commit()
    notify_status_updated(
        application.student.user,
        application.opportunity,
        canonical,
        application.remarks,
    )
    return True, f"Updated {application.student.roll_no} status to '{canonical}'."


def publish_shortlist_service(
    opportunity: Opportunity,
    user: User,
    change_reason: Optional[str] = None,
    summary: Optional[str] = None,
) -> Tuple[bool, str, Optional[ShortlistVersion]]:
    """Publish a new ShortlistVersion; v2+ requires a non-empty change_reason."""
    latest = (
        ShortlistVersion.query.filter_by(opportunity_id=opportunity.id)
        .order_by(ShortlistVersion.version_no.desc())
        .first()
    )
    next_version = (latest.version_no + 1) if latest else 1
    ok, result = validate_shortlist_reason(next_version, change_reason)
    if not ok:
        return False, result, None

    shortlisted_count = sum(
        1 for a in opportunity.applications if a.status in {"Shortlisted", "Interview", "Interview Scheduled", "Selected"}
    )
    auto_summary = summary or f"Shortlist v{next_version}: {shortlisted_count} candidate(s) in active progression."
    version = ShortlistVersion(
        opportunity_id=opportunity.id,
        version_no=next_version,
        published_by=user.id,
        change_reason=result or None,
        summary=auto_summary,
    )
    db.session.add(version)

    for app_item in opportunity.applications:
        reason_text = f" Reason: {result}" if result else ""
        create_notification(
            user_id=app_item.student.user_id,
            category="shortlist_published",
            title=f"Shortlist v{next_version} Published: {opportunity.company.name}",
            message=f"{opportunity.title} shortlist v{next_version} is live.{reason_text}",
            action_url=url_for("student.applications"),
        )

    log_audit_event(
        user_id=user.id,
        action="publish_shortlist",
        entity="Opportunity",
        entity_id=opportunity.id,
        before={"version_no": latest.version_no if latest else 0},
        after={"version_no": next_version, "change_reason": result},
    )
    db.session.commit()
    return True, f"Published Shortlist v{next_version} for {opportunity.title}.", version


def get_blocking_undecided_applications(opportunity: Opportunity) -> List[Application]:
    """Return applications that do not yet have a final status (Selected/Rejected/Withdrawn)."""
    return [a for a in opportunity.applications if a.status not in FINAL_STATUSES]


def close_opportunity_drive(
    opportunity: Opportunity, user: Optional[User] = None
) -> Tuple[bool, str, List[Application]]:
    """
    Block closing a drive if any applicant is still undecided (Applied/Shortlisted/Interview).
    Returns (success, message, blocking_applications).
    """
    blocking = get_blocking_undecided_applications(opportunity)
    if blocking:
        names = ", ".join(f"{a.student.user.full_name} ({a.student.roll_no}: {a.status})" for a in blocking[:5])
        extra = f" and {len(blocking) - 5} more" if len(blocking) > 5 else ""
        return (
            False,
            f"Cannot close drive: {len(blocking)} applicant(s) still lack a final status ({names}{extra}).",
            blocking,
        )

    opportunity.drive_closed_at = utcnow()
    opportunity.is_open = False
    if user:
        log_audit_event(
            user_id=user.id,
            action="close_drive",
            entity="Opportunity",
            entity_id=opportunity.id,
            before={"is_open": True},
            after={"is_open": False, "drive_closed_at": str(opportunity.drive_closed_at)},
        )
    db.session.commit()
    return True, f"Drive '{opportunity.title}' closed cleanly.", []


def bulk_import_shortlist_service(csv_file, opportunity, user_id: int) -> Tuple[bool, str, dict]:
    """Shared handler for processing bulk shortlist CSV files."""
    if not csv_file or not csv_file.filename:
        return False, "Please select a .csv file to import.", {}

    return process_shortlist_csv(csv_file, opportunity, user_id)
