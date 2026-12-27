"""Access tokens (short-lived JWTs) and opaque refresh tokens.

Access JWT claims: sub (user id), role, tv (token version), iat, exp, jti, iss, typ="access". The algorithm is pinned
on decode (never taken from the token header), so ``alg=none`` and algorithm-confusion tokens are rejected. The
server re-checks the user row on every request, so a deactivated user or a password change takes effect at once
even though the JWT itself has not expired.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.core.errors import UnauthorizedError


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    role: str
    token_version: int
    expires_at: datetime


def create_access_token(
    settings: Settings, *, user_id: str, role: str, token_version: int, now: datetime | None = None
) -> str:
    issued = now or datetime.now(UTC)
    payload = {
        "sub": user_id,
        "role": role,
        "tv": token_version,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.access_token_expire_minutes),
        "jti": uuid.uuid4().hex,
        "iss": settings.jwt_issuer,
        "typ": "access",
    }
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm)


def decode_access_token(settings: Settings, token: str) -> AccessClaims:
    try:
        data = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "iss", "typ", "tv", "role"]},
        )
    except jwt.PyJWTError:
        raise UnauthorizedError("Missing or invalid credentials") from None
    if data.get("typ") != "access" or not isinstance(data.get("tv"), int) or not isinstance(data.get("sub"), str):
        raise UnauthorizedError("Missing or invalid credentials")
    return AccessClaims(
        user_id=data["sub"],
        role=str(data["role"]),
        token_version=data["tv"],
        expires_at=datetime.fromtimestamp(data["exp"], UTC),
    )


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
