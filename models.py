"""
Backward-compatibility bridge for models.
Re-exports all models and db from the campushire package.
"""
from campushire.extensions import db
from campushire.models import (
    Application,
    ApplicationStatusHistory,
    AuditLog,
    BulkImportLog,
    Company,
    DriveSchedule,
    InterviewSchedule,
    Notification,
    Offer,
    Opportunity,
    PlacementPolicy,
    Query,
    QueryReply,
    RecruiterProfile,
    Resume,
    ShortlistVersion,
    StudentProfile,
    User,
    utcnow,
)

__all__ = [
    "db",
    "Application",
    "ApplicationStatusHistory",
    "AuditLog",
    "BulkImportLog",
    "Company",
    "DriveSchedule",
    "InterviewSchedule",
    "Notification",
    "Offer",
    "Opportunity",
    "PlacementPolicy",
    "Query",
    "QueryReply",
    "RecruiterProfile",
    "Resume",
    "ShortlistVersion",
    "StudentProfile",
    "User",
    "utcnow",
]
