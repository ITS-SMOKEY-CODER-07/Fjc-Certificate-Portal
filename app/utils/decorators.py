from functools import wraps

from flask import abort
from flask_login import current_user


def role_required(*roles):
    allowed_roles = frozenset(roles)

    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped_view

    return decorator
