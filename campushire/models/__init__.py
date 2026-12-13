"""
Campushire Database Models Package.
Exports all models and re-exports db from campushire.extensions.
"""
from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash
from campushire.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")  # 'student', 'recruiter', 'admin'
    profile_picture = db.Column(db.String(255), nullable=True)
    google_id = db.Column(db.String(120), unique=True, nullable=True)
    provisioned_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    provisioned_by = db.relationship("User", remote_side=[id], backref="provisioned_users")
    student_profile = db.relationship(
        "StudentProfile", backref="user", uselist=False, cascade="all, delete-orphan"
    )
    recruiter_profile = db.relationship(
        "RecruiterProfile", backref="user", uselist=False, cascade="all, delete-orphan"
    )
    bulk_import_logs = db.relationship("BulkImportLog", backref="imported_by_user", lazy=True)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class StudentProfile(db.Model):
    __tablename__ = "student_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    roll_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    branch = db.Column(db.String(20), nullable=False)
    cgpa = db.Column(db.Float, nullable=False, default=0.0)
    graduation_year = db.Column(db.Integer, nullable=False, default=2026)
    active_backlogs = db.Column(db.Integer, nullable=False, default=0)
    skills = db.Column(db.Text, nullable=True)
    resume_filename = db.Column(db.String(255), nullable=True)
    resume_verification_status = db.Column(db.String(30), nullable=False, default="Pending")
    resume_verified_by = db.Column(db.String(120), nullable=True)
    resume_verified_notes = db.Column(db.String(255), nullable=True)
    resume_verified_at = db.Column(db.DateTime, nullable=True)
    target_company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=True)
    ats_score = db.Column(db.Integer, nullable=False, default=0)
    ats_status = db.Column(db.String(30), nullable=False, default="Not Checked")
    ats_feedback = db.Column(db.Text, nullable=True)
    ats_checked_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    target_company = db.relationship("Company", foreign_keys=[target_company_id])
    applications = db.relationship(
        "Application", backref="student", lazy=True, cascade="all, delete-orphan"
    )
    resumes = db.relationship(
        "Resume", backref="student", lazy=True, cascade="all, delete-orphan", order_by="Resume.uploaded_at.desc()"
    )
    queries = db.relationship(
        "Query", backref="student", lazy=True, cascade="all, delete-orphan"
    )


class Company(db.Model):
    __tablename__ = "companies"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    industry = db.Column(db.String(80), nullable=True)
    location = db.Column(db.String(100), nullable=True)
    website = db.Column(db.String(200), nullable=True)

    opportunities = db.relationship(
        "Opportunity", backref="company", lazy=True, cascade="all, delete-orphan"
    )
    recruiters = db.relationship(
        "RecruiterProfile", backref="company", lazy=True, cascade="all, delete-orphan"
    )


class RecruiterProfile(db.Model):
    __tablename__ = "recruiter_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    designation = db.Column(db.String(100), nullable=False, default="Talent Acquisition")
    is_authorized = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class Opportunity(db.Model):
    __tablename__ = "opportunities"

    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    drive_type = db.Column(db.String(30), nullable=False)  # 'Internship' or 'Placement'
    drive_tier = db.Column(db.String(30), nullable=False, default="Regular")  # 'Internship', 'Regular', 'Dream', 'Super-Dream'
    ctc_or_stipend = db.Column(db.String(60), nullable=False)
    ctc_lpa = db.Column(db.Float, nullable=False, default=0.0)
    description = db.Column(db.Text, nullable=False)
    min_cgpa = db.Column(db.Float, nullable=False, default=0.0)
    eligible_branches = db.Column(db.String(200), nullable=False, default="ALL")
    eligible_grad_year = db.Column(db.Integer, nullable=False, default=2026)
    max_backlogs = db.Column(db.Integer, nullable=False, default=0)
    deadline = db.Column(db.Date, nullable=False)
    result_deadline = db.Column(db.DateTime, nullable=True)
    drive_closed_at = db.Column(db.DateTime, nullable=True)
    is_open = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    applications = db.relationship(
        "Application", backref="opportunity", lazy=True, cascade="all, delete-orphan"
    )
    bulk_import_logs = db.relationship(
        "BulkImportLog", backref="opportunity", lazy=True, cascade="all, delete-orphan"
    )
    schedules = db.relationship(
        "DriveSchedule", backref="opportunity", lazy=True, cascade="all, delete-orphan"
    )
    shortlist_versions = db.relationship(
        "ShortlistVersion", backref="opportunity", lazy=True, cascade="all, delete-orphan", order_by="ShortlistVersion.version_no.desc()"
    )


class Application(db.Model):
    __tablename__ = "applications"
    __table_args__ = (
        db.UniqueConstraint("student_id", "opportunity_id", name="uq_student_opportunity"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student_profiles.id"), nullable=False)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id"), nullable=False)
    resume_id = db.Column(db.Integer, db.ForeignKey("resumes.id"), nullable=True)
    status = db.Column(db.String(30), nullable=False, default="Applied")
    remarks = db.Column(db.String(255), nullable=True)
    follow_up_on = db.Column(db.Date, nullable=True)
    private_note = db.Column(db.Text, nullable=True)
    interview_feedback = db.Column(db.Text, nullable=True)
    difficulty_rating = db.Column(db.Integer, nullable=True)
    applied_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    interviews = db.relationship(
        "InterviewSchedule", backref="application", lazy=True, cascade="all, delete-orphan"
    )
    status_history = db.relationship(
        "ApplicationStatusHistory", backref="application", lazy=True, cascade="all, delete-orphan", order_by="ApplicationStatusHistory.changed_at.asc()"
    )
    resume = db.relationship("Resume", foreign_keys=[resume_id])
    offer = db.relationship(
        "Offer", backref="application", uselist=False, cascade="all, delete-orphan"
    )


class InterviewSchedule(db.Model):
    __tablename__ = "interview_schedules"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False)
    round_name = db.Column(db.String(60), nullable=False, default="Technical Interview")
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    venue = db.Column(db.String(120), nullable=False, default="Placement Seminar Hall")
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class DriveSchedule(db.Model):
    __tablename__ = "drive_schedules"

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id"), nullable=False)
    event_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    venue = db.Column(db.String(100), nullable=False)
    round_type = db.Column(db.String(50), nullable=False, default="Aptitude Test")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class BulkImportLog(db.Model):
    __tablename__ = "bulk_import_logs"

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id"), nullable=False)
    admin_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    updated_count = db.Column(db.Integer, nullable=False, default=0)
    skipped_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    category = db.Column(db.String(40), nullable=False, default="general")
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.String(300), nullable=False)
    action_url = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    recipient = db.relationship("User", backref=db.backref("notifications", lazy=True, cascade="all, delete-orphan"))


class ShortlistVersion(db.Model):
    __tablename__ = "shortlist_versions"

    id = db.Column(db.Integer, primary_key=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id"), nullable=False, index=True)
    version_no = db.Column(db.Integer, nullable=False, default=1)
    published_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    published_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    change_reason = db.Column(db.String(255), nullable=True)
    summary = db.Column(db.Text, nullable=True)

    publisher = db.relationship("User", foreign_keys=[published_by])


class ApplicationStatusHistory(db.Model):
    __tablename__ = "application_status_history"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False)
    note = db.Column(db.String(255), nullable=True)
    changed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    changed_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    actor = db.relationship("User", foreign_keys=[changed_by])


class PlacementPolicy(db.Model):
    __tablename__ = "placement_policies"

    id = db.Column(db.Integer, primary_key=True)
    max_offers_per_student = db.Column(db.Integer, nullable=False, default=2)
    upgrade_multiplier = db.Column(db.Float, nullable=False, default=2.0)
    allow_higher_tier_only = db.Column(db.Boolean, nullable=False, default=True)
    default_min_cgpa = db.Column(db.Float, nullable=False, default=0.0)
    default_max_backlogs = db.Column(db.Integer, nullable=False, default=0)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Resume(db.Model):
    __tablename__ = "resumes"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student_profiles.id"), nullable=False, index=True)
    label = db.Column(db.String(100), nullable=False, default="Primary Resume")
    file_path = db.Column(db.String(255), nullable=False)
    ats_score = db.Column(db.Integer, nullable=False, default=0)
    ats_feedback = db.Column(db.Text, nullable=True)
    uploaded_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class Offer(db.Model):
    __tablename__ = "offers"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), unique=True, nullable=False)
    tier = db.Column(db.String(30), nullable=False, default="Regular")
    package = db.Column(db.String(60), nullable=False)
    ctc_lpa = db.Column(db.Float, nullable=False, default=0.0)
    status = db.Column(db.String(30), nullable=False, default="Offered")  # Offered, Accepted, Declined, Joined, Delayed
    joining_date = db.Column(db.Date, nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    action = db.Column(db.String(80), nullable=False)
    entity = db.Column(db.String(60), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    before = db.Column(db.Text, nullable=True)
    after = db.Column(db.Text, nullable=True)
    at = db.Column(db.DateTime, default=utcnow, nullable=False)

    actor = db.relationship("User", foreign_keys=[user_id])


class Query(db.Model):
    __tablename__ = "queries"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student_profiles.id"), nullable=False, index=True)
    subject = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Open")  # Open, Answered, Closed
    visibility = db.Column(db.String(20), nullable=False, default="private")  # private, public
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    replies = db.relationship(
        "QueryReply", backref="query", lazy=True, cascade="all, delete-orphan", order_by="QueryReply.created_at.asc()"
    )


class QueryReply(db.Model):
    __tablename__ = "query_replies"

    id = db.Column(db.Integer, primary_key=True)
    query_id = db.Column(db.Integer, db.ForeignKey("queries.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    author = db.relationship("User", foreign_keys=[user_id])
