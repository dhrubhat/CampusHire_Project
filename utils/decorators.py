from functools import wraps
from flask import abort, flash
from flask_login import current_user, login_required


def role_required(required_role: str):
    """Restrict a route to authenticated users with the specified role."""
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped_view(*args, **kwargs):
            if current_user.role != required_role:
                flash("Access denied: you do not have permission to view that page.", "danger")
                abort(403)
            return view_func(*args, **kwargs)
        return wrapped_view
    return decorator


student_required = role_required("student")
recruiter_required = role_required("recruiter")
admin_required = role_required("admin")
