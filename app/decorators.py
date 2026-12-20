from functools import wraps

from flask import abort
from flask_login import current_user


def admin_required(view):
    """Server-side role gate. Hiding admin links in the UI is NOT a control;
    every admin route passes through this decorator."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_active:
            abort(401)
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_active:
            abort(401)
        if current_user.role != "student":
            abort(403)
        return view(*args, **kwargs)

    return wrapped
