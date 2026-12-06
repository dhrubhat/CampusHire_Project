from datetime import datetime, timezone
from typing import Optional
from flask import url_for
from campushire.extensions import db
from campushire.models import Application, Notification, Opportunity, RecruiterProfile, StudentProfile, User


def create_notification(
    user_id: int,
    category: str,
    title: str,
    message: str,
    action_url: Optional[str] = None,
    commit: bool = False,
) -> Notification:
    """Create and stage an in-app notification for a specific user."""
    notif = Notification(
        user_id=user_id,
        category=category,
        title=title[:140],
        message=message[:300],
        action_url=action_url[:255] if action_url else None,
        is_read=False,
    )
    db.session.add(notif)
    if commit:
        db.session.commit()
    return notif


def notify_resume_uploaded(profile: StudentProfile) -> None:
    """Notify Placement Officers and registered companies where student applied that a resume was uploaded."""
    student_name = profile.user.full_name
    admins = User.query.filter_by(role="admin").all()
    for admin in admins:
        create_notification(
            user_id=admin.id,
            category="resume_uploaded",
            title=f"Resume Ready for Review: {profile.roll_no}",
            message=f"{student_name} ({profile.branch}, CGPA {profile.cgpa:.2f}) uploaded a resume for verification.",
            action_url=url_for("admin.dashboard"),
        )

    # Notify recruiters of companies where this student has an active application
    student_apps = Application.query.filter_by(student_id=profile.id).all()
    notified_company_opps = set()
    for app_item in student_apps:
        opp = app_item.opportunity
        if not opp or opp.company_id in notified_company_opps:
            continue
        notified_company_opps.add(opp.company_id)
        recruiters = RecruiterProfile.query.filter_by(company_id=opp.company_id).all()
        for rec in recruiters:
            create_notification(
                user_id=rec.user_id,
                category="resume_uploaded",
                title=f"Applicant Resume Updated: {student_name}",
                message=f"{student_name} ({profile.roll_no}) updated their resume for {opp.title}. Ready for verification.",
                action_url=url_for("recruiter.applicants", opp_id=opp.id),
            )
    db.session.commit()


def notify_new_application(application: Application) -> None:
    """Notify the registered company's recruiters and Placement Officers when a student applies."""
    opp = application.opportunity
    student = application.student
    student_name = student.user.full_name
    resume_note = "Resume attached for verification." if student.resume_filename else "Pending resume."

    recruiters = RecruiterProfile.query.filter_by(company_id=opp.company_id).all()
    for rec in recruiters:
        create_notification(
            user_id=rec.user_id,
            category="new_application",
            title=f"New Applicant: {student_name} ({student.roll_no})",
            message=f"Applied to {opp.title} (CGPA {student.cgpa:.2f}, {student.branch}). {resume_note}",
            action_url=url_for("recruiter.applicants", opp_id=opp.id),
        )

    admins = User.query.filter_by(role="admin").all()
    for admin in admins:
        create_notification(
            user_id=admin.id,
            category="new_application",
            title=f"Drive Application: {opp.company.name}",
            message=f"{student_name} ({student.roll_no}) applied for {opp.title}.",
            action_url=url_for("admin.applicants", opp_id=opp.id),
        )
    db.session.commit()


def verify_student_resume(
    profile: StudentProfile,
    status: str,
    verifier_label: str,
    notes: Optional[str] = None,
) -> tuple[bool, str]:
    """Update a student's resume verification status and notify the student."""
    allowed = {"Verified": "Verified", "Needs Revision": "Needs Revision", "Pending": "Pending"}
    canonical = allowed.get(status)
    if not canonical:
        return False, "Invalid verification status."
    if not profile.resume_filename:
        return False, "Cannot verify: student has not uploaded a resume yet."

    profile.resume_verification_status = canonical
    profile.resume_verified_by = verifier_label[:120]
    profile.resume_verified_notes = (notes or "").strip()[:255] or None
    profile.resume_verified_at = datetime.now(timezone.utc)

    note_suffix = f" Note: {profile.resume_verified_notes}" if profile.resume_verified_notes else ""
    create_notification(
        user_id=profile.user_id,
        category="resume_verified",
        title=f"Resume {canonical} by {verifier_label}",
        message=f"Your resume status is now '{canonical}'.{note_suffix}",
        action_url=url_for("student.profile"),
    )
    db.session.commit()
    return True, f"Resume for {profile.roll_no} marked as '{canonical}'."


def notify_application_status_change(application: Application, actor_label: str, commit: bool = False) -> None:
    """Notify the student (and Placement Officers if updated by a recruiter) of status changes."""
    opp = application.opportunity
    status = application.status
    stage_summary = (
        "Congratulations! You have been Selected."
        if status == "Selected"
        else "Your application was Not Selected for this drive."
        if status == "Rejected"
        else f"Your application is currently '{status}' (In Process)."
    )
    remark_txt = f" Remarks: {application.remarks}" if application.remarks else ""

    create_notification(
        user_id=application.student.user_id,
        category="status_update",
        title=f"{opp.company.name} — Status: {status}",
        message=f"{opp.title}: {stage_summary}{remark_txt}",
        action_url=url_for("student.applications"),
        commit=commit,
    )
