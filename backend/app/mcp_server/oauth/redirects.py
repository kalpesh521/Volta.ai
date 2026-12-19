"""
Which redirect URIs a dynamically registered client may use. Pure functions, no I/O.

Allowed (RFC 8252 and the MCP authorization spec):

* `https://host/...`
* `http://` on a loopback host only (`localhost`, `127.0.0.1`, `[::1]`), any port: native apps such as Claude Code and
  VS Code listen on an ephemeral local port.
* private-use schemes of installed apps, when they name a vendor: the scheme itself is reverse-domain
  (`com.example.app:/callback`) or the authority is dotted (`cursor://anysphere.cursor-mcp/oauth/callback`).

Refused: plain `http://` to any other host (the code would cross the network in clear), script-capable or local
schemes (`javascript:`, `data:`, `file:`, ...), fragments (RFC 6749 §3.1.2), and user-info (`https://a@b/`, a phishing
trick that makes the host hard to read). At `/authorize` the SDK then requires an exact match with a registered URI.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from urllib.parse import urlsplit

MAX_REDIRECT_URIS = 10
MAX_REDIRECT_URI_LENGTH = 2000
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
FORBIDDEN_SCHEMES = frozenset(
    {"javascript", "data", "file", "vbscript", "about", "blob", "filesystem", "ftp", "ws", "wss", "chrome", "view-source"}
)
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*$")


class RedirectUriRejected(ValueError):
    """The redirect URI is not allowed. The message is safe to return to the client."""


def validate_redirect_uris(uris: Sequence[str]) -> None:
    if not uris:
        raise RedirectUriRejected("at least one redirect_uri is required")
    if len(uris) > MAX_REDIRECT_URIS:
        raise RedirectUriRejected(f"at most {MAX_REDIRECT_URIS} redirect_uris are allowed")
    for uri in uris:
        validate_redirect_uri(uri)


def validate_redirect_uri(uri: str) -> None:
    if not uri or len(uri) > MAX_REDIRECT_URI_LENGTH:
        raise RedirectUriRejected("redirect_uri is empty or too long")
    try:
        parts = urlsplit(uri)
        hostname = parts.hostname
    except ValueError as exc:
        raise RedirectUriRejected("redirect_uri is not a valid URI") from exc
    scheme = parts.scheme.lower()
    if parts.fragment or "#" in uri:
        raise RedirectUriRejected("redirect_uri must not contain a fragment")
    if parts.username is not None or parts.password is not None:
        raise RedirectUriRejected("redirect_uri must not contain user information")
    if scheme == "https":
        _require_host(hostname)
    elif scheme == "http":
        if (hostname or "").lower() not in LOOPBACK_HOSTS:
            raise RedirectUriRejected("http redirect_uris are allowed only for localhost, 127.0.0.1 or [::1]")
    else:
        _validate_private_use(scheme, hostname)


def redirect_display_host(uri: str) -> str:
    """What the consent page shows as the destination: the host for http(s), `scheme://authority` for an app scheme."""
    parts = urlsplit(uri)
    if parts.scheme.lower() in ("http", "https"):
        return parts.netloc.lower()
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}" if parts.netloc else f"{parts.scheme.lower()}:"


def _require_host(hostname: str | None) -> None:
    if not hostname:
        raise RedirectUriRejected("redirect_uri must name a host")


def _validate_private_use(scheme: str, hostname: str | None) -> None:
    if not _SCHEME_RE.fullmatch(scheme) or scheme in FORBIDDEN_SCHEMES:
        raise RedirectUriRejected(f"redirect_uri scheme '{scheme}' is not allowed")
    if "." not in scheme and "." not in (hostname or ""):
        raise RedirectUriRejected(
            "app redirect_uris must use a reverse-domain scheme (com.example.app:/callback) or a dotted authority"
        )
