"""Notification preferences: the API, the delivery policy, and quiet-hours deferral of non-critical email."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.models.user import User
from app.modules.assistant.notifications import deliver
from app.modules.assistant.notifications.preferences import (
    ChannelChoice,
    Preferences,
    QuietHours,
    channels_for,
    delivery_plan,
    in_quiet_hours,
)
from tests.assistant_helpers import auth_headers

IST = timezone(timedelta(hours=5, minutes=30))


def at_ist(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 4, hour, minute, tzinfo=IST)


# ---- API ----------------------------------------------------------------------------------------------------------------
async def test_defaults_are_in_app_on_email_off_and_critical_is_locked_on(client):
    headers = await auth_headers(client, "prefs@example.com")
    body = (await client.get("/auth/me/notification-preferences", headers=headers)).json()
    assert [c["key"] for c in body["categories"]] == ["grid", "system_health", "automation", "updates"]
    assert all(c["in_app"] and not c["email"] for c in body["categories"])
    assert body["critical_always_on"] is True and "always" in body["critical_note"]
    assert body["quiet_hours"] is None and body["timezone"] == "Asia/Kolkata"


async def test_put_merges_categories_and_sets_or_clears_quiet_hours(client):
    headers = await auth_headers(client, "prefs2@example.com")
    url = "/auth/me/notification-preferences"
    saved = await client.put(url, json={"categories": {"grid": {"in_app": True, "email": True}},
                                        "quiet_hours": {"start": "22:00", "end": "07:00"}}, headers=headers)
    assert saved.status_code == 200, saved.text
    body = (await client.get(url, headers=headers)).json()
    by_key = {c["key"]: c for c in body["categories"]}
    assert by_key["grid"]["email"] is True and by_key["updates"]["email"] is False
    assert body["quiet_hours"] == {"start": "22:00", "end": "07:00"}

    kept = await client.put(url, json={"categories": {"updates": {"in_app": False, "email": False}}}, headers=headers)
    assert kept.json()["quiet_hours"] == {"start": "22:00", "end": "07:00"}  # left out: unchanged
    cleared = await client.put(url, json={"quiet_hours": None}, headers=headers)
    assert cleared.json()["quiet_hours"] is None
    assert {c["key"]: c for c in cleared.json()["categories"]}["grid"]["email"] is True


@pytest.mark.parametrize("bad", [
    {"quiet_hours": {"start": "25:00", "end": "07:00"}},
    {"quiet_hours": {"start": "10pm", "end": "07:00"}},
    {"categories": {"critical": {"in_app": False, "email": False}}},  # not a category: critical cannot be switched off
    {"categories": {"push": {"in_app": True, "email": True}}},
])
async def test_invalid_preferences_are_refused(client, bad):
    headers = await auth_headers(client, "prefs3@example.com")
    response = await client.put("/auth/me/notification-preferences", json=bad, headers=headers)
    assert response.status_code == 400


async def test_preferences_need_a_login(client):
    assert (await client.get("/auth/me/notification-preferences")).status_code == 401


# ---- policy ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("hour", "minute", "quiet"), [
    (21, 59, False), (22, 0, True), (3, 0, True), (6, 59, True), (7, 0, False), (12, 0, False),
])
def test_quiet_hours_wrap_midnight_in_ist(hour, minute, quiet):
    assert in_quiet_hours(at_ist(hour, minute), QuietHours(start="22:00", end="07:00")) is quiet


def test_quiet_hours_same_day_window_and_disabled():
    window = QuietHours(start="13:00", end="15:00")
    assert in_quiet_hours(at_ist(14), window) and not in_quiet_hours(at_ist(15), window)
    assert not in_quiet_hours(at_ist(14), None)
    assert not in_quiet_hours(at_ist(14), QuietHours(start="10:00", end="10:00"))


def test_critical_ignores_every_preference():
    prefs = Preferences(
        categories={k: ChannelChoice(in_app=False, email=False) for k in ("grid", "system_health", "automation", "updates")},
        quiet_hours=QuietHours(start="00:00", end="23:59"),
    )
    plan = delivery_plan("grid_outage", prefs, at_ist(3))
    assert plan.in_app_popup and plan.email == "send"
    assert channels_for("critical", "low_battery", prefs) == ("in_app", "email")


def test_non_critical_follows_the_category_and_quiet_hours_defer_email():
    prefs = Preferences(quiet_hours=QuietHours(start="22:00", end="07:00"))
    prefs.categories["grid"] = ChannelChoice(in_app=False, email=True)
    assert delivery_plan("grid_voltage_out_of_band", prefs, at_ist(12)).email == "send"
    night = delivery_plan("grid_voltage_out_of_band", prefs, at_ist(23))
    assert night.email == "defer" and night.in_app_popup is False
    assert delivery_plan("inverter_offline", prefs, at_ist(12)).email == "off"  # system_health: email off by default
    assert channels_for("warning", "high_grid_import", prefs) == ("in_app", "email")
    assert channels_for("warning", "inverter_offline", prefs) == ("in_app",)


# ---- delivery ---------------------------------------------------------------------------------------------------------------
@pytest.fixture
def mail(monkeypatch):
    sent: list[tuple[str, str]] = []

    class FakeMailer:
        def __init__(self, _db):
            pass

        def send(self, template, to, **_context):
            sent.append((template, to))
            return "deferred"

    monkeypatch.setattr(deliver, "DeferredMailer", FakeMailer)
    monkeypatch.setattr(deliver, "email_configured", lambda *a, **k: True)
    published: list[str] = []

    async def fake_publish(household_id, _event):
        published.append(household_id)

    monkeypatch.setattr(deliver, "publish", fake_publish)
    return sent, published


async def _user(db, email):
    user = User(email=email, name="Prefs", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


async def _set(db, user_id, prefs_in):
    from app.modules.assistant.notifications.preferences import NotificationPreferencesIn, save_preferences

    await save_preferences(db, user_id, NotificationPreferencesIn.model_validate(prefs_in), quiet_hours_given=True)


async def test_quiet_hours_hold_the_email_until_they_end(db_session, mail):
    sent, published = mail
    user = await _user(db_session, "quiet@example.com")
    await _set(db_session, user.id, {"categories": {"grid": {"in_app": True, "email": True}},
                                     "quiet_hours": {"start": "22:00", "end": "07:00"}})
    row = await deliver.save_notification(db_session, user_id=user.id, household_id="home_q", kind="high_grid_import",
                                          title="Close to sanctioned load", body="b", now=at_ist(23))
    assert row.email_status == "deferred" and sent == [] and published == ["home_q"]

    assert await deliver.release_deferred_emails(db_session, at_ist(23, 30)) == 0  # still quiet
    assert await deliver.release_deferred_emails(db_session, at_ist(7, 0) + timedelta(days=1)) == 1
    assert sent == [("notification", "quiet@example.com")] and row.email_status == "queued"


async def test_a_held_email_older_than_a_day_is_dropped(db_session, mail):
    sent, _ = mail
    user = await _user(db_session, "old@example.com")
    await _set(db_session, user.id, {"categories": {"grid": {"in_app": True, "email": True}},
                                     "quiet_hours": {"start": "22:00", "end": "07:00"}})
    row = await deliver.save_notification(db_session, user_id=user.id, household_id="home_o", kind="high_grid_import",
                                          title="t", body="b", now=at_ist(23))
    await deliver.release_deferred_emails(db_session, at_ist(23) + timedelta(days=2))
    assert row.email_status == "skipped" and sent == []


async def test_critical_is_emailed_at_once_in_quiet_hours(db_session, mail):
    sent, published = mail
    user = await _user(db_session, "crit@example.com")
    await _set(db_session, user.id, {"quiet_hours": {"start": "00:00", "end": "23:59"}})
    row = await deliver.save_notification(db_session, user_id=user.id, household_id="home_c", kind="grid_outage",
                                          title="Power cut", body="b", now=at_ist(3))
    assert row.email_status == "queued" and sent == [("critical_alert", "crit@example.com")] and published == ["home_c"]


async def test_in_app_off_means_listed_but_no_popup(db_session, mail):
    _, published = mail
    user = await _user(db_session, "nopop@example.com")
    await _set(db_session, user.id, {"categories": {"updates": {"in_app": False, "email": False}}})
    row = await deliver.save_notification(db_session, user_id=user.id, household_id="home_p",
                                          kind="daily_energy_summary_ready", title="t", body="b", dedupe="today")
    assert row is not None and published == []


async def test_an_emailed_preference_is_not_doubled_by_a_rule_email_channel(db_session, mail, monkeypatch):
    queued: list = []
    monkeypatch.setattr(deliver, "send_extra_channels_after_commit", lambda _db, _row, channels: queued.append(list(channels)))
    user = await _user(db_session, "dup@example.com")
    await _set(db_session, user.id, {"categories": {"automation": {"in_app": True, "email": True}}})
    await deliver.save_notification(db_session, user_id=user.id, household_id="home_d", kind="automation_alert",
                                    title="t", body="b", dedupe="none", channels=("in_app", "email"), ref_id=str(uuid.uuid4()))
    assert queued == [["in_app"]]
