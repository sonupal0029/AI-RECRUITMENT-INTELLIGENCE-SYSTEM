"""Shared dashboard and candidate-erasure administrator authentication."""

from __future__ import annotations

import hmac
from datetime import UTC, datetime

import jwt
from fastapi import HTTPException, Request, status

from app.security import tokens


def _bearer_token(request: Request) -> str:
    authorization = request.headers.get("Authorization", "")
    scheme, _, supplied = authorization.partition(" ")
    if scheme.lower() != "bearer" or not supplied:
        return ""
    return supplied.strip()


def _unauthorized(detail: str = "Invalid or expired authentication token") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_dashboard_token(request: Request) -> None:
    """Authenticate dashboard requests using current SQL-backed JWTs."""
    settings = request.app.state.settings

    if getattr(settings.environment, "value", settings.environment) == "test":
        return

    supplied = _bearer_token(request)
    if not supplied:
        raise _unauthorized("Missing authentication token")

    # Temporary compatibility with the previous static dashboard token.
    configured_static = settings.dashboard_access_token.get_secret_value()
    if configured_static and hmac.compare_digest(supplied, configured_static):
        return

    service = getattr(request.app.state, "auth_service", None)

    # Validate the new SQL-backed access token.
    if service is not None:
        try:
            claims = tokens.decode_access_token(settings, supplied)
            user = service.users.get(claims.user_id)
        except Exception:
            user = None
            claims = None

        if claims is not None:
            if (
                user is None
                or not user.is_active
                or user.is_locked(datetime.now(UTC))
                or user.token_version != claims.token_version
                or user.role != claims.role
            ):
                raise _unauthorized()

            return

    # Temporary compatibility with the previous admin-local JWT.
    configured_secret = settings.jwt_secret_key.get_secret_value()
    if not configured_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="JWT authentication is not configured",
        )

    try:
        payload = jwt.decode(
            supplied,
            configured_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        raise _unauthorized() from None

    if (
        payload.get("sub") == "admin-local"
        and payload.get("role") == "admin"
        and str(payload.get("email", "")).lower()
        == settings.admin_email.strip().lower()
    ):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Authenticated user does not have dashboard access",
    )


def require_erasure_admin_token(request: Request) -> str:
    """Require the separate administrator credential for candidate erasure."""
    settings = request.app.state.settings
    configured = settings.candidate_erasure_admin_token.get_secret_value()

    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Candidate erasure administration is not configured",
        )

    supplied = _bearer_token(request)
    if not supplied or not hmac.compare_digest(supplied, configured):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing candidate-erasure administrator token",
        )

    return "erasure_admin"
