"""SQL persistence for users, roles, and refresh tokens."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.auth_models import RefreshTokenRecord as RefreshToken
from app.db.auth_models import RoleRecord as Role
from app.db.auth_models import UserRecord as User
from app.db.session import session_scope
from app.security.permissions import ROLE_DESCRIPTIONS

ScopeFactory = Callable[[], AbstractContextManager[Session]]


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class UserRecord:
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    must_change_password: bool
    failed_login_count: int
    locked_until: datetime | None
    token_version: int
    last_login_at: datetime | None
    created_at: datetime
    password_hash: str

    def is_locked(self, now: datetime) -> bool:
        return self.locked_until is not None and self.locked_until > now


@dataclass(frozen=True)
class RefreshRecord:
    id: str
    user_id: str
    family_id: str
    expires_at: datetime
    revoked_at: datetime | None


def _rec(u: User) -> UserRecord:
    return UserRecord(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role.name,
        is_active=u.is_active,
        must_change_password=u.must_change_password,
        failed_login_count=u.failed_login_count,
        locked_until=u.locked_until,
        token_version=u.token_version,
        last_login_at=u.last_login_at,
        created_at=u.created_at,
        password_hash=u.password_hash,
    )


def normalize_login(email: str) -> str:
    return email.strip().lower()


class SqlUserRepository:
    def __init__(self, scope: ScopeFactory | None = None) -> None:
        self._scope = scope or (
            lambda: session_scope(
                __import__(
                    "app.db.session", fromlist=["get_session_factory"]
                ).get_session_factory(
                    __import__(
                        "app.core.config", fromlist=["get_settings"]
                    ).get_settings()
                )
            )
        )

    def ensure_roles(self) -> None:
        with self._scope() as s:
            have = set(s.scalars(select(Role.name)))
            for role, description in ROLE_DESCRIPTIONS.items():
                if role.value not in have:
                    s.add(Role(name=role.value, description=description))

    def create(
        self,
        *,
        email: str,
        full_name: str,
        role: str,
        password_hash: str,
        must_change_password: bool,
    ) -> UserRecord:
        self.ensure_roles()
        try:
            with self._scope() as s:
                role_row = s.scalar(select(Role).where(Role.name == role))
                if role_row is None:
                    raise NotFoundError("Unknown role", details={"role": role})
                u = User(
                    email=normalize_login(email),
                    full_name=" ".join(full_name.split()),
                    password_hash=password_hash,
                    role_id=role_row.id,
                    is_active=True,
                    must_change_password=must_change_password,
                )
                s.add(u)
                s.flush()
                s.refresh(u)
                return _rec(u)
        except IntegrityError:
            raise ConflictError("A user with that e-mail already exists") from None

    def get(self, user_id: str) -> UserRecord | None:
        with self._scope() as s:
            u = s.get(User, user_id)
            return _rec(u) if u else None

    def get_by_email(self, email: str) -> UserRecord | None:
        with self._scope() as s:
            u = s.scalar(select(User).where(User.email == normalize_login(email)))
            return _rec(u) if u else None

    def list(self) -> list[UserRecord]:
        with self._scope() as s:
            return [
                _rec(u)
                for u in s.scalars(select(User).order_by(User.created_at, User.id))
            ]

    def count_active_admins(self) -> int:
        with self._scope() as s:
            return int(
                s.scalar(
                    select(func.count())
                    .select_from(User)
                    .join(Role)
                    .where(Role.name == "admin", User.is_active.is_(True))
                )
                or 0
            )

    def update(
        self,
        user_id: str,
        *,
        role: str | None = None,
        is_active: bool | None = None,
        full_name: str | None = None,
    ) -> UserRecord:
        with self._scope() as s:
            u = s.get(User, user_id)
            if u is None:
                raise NotFoundError("User not found", details={"user_id": user_id})
            if role is not None and role != u.role.name:
                role_row = s.scalar(select(Role).where(Role.name == role))
                if role_row is None:
                    raise NotFoundError("Unknown role", details={"role": role})
                u.role_id = role_row.id
                u.role = role_row
                u.token_version += 1
            if is_active is not None and is_active != u.is_active:
                u.is_active = is_active
                u.token_version += 1
            if full_name is not None:
                u.full_name = " ".join(full_name.split())
            s.flush()
            s.refresh(u)
            return _rec(u)

    def set_password(
        self, user_id: str, password_hash: str, *, must_change: bool
    ) -> None:
        with self._scope() as s:
            u = s.get(User, user_id)
            if u is None:
                raise NotFoundError("User not found", details={"user_id": user_id})
            u.password_hash = password_hash
            u.must_change_password = must_change
            u.failed_login_count = 0
            u.locked_until = None
            u.token_version += 1

    def record_login_success(
        self, user_id: str, new_hash: str | None = None
    ) -> None:
        with self._scope() as s:
            u = s.get(User, user_id)
            if u is not None:
                u.failed_login_count = 0
                u.locked_until = None
                u.last_login_at = utcnow()
                if new_hash:
                    u.password_hash = new_hash

    def record_login_failure(
        self,
        user_id: str,
        *,
        max_failures: int,
        lockout: timedelta,
    ) -> bool:
        with self._scope() as s:
            u = s.get(User, user_id)
            if u is None:
                return False
            if u.locked_until is not None and u.locked_until <= utcnow():
                u.failed_login_count = 0
                u.locked_until = None
            u.failed_login_count += 1
            if u.failed_login_count >= max_failures:
                u.locked_until = utcnow() + lockout
                return True
            return False

    def add_refresh(
        self,
        *,
        user_id: str,
        family_id: str,
        token_hash: str,
        expires_at: datetime,
    ) -> None:
        with self._scope() as s:
            s.add(
                RefreshToken(
                    user_id=user_id,
                    family_id=family_id,
                    token_hash=token_hash,
                    expires_at=expires_at,
                )
            )

    def get_refresh(self, token_hash: str) -> RefreshRecord | None:
        with self._scope() as s:
            r = s.scalar(
                select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            )
            if r is None:
                return None
            return RefreshRecord(
                r.id, r.user_id, r.family_id, r.expires_at, r.revoked_at
            )

    def revoke_refresh(self, token_hash: str) -> bool:
        with self._scope() as s:
            res = s.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.token_hash == token_hash,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )
            return bool(res.rowcount)  # type: ignore[attr-defined]

    def revoke_family(self, family_id: str) -> None:
        with self._scope() as s:
            s.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )

    def revoke_all_for_user(self, user_id: str) -> None:
        with self._scope() as s:
            s.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )

    def purge_expired_refresh(self) -> int:
        with self._scope() as s:
            res = s.execute(
                delete(RefreshToken).where(
                    RefreshToken.expires_at < utcnow() - timedelta(days=1)
                )
            )
            return int(res.rowcount or 0)  # type: ignore[attr-defined]
