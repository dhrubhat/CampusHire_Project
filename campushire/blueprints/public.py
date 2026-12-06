from datetime import datetime, timezone
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from campushire.extensions import db
from campushire.models import Application, Company, Notification, Opportunity, StudentProfile

public_bp = Blueprint("public", __name__)


def redirect_for_role(role: str):
    """Direct authenticated users to their corresponding dashboard."""
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    if role == "recruiter":
        return redirect(url_for("recruiter.dashboard"))
    return redirect(url_for("student.opportunities"))


@public_bp.route("/")
def index():
    """CampusHire Landing Page."""
    if current_user.is_authenticated:
        return redirect_for_role(current_user.role)
    stats = {
        "companies": Company.query.count(),
        "open_drives": Opportunity.query.filter_by(is_open=True).count(),
        "students": StudentProfile.query.count(),
    }
    return render_template("index.html", stats=stats)


@public_bp.route("/user-guide")
def user_guide():
    """CampusHire Complete User Manual."""
    return render_template("user_guide.html")


@public_bp.route("/notifications")
@login_required
def notifications():
    """Unified Notification Center for Students, Recruiters, and Placement Officers."""
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.is_read.asc(), Notification.created_at.desc())
        .all()
    )
    return render_template("notifications.html", notifications=items)


@public_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notif_id):
    notif = db.session.get(Notification, notif_id)
    if not notif or notif.user_id != current_user.id:
        abort(404)
    notif.is_read = True
    db.session.commit()
    if request.form.get("go") == "1" and notif.action_url:
        return redirect(notif.action_url)
    return redirect(request.referrer or url_for("public.notifications"))


@public_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "info")
    return redirect(request.referrer or url_for("public.notifications"))


@public_bp.route("/api/realtime/status")
@login_required
def realtime_status():
    """
    Real-time status sync endpoint enforcing strict role-based visibility constraints:
    - Student: sees only their own profile, ATS status, and applications.
    - Recruiter: sees only drives & applicants belonging to their own company.
    - Admin (Placement Officer): sees global placement operations summary.
    """
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    payload = {
        "role": current_user.role,
        "unread_notifications": unread_count,
        "server_time": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
    }

    if current_user.role == "student" and current_user.student_profile:
        prof = current_user.student_profile
        apps = Application.query.filter_by(student_id=prof.id).order_by(Application.updated_at.desc()).all()
        payload.update({
            "visibility_scope": "self_only",
            "ats_score": prof.ats_score,
            "ats_status": prof.ats_status,
            "resume_verification_status": prof.resume_verification_status,
            "applications": [
                {
                    "id": a.id,
                    "opportunity_id": a.opportunity_id,
                    "company": a.opportunity.company.name,
                    "title": a.opportunity.title,
                    "status": a.status,
                }
                for a in apps
            ],
        })
    elif current_user.role == "recruiter" and current_user.recruiter_profile:
        comp_id = current_user.recruiter_profile.company_id
        comp_opps = Opportunity.query.filter_by(company_id=comp_id).all()
        opp_ids = [o.id for o in comp_opps]
        apps = (
            Application.query.filter(Application.opportunity_id.in_(opp_ids))
            .order_by(Application.updated_at.desc())
            .limit(20)
            .all()
            if opp_ids
            else []
        )
        payload.update({
            "visibility_scope": f"company:{comp_id}",
            "total_drives": len(comp_opps),
            "open_drives": sum(1 for o in comp_opps if o.is_open),
            "total_applications": len(apps),
            "applications": [
                {
                    "id": a.id,
                    "student_name": a.student.user.full_name,
                    "roll_no": a.student.roll_no,
                    "status": a.status,
                    "ats_score": a.student.ats_score,
                    "ats_status": a.student.ats_status,
                    "resume_verification_status": a.student.resume_verification_status,
                }
                for a in apps
            ],
        })
    elif current_user.role == "admin":
        payload.update({
            "visibility_scope": "campus_global",
            "total_students": StudentProfile.query.count(),
            "total_applications": Application.query.count(),
            "total_selected": Application.query.filter_by(status="Selected").count(),
            "pending_resumes": StudentProfile.query.filter(
                StudentProfile.resume_filename.isnot(None),
                StudentProfile.resume_verification_status == "Pending",
            ).count(),
            "ats_friendly_resumes": StudentProfile.query.filter_by(ats_status="ATS Friendly").count(),
        })

    return jsonify(payload)
