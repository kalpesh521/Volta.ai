"""
Google OAuth2 / OIDC endpoints.

Written against the generic `OAuthProviderClient` interface (injected via
`Depends`), so a second provider can be mounted at `/auth/<provider>/...`
later by adding a new router + client, without touching this file's logic.
"""
import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from app.modules.auth.deps import get_google_oauth_client, get_oauth_service
from app.core.config import settings
from app.core.exceptions import AppError, InvalidTokenError, OAuthAccountLinkingRequiredError
from app.modules.auth.cookies import set_refresh_cookie
from app.modules.auth.schemas import OAuthLinkConfirmRequest, TokenResponse
from app.modules.auth.oauth.base import OAuthProviderClient
from app.modules.auth.oauth_service import OAuthService

router = APIRouter(prefix="/auth/google", tags=["oauth"])

_STATE_COOKIE_NAME = "oauth_state"


@router.get("/login")
async def google_login(
    response: Response, client: OAuthProviderClient = Depends(get_google_oauth_client)
) -> RedirectResponse:
    """Redirects the browser to Google's consent screen. A random `state` value
    is stored in an httponly cookie and echoed back by Google on the callback,
    preventing CSRF on the callback endpoint."""
    state = secrets.token_urlsafe(32)
    redirect = RedirectResponse(url=client.get_authorization_url(state))
    redirect.set_cookie(
        key=_STATE_COOKIE_NAME,
        value=state,
        httponly=True,
        samesite="lax",
        max_age=600,
    )
    return redirect


def _wants_browser_redirect(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def _frontend_callback(fragment: str = "") -> str:
    base = settings.FRONTEND_URL.rstrip("/") + "/auth/callback"
    return f"{base}#{fragment}" if fragment else base


@router.get("/callback", response_model=TokenResponse)
async def google_callback(
    request: Request,
    response: Response,
    code: str = Query(...),
    state: str = Query(...),
    oauth_state_cookie: str | None = Cookie(default=None, alias=_STATE_COOKIE_NAME),
    client: OAuthProviderClient = Depends(get_google_oauth_client),
    oauth_service: OAuthService = Depends(get_oauth_service),
) -> TokenResponse | RedirectResponse:
    """
    Exchanges the authorization code for Google's tokens, verifies the ID
    token, and either logs the user in, links to an existing account, or
    creates a new one - see `OAuthService.authenticate` for the linking policy.

    A browser navigation (Accept: text/html) is redirected to the frontend's
    `/auth/callback` with the refresh token in an httpOnly cookie; the SPA then
    calls `/auth/refresh` for an access token. API clients keep the JSON reply.
    """
    browser = _wants_browser_redirect(request)
    if oauth_state_cookie is None or not secrets.compare_digest(oauth_state_cookie, state):
        if browser:
            return RedirectResponse(_frontend_callback(urlencode({"error": "invalid_state"})), status_code=status.HTTP_302_FOUND)
        raise InvalidTokenError("Invalid OAuth state - possible CSRF attempt")

    if not browser:
        response.delete_cookie(_STATE_COOKIE_NAME)
        return await oauth_service.authenticate(client, code)

    try:
        tokens = await oauth_service.authenticate(client, code)
    except OAuthAccountLinkingRequiredError as exc:
        fragment = urlencode({"link_token": exc.details.get("link_token", "")})
        redirect = RedirectResponse(_frontend_callback(fragment), status_code=status.HTTP_302_FOUND)
    except AppError as exc:
        redirect = RedirectResponse(_frontend_callback(urlencode({"error": exc.code})), status_code=status.HTTP_302_FOUND)
    else:
        redirect = RedirectResponse(_frontend_callback(), status_code=status.HTTP_302_FOUND)
        set_refresh_cookie(redirect, tokens.refresh_token, persistent=True)
    redirect.delete_cookie(_STATE_COOKIE_NAME)
    return redirect


@router.post("/link-confirm", response_model=TokenResponse)
async def confirm_google_link(
    data: OAuthLinkConfirmRequest, oauth_service: OAuthService = Depends(get_oauth_service)
) -> TokenResponse:
    """
    Completes account linking when `/callback` responded with 403
    `oauth_link_confirmation_required` (Google didn't verify the email). The
    caller proves ownership of the existing account with its password.
    """
    return await oauth_service.confirm_link(data.link_token, data.password)
