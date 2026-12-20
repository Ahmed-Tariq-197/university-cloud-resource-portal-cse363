"""Application configuration loaded from environment variables.

No secrets are hardcoded. Values shown as defaults are development-only
fallbacks and must be replaced via .env in any shared environment.
"""
import os


def _database_url_from_env():
    if os.environ.get("TEST_DATABASE_URL"):
        return os.environ["TEST_DATABASE_URL"]
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5432")
    user = os.environ.get("POSTGRES_USER", "portal")
    password = os.environ.get("POSTGRES_PASSWORD", "portal-dev-only")
    database = os.environ.get("POSTGRES_DB", "cloud_portal")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key")

    SQLALCHEMY_DATABASE_URI = _database_url_from_env()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Session / security cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = int(os.environ.get("PERMANENT_SESSION_LIFETIME", 3600))

    # Upload restrictions
    ALLOWED_EXTENSIONS = {"pdf", "txt", "csv", "png", "jpg"}
    MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 6 * 1024 * 1024))

    # Storage backend: "s3" or "local" (documented local-development adapter)
    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local")
    S3_BUCKET = os.environ.get("S3_BUCKET", "")
    S3_REGION = os.environ.get("S3_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
    PRESIGNED_URL_TTL_SECONDS = int(os.environ.get("PRESIGNED_URL_TTL_SECONDS", 300))

    # Local-development storage directory (instance-relative path)
    LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "uploads")
