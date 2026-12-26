"""Business logic for signup, login, password reset, email verification (email/password flows) and account deletion."""
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.core.exceptions import AppError, EmailAlreadyRegisteredError, InvalidCredentialsError, InvalidTokenError
from app.core.security import generate_opaque_token, hash_password, hash_token, verify_password
from app.models.user import User
from app.modules.auth.repositories.email_verification_repository import EmailVerificationRepository
from app.modules.auth.repositories.password_reset_repository import PasswordResetRepository
from app.modules.auth.repositories.user_repository import UserRepository
from app.modules.auth.schemas import TokenResponse
from app.modules.auth.user_schemas import UserCreate
from app.modules.auth.token_service import TokenService
from app.modules.mail import links
from app.modules.mail.mailer import MailPort
from app.modules.mail.unsubscribe import SCOPE_REPORTS, verify_unsubscribe

logger = logging.getLogger("volta.auth")


class ReauthenticationError(AppError):
    """The password or typed email sent to confirm a sensitive change was wrong. 400, not 401: the session itself is fine."""

    code = "reauthentication_failed"

    def __init__(self, message: str = "That doesn't match. Please check and try again."):
        super().__init__(message)


class AuthService:
    def __init__(
        self,
        user_repo: UserRepository,
        token_service: TokenService,
        password_reset_repo: PasswordResetRepository,
        erase_memory: Callable[[uuid.UUID], Awaitable[int]] | None = None,
        erase_user_data: Callable[[uuid.UUID], Awaitable[object]] | None = None,
        *,
        verification_repo: EmailVerificationRepository | None = None,
        mailer: MailPort | None = None,
    ):
        self.user_repo = user_repo
        self.token_service = token_service
        self.password_reset_repo = password_reset_repo
        # Erases every long-term memory item of a user in every home (`MemoryService.erase_user`). The memory table has
        # no foreign key to `users`, so deleting the account row would not remove it.
        self.erase_memory = erase_memory
        # Erases everything else the platform stores for the user: conversations and their checkpoints, recommendations,
        # reports, automation rules, queued commands, proposals, notifications, private documents and homes
        # (`UserDataEraser.erase`, which also covers memory). None of those tables has a foreign key to `users` either.
        self.erase_user_data = erase_user_data
        # Email (docs/multi-agent/22-email.md). Without a mailer nothing is sent and the flows still work; the reset and
        # verification tokens are then simply never delivered.
        self.verification_repo = verification_repo
        self.mailer = mailer

    async def signup(self, data: UserCreate) -> User:
        existing = await self.user_repo.get_by_email(data.email)
        if existing is not None:
            raise EmailAlreadyRegisteredError()

        hashed = hash_password(data.password)
        user = await self.user_repo.create(
            email=data.email, hashed_password=hashed, name=data.name.strip()
        )
        await self._send_welcome(user)
        return user

    async def _send_welcome(self, user: User) -> None:
        """One email after signup: a welcome with the verification link, or the link alone when welcomes are switched off."""
        if self.mailer is None:
            return
        if self.verification_repo is None:
            if settings.EMAIL_SEND_WELCOME:
                self.mailer.send("welcome", user.email, name=user.name, app_url=links.app_url())
            return
        raw = await self._new_verification_token(user)
        template = "welcome_verify" if settings.EMAIL_SEND_WELCOME else "email_verification"
        self.mailer.send(
            template, user.email, name=user.name, verify_url=links.verify_email_url(raw),
            expires_hours=str(settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS),
        )

    async def _new_verification_token(self, user: User) -> str:
        assert self.verification_repo is not None
        raw = generate_opaque_token()
        await self.verification_repo.create(
            user_id=user.id, token_hash=hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS),
        )
        return raw

    async def request_email_verification(self, user: User) -> bool:
        """Send a fresh verification link. False when the address is already verified (nothing is sent)."""
        if user.email_verified or self.verification_repo is None or self.mailer is None:
            return False
        raw = await self._new_verification_token(user)
        self.mailer.send(
            "email_verification", user.email, name=user.name, verify_url=links.verify_email_url(raw),
            expires_hours=str(settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS),
        )
        return True

    async def confirm_email_verification(self, raw_token: str) -> None:
        if self.verification_repo is None:
            raise InvalidTokenError("Email verification token is invalid or expired")
        stored = await self.verification_repo.get_by_hash(hash_token(raw_token))
        if stored is None or not self.verification_repo.is_valid(stored):
            raise InvalidTokenError("Email verification token is invalid or expired")
        user = await self.user_repo.get_by_id(stored.user_id)
        if user is None:
            raise InvalidTokenError("Email verification token is invalid or expired")
        await self.user_repo.set_email_verified(user)
        await self.verification_repo.mark_used(stored)

    async def set_email_reports(self, user: User, enabled: bool) -> User:
        return await self.user_repo.set_email_reports(user, enabled)

    async def unsubscribe_from_token(self, token: str) -> bool:
        """Switch off the email kind a signed link names. False for a token that is not valid or whose user is gone."""
        verified = verify_unsubscribe(token)
        if verified is None:
            return False
        user_id, scope = verified
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            return False
        if scope == SCOPE_REPORTS:
            await self.user_repo.set_email_reports(user, False)
        return True

    async def login(self, email: str, password: str) -> TokenResponse:
        user = await self.user_repo.get_by_email(email)

        # Same generic error whether the user doesn't exist, has no password
        # (OAuth-only account), or the password is wrong - never leak which case it is.
        if user is None or user.hashed_password is None:
            raise InvalidCredentialsError()

        if not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError()

        if not user.is_active:
            raise InvalidCredentialsError()

        return await self.token_service.issue_token_pair(user.id)

    async def update_profile(self, user: User, name: str) -> User:
        return await self.user_repo.set_name(user, name.strip())

    async def change_password(self, user: User, current_password: str, new_password: str) -> TokenResponse:
        """
        Set a new password after checking the current one. Every existing session is signed out (a stolen refresh token
        stops working) and a fresh token pair is returned for the device that made the change.
        """
        if user.hashed_password is None:
            raise AppError(
                "Your account signs in with Google and has no password yet. Use “Forgot password” to set one.",
                code="no_password_set",
            )
        if not verify_password(current_password, user.hashed_password):
            raise ReauthenticationError("Your current password is not correct.")
        await self.user_repo.set_password(user, hash_password(new_password))
        await self.token_service.refresh_token_repo.revoke_all_for_user(user.id)
        if self.mailer is not None:
            self.mailer.send("password_changed", user.email, name=user.name)
        return await self.token_service.issue_token_pair(user.id)

    @staticmethod
    def verify_deletion_request(user: User, password: str | None, confirm_email: str | None) -> None:
        """
        Re-authentication for deleting the account: the current password when the account has one, otherwise (Google-only)
        the account's own email address typed out. Raises `ReauthenticationError` when it does not match.
        """
        if user.hashed_password is not None:
            if not password or not verify_password(password, user.hashed_password):
                raise ReauthenticationError("Your password is not correct.")
            return
        if not confirm_email or confirm_email.strip().lower() != user.email.lower():
            raise ReauthenticationError("Type your account's email address exactly to confirm.")

    async def delete_own_account(self, user: User, password: str | None, confirm_email: str | None) -> None:
        """The self-service `DELETE /auth/me`: re-authenticate, then erase everything (see `delete_account`)."""
        self.verify_deletion_request(user, password, confirm_email)
        logger.warning("account deletion requested by the account holder user=%s", user.id)
        await self.delete_account(user.id)

    async def delete_account(self, user_id: uuid.UUID) -> bool:
        """
        Delete an account and the personal data the assistant holds for it. False when there is no such user.

        Called by the self-service `DELETE /auth/me` (after re-authentication, `delete_own_account`) and by an operator
        handling an erasure request. The user's data goes first, in the caller's
        transaction, so a failure leaves the account whole instead of leaving data behind an account that no longer
        exists. What is erased, and what is kept on purpose, is listed in `agents_platform/erasure.py`.
        """
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            return False
        if self.erase_user_data is not None:
            await self.erase_user_data(user_id)
        if self.erase_memory is not None:
            await self.erase_memory(user_id)
        await self.user_repo.delete(user)
        return True

    async def request_password_reset(self, email: str) -> None:
        """
        Always returns successfully regardless of whether the email exists,
        so this endpoint can't be used to enumerate registered accounts.
        The raw token goes only into the emailed link; it is never logged.
        """
        user = await self.user_repo.get_by_email(email)
        if user is None:
            return

        raw_token = generate_opaque_token()
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        )
        await self.password_reset_repo.create(
            user_id=user.id, token_hash=hash_token(raw_token), expires_at=expires_at
        )
        if self.mailer is None:
            logger.warning("password reset requested but no mailer is configured: the link was not delivered user=%s", user.id)
            return
        self.mailer.send(
            "password_reset", user.email, name=user.name, reset_url=links.password_reset_url(raw_token),
            expires_minutes=str(settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES),
        )

    async def reset_password(self, raw_token: str, new_password: str) -> None:
        token_hash = hash_token(raw_token)
        stored_token = await self.password_reset_repo.get_by_hash(token_hash)

        if stored_token is None or not self.password_reset_repo.is_valid(stored_token):
            raise InvalidTokenError("Password reset token is invalid or expired")

        user = await self.user_repo.get_by_id(stored_token.user_id)
        if user is None:
            raise InvalidTokenError("Password reset token is invalid or expired")

        await self.user_repo.set_password(user, hash_password(new_password))
        await self.password_reset_repo.mark_used(stored_token)
        # A reset is what someone does when they think their account is at risk: sign every device out, as a change does.
        await self.token_service.refresh_token_repo.revoke_all_for_user(user.id)
        if self.mailer is not None:
            self.mailer.send("password_changed", user.email, name=user.name)  # so an unexpected reset is noticed
