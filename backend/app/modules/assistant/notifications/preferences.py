"""
Notification preferences: which categories reach a user in-app and by email, and quiet hours for email.

The rules, in one place:

* **Critical alerts ignore every preference.** A power cut, a battery about to hit its reserve during one, or an inverter
  fault is always shown in-app and always emailed, at once, quiet hours or not.
* Every other notification belongs to one category (`category_for_kind`). Per category the user picks:
  - `in_app`: on = the live pop-up and the bell; off = the notification is still listed on the Alerts page, quietly.
  - `email`: on = emailed too. Off by default (it used to be critical-only).
* **Quiet hours** (HH:MM to HH:MM, Asia/Kolkata, may wrap past midnight) hold back non-critical email; the alert worker sends
  what was held once the quiet hours end (`email_status = "deferred"` until then).
* Weekly / monthly report emails keep their own switch (`users.email_reports_enabled`, `/auth/me/email-preferences`).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistant.domain.alerts import priority_for
from app.modules.assistant.notifications.models import NotificationPreference

PREFERENCES_TIMEZONE = "Asia/Kolkata"
_ZONE = ZoneInfo(PREFERENCES_TIMEZONE)
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

PreferenceCategory = Literal["grid", "system_health", "automation", "updates"]

# Display order, label and description of each category (served to the settings screen, so it is defined once).
CATEGORIES: tuple[tuple[PreferenceCategory, str, str], ...] = (
    ("grid", "Grid & power quality", "Power back after a cut, voltage or frequency out of range, import near your sanctioned load"),
    ("system_health", "System health", "Inverter offline, low solar output, data feed problems, battery below reserve"),
    ("automation", "Automations & device actions", "Rule suggestions, actions waiting for your OK, failed device commands"),
    ("updates", "Daily summaries & tips", "Your daily energy summary and energy-saving insights"),
)
CATEGORY_KEYS: tuple[PreferenceCategory, ...] = tuple(key for key, _, _ in CATEGORIES)

_CATEGORY_BY_KIND: dict[str, PreferenceCategory] = {
    "grid_restored": "grid",
    "grid_voltage_out_of_band": "grid",
    "grid_frequency_out_of_band": "grid",
    "high_grid_import": "grid",
    "inverter_offline": "system_health",
    "sensor_offline": "system_health",
    "solar_generation_low": "system_health",
    "underperformance": "system_health",
    "battery_below_reserve": "system_health",
    "device_command_failed": "automation",
    "device_command_applied_late": "automation",
    "action_waiting_confirmation": "automation",
    "automation_suggestion": "automation",
    "automation_alert": "automation",
    "automation_paused": "automation",
    "daily_energy_summary_ready": "updates",
    "recommendation_ready": "updates",
}

CRITICAL_NOTE = "Critical alerts (power cut, battery about to run out in a cut, inverter fault) are always shown and emailed."


def category_for_kind(kind: str) -> PreferenceCategory:
    return _CATEGORY_BY_KIND.get(kind, "automation")  # unknown kinds come from user rules


class ChannelChoice(BaseModel):
    in_app: bool = True
    email: bool = False


class QuietHours(BaseModel):
    start: str = Field(description="HH:MM, Asia/Kolkata")
    end: str = Field(description="HH:MM, Asia/Kolkata")

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, value: str) -> str:
        if not _HHMM.match(value):
            raise ValueError("use 24-hour HH:MM, for example 22:00")
        return value


class Preferences(BaseModel):
    """The effective preferences of one user (defaults filled in)."""

    categories: dict[PreferenceCategory, ChannelChoice] = Field(default_factory=lambda: {k: ChannelChoice() for k in CATEGORY_KEYS})
    quiet_hours: QuietHours | None = None


# ---- API contracts ---------------------------------------------------------------------------------------------------
class CategoryPreferenceOut(BaseModel):
    key: PreferenceCategory
    label: str
    description: str
    in_app: bool
    email: bool


class NotificationPreferencesOut(BaseModel):
    categories: list[CategoryPreferenceOut]
    quiet_hours: QuietHours | None = None
    timezone: str = PREFERENCES_TIMEZONE
    critical_always_on: bool = True
    critical_note: str = CRITICAL_NOTE


class NotificationPreferencesIn(BaseModel):
    """Categories left out keep their current setting. `quiet_hours: null` turns quiet hours off; leaving it out keeps them."""

    categories: dict[PreferenceCategory, ChannelChoice] = Field(default_factory=dict)
    quiet_hours: QuietHours | None = None


def to_out(prefs: Preferences) -> NotificationPreferencesOut:
    return NotificationPreferencesOut(
        categories=[
            CategoryPreferenceOut(key=key, label=label, description=description, **prefs.categories[key].model_dump())
            for key, label, description in CATEGORIES
        ],
        quiet_hours=prefs.quiet_hours,
    )


# ---- policy (pure) ---------------------------------------------------------------------------------------------------
def in_quiet_hours(now: datetime, quiet: QuietHours | None) -> bool:
    if quiet is None or quiet.start == quiet.end:
        return False
    local = now.astimezone(_ZONE).time().replace(second=0, microsecond=0)
    start, end = time.fromisoformat(quiet.start), time.fromisoformat(quiet.end)
    if start < end:
        return start <= local < end
    return local >= start or local < end  # wraps midnight, e.g. 22:00-07:00


EmailPlan = Literal["send", "defer", "off"]


@dataclass(frozen=True)
class DeliveryPlan:
    in_app_popup: bool
    email: EmailPlan

    @property
    def channels(self) -> tuple[str, ...]:
        return ("in_app", "email") if self.email != "off" else ("in_app",)


def delivery_plan(kind: str, prefs: Preferences, now: datetime) -> DeliveryPlan:
    if priority_for(kind) == "critical":
        return DeliveryPlan(in_app_popup=True, email="send")
    choice = prefs.categories.get(category_for_kind(kind), ChannelChoice())
    if not choice.email:
        return DeliveryPlan(choice.in_app, "off")
    return DeliveryPlan(choice.in_app, "defer" if in_quiet_hours(now, prefs.quiet_hours) else "send")


def channels_for(priority: str, kind: str | None = None, prefs: Preferences | None = None) -> tuple[str, ...]:
    """The channels a notification of this priority (and kind, for this user) is delivered on."""
    if priority == "critical":
        return ("in_app", "email")
    if kind is None or prefs is None:
        return ("in_app",)
    choice = prefs.categories.get(category_for_kind(kind), ChannelChoice())
    return ("in_app", "email") if choice.email else ("in_app",)


# ---- storage ---------------------------------------------------------------------------------------------------------
def _from_row(row: NotificationPreference | None) -> Preferences:
    prefs = Preferences()
    if row is None:
        return prefs
    for key, raw in (row.categories or {}).items():
        if key in CATEGORY_KEYS and isinstance(raw, dict):
            prefs.categories[key] = ChannelChoice.model_validate(raw)
    if row.quiet_start and row.quiet_end:
        prefs.quiet_hours = QuietHours(start=row.quiet_start, end=row.quiet_end)
    return prefs


async def load_preferences(db: AsyncSession, user_id: uuid.UUID) -> Preferences:
    return _from_row(await db.get(NotificationPreference, user_id))


async def save_preferences(
    db: AsyncSession, user_id: uuid.UUID, update: NotificationPreferencesIn, *, quiet_hours_given: bool
) -> Preferences:
    row = await db.get(NotificationPreference, user_id)
    prefs = _from_row(row)
    prefs.categories.update(update.categories)
    if quiet_hours_given:
        prefs.quiet_hours = update.quiet_hours
    if row is None:
        row = NotificationPreference(user_id=user_id)
        db.add(row)
    row.categories = {key: choice.model_dump() for key, choice in prefs.categories.items()}
    row.quiet_start = prefs.quiet_hours.start if prefs.quiet_hours else None
    row.quiet_end = prefs.quiet_hours.end if prefs.quiet_hours else None
    await db.flush()
    return prefs
