"""Email/password auth endpoints: signup, login, refresh, logout, /me (read, edit, password, export, delete), password reset."""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import HTMLResponse, JSONResponse

from app.core.deps import get_current_user
from app.modules.auth.deps import get_auth_service, get_token_service
from app.core.rate_limit import limiter
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AppError, InvalidTokenError
from app.models.user import User
from app.modules.auth.cookies import (
    clear_refresh_cookie,
    ensure_trusted_origin,
    is_persistent_session,
    read_refresh_cookie,
    set_refresh_cookie,
    wants_cookie,
)
from app.modules.auth.export import UserDataExporter
from app.modules.auth.schemas import (
    AccessTokenResponse,
    AccountDeletionRequest,
    EmailPreferences,
    EmailPreferencesOut,
    EmailVerificationConfirm,
    LoginRequest,
    LogoutRequest,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    ProfileUpdate,
    RefreshRequest,
    TokenResponse,
)
from app.modules.auth.user_schemas import UserCreate, UserOut
from app.modules.auth.service import AuthService
from app.modules.auth.token_service import TokenService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def signup(data: UserCreate, auth_service: AuthService = Depends(get_auth_service)) -> UserOut:
    """Creates a new password-based account. Returns 409 if the email is already taken."""
    user = await auth_service.signup(data)
    return UserOut.model_validate(user)


def _issue(request: Request, response: Response, tokens: TokenResponse, *, persistent: bool) -> TokenResponse | AccessTokenResponse:
    if not wants_cookie(request):
        return tokens
    set_refresh_cookie(response, tokens.refresh_token, persistent=persistent)
    return AccessTokenResponse(access_token=tokens.access_token, token_type=tokens.token_type)


def _refresh_token_from(request: Request, body_token: str | None) -> str:
    if body_token:
        return body_token
    if wants_cookie(request):
        ensure_trusted_origin(request)
        cookie_token = read_refresh_cookie(request)
        if cookie_token:
            return cookie_token
    raise InvalidTokenError("Refresh token missing")


@router.post("/login", response_model=TokenResponse | AccessTokenResponse)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def login(
    request: Request,  # required by slowapi to read the client IP for rate limiting
    response: Response,
    data: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse | AccessTokenResponse:
    """Issues an access + refresh token pair. Errors are intentionally generic (401).
    With `X-Auth-Transport: cookie` the refresh token is set as an httpOnly cookie instead of returned."""
    if wants_cookie(request):
        ensure_trusted_origin(request)
    tokens = await auth_service.login(data.email, data.password)
    return _issue(request, response, tokens, persistent=data.remember)


@router.post("/refresh", response_model=TokenResponse | AccessTokenResponse, responses={401: {"description": "Invalid or expired refresh token"}})
async def refresh(
    request: Request,
    response: Response,
    data: RefreshRequest | None = None,
    token_service: TokenService = Depends(get_token_service),
) -> TokenResponse | AccessTokenResponse | JSONResponse:
    """Rotates the refresh token: the old one is revoked, a new pair is issued (body or httpOnly cookie)."""
    raw = _refresh_token_from(request, data.refresh_token if data else None)
    try:
        tokens = await token_service.rotate_refresh_token(raw)
    except InvalidTokenError as exc:
        if not wants_cookie(request):
            raise
        rejected = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"success": False, "error": {"code": exc.code, "message": exc.message}},
        )
        clear_refresh_cookie(rejected)
        return rejected
    return _issue(request, response, tokens, persistent=is_persistent_session(request))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    data: LogoutRequest | None = None,
    token_service: TokenService = Depends(get_token_service),
) -> None:
    """Revokes the given refresh token and clears the session cookie. Idempotent - no error if already revoked."""
    body_token = data.refresh_token if data else None
    if wants_cookie(request):
        ensure_trusted_origin(request)
        raw = body_token or read_refresh_cookie(request)
        clear_refresh_cookie(response)
    else:
        if not body_token:
            raise InvalidTokenError("Refresh token missing")
        raw = body_token
    if raw:
        await token_service.revoke_refresh_token(raw)


@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Protected endpoint - requires a valid, non-expired access token."""
    return UserOut.model_validate(current_user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    data: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserOut:
    """Edit the signed-in user's own profile (the display name)."""
    return UserOut.model_validate(await auth_service.update_profile(current_user, data.name))


@router.post("/me/password", response_model=TokenResponse | AccessTokenResponse)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def change_password(
    request: Request,
    response: Response,
    data: PasswordChange,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse | AccessTokenResponse:
    """
    Change the password (the current one is required). Signs out every other session: all refresh tokens are revoked and
    a fresh pair is issued to this device (body, or the httpOnly cookie with `X-Auth-Transport: cookie`).
    """
    if wants_cookie(request):
        ensure_trusted_origin(request)
    tokens = await auth_service.change_password(current_user, data.current_password, data.new_password)
    return _issue(request, response, tokens, persistent=is_persistent_session(request))


@router.get("/me/export", response_class=Response, responses={200: {"content": {"application/json": {}}}})
async def export_my_data(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> Response:
    """
    Everything Volta stores for the signed-in user, as one JSON file download: profile, homes with system and tariff
    configuration, notification preferences, Suryaa's memory for every home, conversations, document metadata,
    automations, recommendations, reports, notifications and device actions. What is left out, and why, is listed in
    `app/modules/auth/export.py`.
    """
    payload = await UserDataExporter(db).export(current_user)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="volta-my-data-{stamp}.json"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(settings.RATE_LIMIT_LOGIN)
async def delete_me(
    request: Request,
    response: Response,
    data: AccountDeletionRequest = Body(...),
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """
    Permanently delete the signed-in account and everything stored for it (`agents_platform/erasure.py`).

    Re-authentication is required: the current password, or for a Google-only account the account email typed out
    (see `AccountDeletionRequest`). Every session ends with the account (its refresh tokens are deleted with the user
    row) and the session cookie is cleared.
    """
    if wants_cookie(request):
        ensure_trusted_origin(request)
    await auth_service.delete_own_account(current_user, data.password, data.confirm_email)
    clear_refresh_cookie(response)


@router.post("/password-reset/request", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(settings.RATE_LIMIT_PASSWORD_RESET)
async def request_password_reset(
    request: Request,
    data: PasswordResetRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """Always returns 204 regardless of whether the email exists (no user enumeration)."""
    await auth_service.request_password_reset(data.email)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_password_reset(
    data: PasswordResetConfirm, auth_service: AuthService = Depends(get_auth_service)
) -> None:
    """Consumes a (single-use, time-limited) reset token and sets the new password."""
    await auth_service.reset_password(data.token, data.new_password)


# --- Email: address verification, preferences, one-click unsubscribe (docs/multi-agent/22-email.md) -------------------


@router.post("/email-verification/request", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(settings.RATE_LIMIT_EMAIL_VERIFICATION)
async def request_email_verification(
    request: Request,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """Emails a fresh verification link to the signed-in user. Nothing is sent when the address is already verified."""
    await auth_service.request_email_verification(current_user)


@router.post("/email-verification/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_email_verification(
    data: EmailVerificationConfirm, auth_service: AuthService = Depends(get_auth_service)
) -> None:
    """Consumes a single-use, time-limited token from the emailed link and marks the address verified."""
    await auth_service.confirm_email_verification(data.token)


@router.get("/me/email-preferences", response_model=EmailPreferencesOut)
async def get_email_preferences(current_user: User = Depends(get_current_user)) -> EmailPreferencesOut:
    return EmailPreferencesOut(reports=current_user.email_reports_enabled, email_verified=current_user.email_verified)


@router.put("/me/email-preferences", response_model=EmailPreferencesOut)
async def update_email_preferences(
    data: EmailPreferences,
    current_user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> EmailPreferencesOut:
    user = await auth_service.set_email_reports(current_user, data.reports)
    return EmailPreferencesOut(reports=user.email_reports_enabled, email_verified=user.email_verified)


_UNSUBSCRIBE_PAGE = (
    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>Report emails</title><body style='font-family:system-ui,sans-serif;max-width:480px;margin:15vh auto;padding:0 16px'>"
    "<h1 style='font-size:1.3rem'>Turn off report emails?</h1>"
    "<p>You will stop getting the weekly and monthly report by email. Critical alerts and account emails are not affected.</p>"
    "<form method=post action=''><button style='padding:10px 18px;font-size:1rem'>Turn off report emails</button></form></body>"
)


@router.get("/email/unsubscribe", response_class=HTMLResponse, include_in_schema=False)
async def unsubscribe_page(token: str = Query(min_length=10, max_length=400)) -> HTMLResponse:
    """
    Shows a confirmation page and changes nothing. Mail scanners fetch links in emails, so a GET that unsubscribed would
    switch reports off for people who never clicked. The button posts to this same address.
    """
    return HTMLResponse(_UNSUBSCRIBE_PAGE, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"})


@router.post("/email/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(
    token: str = Query(min_length=10, max_length=400), auth_service: AuthService = Depends(get_auth_service)
) -> None:
    """RFC 8058 one-click unsubscribe (the `List-Unsubscribe-Post` header points mail apps here). The signed token is the credential."""
    if not await auth_service.unsubscribe_from_token(token):
        raise AppError("This unsubscribe link is not valid.", code="invalid_unsubscribe_token")
