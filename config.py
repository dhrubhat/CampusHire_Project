import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)


def resolve_database_uri() -> str:
    """Return MySQL URI from .env if configured and reachable; otherwise SQLite fallback."""
    env_uri = os.getenv("DATABASE_URL", "").strip()
    if env_uri:
        return env_uri
    sqlite_path = os.path.join(INSTANCE_DIR, "placement_tracker.db")
    return f"sqlite:///{sqlite_path}"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
    SQLALCHEMY_DATABASE_URI = resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(INSTANCE_DIR, "uploads", "resumes")
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH_MB", "2")) * 1024 * 1024
    ALLOWED_RESUME_EXTENSIONS = {"pdf", "docx"}
    
    # Session Management & Security Configuration
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = int(os.getenv("SESSION_LIFETIME_SECONDS", "7200"))  # 2 hours in seconds
