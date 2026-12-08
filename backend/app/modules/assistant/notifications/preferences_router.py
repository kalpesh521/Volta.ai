"""
  GET /auth/me/notification-preferences
  PUT /auth/me/notification-preferences

Per user (not per home): which categories reach the user in-app and by email, and quiet hours for email (Asia/Kolkata).
Critical alerts are always delivered in-app and by email; the response says so and there is nothing to switch.

Do not add `from __future__ import annotations` in this file.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.modules.assistant.notifications.preferences import (
    NotificationPreferencesIn,
    NotificationPreferencesOut,
    load_preferences,
    save_preferences,
    to_out,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me/notification-preferences", response_model=NotificationPreferencesOut, summary="My notification settings")
async def get_notification_preferences(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationPreferencesOut:
    return to_out(await load_preferences(db, current_user.id))


@router.put("/me/notification-preferences", response_model=NotificationPreferencesOut, summary="Change my notification settings")
async def put_notification_preferences(
    payload: NotificationPreferencesIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationPreferencesOut:
    prefs = await save_preferences(
        db, current_user.id, payload, quiet_hours_given="quiet_hours" in payload.model_fields_set
    )
    return to_out(prefs)
