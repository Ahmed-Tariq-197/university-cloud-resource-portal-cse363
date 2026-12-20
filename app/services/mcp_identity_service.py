"""Identity lookups used by the MCP boundary.

This deliberately lives in the application service layer so the MCP adapter
never queries the database directly.
"""

from app.extensions import db
from app.models import User


def get_active_user_identity(user_id: int) -> dict | None:
    """Return the minimum identity state required to authorize an MCP caller."""
    try:
        normalized_id = int(user_id)
    except (TypeError, ValueError):
        return None
    user = db.session.get(User, normalized_id)
    if user is None or not user.is_active:
        return None
    return {
        "user_id": user.id,
        "role": user.role,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
    }
