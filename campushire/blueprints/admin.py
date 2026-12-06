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
    return render_template(
        "admin/dashboard.html",
        kpis=kpis,
        opportunities=opportunities,
        students=students,
        upcoming_schedules=upcoming_schedules,
        recent_notifications=recent_notifications,
    )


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
    opp.is_open = not opp.is_open
    db.session.commit()
    if opp.is_open:
        from utils.eligibility import evaluate_eligibility

        eligible = [st for st in StudentProfile.query.all() if evaluate_eligibility(st, opp)[0]]
        notify_drive_approved(opp, eligible)
    flash(f"Drive '{opp.title}' has been {'opened' if opp.is_open else 'closed'}.", "info")
    return redirect(request.referrer or url_for("admin.opportunities"))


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
        back_url=url_for("admin.opportunities"),
        status_endpoint="admin.update_status",
        schedule_endpoint="admin.schedule_interview",
        bulk_endpoint="admin.bulk_import",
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
    branch_rows = build_branch_report()
    naac_rows, naac_summary = build_naac_report_data()
    return render_template(
        "admin/reports.html",
        branch_rows=branch_rows,
        naac_rows=naac_rows,
        naac_summary=naac_summary,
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
    return render_template("admin/team.html", admins=admins)
