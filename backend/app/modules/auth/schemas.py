"""Pydantic schemas for login, token exchange, and password reset flows."""
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    remember: bool = True


class TokenResponse(BaseModel):
    """Returned by login, refresh, and Google OAuth callback - one shape for all auth paths."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AccessTokenResponse(BaseModel):
    """Cookie-transport variant: the refresh token travels only in the httpOnly cookie."""
    access_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class OAuthLinkConfirmRequest(BaseModel):
    """Used to complete linking a Google identity to an existing password
    account when Google did not report the email as verified."""
    link_token: str
    password: str


class EmailVerificationConfirm(BaseModel):
    token: str


class EmailPreferences(BaseModel):
    """What the user can switch for themselves. Account-security and critical-alert emails are not optional."""
    reports: bool


class EmailPreferencesOut(EmailPreferences):
    email_verified: bool
