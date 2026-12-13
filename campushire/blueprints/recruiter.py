from datetime import date
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from campushire.extensions import db
from campushire.models import Application, BulkImportLog, Notification, Opportunity, StudentProfile
from campushire.services.applicant_service import bulk_import_shortlist_service, update_application_status_service
from campushire.services.interview_service import build_applicants_interview_context, schedule_interview_for_application
from campushire.services.notification_service import verify_student_resume
from campushire.services.opportunity_service import create_opportunity_from_form, update_opportunity_from_form
from utils.decorators import recruiter_required

recruiter_bp = Blueprint("recruiter", __name__)


def _get_recruiter_opportunity_or_403(opp_id: int) -> Opportunity:
    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        abort(404)
    rec_profile = current_user.recruiter_profile
    if not rec_profile or opp.company_id != rec_profile.company_id:
        abort(403)
    return opp


@recruiter_bp.route("/recruiter/dashboard")
@recruiter_required
def dashboard():
    rec_profile = current_user.recruiter_profile
    company = rec_profile.company
    company_opps = Opportunity.query.filter_by(company_id=company.id).order_by(Opportunity.created_at.desc()).all()
    opp_ids = [o.id for o in company_opps]

    total_apps = Application.query.filter(Application.opportunity_id.in_(opp_ids)).count() if opp_ids else 0
    shortlisted = (
        Application.query.filter(
            Application.opportunity_id.in_(opp_ids),
            Application.status.in_(["Shortlisted", "Interview Scheduled"]),
        ).count()
        if opp_ids
        else 0
    )
    selected = (
        Application.query.filter(
            Application.opportunity_id.in_(opp_ids),
            Application.status == "Selected",
        ).count()
        if opp_ids
        else 0
    )

    recent_applications = (
        Application.query.filter(Application.opportunity_id.in_(opp_ids))
        .order_by(Application.updated_at.desc(), Application.applied_at.desc())
        .limit(8)
        .all()
        if opp_ids
        else []
    )
    recent_notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.is_read.asc(), Notification.created_at.desc())
        .limit(5)
        .all()
    )

    from utils.scheduler import get_overdue_result_opportunities, notify_overdue_result_deadlines
    notify_overdue_result_deadlines()
    all_overdue = get_overdue_result_opportunities()
    overdue_opportunities = [o for o in all_overdue if o.company_id == company.id]

    kpis = {
        "total_drives": len(company_opps),
        "open_drives": sum(1 for o in company_opps if o.is_open),
        "total_applications": total_apps,
        "selected": selected,
        "shortlisted": shortlisted,
        "overdue_drives": len(overdue_opportunities),
    }
    from campushire.models import Offer
    company_offers = (
        Offer.query.join(Application, Offer.application_id == Application.id)
        .filter(Application.opportunity_id.in_(opp_ids))
        .order_by(Offer.updated_at.desc())
        .all()
        if opp_ids
        else []
    )

    return render_template(
        "recruiter/dashboard.html",
        company=company,
        kpis=kpis,
        opportunities=company_opps,
        overdue_opportunities=overdue_opportunities,
        offers=company_offers,
        recent_applications=recent_applications,
        recent_notifications=recent_notifications,
    )


@recruiter_bp.route("/recruiter/opportunities", methods=["GET", "POST"])
@recruiter_required
def opportunities():
    rec_profile = current_user.recruiter_profile
    company = rec_profile.company
    if request.method == "POST":
        opp, msg = create_opportunity_from_form(request, company)
        flash(msg, "success" if opp else "danger")
        return redirect(url_for("recruiter.opportunities"))

    all_opps = Opportunity.query.filter_by(company_id=company.id).order_by(Opportunity.created_at.desc()).all()
    return render_template("recruiter/opportunities.html", company=company, opportunities=all_opps)


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/edit", methods=["GET", "POST"])
@recruiter_required
def edit_opportunity(opp_id):
    opp = _get_recruiter_opportunity_or_403(opp_id)
    if request.method == "POST":
        ok, msg = update_opportunity_from_form(request, opp)
        flash(msg, "success" if ok else "danger")
        if ok:
            return redirect(url_for("recruiter.opportunities"))
    return render_template("admin/opportunity_form.html", opportunity=opp, back_url=url_for("recruiter.opportunities"))


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/toggle", methods=["POST"])
@recruiter_required
def toggle_opportunity(opp_id):
    opp = _get_recruiter_opportunity_or_403(opp_id)
    if opp.is_open:
        from campushire.services.applicant_service import close_opportunity_drive
        ok, msg, _ = close_opportunity_drive(opp, current_user)
        flash(msg, "info" if ok else "danger")
    else:
        opp.is_open = True
        opp.drive_closed_at = None
        db.session.commit()
        flash(f"Drive '{opp.title}' has been opened.", "info")
    return redirect(url_for("recruiter.opportunities"))


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/publish-shortlist", methods=["POST"])
@recruiter_required
def publish_shortlist(opp_id):
    opp = _get_recruiter_opportunity_or_403(opp_id)
    from campushire.services.applicant_service import publish_shortlist_service
    reason = request.form.get("change_reason", "")
    summary = request.form.get("summary", "")
    ok, msg, _ = publish_shortlist_service(opp, current_user, reason, summary)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("recruiter.applicants", opp_id=opp_id))


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/close-drive", methods=["POST"])
@recruiter_required
def close_drive(opp_id):
    opp = _get_recruiter_opportunity_or_403(opp_id)
    from campushire.services.applicant_service import close_opportunity_drive
    ok, msg, _ = close_opportunity_drive(opp, current_user)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("recruiter.applicants", opp_id=opp_id))


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/applicants")
@recruiter_required
def applicants(opp_id):
    opportunity = _get_recruiter_opportunity_or_403(opp_id)
    status_filter = request.args.get("status", "ALL").strip()
    ats_filter = request.args.get("ats_status", "ALL").strip()

    query = Application.query.filter_by(opportunity_id=opp_id).join(
        StudentProfile, Application.student_id == StudentProfile.id
    )
    if status_filter != "ALL":
        query = query.filter(Application.status == status_filter)
    if ats_filter != "ALL":
        query = query.filter(StudentProfile.ats_status == ats_filter)

    opp_applicants = query.order_by(StudentProfile.cgpa.desc()).all()
    import_logs = (
        BulkImportLog.query.filter_by(opportunity_id=opp_id)
        .order_by(BulkImportLog.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template(
        "admin/applicants.html",
        opportunity=opportunity,
        applicants=opp_applicants,
        interviews_by_app=build_applicants_interview_context(opp_applicants),
        import_logs=import_logs,
        shortlist_versions=opportunity.shortlist_versions,
        back_url=url_for("recruiter.opportunities"),
        status_endpoint="recruiter.update_status",
        schedule_endpoint="recruiter.schedule_interview",
        bulk_endpoint="recruiter.bulk_import",
        publish_shortlist_endpoint="recruiter.publish_shortlist",
        close_drive_endpoint="recruiter.close_drive",
        verify_endpoint="recruiter.verify_resume",
        today_str=date.today().strftime("%Y-%m-%d"),
        status_filter=status_filter,
        ats_filter=ats_filter,
    )


@recruiter_bp.route("/recruiter/students/<int:student_id>/verify-resume", methods=["POST"])
@recruiter_required
def verify_resume(student_id):
    rec_profile = current_user.recruiter_profile
    has_applied = (
        db.session.query(Application.id)
        .join(Opportunity, Application.opportunity_id == Opportunity.id)
        .filter(Application.student_id == student_id, Opportunity.company_id == rec_profile.company_id)
        .first()
        is not None
    )
    if not has_applied:
        abort(403)

    st_profile = db.session.get(StudentProfile, student_id)
    if not st_profile:
        abort(404)

    status = request.form.get("verification_status", "Verified").strip()
    notes = request.form.get("verification_notes", "").strip()
    verifier = f"{current_user.full_name} ({rec_profile.company.name})"
    ok, msg = verify_student_resume(st_profile, status, verifier, notes)
    flash(msg, "success" if ok else "danger")
    return redirect(request.referrer or url_for("recruiter.dashboard"))


@recruiter_bp.route("/recruiter/applications/<int:app_id>/schedule-interview", methods=["POST"])
@recruiter_required
def schedule_interview(app_id):
    application = db.session.get(Application, app_id)
    if not application:
        abort(404)
    _get_recruiter_opportunity_or_403(application.opportunity_id)
    ok, msg = schedule_interview_for_application(request, application)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("recruiter.applicants", opp_id=application.opportunity_id))


@recruiter_bp.route("/recruiter/applications/<int:app_id>/status", methods=["POST"])
@recruiter_required
def update_status(app_id):
    application = db.session.get(Application, app_id)
    if not application:
        abort(404)
    _get_recruiter_opportunity_or_403(application.opportunity_id)

    rec_profile = current_user.recruiter_profile
    actor = f"{current_user.full_name} ({rec_profile.company.name})"
    ok, msg = update_application_status_service(request, application, actor_label=actor)
    flash(msg, "success" if ok else "danger")
    if request.form.get("return_to") == "dashboard":
        return redirect(url_for("recruiter.dashboard"))
    return redirect(url_for("recruiter.applicants", opp_id=application.opportunity_id))


@recruiter_bp.route("/recruiter/opportunities/<int:opp_id>/bulk-import", methods=["POST"])
@recruiter_required
def bulk_import(opp_id):
    opportunity = _get_recruiter_opportunity_or_403(opp_id)
    csv_file = request.files.get("shortlist_csv")

    ok, msg, stats = bulk_import_shortlist_service(csv_file, opportunity, current_user.id)
    if not ok:
        flash(msg, "danger")
        return redirect(url_for("recruiter.applicants", opp_id=opp_id))

    skipped_preview = ""
    if stats.get("skipped_items"):
        skipped_preview = " Skipped: " + ", ".join(stats["skipped_items"][:5])
        if len(stats["skipped_items"]) > 5:
            skipped_preview += f" (+{len(stats['skipped_items']) - 5} more)"

    flash(
        f"Bulk Shortlist Import complete — Updated: {stats['updated_count']}, "
        f"Skipped: {stats['skipped_count']}.{skipped_preview}",
        "success" if stats["updated_count"] > 0 else "warning",
    )
    return redirect(url_for("recruiter.applicants", opp_id=opp_id))


@recruiter_bp.route("/recruiter/offers/<int:offer_id>/joining", methods=["POST"])
@recruiter_required
def update_offer_joining(offer_id):
    from datetime import datetime
    from campushire.models import Offer

    offer = db.session.get(Offer, offer_id)
    if not offer:
        abort(404)
    _get_recruiter_opportunity_or_403(offer.application.opportunity_id)

    status = request.form.get("status", "").strip()
    if status not in {"Offered", "Accepted", "Declined", "Joined", "Delayed"}:
        flash("Invalid offer status.", "danger")
        return redirect(url_for("recruiter.dashboard"))

    joining_raw = request.form.get("joining_date", "").strip()
    if joining_raw:
        try:
            offer.joining_date = datetime.strptime(joining_raw, "%Y-%m-%d").date()
        except ValueError:
            flash("Invalid joining date.", "danger")
            return redirect(url_for("recruiter.dashboard"))
    offer.status = status
    db.session.commit()
    flash(f"Offer status updated to '{status}'.", "success")
    return redirect(url_for("recruiter.dashboard"))
