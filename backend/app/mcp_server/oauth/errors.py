"""App-facing errors of the consent and connections API, in the project's error envelope (`AppError`)."""
from __future__ import annotations

from fastapi import status

from app.core.exceptions import AppError


class ConsentRequestNotFoundError(AppError):
    """Unknown, expired, or held by another user: the three look the same, so ids cannot be probed."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "oauth_request_not_found"

    def __init__(self, message: str = "This sign-in request was not found or has expired. Start again from the app.") -> None:
        super().__init__(message)


class ConsentRequestDecidedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "oauth_request_already_decided"

    def __init__(self, message: str = "This sign-in request was already approved or denied.") -> None:
        super().__init__(message)


class InvalidConsentScopesError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_scopes"


class ConnectionNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "mcp_connection_not_found"

    def __init__(self, message: str = "Connection not found.") -> None:
        super().__init__(message)
