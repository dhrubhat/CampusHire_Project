from flask_login import current_user
from campushire.models import Notification


def register_context_processors(app):
    """Register template context processors for layout state, notifications, and auth info."""

    @app.context_processor
    def inject_ui_context():
        if current_user.is_authenticated:
            role = current_user.role
            user_name = current_user.full_name
            initials = "".join(part[0].upper() for part in user_name.split()[:2]) or "U"
            unread_notifs = (
                Notification.query.filter_by(user_id=current_user.id, is_read=False)
                .order_by(Notification.created_at.desc())
                .limit(5)
                .all()
            )
            unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        else:
            role = "guest"
            user_name = ""
            initials = ""
            unread_notifs = []
            unread_count = 0
        return {
            "ui_role": role,
            "ui_user_name": user_name,
            "ui_initials": initials,
            "ui_unread_notifications": unread_notifs,
            "ui_unread_count": unread_count,
            "allowed_statuses": ["Applied", "Shortlisted", "Interview Scheduled", "Selected", "Rejected"],
        }
