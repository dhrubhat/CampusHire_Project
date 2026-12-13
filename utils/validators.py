import re

STUDENT_EMAIL_PATTERN = re.compile(
    r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.(com|ac\.in)$",
    re.IGNORECASE,
)


def is_valid_student_email(email: str) -> bool:
    """Validate that a student email ends with .com or .ac.in (e.g. collegename.ac.in)."""
    if not email or "@" not in email:
        return False
    return bool(STUDENT_EMAIL_PATTERN.match(email.strip()))


def is_valid_email_format(email: str) -> bool:
    """Basic email validation for recruiter/admin accounts."""
    if not email:
        return False
    return bool(re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email.strip()))


def validate_shortlist_reason(version_no: int, change_reason: str | None) -> tuple[bool, str]:
    """Require a non-empty change_reason when publishing shortlist version 2 or later."""
    cleaned = (change_reason or "").strip()
    if version_no >= 2 and not cleaned:
        return False, "A reason is required when publishing a revised shortlist (v2+)."
    if len(cleaned) > 255:
        return False, "Change reason must be 255 characters or fewer."
    return True, cleaned
