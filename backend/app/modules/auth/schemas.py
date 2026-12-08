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


class ProfileUpdate(BaseModel):
    """What a user may change about their own profile. The email is the sign-in identity and is not editable here."""
    name: str = Field(min_length=1, max_length=100)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class AccountDeletionRequest(BaseModel):
    """
    Re-authentication for deleting the account (DELETE /auth/me):

    * an account with a password must send the current `password`;
    * a Google-only account (no password) must type its own email address in `confirm_email`.

    The signed-in access token alone is never enough, so a moment at an unlocked screen cannot delete the account by a
    single click. For Google-only accounts the typed email is a deliberate-intent check, not a second factor: it is the
    strongest proof available without a fresh Google round trip.
    """
    password: str | None = Field(default=None, max_length=128)
    confirm_email: str | None = Field(default=None, max_length=320)
