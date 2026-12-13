import os
from flask import Flask
from sqlalchemy import inspect, text
from campushire.config import get_config
from campushire.context_processors import register_context_processors
from campushire.errors import register_error_handlers
from campushire.extensions import csrf, db, login_manager
from campushire.models import User


def _ensure_student_profile_columns():
    """Safely add new columns to pre-existing SQLite tables if missing."""
    inspector = inspect(db.engine)
    tables = inspector.get_table_names()

    if "users" in tables:
        existing_u = {col["name"] for col in inspector.get_columns("users")}
        u_stmts = []
        if "google_id" not in existing_u:
            u_stmts.append("ALTER TABLE users ADD COLUMN google_id VARCHAR(120)")
        if "provisioned_by_id" not in existing_u:
            u_stmts.append("ALTER TABLE users ADD COLUMN provisioned_by_id INTEGER")
        for stmt in u_stmts:
            db.session.execute(text(stmt))
        if u_stmts:
            db.session.commit()

    if "student_profiles" not in tables:
        return
    existing = {col["name"] for col in inspector.get_columns("student_profiles")}
    statements = []
    if "resume_verification_status" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN resume_verification_status VARCHAR(30) NOT NULL DEFAULT 'Pending'")
    if "resume_verified_by" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN resume_verified_by VARCHAR(120)")
    if "resume_verified_notes" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN resume_verified_notes VARCHAR(255)")
    if "resume_verified_at" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN resume_verified_at DATETIME")
    if "target_company_id" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN target_company_id INTEGER")
    if "ats_score" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN ats_score INTEGER NOT NULL DEFAULT 0")
    if "ats_status" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN ats_status VARCHAR(30) NOT NULL DEFAULT 'Not Checked'")
    if "ats_feedback" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN ats_feedback TEXT")
    if "ats_checked_at" not in existing:
        statements.append("ALTER TABLE student_profiles ADD COLUMN ats_checked_at DATETIME")
    for stmt in statements:
        db.session.execute(text(stmt))
    if statements:
        db.session.commit()

    if "opportunities" in tables:
        existing_o = {col["name"] for col in inspector.get_columns("opportunities")}
        o_stmts = []
        if "result_deadline" not in existing_o:
            o_stmts.append("ALTER TABLE opportunities ADD COLUMN result_deadline DATETIME")
        if "drive_closed_at" not in existing_o:
            o_stmts.append("ALTER TABLE opportunities ADD COLUMN drive_closed_at DATETIME")
        for stmt in o_stmts:
            db.session.execute(text(stmt))
        if o_stmts:
            db.session.commit()

    if "applications" in tables:
        existing_a = {col["name"] for col in inspector.get_columns("applications")}
        a_stmts = []
        if "resume_id" not in existing_a:
            a_stmts.append("ALTER TABLE applications ADD COLUMN resume_id INTEGER")
        if "follow_up_on" not in existing_a:
            a_stmts.append("ALTER TABLE applications ADD COLUMN follow_up_on DATE")
        if "private_note" not in existing_a:
            a_stmts.append("ALTER TABLE applications ADD COLUMN private_note TEXT")
        for stmt in a_stmts:
            db.session.execute(text(stmt))
        if a_stmts:
            db.session.commit()

    if "recruiter_profiles" in tables:
        existing_r = {col["name"] for col in inspector.get_columns("recruiter_profiles")}
        if "is_authorized" not in existing_r:
            db.session.execute(text("ALTER TABLE recruiter_profiles ADD COLUMN is_authorized BOOLEAN NOT NULL DEFAULT 1"))
            db.session.commit()


def create_app(config_class=None):
    """Application Factory Pattern for CampusHire."""
    if config_class is None:
        config_class = get_config()

    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    template_folder = os.path.join(base_dir, "templates")
    static_folder = os.path.join(base_dir, "static")

    app = Flask(
        __name__,
        template_folder=template_folder,
        static_folder=static_folder,
    )
    app.config.from_object(config_class)

    os.makedirs(app.config.get("UPLOAD_FOLDER", os.path.join(base_dir, "instance", "uploads", "resumes")), exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Register blueprints
    from campushire.blueprints.public import public_bp
    from campushire.blueprints.auth import auth_bp
    from campushire.blueprints.student import student_bp
    from campushire.blueprints.recruiter import recruiter_bp
    from campushire.blueprints.admin import admin_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(recruiter_bp)
    app.register_blueprint(admin_bp)

    # Register error handlers and context processors
    register_error_handlers(app)
    register_context_processors(app)

    with app.app_context():
        db.create_all()
        _ensure_student_profile_columns()

    return app
