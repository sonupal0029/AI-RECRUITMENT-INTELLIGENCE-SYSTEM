"""SQL-backed authentication endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr

from app.core.errors import UnauthorizedError
from app.repositories.sql_users import UserRecord
from app.security import tokens
from app.security.permissions import permissions_for
from app.services.auth_service import AuthService, Session

router = APIRouter(prefix="/auth", tags=["authentication"])

bearer_scheme = HTTPBearer(auto_error=False)
REFRESH_COOKIE = "recruit.refresh"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ChangePasswordInput(BaseModel):
    current_password: str
    new_password: str


class AuthUser(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    permissions: list[str]
    must_change_password: bool


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: AuthUser


def get_auth_service(request: Request) -> AuthService:
    service = getattr(request.app.state, "auth_service", None)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured",
        )
    return cast(AuthService, service)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def user_response(user: UserRecord) -> AuthUser:
    return AuthUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        permissions=sorted(p.value for p in permissions_for(user.role)),
        must_change_password=user.must_change_password,
    )


def set_refresh_cookie(response: Response, request: Request, session: Session) -> None:
    settings = request.app.state.settings
    environment = getattr(settings.environment, "value", settings.environment)

    response.set_cookie(
        key=REFRESH_COOKIE,
        value=session.refresh_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=str(environment).lower() in {"production", "prod"},
        samesite="lax",
        path=f"{settings.api_v1_prefix.rstrip('/')}/auth",
    )


def clear_refresh_cookie(response: Response, request: Request) -> None:
    settings = request.app.state.settings
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=f"{settings.api_v1_prefix.rstrip('/')}/auth",
        httponly=True,
        secure=str(getattr(settings.environment, "value", settings.environment)).lower()
        in {"production", "prod"},
        samesite="lax",
    )


def token_response(session: Session, response: Response, request: Request) -> AuthTokenResponse:
    set_refresh_cookie(response, request, session)
    return AuthTokenResponse(
        access_token=session.access_token,
        expires_in=session.expires_in,
        user=user_response(session.user),
    )


def get_current_user(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ] = None,
    service: AuthService = Depends(get_auth_service),
) -> UserRecord:
    if credentials is None:
        raise UnauthorizedError("Missing or invalid credentials")

    settings = request.app.state.settings
    claims = tokens.decode_access_token(settings, credentials.credentials)

    user = service.users.get(claims.user_id)
    if (
        user is None
        or not user.is_active
        or user.is_locked(datetime.now(UTC))
        or user.token_version != claims.token_version
        or user.role != claims.role
    ):
        raise UnauthorizedError("Missing or invalid credentials")

    return user


@router.post("/login", response_model=AuthTokenResponse)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    session = service.login(
        str(body.email),
        body.password,
        ip=client_ip(request),
    )
    return token_response(session, response, request)


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
    service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    session = service.refresh(refresh_token, ip=client_ip(request))
    return token_response(session, response, request)


@router.get("/me", response_model=AuthUser)
def me(
    current_user: UserRecord = Depends(get_current_user),
) -> AuthUser:
    return user_response(current_user)


@router.post("/change-password", response_model=AuthTokenResponse)
def change_password(
    body: ChangePasswordInput,
    request: Request,
    response: Response,
    current_user: UserRecord = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> AuthTokenResponse:
    session = service.change_password(
        current_user,
        body.current_password,
        body.new_password,
        ip=client_ip(request),
    )
    return token_response(session, response, request)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
    service: AuthService = Depends(get_auth_service),
) -> Response:
    service.logout(
        refresh_token,
        user_id=None,
        ip=client_ip(request),
    )
    clear_refresh_cookie(response, request)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
