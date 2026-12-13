import os
import uuid
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename
from campushire.extensions import db
from campushire.models import Application, Company, Notification, Opportunity, StudentProfile, utcnow
from campushire.services.email_notifier import notify_application_receipt
from campushire.services.notification_service import notify_new_application, notify_resume_uploaded
from utils.ats_analyzer import analyze_resume_ats, deserialize_ats_report, serialize_ats_report
from utils.decorators import student_required
from utils.eligibility import evaluate_eligibility
from utils.policy import get_effective_tier
from utils.readiness import compute_readiness_score
from utils.scheduler import get_student_interview_clash_map

student_bp = Blueprint("student", __name__)


def allowed_resume_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in current_app.config["ALLOWED_RESUME_EXTENSIONS"]


@student_bp.route("/student/opportunities")
@student_required
def opportunities():
    profile = current_user.student_profile
    if not profile:
        flash("Your student profile is missing. Please contact the Placement Cell.", "warning")
        return redirect(url_for("public.index"))

    search_q = request.args.get("q", "").strip().lower()
    drive_filter = request.args.get("type", "ALL").strip()
    company_filter = request.args.get("company_id", "ALL").strip()
    status_filter = request.args.get("app_status", "ALL").strip()
    eligible_only = request.args.get("eligible_only") == "1"

    companies = Company.query.order_by(Company.name.asc()).all()
    all_opps = Opportunity.query.order_by(Opportunity.is_open.desc(), Opportunity.deadline.asc()).all()
    student_apps = Application.query.filter_by(student_id=profile.id).all()
    app_status_map = {app_row.opportunity_id: app_row.status for app_row in student_apps}
    applied_opp_ids = set(app_status_map.keys())
    readiness = compute_readiness_score(profile, applications=student_apps, opportunities=all_opps)

    # Determine if registration details/resume are incomplete
    has_resume = bool(profile.resume_filename)
    has_academic_profile = bool(profile.cgpa and profile.cgpa > 0.0 and profile.roll_no and profile.branch)
    profile_incomplete = not (has_resume and has_academic_profile)

    from utils.ats_analyzer import extract_text_from_resume, match_resume_to_job
    resume_text = ""
    if profile.resume_filename:
        r_path = os.path.join(current_app.config["UPLOAD_FOLDER"], profile.resume_filename)
        if os.path.exists(r_path):
            resume_text = extract_text_from_resume(r_path)

    opportunity_cards = []
    for opp in all_opps:
        if drive_filter in {"Internship", "Placement"} and opp.drive_type != drive_filter:
            continue
        if company_filter != "ALL" and company_filter.isdigit() and opp.company_id != int(company_filter):
            continue
        if search_q and search_q not in opp.title.lower() and search_q not in opp.company.name.lower():
            continue

        app_status = app_status_map.get(opp.id)
        if status_filter != "ALL":
            if status_filter == "Not Applied" and app_status is not None:
                continue
            elif status_filter != "Not Applied" and app_status != status_filter:
                continue

        is_eligible, checks = evaluate_eligibility(profile, opp)
        if eligible_only and not (is_eligible and opp.is_open):
            continue

        job_match = match_resume_to_job(resume_text, opp, declared_skills=profile.skills or "")

        opportunity_cards.append({
            "id": opp.id,
            "company_name": opp.company.name,
            "industry": opp.company.industry or "Technology",
            "location": opp.company.location or "India",
            "title": opp.title,
            "drive_type": opp.drive_type,
            "drive_tier": get_effective_tier(opp),
            "ctc_or_stipend": opp.ctc_or_stipend,
            "description": opp.description,
            "deadline": opp.deadline.strftime("%Y-%m-%d"),
            "min_cgpa": opp.min_cgpa,
            "eligible_branches": opp.eligible_branches,
            "is_open": opp.is_open,
            "already_applied": opp.id in applied_opp_ids,
            "application_status": app_status,
            "is_eligible": is_eligible,
            "eligibility_checks": checks,
            "job_match": job_match,
        })

    return render_template(
        "student/opportunities.html",
        opportunities=opportunity_cards,
        companies=companies,
        profile=profile,
        has_resume=has_resume,
        has_academic_profile=has_academic_profile,
        profile_incomplete=profile_incomplete,
        readiness=readiness,
        search_q=request.args.get("q", ""),
        drive_filter=drive_filter,
        company_filter=company_filter,
        status_filter=status_filter,
        eligible_only=eligible_only,
        resumes=profile.resumes,
    )


@student_bp.route("/student/apply/<int:opp_id>", methods=["POST"])
@student_required
def apply(opp_id):
    profile = current_user.student_profile
    if not profile:
        flash("Please complete your student profile first.", "warning")
        return redirect(url_for("student.profile"))

    opp = db.session.get(Opportunity, opp_id)
    if not opp:
        flash("Opportunity not found.", "danger")
        return redirect(url_for("student.opportunities"))

    if not opp.is_open:
        flash("This drive is currently closed.", "warning")
        return redirect(url_for("student.opportunities"))

    existing = Application.query.filter_by(student_id=profile.id, opportunity_id=opp.id).first()
    if existing:
        flash("You have already applied to this drive.", "warning")
        return redirect(url_for("student.opportunities"))

    is_eligible, _ = evaluate_eligibility(profile, opp)
    if not is_eligible:
        flash("You do not meet the eligibility criteria for this drive.", "danger")
        return redirect(url_for("student.opportunities"))

    resume_id_raw = request.form.get("resume_id", "").strip()
    selected_resume_id = None
    if resume_id_raw.isdigit():
        from campushire.models import Resume
        res_obj = Resume.query.filter_by(id=int(resume_id_raw), student_id=profile.id).first()
        if res_obj:
            selected_resume_id = res_obj.id
    elif profile.resumes:
        selected_resume_id = profile.resumes[0].id

    from campushire.models import ApplicationStatusHistory
    application = Application(
        student_id=profile.id,
        opportunity_id=opp.id,
        resume_id=selected_resume_id,
        status="Applied",
    )
    db.session.add(application)
    db.session.flush()
    db.session.add(
        ApplicationStatusHistory(
            application_id=application.id,
            status="Applied",
            note="Application submitted",
            changed_by=current_user.id,
        )
    )
    db.session.commit()
    notify_new_application(application)
    notify_application_receipt(current_user, opp)
    flash(f"Successfully applied to {opp.company.name} — {opp.title}!", "success")
    return redirect(url_for("student.applications"))


@student_bp.route("/student/applications/<int:app_id>/feedback", methods=["POST"])
@student_required
def submit_interview_feedback(app_id):
    profile = current_user.student_profile
    if not profile:
        flash("Please complete your student profile first.", "warning")
        return redirect(url_for("student.profile"))

    app_row = Application.query.filter_by(id=app_id, student_id=profile.id).first()
    if not app_row:
        abort(404)

    if app_row.status not in ("Interview Scheduled", "Selected"):
        flash("Feedback can only be submitted after an interview is scheduled or selected.", "warning")
        return redirect(url_for("student.applications"))

    feedback = request.form.get("interview_feedback", "").strip()
    try:
        rating = int(request.form.get("difficulty_rating", "3"))
    except ValueError:
        rating = 3
    rating = max(1, min(5, rating))

    app_row.interview_feedback = feedback or None
    app_row.difficulty_rating = rating
    db.session.commit()
    flash("Thank you! Your interview feedback has been saved for TPO insights.", "success")
    return redirect(url_for("student.applications"))


@student_bp.route("/student/interviews/<int:schedule_id>/ics")
@student_required
def download_interview_ics(schedule_id):
    from flask import Response
    from campushire.models import InterviewSchedule
    from utils.scheduler import generate_interview_ics

    profile = current_user.student_profile
    sched = db.session.get(InterviewSchedule, schedule_id)
    if not sched or sched.application.student_id != profile.id:
        abort(404)

    opp = sched.application.opportunity
    ics_content = generate_interview_ics(
        title=opp.title,
        company_name=opp.company.name,
        round_name=sched.round_name,
        start_time=sched.start_time,
        end_time=sched.end_time,
        venue=sched.venue,
        description=sched.notes or "",
    )
    return Response(
        ics_content,
        mimetype="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=interview_{sched.id}.ics"},
    )


@student_bp.route("/student/applications/<int:app_id>/note", methods=["POST"])
@student_required
def update_application_note(app_id):
    profile = current_user.student_profile
    app_row = Application.query.filter_by(id=app_id, student_id=profile.id).first()
    if not app_row:
        abort(404)
    follow_up_raw = request.form.get("follow_up_on", "").strip()
    private_note = request.form.get("private_note", "").strip()
    if follow_up_raw:
        from datetime import datetime
        try:
            app_row.follow_up_on = datetime.strptime(follow_up_raw, "%Y-%m-%d").date()
        except ValueError:
            flash("Invalid follow-up date format.", "danger")
            return redirect(url_for("student.applications"))
    else:
        app_row.follow_up_on = None
    app_row.private_note = private_note or None
    db.session.commit()
    flash("Application note and follow-up reminder saved.", "success")
    return redirect(url_for("student.applications"))


@student_bp.route("/student/offers/<int:offer_id>/respond", methods=["POST"])
@student_required
def respond_offer(offer_id):
    from campushire.models import Offer
    from utils.policy import evaluate_offer_policy, get_active_policy, get_effective_ctc_lpa

    profile = current_user.student_profile
    offer = db.session.get(Offer, offer_id)
    if not offer or offer.application.student_id != profile.id:
        abort(404)

    decision = request.form.get("decision", "").strip()
    if decision not in {"Accepted", "Declined"}:
        flash("Invalid offer response.", "danger")
        return redirect(url_for("student.applications"))

    if decision == "Accepted":
        opp = offer.application.opportunity
        if opp.drive_type == "Placement":
            policy = get_active_policy()
            max_offers = int(getattr(policy, "max_offers_per_student", 2) or 2)
            accepted_offers = [
                a.offer
                for a in Application.query.filter_by(student_id=profile.id).all()
                if a.offer and a.offer.id != offer.id and a.offer.status in {"Accepted", "Joined"}
                and a.opportunity.drive_type == "Placement"
            ]
            if len(accepted_offers) >= max_offers:
                flash(
                    f"Cannot accept offer: maximum limit of {max_offers} accepted placement offer(s) reached.",
                    "danger",
                )
                return redirect(url_for("student.applications"))

            # Also check offer-cap / upgrade multiplier against other accepted offers
            best_existing = max(
                (o.ctc_lpa or get_effective_ctc_lpa(o.application.opportunity) for o in accepted_offers),
                default=0.0,
            )
            multiplier = float(getattr(policy, "upgrade_multiplier", 2.0) or 2.0)
            target_ctc = offer.ctc_lpa or get_effective_ctc_lpa(opp)
            if accepted_offers and best_existing > 0 and target_ctc < round(best_existing * multiplier, 2):
                flash(
                    f"Cannot accept offer: campus {multiplier:g}x rule requires >= {best_existing * multiplier:.2f} LPA.",
                    "danger",
                )
                return redirect(url_for("student.applications"))

    offer.status = decision
    db.session.commit()
    flash(f"Offer {decision.lower()} successfully.", "success")
    return redirect(url_for("student.applications"))


@student_bp.route("/student/applications")
@student_required
def applications():
    from utils.scheduler import notify_follow_up_reminders
    notify_follow_up_reminders()

    profile = current_user.student_profile
    status_filter = request.args.get("status", "ALL").strip()
    resume_filter = request.args.get("resume_id", "ALL").strip()

    all_apps = (
        Application.query.filter_by(student_id=profile.id)
        .order_by(Application.updated_at.desc(), Application.applied_at.desc())
        .all()
    )
    apps = all_apps
    if status_filter != "ALL":
        apps = [a for a in apps if a.status == status_filter]
    if resume_filter != "ALL" and resume_filter.isdigit():
        rid = int(resume_filter)
        apps = [a for a in apps if a.resume_id == rid]

    pipeline_columns = [
        {"key": "Applied", "label": "Applied", "badge": "bg-secondary", "apps": []},
        {"key": "Shortlisted", "label": "Shortlisted", "badge": "bg-info text-dark", "apps": []},
        {"key": "Interview Scheduled", "label": "Interview Scheduled", "badge": "bg-warning text-dark", "apps": []},
        {"key": "Selected", "label": "Selected (Offer)", "badge": "bg-success", "apps": []},
        {"key": "Rejected", "label": "Not Progressed", "badge": "bg-danger", "apps": []},
    ]
    col_map = {col["key"]: col for col in pipeline_columns}
    for app_item in apps:
        col = col_map.get(app_item.status, col_map["Applied"])
        col["apps"].append(app_item)

    schedules, clashing_ids, clash_warnings = get_student_interview_clash_map(profile.id)
    interview_by_app = {}
    for sched in schedules:
        interview_by_app.setdefault(sched.application_id, []).append(sched)

    status_summary = {
        "in_process": sum(1 for a in apps if a.status in {"Applied", "Interview Scheduled"}),
        "shortlisted": sum(1 for a in apps if a.status == "Shortlisted"),
        "selected": sum(1 for a in apps if a.status == "Selected"),
        "rejected": sum(1 for a in apps if a.status == "Rejected"),
    }
    recent_notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
        .all()
    )

    return render_template(
        "student/applications.html",
        applications=apps,
        pipeline_columns=pipeline_columns,
        schedules=schedules,
        clashing_ids=clashing_ids,
        clash_warnings=clash_warnings,
        interview_by_app=interview_by_app,
        status_summary=status_summary,
        recent_notifications=recent_notifications,
        profile=profile,
        resumes=profile.resumes,
        status_filter=status_filter,
        resume_filter=resume_filter,
    )


@student_bp.route("/student/resumes/<int:resume_id>/delete", methods=["POST"])
@student_required
def delete_resume_version(resume_id):
    from campushire.models import Resume
    profile = current_user.student_profile
    res = Resume.query.filter_by(id=resume_id, student_id=profile.id).first()
    if not res:
        abort(404)
    db.session.delete(res)
    db.session.commit()
    flash(f"Removed resume version '{res.label}'.", "info")
    return redirect(url_for("student.profile"))


@student_bp.route("/student/profile", methods=["GET", "POST"])
@student_required
def profile():
    student_prof = current_user.student_profile
    student_apps = Application.query.filter_by(student_id=student_prof.id).all()
    readiness = compute_readiness_score(student_prof, applications=student_apps)
    companies = Company.query.order_by(Company.name.asc()).all()
    ats_report = deserialize_ats_report(student_prof.ats_feedback)

    def _render_profile():
        from utils.eligibility import simulate
        try:
            sim_cgpa = float(request.args.get("sim_cgpa", min(10.0, round(student_prof.cgpa + 0.5, 2))))
        except ValueError:
            sim_cgpa = min(10.0, round(student_prof.cgpa + 0.5, 2))
        try:
            sim_backlogs = max(0, int(request.args.get("sim_backlogs", 0)))
        except ValueError:
            sim_backlogs = 0

        simulation = simulate(
            student_prof,
            overrides={"cgpa": sim_cgpa, "active_backlogs": sim_backlogs},
        )
        return render_template(
            "student/profile.html",
            profile=student_prof,
            readiness=readiness,
            companies=companies,
            ats_report=ats_report,
            simulation=simulation,
            resumes=student_prof.resumes,
        )

    if request.method == "POST":
        roll_no = request.form.get("roll_no", "").strip().upper()
        branch = request.form.get("branch", "").strip().upper()
        if branch == "OTHER":
            custom_branch = request.form.get("custom_branch", "").strip().upper()
            if custom_branch:
                branch = custom_branch[:20]
        skills = request.form.get("skills", "").strip()
        target_company_raw = request.form.get("target_company_id", "").strip()
        target_company_id = int(target_company_raw) if target_company_raw.isdigit() else None

        try:
            cgpa = float(request.form.get("cgpa", 0))
            grad_year = int(request.form.get("graduation_year", 2026))
            active_backlogs = int(request.form.get("active_backlogs", 0))
        except ValueError:
            flash("CGPA, Graduation Year, and Backlogs must be valid numbers.", "danger")
            return _render_profile()

        if not roll_no or not branch:
            flash("Roll Number and Branch are required.", "danger")
            return _render_profile()

        if not (0.0 <= cgpa <= 10.0):
            flash("CGPA must be between 0.0 and 10.0.", "danger")
            return _render_profile()

        if active_backlogs < 0:
            flash("Active backlogs cannot be negative.", "danger")
            return _render_profile()

        dup_roll = StudentProfile.query.filter(
            StudentProfile.roll_no == roll_no,
            StudentProfile.id != student_prof.id,
        ).first()
        if dup_roll:
            flash("Another student already uses that Roll Number.", "warning")
            return _render_profile()

        resume_uploaded_now = False
        resume_file = request.files.get("resume")
        if resume_file and resume_file.filename:
            from campushire.models import Resume
            if len(student_prof.resumes) >= 5:
                flash("Resume limit reached (max 5 versions). Delete an older resume version first.", "warning")
                return _render_profile()
            if not allowed_resume_file(resume_file.filename):
                flash("Invalid resume format. Only .pdf and .docx files are allowed.", "danger")
                return _render_profile()

            safe_name = secure_filename(resume_file.filename)
            unique_name = f"student_{student_prof.id}_{uuid.uuid4().hex[:8]}_{safe_name}"
            save_path = os.path.join(current_app.config["UPLOAD_FOLDER"], unique_name)
            resume_file.save(save_path)

            student_prof.resume_filename = unique_name
            student_prof.resume_verification_status = "Pending"
            student_prof.resume_verified_by = None
            student_prof.resume_verified_notes = None
            student_prof.resume_verified_at = None
            resume_uploaded_now = True

            target_comp = db.session.get(Company, target_company_id) if target_company_id else None
            target_kw = [target_comp.name] if target_comp else []
            ver_report = analyze_resume_ats(save_path, declared_skills=skills, target_keywords=target_kw)
            label = request.form.get("resume_label", "").strip() or safe_name
            db.session.add(
                Resume(
                    student_id=student_prof.id,
                    label=label[:100],
                    file_path=unique_name,
                    ats_score=ver_report["score"],
                    ats_feedback=serialize_ats_report(ver_report),
                )
            )

        student_prof.roll_no = roll_no
        student_prof.branch = branch
        student_prof.cgpa = cgpa
        student_prof.graduation_year = grad_year
        student_prof.active_backlogs = active_backlogs
        student_prof.skills = skills
        student_prof.target_company_id = target_company_id

        # Run ATS check when resume is uploaded or already exists
        if student_prof.resume_filename:
            resume_path = os.path.join(current_app.config["UPLOAD_FOLDER"], student_prof.resume_filename)
            if os.path.exists(resume_path):
                target_comp = db.session.get(Company, target_company_id) if target_company_id else None
                target_kw = [target_comp.name] if target_comp else []
                report = analyze_resume_ats(resume_path, declared_skills=skills, target_keywords=target_kw)
                student_prof.ats_score = report["score"]
                student_prof.ats_status = report["status"]
                student_prof.ats_feedback = serialize_ats_report(report)
                student_prof.ats_checked_at = utcnow()

        db.session.commit()

        if resume_uploaded_now:
            notify_resume_uploaded(student_prof)
            flash(
                f"Academic profile updated successfully! Resume ATS check: {student_prof.ats_status} ({student_prof.ats_score}/100).",
                "success" if student_prof.ats_status == "ATS Friendly" else "warning",
            )
        else:
            flash("Academic profile updated successfully!", "success")
        return redirect(url_for("student.profile"))

    return _render_profile()


@student_bp.route("/resumes/<int:student_id>")
@login_required
def download_resume(student_id):
    is_admin = current_user.role == "admin"
    is_owner = (
        current_user.role == "student"
        and current_user.student_profile is not None
        and current_user.student_profile.id == student_id
    )
    is_authorized_recruiter = False
    if current_user.role == "recruiter" and current_user.recruiter_profile is not None:
        company_id = current_user.recruiter_profile.company_id
        is_authorized_recruiter = (
            db.session.query(Application.id)
            .join(Opportunity, Application.opportunity_id == Opportunity.id)
            .filter(Application.student_id == student_id, Opportunity.company_id == company_id)
            .first()
            is not None
        )

    if not (is_admin or is_owner or is_authorized_recruiter):
        abort(403)

    st_profile = db.session.get(StudentProfile, student_id)
    if not st_profile or not st_profile.resume_filename:
        abort(404)

    if is_authorized_recruiter:
        from campushire.services.audit_service import log_audit_event
        log_audit_event(
            user_id=current_user.id,
            action="download_resume",
            entity="StudentProfile",
            entity_id=st_profile.id,
            after={"roll_no": st_profile.roll_no, "file": st_profile.resume_filename},
            commit=True,
        )

    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"],
        st_profile.resume_filename,
        as_attachment=True,
    )


@student_bp.route("/student/queries", methods=["GET", "POST"])
@student_required
def queries():
    from campushire.models import Query
    profile = current_user.student_profile
    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()
        if not subject or not message:
            flash("Subject and message are required.", "danger")
            return redirect(url_for("student.queries"))
        q = Query(
            student_id=profile.id,
            subject=subject[:150],
            message=message,
            status="Open",
            visibility="private",
        )
        db.session.add(q)
        db.session.flush()

        from campushire.models import User
        from campushire.services.notification_service import create_notification

        admins = User.query.filter_by(role="admin").all()
        for adm in admins:
            create_notification(
                user_id=adm.id,
                category="student_query",
                title=f"New Student Query: {subject[:100]}",
                message=f"{current_user.full_name} ({profile.roll_no}) asked: {message[:180]}",
                action_url=url_for("admin.queries"),
            )

        db.session.commit()
        flash("Your query has been submitted to the Placement Cell.", "success")
        return redirect(url_for("student.queries"))

    my_queries = (
        Query.query.filter_by(student_id=profile.id)
        .order_by(Query.created_at.desc())
        .all()
    )
    return render_template("student/queries.html", queries=my_queries, profile=profile)
