from datetime import date, datetime
from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from campushire.extensions import db
from campushire.models import Application, BulkImportLog, Company, DriveSchedule, Notification, Opportunity, RecruiterProfile, StudentProfile, User
from campushire.services.applicant_service import bulk_import_shortlist_service, update_application_status_service
from campushire.services.email_notifier import notify_drive_approved
from campushire.services.interview_service import build_applicants_interview_context, schedule_interview_for_application
from campushire.services.notification_service import verify_student_resume
from campushire.services.opportunity_service import create_opportunity_from_form, update_opportunity_from_form
from campushire.services.report_service import build_branch_report, build_naac_report_data, generate_branch_summary_csv, generate_naac_report_csv
from utils.decorators import admin_required
from utils.scheduler import detect_drive_schedule_conflicts
from utils.validators import is_valid_email_format

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/admin/dashboard")
@admin_required
def dashboard():
    kpis = {
        "total_students": StudentProfile.query.count(),
        "total_recruiters": RecruiterProfile.query.count(),
        "active_drives": Opportunity.query.filter_by(is_open=True).count(),
        "total_applications": Application.query.count(),
        "total_selected": Application.query.filter_by(status="Selected").count(),
        "total_resumes": StudentProfile.query.filter(StudentProfile.resume_filename.isnot(None)).count(),
        "pending_resumes": StudentProfile.query.filter(
            StudentProfile.resume_filename.isnot(None),
            StudentProfile.resume_verification_status == "Pending",
        ).count(),
        "total_companies": Company.query.count(),
        "scheduled_drives": DriveSchedule.query.filter(DriveSchedule.event_date >= date.today()).count(),
        "applied_count": Application.query.filter_by(status="Applied").count(),
        "shortlisted_count": Application.query.filter_by(status="Shortlisted").count(),
        "interview_count": Application.query.filter_by(status="Interview Scheduled").count(),
        "rejected_count": Application.query.filter_by(status="Rejected").count(),
        "verified_resumes": StudentProfile.query.filter_by(resume_verification_status="Verified").count(),
    }
    opportunities = Opportunity.query.order_by(Opportunity.created_at.desc()).all()
    students = StudentProfile.query.order_by(StudentProfile.cgpa.desc()).limit(10).all()
    upcoming_schedules = (
        DriveSchedule.query.filter(DriveSchedule.event_date >= date.today())
        .order_by(DriveSchedule.event_date.asc(), DriveSchedule.start_time.asc())
        .limit(5)
        .all()
    )
    recent_notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.is_read.asc(), Notification.created_at.desc())
        .limit(5)
        .all()
    )
    from utils.scheduler import get_overdue_result_opportunities, notify_overdue_result_deadlines
    from utils.policy import get_active_policy
    from campushire.models import Query
    notify_overdue_result_deadlines()
    overdue_opportunities = get_overdue_result_opportunities()
    kpis["overdue_drives"] = len(overdue_opportunities)
    kpis["open_queries"] = Query.query.filter_by(status="Open").count()
    policy = get_active_policy()

    return render_template(
        "admin/dashboard.html",
        kpis=kpis,
        opportunities=opportunities,
        overdue_opportunities=overdue_opportunities,
        policy=policy,
        students=students,
        upcoming_schedules=upcoming_schedules,
        recent_notifications=recent_notifications,
    )


@admin_bp.route("/admin/policy", methods=["POST"])
@admin_required
def update_policy():
    from campushire.models import PlacementPolicy
    from campushire.services.audit_service import log_audit_event

    policy = PlacementPolicy.query.first()
    before = None
    if not policy:
        policy = PlacementPolicy()
        db.session.add(policy)
    else:
        before = {
            "max_offers_per_student": policy.max_offers_per_student,
            "upgrade_multiplier": policy.upgrade_multiplier,
            "allow_higher_tier_only": policy.allow_higher_tier_only,
        }

    try:
        max_offers = int(request.form.get("max_offers_per_student", 2))
        multiplier = float(request.form.get("upgrade_multiplier", 2.0))
    except ValueError:
        flash("Policy values must be valid numbers.", "danger")
        return redirect(url_for("admin.dashboard"))

    if max_offers < 1 or multiplier < 1.0:
        flash("Max offers must be >= 1 and upgrade multiplier >= 1.0.", "danger")
        return redirect(url_for("admin.dashboard"))

    policy.max_offers_per_student = max_offers
    policy.upgrade_multiplier = multiplier
    policy.allow_higher_tier_only = request.form.get("allow_higher_tier_only") == "on"
    policy.updated_by = current_user.id

    log_audit_event(
        user_id=current_user.id,
        action="update_policy",
        entity="PlacementPolicy",
        entity_id=policy.id,
        before=before,
        after={
            "max_offers_per_student": max_offers,
            "upgrade_multiplier": multiplier,
            "allow_higher_tier_only": policy.allow_higher_tier_only,
        },
    )
    db.session.commit()
    flash("Campus placement policy updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/admin/opportunities", methods=["GET", "POST"])
@admin_required
def opportunities():
    companies = Company.query.order_by(Company.name.asc()).all()
    if request.method == "POST":
        company_select = request.form.get("company_select", "").strip()
        company_input = request.form.get("company_name", "").strip()
        company_name = company_input if (company_select == "__other__" or not company_select) else company_select
        if not company_name:
            flash("Company name is required.", "danger")
            return redirect(url_for("admin.opportunities"))

        company = Company.query.filter(func.lower(Company.name) == company_name.lower()).first()
        if not company:
            company = Company(name=company_name)
            db.session.add(company)
            db.session.flush()

        opp, msg = create_opportunity_from_form(request, company)
        flash(msg, "success" if opp else "danger")
        return redirect(url_for("admin.opportunities"))

    company_filter = request.args.get("company_id", "ALL").strip()
    status_filter = request.args.get("status", "ALL").strip()
    query = Opportunity.query
    if company_filter != "ALL" and company_filter.isdigit():
        query = query.filter(Opportunity.company_id == int(company_filter))
    if status_filter == "open":
        query = query.filter(Opportunity.is_open.is_(True))
    elif status_filter == "closed":
        query = query.filter(Opportunity.is_open.is_(False))

    all_opps = query.order_by(Opportunity.created_at.desc()).all()
    return render_template(
        "admin/opportunities.html",
        opportunities=all_opps,
        companies=companies,
        company_filter=company_filter,
        status_filter=status_filter,
    )


@admin_bp.route("/admin/opportunities/<int:opp_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_opportunity(opp_id):
    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        abort(404)

    if request.method == "POST":
        ok, msg = update_opportunity_from_form(request, opp)
        flash(msg, "success" if ok else "danger")
        if ok:
            return redirect(url_for("admin.opportunities"))

    return render_template("admin/opportunity_form.html", opportunity=opp, back_url=url_for("admin.opportunities"))


@admin_bp.route("/admin/opportunities/<int:opp_id>/toggle", methods=["POST"])
@admin_required
def toggle_opportunity(opp_id):
    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        abort(404)
    if opp.is_open:
        from campushire.services.applicant_service import close_opportunity_drive
        ok, msg, _ = close_opportunity_drive(opp, current_user)
        flash(msg, "info" if ok else "danger")
    else:
        opp.is_open = True
        opp.drive_closed_at = None
        db.session.commit()
        from utils.eligibility import evaluate_eligibility

        eligible = [st for st in StudentProfile.query.all() if evaluate_eligibility(st, opp)[0]]
        notify_drive_approved(opp, eligible)
        flash(f"Drive '{opp.title}' has been opened.", "info")
    return redirect(request.referrer or url_for("admin.opportunities"))


@admin_bp.route("/admin/opportunities/<int:opp_id>/publish-shortlist", methods=["POST"])
@admin_required
def publish_shortlist(opp_id):
    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        abort(404)
    from campushire.services.applicant_service import publish_shortlist_service
    reason = request.form.get("change_reason", "")
    summary = request.form.get("summary", "")
    ok, msg, _ = publish_shortlist_service(opp, current_user, reason, summary)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("admin.applicants", opp_id=opp_id))


@admin_bp.route("/admin/opportunities/<int:opp_id>/close-drive", methods=["POST"])
@admin_required
def close_drive(opp_id):
    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        abort(404)
    from campushire.services.applicant_service import close_opportunity_drive
    ok, msg, _ = close_opportunity_drive(opp, current_user)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("admin.applicants", opp_id=opp_id))


@admin_bp.route("/admin/opportunities/<int:opp_id>/applicants")
@admin_required
def applicants(opp_id):
    opportunity = db.session.get(Opportunity, opp_id)
    if not opportunity:
        abort(404)

    status_filter = request.args.get("status", "ALL").strip()
    ats_filter = request.args.get("ats_status", "ALL").strip()

    query = Application.query.filter_by(opportunity_id=opp_id).join(
        StudentProfile, Application.student_id == StudentProfile.id
    )
    if status_filter != "ALL":
        query = query.filter(Application.status == status_filter)
    if ats_filter != "ALL":
        query = query.filter(StudentProfile.ats_status == ats_filter)

    all_applicants = query.order_by(StudentProfile.cgpa.desc()).all()
    import_logs = (
        BulkImportLog.query.filter_by(opportunity_id=opp_id)
        .order_by(BulkImportLog.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template(
        "admin/applicants.html",
        opportunity=opportunity,
        applicants=all_applicants,
        interviews_by_app=build_applicants_interview_context(all_applicants),
        import_logs=import_logs,
        shortlist_versions=opportunity.shortlist_versions,
        back_url=url_for("admin.opportunities"),
        status_endpoint="admin.update_status",
        schedule_endpoint="admin.schedule_interview",
        bulk_endpoint="admin.bulk_import",
        publish_shortlist_endpoint="admin.publish_shortlist",
        close_drive_endpoint="admin.close_drive",
        verify_endpoint="admin.verify_resume",
        today_str=date.today().strftime("%Y-%m-%d"),
        status_filter=status_filter,
        ats_filter=ats_filter,
    )


@admin_bp.route("/admin/students/<int:student_id>/verify-resume", methods=["POST"])
@admin_required
def verify_resume(student_id):
    st_profile = db.session.get(StudentProfile, student_id)
    if not st_profile:
        abort(404)
    status = request.form.get("verification_status", "Verified").strip()
    notes = request.form.get("verification_notes", "").strip()
    verifier = f"{current_user.full_name} (Placement Cell)"
    ok, msg = verify_student_resume(st_profile, status, verifier, notes)
    flash(msg, "success" if ok else "danger")
    return redirect(request.referrer or url_for("admin.dashboard"))


@admin_bp.route("/admin/applications/<int:app_id>/schedule-interview", methods=["POST"])
@admin_required
def schedule_interview(app_id):
    application = db.session.get(Application, app_id)
    if not application:
        abort(404)
    ok, msg = schedule_interview_for_application(request, application)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("admin.applicants", opp_id=application.opportunity_id))


@admin_bp.route("/admin/applications/<int:app_id>/status", methods=["POST"])
@admin_required
def update_status(app_id):
    application = db.session.get(Application, app_id)
    if not application:
        abort(404)

    ok, msg = update_application_status_service(
        request,
        application,
        actor_label=f"{current_user.full_name} (Placement Cell)",
    )
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("admin.applicants", opp_id=application.opportunity_id))


@admin_bp.route("/admin/opportunities/<int:opp_id>/bulk-import", methods=["POST"])
@admin_required
def bulk_import(opp_id):
    opportunity = db.session.get(Opportunity, opp_id)
    if not opportunity:
        abort(404)

    csv_file = request.files.get("shortlist_csv")
    ok, msg, stats = bulk_import_shortlist_service(csv_file, opportunity, current_user.id)
    if not ok:
        flash(msg, "danger")
        return redirect(url_for("admin.applicants", opp_id=opp_id))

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
    return redirect(url_for("admin.applicants", opp_id=opp_id))


@admin_bp.route("/admin/reports")
@admin_required
def reports():
    from campushire.services.report_service import build_fairness_report
    branch_rows = build_branch_report()
    naac_rows, naac_summary = build_naac_report_data()
    fairness = build_fairness_report()
    return render_template(
        "admin/reports.html",
        branch_rows=branch_rows,
        naac_rows=naac_rows,
        naac_summary=naac_summary,
        fairness=fairness,
    )


@admin_bp.route("/admin/reports/fairness-export")
@admin_required
def reports_fairness_export():
    from campushire.services.report_service import generate_fairness_report_csv
    csv_data = generate_fairness_report_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=fairness_audit_report.csv"},
    )


@admin_bp.route("/admin/reports/export")
@admin_required
def reports_export():
    csv_data = generate_branch_summary_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=placement_summary_report.csv"},
    )


@admin_bp.route("/admin/reports/naac-export")
@admin_required
def reports_naac_export():
    csv_data = generate_naac_report_csv()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=naac_nirf_placement_report.csv"},
    )


@admin_bp.route("/admin/calendar", methods=["GET", "POST"])
@admin_required
def calendar():
    all_opps = Opportunity.query.order_by(Opportunity.created_at.desc()).all()

    if request.method == "POST":
        try:
            opp_id = int(request.form.get("opportunity_id", 0))
            event_date = datetime.strptime(request.form.get("event_date", "").strip(), "%Y-%m-%d").date()
            start_t = datetime.strptime(request.form.get("start_time", "").strip(), "%H:%M").time()
            end_t = datetime.strptime(request.form.get("end_time", "").strip(), "%H:%M").time()
        except ValueError:
            flash("Please provide a valid drive, date, start time, and end time.", "danger")
            return redirect(url_for("admin.calendar"))

        venue = request.form.get("venue", "").strip()
        round_type = request.form.get("round_type", "Aptitude Test").strip() or "Aptitude Test"
        opp = db.session.get(Opportunity, opp_id)

        if not opp or not venue:
            flash("Valid drive and venue are required.", "danger")
            return redirect(url_for("admin.calendar"))

        if end_t <= start_t:
            flash("End time must be after start time.", "danger")
            return redirect(url_for("admin.calendar"))

        conflicts = detect_drive_schedule_conflicts(event_date, start_t, end_t, venue, opp)
        if conflicts["has_venue_conflict"]:
            for err in conflicts["venue_conflicts"]:
                flash(f"Schedule Blocked — {err}", "danger")
            return redirect(url_for("admin.calendar"))

        schedule = DriveSchedule(
            opportunity_id=opp.id,
            event_date=event_date,
            start_time=start_t,
            end_time=end_t,
            venue=venue,
            round_type=round_type,
        )
        db.session.add(schedule)
        db.session.commit()

        flash(
            f"Drive round scheduled: {opp.company.name} ({round_type}) on {event_date.strftime('%Y-%m-%d')} "
            f"from {start_t.strftime('%H:%M')}–{end_t.strftime('%H:%M')} at {venue}.",
            "success",
        )
        for warn in conflicts["branch_warnings"]:
            flash(f"Heads-Up — {warn}", "warning")
        return redirect(url_for("admin.calendar"))

    all_schedules = DriveSchedule.query.order_by(DriveSchedule.event_date.asc(), DriveSchedule.start_time.asc()).all()
    return render_template(
        "admin/calendar.html",
        opportunities=all_opps,
        schedules=all_schedules,
        today_str=date.today().strftime("%Y-%m-%d"),
    )


@admin_bp.route("/admin/calendar/events")
@admin_required
def calendar_events():
    schedules = DriveSchedule.query.order_by(DriveSchedule.event_date.asc(), DriveSchedule.start_time.asc()).all()
    round_colors = {
        "Pre-Placement Talk": "#0ea5e9",
        "Aptitude Test": "#4f46e5",
        "Group Discussion": "#f59e0b",
        "Technical Interview": "#059669",
        "HR Interview": "#7c3aed",
    }
    events = []
    for s in schedules:
        events.append({
            "id": s.id,
            "title": f"{s.opportunity.company.name}: {s.round_type} ({s.venue})",
            "start": f"{s.event_date.strftime('%Y-%m-%d')}T{s.start_time.strftime('%H:%M:%S')}",
            "end": f"{s.event_date.strftime('%Y-%m-%d')}T{s.end_time.strftime('%H:%M:%S')}",
            "color": round_colors.get(s.round_type, "#4f46e5"),
            "extendedProps": {
                "company": s.opportunity.company.name,
                "role": s.opportunity.title,
                "venue": s.venue,
                "round_type": s.round_type,
                "branches": s.opportunity.eligible_branches,
            },
        })
    return jsonify(events)


@admin_bp.route("/admin/calendar/<int:schedule_id>/delete", methods=["POST"])
@admin_required
def calendar_delete(schedule_id):
    sched = db.session.get(DriveSchedule, schedule_id)
    if not sched:
        abort(404)
    db.session.delete(sched)
    db.session.commit()
    flash("Scheduled drive slot removed.", "info")
    return redirect(url_for("admin.calendar"))


@admin_bp.route("/admin/team", methods=["GET", "POST"])
@admin_required
def team_management():
    """Authorize new Placement Officers (Admins) with email and password credentials."""
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()

        if not full_name or not email or not password:
            flash("Full name, email ID, and password are required.", "danger")
            return redirect(url_for("admin.team_management"))

        if not is_valid_email_format(email):
            flash("Please provide a valid email address.", "danger")
            return redirect(url_for("admin.team_management"))

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return redirect(url_for("admin.team_management"))

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "warning")
            return redirect(url_for("admin.team_management"))

        new_admin = User(
            full_name=full_name,
            email=email,
            role="admin",
            provisioned_by_id=current_user.id,
        )
        new_admin.set_password(password)
        db.session.add(new_admin)
        db.session.commit()
        flash(f"Authorized Placement Officer {full_name} ({email}) successfully!", "success")
        return redirect(url_for("admin.team_management"))

    admins = User.query.filter_by(role="admin").order_by(User.created_at.desc()).all()
    pending_recruiters = (
        RecruiterProfile.query.filter_by(is_authorized=False)
        .order_by(RecruiterProfile.created_at.desc())
        .all()
    )
    authorized_recruiters = (
        RecruiterProfile.query.filter_by(is_authorized=True)
        .order_by(RecruiterProfile.created_at.desc())
        .all()
    )
    companies = Company.query.order_by(Company.name.asc()).all()
    return render_template(
        "admin/team.html",
        admins=admins,
        pending_recruiters=pending_recruiters,
        authorized_recruiters=authorized_recruiters,
        companies=companies,
    )


@admin_bp.route("/admin/recruiters/<int:rec_id>/authorize", methods=["POST"])
@admin_required
def authorize_recruiter(rec_id):
    from campushire.services.audit_service import log_audit_event
    from campushire.services.email_notifier import notify_recruiter_authorized
    from campushire.services.notification_service import create_notification

    rec = db.session.get(RecruiterProfile, rec_id)
    if not rec:
        abort(404)

    rec.is_authorized = True
    log_audit_event(
        user_id=current_user.id,
        action="authorize_recruiter",
        entity="RecruiterProfile",
        entity_id=rec.id,
        before={"is_authorized": False},
        after={"is_authorized": True, "email": rec.user.email},
    )
    create_notification(
        user_id=rec.user_id,
        category="recruiter_authorized",
        title="Recruiter Account Authorized",
        message=f"Your recruiter account for {rec.company.name} was authorized by {current_user.full_name}.",
        action_url="/recruiter/dashboard",
    )
    db.session.commit()
    notify_recruiter_authorized(rec.user, rec.company.name, current_user.full_name)
    flash(f"Authorized recruiter {rec.user.full_name} ({rec.user.email}) and sent confirmation email.", "success")
    return redirect(url_for("admin.team_management"))


@admin_bp.route("/admin/recruiters/<int:rec_id>/revoke", methods=["POST"])
@admin_required
def revoke_recruiter(rec_id):
    from campushire.services.audit_service import log_audit_event

    rec = db.session.get(RecruiterProfile, rec_id)
    if not rec:
        abort(404)

    rec.is_authorized = False
    log_audit_event(
        user_id=current_user.id,
        action="revoke_recruiter",
        entity="RecruiterProfile",
        entity_id=rec.id,
        before={"is_authorized": True},
        after={"is_authorized": False, "email": rec.user.email},
    )
    db.session.commit()
    flash(f"Revoked access for recruiter {rec.user.full_name}.", "info")
    return redirect(url_for("admin.team_management"))


@admin_bp.route("/admin/recruiters/add", methods=["POST"])
@admin_required
def add_authorized_recruiter():
    from sqlalchemy import func
    from campushire.services.audit_service import log_audit_event
    from campushire.services.email_notifier import notify_recruiter_authorized

    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    company_name = request.form.get("company_name", "").strip()
    designation = request.form.get("designation", "Talent Acquisition").strip() or "Talent Acquisition"
    password = request.form.get("password", "").strip()

    if not all([full_name, email, company_name, password]):
        flash("All recruiter fields are required.", "danger")
        return redirect(url_for("admin.team_management"))
    if not is_valid_email_format(email):
        flash("Please provide a valid recruiter email address.", "danger")
        return redirect(url_for("admin.team_management"))
    if len(password) < 6:
        flash("Password must be at least 6 characters long.", "danger")
        return redirect(url_for("admin.team_management"))
    if User.query.filter_by(email=email).first():
        flash("An account with this email already exists.", "warning")
        return redirect(url_for("admin.team_management"))

    company = Company.query.filter(func.lower(Company.name) == company_name.lower()).first()
    if not company:
        company = Company(name=company_name)
        db.session.add(company)
        db.session.flush()

    rec_user = User(
        full_name=full_name,
        email=email,
        role="recruiter",
        provisioned_by_id=current_user.id,
    )
    rec_user.set_password(password)
    db.session.add(rec_user)
    db.session.flush()

    rec_prof = RecruiterProfile(
        user_id=rec_user.id,
        company_id=company.id,
        designation=designation,
        is_authorized=True,
    )
    db.session.add(rec_prof)
    db.session.flush()
    log_audit_event(
        user_id=current_user.id,
        action="authorize_recruiter",
        entity="RecruiterProfile",
        entity_id=rec_prof.id,
        after={"is_authorized": True, "email": email, "company": company.name},
    )
    db.session.commit()
    notify_recruiter_authorized(rec_user, company.name, current_user.full_name)
    flash(f"Added and authorized recruiter {full_name} ({email}) for {company.name}.", "success")
    return redirect(url_for("admin.team_management"))


@admin_bp.route("/admin/queries")
@admin_required
def queries():
    from campushire.models import Query
    all_queries = Query.query.order_by(Query.created_at.desc()).all()
    open_count = sum(1 for q in all_queries if q.status == "Open")
    return render_template("admin/queries.html", queries=all_queries, open_count=open_count)


@admin_bp.route("/admin/queries/<int:query_id>/reply", methods=["POST"])
@admin_required
def reply_query(query_id):
    from campushire.models import Query, QueryReply
    from campushire.services.notification_service import create_notification

    q = db.session.get(Query, query_id)
    if not q:
        abort(404)

    message = request.form.get("message", "").strip()
    status = request.form.get("status", "Answered").strip()
    visibility = request.form.get("visibility", q.visibility).strip()

    if status not in {"Open", "Answered", "Closed"}:
        status = "Answered"
    if visibility not in {"private", "public"}:
        visibility = "private"

    if message:
        db.session.add(QueryReply(query_id=q.id, user_id=current_user.id, message=message))
    q.status = status
    q.visibility = visibility
    create_notification(
        user_id=q.student.user_id,
        category="query_reply",
        title=f"Query Updated: {q.subject}",
        message=f"Placement Cell marked your query '{q.subject}' as {q.status}.",
        action_url=url_for("student.queries"),
    )
    db.session.commit()
    flash("Query reply and status saved.", "success")
    return redirect(url_for("admin.queries"))
