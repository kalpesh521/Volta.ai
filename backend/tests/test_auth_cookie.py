"""Browser session transport: refresh token in an httpOnly cookie (`X-Auth-Transport: cookie`)."""
from http.cookies import SimpleCookie

import httpx
from httpx import AsyncClient

from app.core.config import settings
from app.core.deps import get_google_oauth_client
from app.modules.auth.oauth.base import OAuthUserInfo
from main import app
from tests.test_oauth import FakeGoogleClient

ORIGIN = "http://localhost:5173"
COOKIE_HEADERS = {"X-Auth-Transport": "cookie", "Origin": ORIGIN}
CREDENTIALS = {"email": "cookie@example.com", "password": "StrongPass123"}


def _set_cookies(response: httpx.Response) -> dict[str, SimpleCookie]:
    parsed: dict[str, SimpleCookie] = {}
    for raw in response.headers.get_list("set-cookie"):
        jar = SimpleCookie()
        jar.load(raw)
        for name in jar:
            parsed[name] = jar
    return parsed


def _refresh_value(response: httpx.Response) -> str:
    return _set_cookies(response)[settings.AUTH_COOKIE_NAME][settings.AUTH_COOKIE_NAME].value


def _cookie_header(refresh_token: str, persistent: bool = True) -> dict[str, str]:
    name = settings.AUTH_COOKIE_NAME
    return {"Cookie": f"{name}={refresh_token}; {name}_persist={'1' if persistent else '0'}"}


async def _signup(client: AsyncClient) -> None:
    await client.post("/auth/signup", json={"name": "Cookie", **CREDENTIALS})


async def _login(client: AsyncClient, remember: bool = True) -> httpx.Response:
    return await client.post("/auth/login", json={**CREDENTIALS, "remember": remember}, headers=COOKIE_HEADERS)


async def test_cookie_login_sets_httponly_cookie_and_hides_refresh_token(client: AsyncClient):
    await _signup(client)
    response = await _login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert "refresh_token" not in body

    morsel = _set_cookies(response)[settings.AUTH_COOKIE_NAME][settings.AUTH_COOKIE_NAME]
    assert morsel.value
    assert morsel["httponly"]
    assert morsel["path"] == settings.AUTH_COOKIE_PATH
    assert morsel["samesite"].lower() == settings.AUTH_COOKIE_SAMESITE
    assert int(morsel["max-age"]) == settings.REFRESH_TOKEN_EXPIRE_DAYS * 86_400


async def test_cookie_login_without_remember_sets_session_cookie(client: AsyncClient):
    await _signup(client)
    response = await _login(client, remember=False)

    morsel = _set_cookies(response)[settings.AUTH_COOKIE_NAME][settings.AUTH_COOKIE_NAME]
    assert morsel["max-age"] == ""


async def test_cookie_login_rejects_untrusted_origin(client: AsyncClient):
    await _signup(client)
    response = await client.post(
        "/auth/login",
        json=CREDENTIALS,
        headers={"X-Auth-Transport": "cookie", "Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert not response.headers.get_list("set-cookie")


async def test_cookie_refresh_rotates_and_detects_reuse(client: AsyncClient):
    await _signup(client)
    first = _refresh_value(await _login(client))

    rotated = await client.post("/auth/refresh", headers={**COOKIE_HEADERS, **_cookie_header(first)})
    assert rotated.status_code == 200
    assert rotated.json()["access_token"]
    assert "refresh_token" not in rotated.json()
    second = _refresh_value(rotated)
    assert second != first

    reused = await client.post("/auth/refresh", headers={**COOKIE_HEADERS, **_cookie_header(first)})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "invalid_token"
    assert _refresh_value(reused) == ""

    revoked = await client.post("/auth/refresh", headers={**COOKIE_HEADERS, **_cookie_header(second)})
    assert revoked.status_code == 401


async def test_cookie_refresh_keeps_session_lifetime(client: AsyncClient):
    await _signup(client)
    token = _refresh_value(await _login(client, remember=False))

    rotated = await client.post("/auth/refresh", headers={**COOKIE_HEADERS, **_cookie_header(token, persistent=False)})
    morsel = _set_cookies(rotated)[settings.AUTH_COOKIE_NAME][settings.AUTH_COOKIE_NAME]
    assert morsel["max-age"] == ""


async def test_cookie_refresh_requires_trusted_origin(client: AsyncClient):
    await _signup(client)
    token = _refresh_value(await _login(client))

    no_origin = await client.post("/auth/refresh", headers={"X-Auth-Transport": "cookie", **_cookie_header(token)})
    assert no_origin.status_code == 403

    bad_origin = await client.post(
        "/auth/refresh",
        headers={"X-Auth-Transport": "cookie", "Origin": "https://evil.example", **_cookie_header(token)},
    )
    assert bad_origin.status_code == 403


async def test_refresh_without_any_token_is_401(client: AsyncClient):
    response = await client.post("/auth/refresh", headers=COOKIE_HEADERS)
    assert response.status_code == 401


async def test_cookie_logout_revokes_and_clears_cookie(client: AsyncClient):
    await _signup(client)
    token = _refresh_value(await _login(client))

    logout = await client.post("/auth/logout", headers={**COOKIE_HEADERS, **_cookie_header(token)})
    assert logout.status_code == 204
    assert _refresh_value(logout) == ""

    after = await client.post("/auth/refresh", headers={**COOKIE_HEADERS, **_cookie_header(token)})
    assert after.status_code == 401


async def test_body_transport_is_unchanged(client: AsyncClient):
    await _signup(client)
    login = await client.post("/auth/login", json=CREDENTIALS)
    body = login.json()
    assert body["refresh_token"]
    assert not login.headers.get_list("set-cookie")

    rotated = await client.post("/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert rotated.status_code == 200
    assert rotated.json()["refresh_token"]

    missing = await client.post("/auth/logout", json={})
    assert missing.status_code == 401


async def test_google_callback_redirects_browser_with_cookie(client: AsyncClient):
    app.dependency_overrides[get_google_oauth_client] = lambda: FakeGoogleClient(
        OAuthUserInfo(provider="google", provider_user_id="google-cookie-1", email="gcookie@example.com", email_verified=True)
    )
    try:
        client.cookies.set("oauth_state", "test-state")
        response = await client.get(
            "/auth/google/callback",
            params={"code": "fake-code", "state": "test-state"},
            headers={"Accept": "text/html"},
        )
        assert response.status_code == 302
        assert response.headers["location"] == settings.FRONTEND_URL.rstrip("/") + "/auth/callback"
        assert _refresh_value(response)

        client.cookies.set("oauth_state", "test-state")
        bad_state = await client.get(
            "/auth/google/callback",
            params={"code": "fake-code", "state": "other"},
            headers={"Accept": "text/html"},
        )
        assert bad_state.status_code == 302
        assert bad_state.headers["location"].endswith("#error=invalid_state")
    finally:
        app.dependency_overrides.pop(get_google_oauth_client, None)
