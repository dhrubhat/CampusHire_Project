"""
Campushire Blueprints Package.
"""
from campushire.blueprints.public import public_bp
from campushire.blueprints.auth import auth_bp
from campushire.blueprints.student import student_bp
from campushire.blueprints.recruiter import recruiter_bp
from campushire.blueprints.admin import admin_bp

__all__ = ["public_bp", "auth_bp", "student_bp", "recruiter_bp", "admin_bp"]
