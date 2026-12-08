"""
Who counts as a Suryaa admin: the user flag, or a *verified* email listed in the environment.

Signup does not require email verification, so anyone could register an address on the allow-list before its owner
does. The allow-list therefore only counts once the address has been proven (emailed link, or Google vouched for it).
"""
from __future__ import annotations

from app.core.config import settings
from app.core.exceptions import ForbiddenError
from app.models.user import User


def is_suryaa_admin(user: User) -> bool:
    if user.is_admin:
        return True
    if not user.email_verified:
        return False
    allowed = {
        email.strip().lower()
        for email in settings.SURYAA_ADMIN_EMAILS.split(",")
        if email.strip()
    }
    return user.email.lower() in allowed


def require_suryaa_admin(user: User) -> User:
    if not is_suryaa_admin(user):
        raise ForbiddenError("Suryaa admin access is required.")
    return user
