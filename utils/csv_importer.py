import csv
import io
from typing import Dict, List, Tuple
from werkzeug.utils import secure_filename

from models import Application, BulkImportLog, StudentProfile, db
from campushire.services.notification_service import notify_application_status_change

ALLOWED_STATUSES = {
    "applied": "Applied",
    "shortlisted": "Shortlisted",
    "interview": "Interview",
    "interview scheduled": "Interview Scheduled",
    "selected": "Selected",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
}


def process_shortlist_csv(file_storage, opportunity, admin_user_id: int) -> Tuple[bool, str, Dict]:
    """
    USP 3: 1-Click TPO Bulk Shortlist CSV Importer.
    Parses a CSV with columns `roll_no`, `status`, and optional `remarks`,
    updates matching Applications for the given opportunity in one transaction,
    and records a BulkImportLog entry.
    """
    raw_name = file_storage.filename or ""
    if not raw_name.lower().endswith(".csv"):
        return False, "Please upload a valid .csv file.", {}

    try:
        raw_bytes = file_storage.read()
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False, "Unable to decode CSV file. Please save it as UTF-8.", {}

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return False, "The uploaded CSV file is empty.", {}

    normalized_headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    if "roll_no" not in normalized_headers or "status" not in normalized_headers:
        return False, "CSV must include 'roll_no' and 'status' header columns.", {}

    roll_col = normalized_headers["roll_no"]
    status_col = normalized_headers["status"]
    remarks_col = normalized_headers.get("remarks")

    updated_count = 0
    skipped_items: List[str] = []

    # Preload applications for this opportunity keyed by uppercase roll_no
    apps_for_opp = (
        db.session.query(Application, StudentProfile.roll_no)
        .join(StudentProfile, Application.student_id == StudentProfile.id)
        .filter(Application.opportunity_id == opportunity.id)
        .all()
    )
    app_by_roll = {roll_no.strip().upper(): app_obj for app_obj, roll_no in apps_for_opp}

    for row_num, row in enumerate(reader, start=2):
        roll_no = (row.get(roll_col) or "").strip().upper()
        raw_status = (row.get(status_col) or "").strip().lower()
        remarks = (row.get(remarks_col) or "").strip() if remarks_col else ""

        if not roll_no:
            skipped_items.append(f"Row {row_num} (missing roll_no)")
            continue

        canonical_status = ALLOWED_STATUSES.get(raw_status)
        if not canonical_status:
            skipped_items.append(f"{roll_no} (invalid status '{row.get(status_col)}')")
            continue

        application = app_by_roll.get(roll_no)
        if not application:
            skipped_items.append(f"{roll_no} (not an applicant)")
            continue

        from campushire.services.applicant_service import set_application_status

        set_application_status(
            application,
            canonical_status,
            remarks[:255] if remarks else None,
            user_id=admin_user_id,
            actor_label=opportunity.company.name,
        )
        updated_count += 1

    log_entry = BulkImportLog(
        opportunity_id=opportunity.id,
        admin_user_id=admin_user_id,
        filename=secure_filename(raw_name) or "shortlist.csv",
        updated_count=updated_count,
        skipped_count=len(skipped_items),
    )
    db.session.add(log_entry)
    db.session.commit()

    return True, "Bulk shortlist import completed.", {
        "updated_count": updated_count,
        "skipped_count": len(skipped_items),
        "skipped_items": skipped_items,
    }
