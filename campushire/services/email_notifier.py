"""Asynchronous Gmail SMTP Notifier service with safe offline/test fallback."""

from __future__ import annotations

import logging
import os
import smtplib
import threading
from email.message import EmailMessage

from dotenv import load_dotenv
from flask import current_app, has_app_context

load_dotenv()

logger = logging.getLogger("campushire.email_notifier")


def _get_smtp_config() -> dict:
    return {
        "host": os.environ.get("EMAIL_HOST", "smtp.gmail.com"),
        "port": int(os.environ.get("EMAIL_PORT", "587")),
        "use_tls": os.environ.get("EMAIL_USE_TLS", "True").strip().lower() in ("1", "true", "yes"),
        "user": os.environ.get("EMAIL_HOST_USER", "").strip(),
        "password": os.environ.get("EMAIL_HOST_PASSWORD", "").strip(),
        "from_email": os.environ.get("DEFAULT_FROM_EMAIL", "").strip()
        or os.environ.get("EMAIL_HOST_USER", "noreply@campushire.local").strip(),
    }


def _is_testing_mode() -> bool:
    return bool(has_app_context() and current_app.config.get("TESTING"))


def _send_smtp_sync(msg: EmailMessage, cfg: dict) -> None:
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=10) as server:
            if cfg["use_tls"]:
                server.starttls()
            if cfg["user"] and cfg["password"]:
                server.login(cfg["user"], cfg["password"])
            server.send_message(msg)
    except Exception as exc:
        logger.warning("SMTP send failed: %s", exc)


def send_email_async(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
    attachments: list[tuple[str, bytes, str, str]] | None = None,
) -> None:
    """Send an email asynchronously, or log cleanly in TESTING / missing-credentials mode."""
    if not to_email:
        return

    cfg = _get_smtp_config()
    if _is_testing_mode() or not cfg["user"]:
        att_info = f" | Attachments={[a[0] for a in attachments]}" if attachments else ""
        print(f"[EmailNotifier:DRY-RUN] To={to_email} | Subject={subject}{att_info} | Body={body}")
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["from_email"]
    msg["To"] = to_email
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    if attachments:
        for filename, content_bytes, maintype, subtype in attachments:
            msg.add_attachment(
                content_bytes,
                maintype=maintype,
                subtype=subtype,
                filename=filename,
            )

    thread = threading.Thread(target=_send_smtp_sync, args=(msg, cfg), daemon=True)
    thread.start()


def notify_drive_approved(opportunity, eligible_students: list) -> None:
    """1. Admin Drive Approved: Email eligible students."""
    company_name = opportunity.company.name if opportunity.company else "Campus Partner"
    subject = f"New Eligible Drive: {opportunity.title} at {company_name}"
    for profile in eligible_students:
        user = getattr(profile, "user", None)
        if not user or not user.email:
            continue
        opp_type = getattr(opportunity, "type", "Placement")
        body = (
            f"Hi {user.full_name},\n\n"
            f"A new {opp_type} drive '{opportunity.title}' at {company_name} "
            f"has been approved and matches your academic profile.\n"
            f"CTC / Stipend: {opportunity.stipend_or_ctc}\n"
            f"Deadline: {opportunity.deadline.strftime('%d %b %Y') if opportunity.deadline else 'TBA'}\n\n"
            "Log in to CampusHire to apply."
        )
        send_email_async(user.email, subject, body)


def notify_application_receipt(student_user, opportunity) -> None:
    """2. Student 1-Click Apply: Instant application receipt email."""
    if not student_user or not student_user.email:
        return
    company_name = opportunity.company.name if opportunity.company else "Campus Partner"
    subject = f"Application Received: {opportunity.title} at {company_name}"
    opp_type = getattr(opportunity, "type", "Placement")
    body = (
        f"Hi {student_user.full_name},\n\n"
        f"Your application for '{opportunity.title}' at {company_name} "
        f"({opp_type}) has been received.\n"
        "You can track live status updates in My Applications on CampusHire."
    )
    send_email_async(student_user.email, subject, body)


def notify_status_updated(
    student_user, opportunity, new_status: str, remarks: str | None = None
) -> None:
    """3. Recruiter / Admin Status Updated or Bulk CSV Shortlist."""
    if not student_user or not student_user.email:
        return
    if new_status not in ("Shortlisted", "Interview Scheduled", "Selected", "Rejected"):
        return
    company_name = opportunity.company.name if opportunity.company else "Campus Partner"
    if new_status == "Selected":
        ctc = getattr(opportunity, "ctc_or_stipend", "As per offer")
        subject = f"Provisional Selection & Onboarding Checklist: {opportunity.title} at {company_name}"
        remarks_line = f"\nRemarks: {remarks}" if remarks else ""
        body = (
            f"Congratulations {student_user.full_name}!\n\n"
            f"You have been provisionally SELECTED for '{opportunity.title}' at {company_name} "
            f"(Package / Stipend: {ctc}).{remarks_line}\n\n"
            "Reporting Instructions:\n"
            "- Report to the Placement Cell (TPO Office) within 3 working days to acknowledge your offer.\n\n"
            "Mandatory Verification Document Checklist:\n"
            "1. 10th & 12th Marks Cards (Originals + 2 Photocopies)\n"
            "2. All Semester Grade Cards / Transcripts\n"
            "3. College ID Card\n"
            "4. Government ID Proof (Aadhaar / PAN / Passport)\n"
            "5. Updated Resume (Signed Copy)\n\n"
            "Best wishes from the CampusHire Placement Cell!"
        )
        html_body = (
            f"<h2>Congratulations {student_user.full_name}!</h2>"
            f"<p>You have been provisionally <strong>SELECTED</strong> for "
            f"<strong>{opportunity.title}</strong> at <strong>{company_name}</strong> "
            f"(Package / Stipend: <strong>{ctc}</strong>).</p>"
            f"{f'<p><em>Remarks: {remarks}</em></p>' if remarks else ''}"
            "<h4>Reporting Instructions</h4>"
            "<p>Please report to the Placement Cell (TPO Office) within 3 working days to acknowledge your offer.</p>"
            "<h4>Mandatory Verification Document Checklist</h4>"
            "<ul>"
            "<li>10th &amp; 12th Marks Cards (Originals + 2 Photocopies)</li>"
            "<li>All Semester Grade Cards / Transcripts</li>"
            "<li>College ID Card</li>"
            "<li>Government ID Proof (Aadhaar / PAN / Passport)</li>"
            "<li>Updated Resume (Signed Copy)</li>"
            "</ul>"
        )
        send_email_async(student_user.email, subject, body, html_body=html_body)
        return

    subject = f"Application Update ({new_status}): {opportunity.title} at {company_name}"
    remarks_line = f"\nRemarks: {remarks}" if remarks else ""
    body = (
        f"Hi {student_user.full_name},\n\n"
        f"Your application status for '{opportunity.title}' at {company_name} "
        f"has been updated to: {new_status}.{remarks_line}\n\n"
        "Log in to CampusHire for full details."
    )
    send_email_async(student_user.email, subject, body)


def notify_interview_scheduled(
    student_user, opportunity, round_name: str, start_time, end_time, venue: str
) -> None:
    """4. Interview Scheduled: Email student date, time slot, venue/link, and .ics invite."""
    if not student_user or not student_user.email:
        return
    from utils.scheduler import generate_interview_ics

    company_name = opportunity.company.name if opportunity.company else "Campus Partner"
    subject = f"Interview Scheduled: {round_name} - {opportunity.title} ({company_name})"
    date_str = start_time.strftime("%d %b %Y")
    slot_str = f"{start_time.strftime('%I:%M %p')} - {end_time.strftime('%I:%M %p')}"
    body = (
        f"Hi {student_user.full_name},\n\n"
        f"Your {round_name} for '{opportunity.title}' at {company_name} is scheduled:\n"
        f"Date: {date_str}\n"
        f"Time Slot: {slot_str}\n"
        f"Venue / Link: {venue}\n\n"
        "An interview_invite.ics calendar invite is attached. Please be on time. Best of luck!"
    )
    ics_content = generate_interview_ics(
        title=opportunity.title,
        company_name=company_name,
        round_name=round_name,
        start_time=start_time,
        end_time=end_time,
        venue=venue,
    )
    attachments = [("interview_invite.ics", ics_content.encode("utf-8"), "text", "calendar")]
    send_email_async(student_user.email, subject, body, attachments=attachments)


def notify_recruiter_authorized(recruiter_user, company_name: str, officer_name: str) -> None:
    """Notify a recruiter by email once a Placement Officer authorizes their account."""
    if not recruiter_user or not recruiter_user.email:
        return
    subject = "CampusHire Recruiter Account Authorized"
    body = (
        f"Hi {recruiter_user.full_name},\n\n"
        f"Your recruiter account for {company_name} has been authorized by the Placement Officer ({officer_name}).\n"
        "You can now sign in to the CampusHire Recruiter Portal using your email and password or Google Sign-In.\n\n"
        "Best regards,\nCampusHire Placement Cell"
    )
    send_email_async(recruiter_user.email, subject, body)
