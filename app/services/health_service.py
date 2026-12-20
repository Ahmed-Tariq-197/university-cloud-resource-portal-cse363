"""Health checks delegated through the application's service boundary."""

from app.extensions import db


def check_database_connection() -> bool:
    """Return True when the configured application database answers a simple query."""
    db.session.execute(db.text("SELECT 1"))
    return True
