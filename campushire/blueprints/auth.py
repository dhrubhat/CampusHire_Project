import json
import secrets
import urllib.parse
import urllib.request
from datetime import datetime
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from campushire.extensions import db
from campushire.models import Company, RecruiterProfile, StudentProfile, User
from campushire.blueprints.public import redirect_for_role
from utils.validators import is_valid_email_format, is_valid_student_email

auth_bp = Blueprint("auth", __name__)


@auth_bp.context_processor
def inject_google_auth_context():
    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET", "")
    return {
        "google_oauth_enabled": bool(client_id and client_secret),
    }


def handle_role_login(expected_role: str):
    """Shared login handler enforcing separate Student, Recruiter, and Placement-Cell portals."""
    if current_user.is_authenticated:
        return redirect_for_role(current_user.role)

    portal_labels = {
        "student": "Student",
        "recruiter": "Recruiter",
        "admin": "Placement Cell",
    }

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", active_portal=expected_role)

        if user.role != expected_role:
            flash(
                f"This account belongs to the {portal_labels.get(user.role, user.role)} portal. "
                f"Please sign in using the {portal_labels.get(user.role, user.role)} tab.",
                "warning",
            )
            return render_template("auth/login.html", active_portal=user.role)

        if expected_role == "recruiter" and (not user.recruiter_profile or not user.recruiter_profile.is_authorized):
            flash(
                "Your recruiter account is pending Placement Officer authorization. "
                "You will receive an email notification once approved.",
                "warning",
            )
            return render_template("auth/login.html", active_portal="recruiter")

        session.permanent = True
        login_user(user, remember=True)
        session.permanent = True
        session["user_role"] = user.role
        session["user_name"] = user.full_name
        session["login_time"] = datetime.now().isoformat()
        flash(f"Welcome back, {user.full_name}!", "success")
        next_page = request.args.get("next")
        if next_page and next_page.startswith("/"):
            return redirect(next_page)
        return redirect_for_role(user.role)

    return render_template("auth/login.html", active_portal=expected_role)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    portal = request.form.get("portal", "student") if request.method == "POST" else request.args.get("portal", "student")
    return handle_role_login(portal)


@auth_bp.route("/login/student", methods=["GET", "POST"])
def login_student():
    return handle_role_login("student")


@auth_bp.route("/login/recruiter", methods=["GET", "POST"])
def login_recruiter():
    return handle_role_login("recruiter")


@auth_bp.route("/login/admin", methods=["GET", "POST"])
def login_admin():
    return handle_role_login("admin")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect_for_role(current_user.role)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_no = request.form.get("roll_no", "").strip().upper()
        branch = request.form.get("branch", "CSE").strip().upper()
        if branch == "OTHER":
            custom_branch = request.form.get("custom_branch", "").strip().upper()
            if custom_branch:
                branch = custom_branch[:20]
        grad_year_raw = request.form.get("graduation_year", "2026").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([full_name, email, roll_no, password]):
            flash("All required fields must be filled.", "danger")
            return render_template("auth/register.html")

        if not is_valid_student_email(email):
            flash(
                "Invalid student email domain. Email must end with .com, .ac.in, or <collegename>.ac.in.",
                "danger",
            )
            return render_template("auth/register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register.html")

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "warning")
            return render_template("auth/register.html")

        if StudentProfile.query.filter_by(roll_no=roll_no).first():
            flash("A student with this Roll Number is already registered.", "warning")
            return render_template("auth/register.html")

        try:
            grad_year = int(grad_year_raw)
        except ValueError:
            flash("Graduation year must be a valid number.", "danger")
            return render_template("auth/register.html")

        user = User(full_name=full_name, email=email, role="student")
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        profile = StudentProfile(
            user_id=user.id,
            roll_no=roll_no,
            branch=branch,
            cgpa=0.0,
            graduation_year=grad_year,
            active_backlogs=0,
        )
        db.session.add(profile)
        db.session.commit()

        flash("Student registration successful! Sign in via the Student Portal and complete your academic profile.", "success")
        return redirect(url_for("auth.login_student"))

    return render_template("auth/register.html")


@auth_bp.route("/register/recruiter", methods=["GET", "POST"])
def register_recruiter():
    if current_user.is_authenticated:
        return redirect_for_role(current_user.role)

    companies = Company.query.order_by(Company.name.asc()).all()

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        company_select = request.form.get("company_select", "").strip()
        company_name_input = request.form.get("company_name", "").strip()
        company_name = company_name_input if (company_select == "__other__" or not company_select) else company_select
        designation = request.form.get("designation", "Talent Acquisition").strip()
        industry = request.form.get("industry", "").strip()
        location = request.form.get("location", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([full_name, email, company_name, password]):
            flash("All required fields must be filled.", "danger")
            return render_template("auth/register_recruiter.html", companies=companies)

        if not is_valid_email_format(email):
            flash("Please provide a valid work email address.", "danger")
            return render_template("auth/register_recruiter.html", companies=companies)

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register_recruiter.html", companies=companies)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("auth/register_recruiter.html", companies=companies)

        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "warning")
            return render_template("auth/register_recruiter.html", companies=companies)

        company = Company.query.filter(func.lower(Company.name) == company_name.lower()).first()
        if not company:
            company = Company(name=company_name, industry=industry or None, location=location or None)
            db.session.add(company)
            db.session.flush()

        user = User(full_name=full_name, email=email, role="recruiter")
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        recruiter_profile = RecruiterProfile(
            user_id=user.id,
            company_id=company.id,
            designation=designation or "Talent Acquisition",
            is_authorized=False,
        )
        db.session.add(recruiter_profile)
        db.session.flush()

        from campushire.services.notification_service import create_notification
        admins = User.query.filter_by(role="admin").all()
        for adm in admins:
            create_notification(
                user_id=adm.id,
                category="recruiter_pending",
                title=f"Recruiter Authorization Request: {full_name}",
                message=f"{full_name} ({email}) from {company.name} is requesting access to the Recruiter Portal.",
                action_url=url_for("admin.team_management"),
            )
        db.session.commit()

        flash(
            "Recruiter registration submitted! A Placement Officer has been notified and must authorize your account before you can sign in.",
            "info",
        )
        return redirect(url_for("auth.login_recruiter"))

    return render_template("auth/register_recruiter.html", companies=companies)


def _complete_google_login(email: str, full_name: str, google_id: str, portal: str):
    """Shared helper for Google OAuth callback and local Google Account Picker."""
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first()

    if user:
        if user.role != portal:
            portal_labels = {"student": "Student", "recruiter": "Recruiter", "admin": "Placement Officer"}
            flash(
                f"Access denied: this Google account is registered as a {portal_labels.get(user.role, user.role)}, "
                f"not {portal_labels.get(portal, portal)}. Please sign in through the {portal_labels.get(user.role, user.role)} portal.",
                "danger",
            )
            return redirect(url_for("auth.login", portal=portal))
        if portal == "recruiter" and (not user.recruiter_profile or not user.recruiter_profile.is_authorized):
            flash(
                "Your recruiter account is pending Placement Officer authorization. "
                "You will receive an email once approved.",
                "warning",
            )
            return redirect(url_for("auth.login", portal="recruiter"))
        if google_id and not user.google_id:
            user.google_id = google_id
            db.session.commit()
    else:
        if portal != "student":
            flash(
                "No authorized account found for this Google email. "
                "Recruiters must register first, and Placement Officers must be authorized by an Admin.",
                "warning",
            )
            return redirect(url_for("auth.login", portal=portal))

        display_name = full_name.strip() or email.split("@")[0].replace(".", " ").title()
        user = User(
            full_name=display_name,
            email=email,
            role="student",
            google_id=google_id or f"google-{secrets.token_hex(8)}",
        )
        user.set_password(secrets.token_urlsafe(16))
        db.session.add(user)
        db.session.flush()

        roll_no = f"G26{secrets.token_hex(3).upper()}"
        profile = StudentProfile(
            user_id=user.id,
            roll_no=roll_no,
            branch="CSE",
            cgpa=0.0,
            graduation_year=2026,
            active_backlogs=0,
        )
        db.session.add(profile)
        db.session.commit()
        flash("Account created via Google! Please complete your academic profile and upload your resume.", "success")

    session.permanent = True
    login_user(user, remember=True)
    session.permanent = True
    session["user_role"] = user.role
    session["user_name"] = user.full_name
    session["login_time"] = datetime.now().isoformat()
    session["auth_provider"] = "google"
    flash(f"Signed in with Google as {user.full_name} ({user.email}).", "success")
    if user.role == "student":
        return redirect(url_for("student.profile"))
    return redirect_for_role(user.role)


@auth_bp.route("/auth/google", methods=["GET", "POST"])
def google_login():
    if current_user.is_authenticated:
        return redirect_for_role(current_user.role)

    portal = (request.values.get("portal") or "student").strip().lower()
    if portal not in {"student", "recruiter", "admin"}:
        portal = "student"

    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET", "")

    if request.method == "POST":
        google_email = request.form.get("google_email", "").strip().lower()
        google_name = request.form.get("google_name", "").strip()
        google_consent = request.form.get("google_consent", "").strip()
        if google_consent != "1":
            flash("Please agree to the Google Sign-In & CampusHire privacy consent before continuing.", "warning")
            return redirect(url_for("auth.google_login", portal=portal))
        if not google_email or not is_valid_email_format(google_email):
            flash("Please enter a valid Google email address.", "danger")
            return redirect(url_for("auth.google_login", portal=portal))
        return _complete_google_login(google_email, google_name, f"local-google-{google_email}", portal)

    if client_id and client_secret:
        state_token = f"{secrets.token_urlsafe(16)}|{portal}"
        session["google_oauth_state"] = state_token
        params = urllib.parse.urlencode({
            "client_id": client_id,
            "redirect_uri": url_for("auth.google_callback", _external=True),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state_token,
            "prompt": "select_account",
        })
        return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")

    flash(
        "Google OAuth 2.0 is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env to redirect to your Google account.",
        "warning",
    )
    return redirect(url_for("auth.login", portal=portal))


@auth_bp.route("/auth/google/callback")
def google_callback():
    state = request.args.get("state", "")
    expected_state = session.pop("google_oauth_state", None)
    if not expected_state or state != expected_state:
        flash("Google Sign-In state verification failed. Please try again.", "danger")
        return redirect(url_for("auth.login"))

    portal = state.split("|")[-1] if "|" in state else "student"
    code = request.args.get("code", "")
    if not code:
        flash("Google Sign-In was cancelled.", "warning")
        return redirect(url_for("auth.login", portal=portal))

    client_id = current_app.config.get("GOOGLE_CLIENT_ID", "")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET", "")
    try:
        token_data = urllib.parse.urlencode({
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": url_for("auth.google_callback", _external=True),
            "grant_type": "authorization_code",
        }).encode("utf-8")
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=token_data, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            tokens = json.loads(resp.read().decode("utf-8"))
        access_token = tokens.get("access_token")
        info_req = urllib.request.Request(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        with urllib.request.urlopen(info_req, timeout=10) as resp:
            userinfo = json.loads(resp.read().decode("utf-8"))
        if userinfo.get("verified_email") is False:
            flash("Your Google email address is not verified by Google.", "danger")
            return redirect(url_for("auth.login", portal=portal))
        return _complete_google_login(
            userinfo.get("email", ""),
            userinfo.get("name", ""),
            userinfo.get("id", ""),
            portal,
        )
    except Exception:
        flash("Could not complete Google Sign-In. Please try again or use email/password.", "danger")
        return redirect(url_for("auth.login", portal=portal))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("public.index"))


def _password_reset_serializer():
    from itsdangerous import URLSafeTimedSerializer

    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="campushire-password-reset")


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Send a time-limited password reset link for any role (Student, Recruiter, Admin)."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter(func.lower(User.email) == email).first() if email else None
        if user:
            from campushire.services.email_notifier import send_email_async

            token = _password_reset_serializer().dumps({"user_id": user.id, "email": user.email})
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            body = (
                f"Hi {user.full_name},\n\n"
                "We received a request to reset your CampusHire password.\n"
                f"Click the link below to set a new password (valid for 1 hour):\n{reset_url}\n\n"
                "If you did not request this, you can safely ignore this email."
            )
            send_email_async(user.email, "CampusHire Password Reset Request", body)

        flash("If an account with that email exists, a password reset link has been sent.", "info")
        return redirect(url_for("auth.login_student"))

    return render_template("auth/forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    """Verify signed reset token and update user password."""
    from itsdangerous import BadSignature, SignatureExpired

    try:
        data = _password_reset_serializer().loads(token, max_age=3600)
    except (SignatureExpired, BadSignature):
        flash("This password reset link is invalid or has expired. Please request a new one.", "danger")
        return redirect(url_for("auth.forgot_password"))

    user = db.session.get(User, data.get("user_id"))
    if not user:
        flash("Account not found.", "danger")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return render_template("auth/reset_password.html", token=token)
        if password != confirm:
            flash("Passwords do not match.", "danger")
            return render_template("auth/reset_password.html", token=token)

        user.set_password(password)
        db.session.commit()
        flash("Password updated successfully! Please sign in with your new password.", "success")
        if user.role == "admin":
            return redirect(url_for("auth.login_admin"))
        if user.role == "recruiter":
            return redirect(url_for("auth.login_recruiter"))
        return redirect(url_for("auth.login_student"))

    return render_template("auth/reset_password.html", token=token)
