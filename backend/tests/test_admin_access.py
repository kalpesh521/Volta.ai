"""
Who counts as a Suryaa admin (modules/knowledge/access.py).

The SURYAA_ADMIN_EMAILS allow-list must only grant admin to an address its owner has proven: signup does not require
verification, so otherwise anyone could register an allow-listed address first and become an operator.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.core.config import settings
from app.core.exceptions import ForbiddenError
from app.models.user import User
from app.modules.knowledge.access import is_suryaa_admin, require_suryaa_admin


def _user(email: str, *, verified: bool, is_admin: bool = False) -> User:
    return User(
        email=email, name="x", is_admin=is_admin,
        email_verified_at=datetime.now(timezone.utc) if verified else None,
    )


@pytest.fixture(autouse=True)
def allow_list(monkeypatch):
    monkeypatch.setattr(settings, "SURYAA_ADMIN_EMAILS", " Ops@Example.com , other@example.com")


def test_a_verified_allow_listed_email_is_an_admin():
    assert is_suryaa_admin(_user("ops@example.com", verified=True))
    assert require_suryaa_admin(_user("OPS@example.com", verified=True))


def test_an_unverified_allow_listed_email_is_not_an_admin():
    user = _user("ops@example.com", verified=False)
    assert not is_suryaa_admin(user)
    with pytest.raises(ForbiddenError):
        require_suryaa_admin(user)


def test_a_verified_email_off_the_list_is_not_an_admin():
    assert not is_suryaa_admin(_user("someone@example.com", verified=True))


def test_the_admin_flag_does_not_depend_on_verification():
    assert is_suryaa_admin(_user("someone@example.com", verified=False, is_admin=True))


async def test_unverified_signup_with_an_allow_listed_email_gets_403_from_admin_api(client):
    await client.post("/auth/signup", json={"name": "Mallory", "email": "ops@example.com", "password": "StrongPass123"})
    login = await client.post("/auth/login", json={"email": "ops@example.com", "password": "StrongPass123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    response = await client.get("/v2/assistant/admin/stats", headers=headers)

    assert response.status_code == 403
