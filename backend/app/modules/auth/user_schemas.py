"""Pydantic schemas for user signup and public user representation."""
import uuid
from datetime import datetime

from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    """Public-facing user representation - never includes the password hash."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    is_active: bool
    email_verified: bool
    email_reports_enabled: bool
    created_at: datetime
    # Whether password sign-in is set up. False for a Google-only account, which confirms sensitive changes differently
    # (see `AccountDeletionRequest`). Never the hash itself.
    has_password: bool = False

    @model_validator(mode="before")
    @classmethod
    def _from_user_row(cls, data: Any) -> Any:
        if isinstance(data, dict) or not hasattr(data, "hashed_password"):
            return data
        fields = {name: getattr(data, name) for name in cls.model_fields if name != "has_password"}
        return {**fields, "has_password": data.hashed_password is not None}
