from typing import Optional, Tuple
from flask import Request
from campushire.extensions import db
from campushire.models import Application
from campushire.services.email_notifier import notify_status_updated
from campushire.services.notification_service import notify_application_status_change
from utils.csv_importer import ALLOWED_STATUSES, process_shortlist_csv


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

    application.status = canonical
    remarks = req.form.get("remarks")
    if remarks is not None:
        application.remarks = remarks.strip()[:255] or None
    notify_application_status_change(application, actor_label or application.opportunity.company.name)
    db.session.commit()
    notify_status_updated(
        application.student.user,
        application.opportunity,
        canonical,
        application.remarks,
    )
    return True, f"Updated {application.student.roll_no} status to '{canonical}'."


def bulk_import_shortlist_service(csv_file, opportunity, user_id: int) -> Tuple[bool, str, dict]:
    """Shared handler for processing bulk shortlist CSV files."""
    if not csv_file or not csv_file.filename:
        return False, "Please select a .csv file to import.", {}

    return process_shortlist_csv(csv_file, opportunity, user_id)
