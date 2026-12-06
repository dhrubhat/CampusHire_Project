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
