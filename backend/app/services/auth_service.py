"""Login, token refresh, logout, password changes and user administration.

Security properties implemented here (each has a test):
- one generic failure for unknown e-mail, wrong password, inactive and locked accounts (no user enumeration);
- account lockout after N consecutive failures, stored in the database (survives restarts and extra workers);
- refresh tokens rotate on every use; presenting an already-used token revokes the whole family (stolen-token signal);
- a password change or reset, deactivation or role change invalidates existing access tokens (token_version);
- the last active administrator can never be deactivated or demoted;
- passwords are checked against the policy and hashed with Argon2id; no secret is ever written to the audit log.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError, ValidationFailed
from app.repositories.sql_audit import SqlAuditRepository
from app.repositories.sql_users import SqlUserRepository, UserRecord, normalize_login
from app.security import passwords, tokens
from app.security.permissions import Role


def utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    """Normalize database datetimes to timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


GENERIC_LOGIN_FAILURE = "Invalid e-mail or password, or the account is temporarily locked."


@dataclass(frozen=True)
class Session:
    user: UserRecord
    access_token: str
    refresh_token: str
    expires_in: int


def _email_tag(email: str) -> str:
    """Short hash so failed attempts can be correlated without storing the typed address."""
    return hashlib.sha256(normalize_login(email).encode()).hexdigest()[:12]


class AuthService:
    def __init__(self, users: SqlUserRepository, audit: SqlAuditRepository, settings: Settings) -> None:
        self.users, self.audit, self.settings = users, audit, settings

    # --- sessions ---------------------------------------------------------
    def _issue(self, user: UserRecord, family_id: str) -> Session:
        refresh = tokens.new_refresh_token()
        self.users.add_refresh(
            user_id=user.id,
            family_id=family_id,
            token_hash=tokens.hash_refresh_token(refresh),
            expires_at=utcnow() + timedelta(days=self.settings.refresh_token_expire_days),
        )
        access = tokens.create_access_token(
            self.settings, user_id=user.id, role=user.role, token_version=user.token_version
        )
        return Session(user, access, refresh, self.settings.access_token_expire_minutes * 60)

    def login(self, email: str, password: str, *, ip: str | None) -> Session:
        user = self.users.get_by_email(email)
        now = utcnow()
        ok = passwords.verify_password(password, user.password_hash if user else None)
        if user is None or not ok or not user.is_active or user.is_locked(now):
            reason = (
                "unknown_user"
                if user is None
                else "locked"
                if user.is_locked(now)
                else "inactive"
                if not user.is_active
                else "bad_password"
            )
            if user is not None and not ok and user.is_active and not user.is_locked(now):
                locked = self.users.record_login_failure(
                    user.id,
                    max_failures=self.settings.login_max_failures,
                    lockout=timedelta(minutes=self.settings.login_lockout_minutes),
                )
                if locked:
                    self.audit.record("auth.account_locked", "user", user.id, actor_id=user.id, ip=ip)
            self.audit.record(
                "auth.login_failed",
                "user",
                user.id if user else None,
                actor_id=user.id if user else None,
                ip=ip,
                details={"reason": reason, "email_tag": _email_tag(email)},
            )
            raise UnauthorizedError(GENERIC_LOGIN_FAILURE)
        new_hash = passwords.hash_password(password) if passwords.needs_rehash(user.password_hash) else None
        self.users.record_login_success(user.id, new_hash)
        self.audit.record("auth.login_succeeded", "user", user.id, actor_id=user.id, ip=ip)
        return self._issue(user, family_id=str(uuid.uuid4()))

    def refresh(self, refresh_token: str | None, *, ip: str | None) -> Session:
        if not refresh_token:
            raise UnauthorizedError("Missing or invalid credentials")
        h = tokens.hash_refresh_token(refresh_token)
        rec = self.users.get_refresh(h)
        if rec is None:
            raise UnauthorizedError("Missing or invalid credentials")
        if rec.revoked_at is not None:
            # A rotated-out token is being replayed: assume theft and end every session in this family.
            self.users.revoke_family(rec.family_id)
            self.audit.record("auth.refresh_reuse_detected", "user", rec.user_id, actor_id=rec.user_id, ip=ip)
            raise UnauthorizedError("Missing or invalid credentials")
        user = self.users.get(rec.user_id)
        if _as_utc(rec.expires_at) <= utcnow() or user is None or not user.is_active or user.is_locked(utcnow()):
            self.users.revoke_family(rec.family_id)
            raise UnauthorizedError("Missing or invalid credentials")
        if not self.users.revoke_refresh(h):  # lost a race with a concurrent refresh: treat as reuse
            self.users.revoke_family(rec.family_id)
            raise UnauthorizedError("Missing or invalid credentials")
        return self._issue(user, family_id=rec.family_id)

    def logout(self, refresh_token: str | None, *, user_id: str | None, ip: str | None) -> None:
        if refresh_token:
            rec = self.users.get_refresh(tokens.hash_refresh_token(refresh_token))
            if rec is not None:
                self.users.revoke_family(rec.family_id)
                user_id = user_id or rec.user_id
        if user_id:
            self.audit.record("auth.logout", "user", user_id, actor_id=user_id, ip=ip)

    # --- passwords --------------------------------------------------------
    def _validate_new_password(self, password: str, email: str) -> None:
        problems = passwords.password_problems(password, email=email, min_length=self.settings.password_min_length)
        if problems:
            raise ValidationFailed("The new password is not acceptable", details={"problems": problems})

    def change_password(self, user: UserRecord, current: str, new: str, *, ip: str | None) -> Session:
        if not passwords.verify_password(current, user.password_hash):
            self.audit.record("auth.password_change_failed", "user", user.id, actor_id=user.id, ip=ip)
            raise UnauthorizedError("The current password is incorrect")
        if passwords.verify_password(new, user.password_hash):
            raise ValidationFailed("The new password must differ from the current one")
        self._validate_new_password(new, user.email)
        self.users.set_password(user.id, passwords.hash_password(new), must_change=False)
        self.users.revoke_all_for_user(user.id)
        self.audit.record("auth.password_changed", "user", user.id, actor_id=user.id, ip=ip)
        fresh = self.users.get(user.id)
        assert fresh is not None
        return self._issue(fresh, family_id=str(uuid.uuid4()))

    # --- administration ---------------------------------------------------
    def create_user(self, *, email: str, full_name: str, role: str, password: str, actor_id: str | None) -> UserRecord:
        self._check_role(role)
        self._validate_new_password(password, email)
        user = self.users.create(
            email=email,
            full_name=full_name,
            role=role,
            password_hash=passwords.hash_password(password),
            must_change_password=True,
        )
        self.audit.record("user.created", "user", user.id, actor_id=actor_id, details={"role": role})
        return user

    def create_first_admin(self, *, email: str, full_name: str, password: str) -> UserRecord:
        """Used by the command line only. Refuses if an administrator already exists."""
        self.users.ensure_roles()
        if self.users.count_active_admins() > 0:
            raise ConflictError("An administrator already exists. Create further users from the Administration page.")
        self._validate_new_password(password, email)
        user = self.users.create(
            email=email,
            full_name=full_name,
            role=Role.ADMIN.value,
            password_hash=passwords.hash_password(password),
            must_change_password=False,
        )
        self.audit.record("user.created", "user", user.id, actor_id=None, details={"role": "admin", "via": "cli"})
        return user

    def update_user(
        self, user_id: str, *, actor_id: str, role: str | None, is_active: bool | None, full_name: str | None
    ) -> UserRecord:
        target = self.users.get(user_id)
        if target is None:
            raise NotFoundError("User not found", details={"user_id": user_id})
        if role is not None:
            self._check_role(role)
        removing_admin = (
            target.role == Role.ADMIN.value
            and target.is_active
            and ((role is not None and role != Role.ADMIN.value) or is_active is False)
        )
        if removing_admin and self.users.count_active_admins() <= 1:
            raise ConflictError("There must always be at least one active administrator.")
        if user_id == actor_id and (is_active is False or (role is not None and role != target.role)):
            raise ForbiddenError("You cannot change your own role or deactivate your own account.")
        updated = self.users.update(user_id, role=role, is_active=is_active, full_name=full_name)
        if is_active is False or (role is not None and role != target.role):
            self.users.revoke_all_for_user(user_id)
        self.audit.record(
            "user.updated",
            "user",
            user_id,
            actor_id=actor_id,
            details={
                k: v
                for k, v in {"role": role, "is_active": is_active, "renamed": full_name is not None or None}.items()
                if v is not None
            },
        )
        return updated

    def admin_reset_password(self, user_id: str, *, actor_id: str) -> tuple[UserRecord, str]:
        """Sets a random one-time password the admin hands over; the user must change it at next sign-in."""
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError("User not found", details={"user_id": user_id})
        temp = secrets.token_urlsafe(12) + "aA1!"
        self.users.set_password(user_id, passwords.hash_password(temp), must_change=True)
        self.users.revoke_all_for_user(user_id)
        self.audit.record("user.password_reset", "user", user_id, actor_id=actor_id)
        fresh = self.users.get(user_id)
        assert fresh is not None
        return fresh, temp

    @staticmethod
    def _check_role(role: str) -> None:
        if role not in {r.value for r in Role}:
            raise ValidationFailed("Unknown role", details={"allowed": [r.value for r in Role]})
