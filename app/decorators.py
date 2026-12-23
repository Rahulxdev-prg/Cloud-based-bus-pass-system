"""Authorization decorators for role-based access control."""

from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def admin_required(view_func):
    """Restrict access to authenticated administrator accounts only."""

    @wraps(view_func)
    @login_required
    def wrapped_view(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped_view
