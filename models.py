"""
Backward-compatibility bridge for models.
Re-exports all models and db from the campushire package.
"""
from campushire.extensions import db
from campushire.models import (
    Application,
    BulkImportLog,
    Company,
    DriveSchedule,
    InterviewSchedule,
    Notification,
    Opportunity,
    RecruiterProfile,
    StudentProfile,
    User,
    utcnow,
)

__all__ = [
    "db",
    "Application",
    "BulkImportLog",
    "Company",
    "DriveSchedule",
    "InterviewSchedule",
    "Notification",
    "Opportunity",
    "RecruiterProfile",
    "StudentProfile",
    "User",
    "utcnow",
]
