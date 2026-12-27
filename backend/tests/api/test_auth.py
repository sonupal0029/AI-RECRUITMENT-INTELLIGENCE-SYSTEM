"""Integration tests for SQL-backed authentication endpoints."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import Base
from app.db.auth_models import (
    AuthAuditRecord,
    RefreshTokenRecord,
    RoleRecord,
    UserRecord as UserTable,
)
from app.main import create_app
from app.repositories.sql_users import SqlUserRepository
from app.repositories.sql_audit import SqlAuditRepository
from app.services.auth_service import AuthService
from app.db.session import session_scope


ADMIN_EMAIL = "admin.auth@example.com"
ADMIN_PASSWORD = "Tide!Forest-Quartz-4829"
NEW_PASSWORD = "Pine!River-Canvas-7392"
REFRESH_COOKIE = "recruit.refresh"


@pytest.fixture
def auth_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Build an application with an isolated SQLite authentication database."""
    database_path = tmp_path / "auth_test.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{database_path}",
        connect_args={"check_same_thread": False},
    )
    factory: sessionmaker[Session] = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    # Create the schema inside this isolated temporary SQLite database.
    Base.metadata.create_all(bind=engine)

    def scope() -> AbstractContextManager[Session]:
        return session_scope(factory)

    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="isolated-test-secret-key-12345678901234567890",
    )

    service = AuthService(
        users=SqlUserRepository(scope=scope),
        audit=SqlAuditRepository(scope),
        settings=settings,
    )

    service.create_first_admin(
        email=ADMIN_EMAIL,
        full_name="Authentication Test Admin",
        password=ADMIN_PASSWORD,
    )

    app = create_app(settings)
    app.state.auth_service = service

    try:
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()


def login(client: TestClient) -> dict[str, object]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    return cast(dict[str, object], response.json())


def test_login_and_current_user(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )

    assert response.status_code == 200
    body = response.json()

    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["user"]["email"] == ADMIN_EMAIL
    assert body["user"]["role"] == "admin"
    assert isinstance(body["user"]["permissions"], list)

    cookie_header = response.headers["set-cookie"].lower()
    assert REFRESH_COOKIE in cookie_header
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "path=/api/v1/auth" in cookie_header

    me_response = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )

    assert me_response.status_code == 200
    assert me_response.json()["email"] == ADMIN_EMAIL
    assert me_response.json()["role"] == "admin"


def test_login_rejects_invalid_password(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": "Wrong-Password-123!"},
    )

    assert response.status_code == 401
    assert "access_token" not in response.json()


def test_refresh_rotates_token_and_detects_reuse(
    auth_client: TestClient,
) -> None:
    login(auth_client)

    old_refresh = auth_client.cookies.get(REFRESH_COOKIE)
    assert old_refresh is not None

    refresh_response = auth_client.post("/api/v1/auth/refresh")
    assert refresh_response.status_code == 200

    new_refresh = auth_client.cookies.get(REFRESH_COOKIE)
    assert new_refresh is not None
    assert new_refresh != old_refresh

    # Replaying a previously rotated token must be rejected.
    auth_client.cookies.set(REFRESH_COOKIE, old_refresh)
    replay_response = auth_client.post("/api/v1/auth/refresh")
    assert replay_response.status_code == 401

    # Reuse detection revokes the entire refresh-token family.
    auth_client.cookies.set(REFRESH_COOKIE, new_refresh)
    family_response = auth_client.post("/api/v1/auth/refresh")
    assert family_response.status_code == 401


def test_logout_revokes_refresh_token(auth_client: TestClient) -> None:
    login(auth_client)

    old_refresh = auth_client.cookies.get(REFRESH_COOKIE)
    assert old_refresh is not None

    response = auth_client.post("/api/v1/auth/logout")
    assert response.status_code == 204

    auth_client.cookies.set(REFRESH_COOKIE, old_refresh)
    refresh_response = auth_client.post("/api/v1/auth/refresh")
    assert refresh_response.status_code == 401


def test_password_change_invalidates_old_access_token(
    auth_client: TestClient,
) -> None:
    login_response = login(auth_client)
    old_access = str(login_response["access_token"])
    old_refresh = auth_client.cookies.get(REFRESH_COOKIE)
    assert old_refresh is not None

    change_response = auth_client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {old_access}"},
        json={
            "current_password": ADMIN_PASSWORD,
            "new_password": NEW_PASSWORD,
        },
    )

    assert change_response.status_code == 200
    changed = change_response.json()
    new_access = changed["access_token"]

    assert new_access
    assert new_access != old_access

    # The old access token must no longer authenticate.
    old_me_response = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert old_me_response.status_code == 401

    # The newly issued access token must authenticate.
    new_me_response = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert new_me_response.status_code == 200

    # The previous refresh token must also be revoked.
    auth_client.cookies.set(REFRESH_COOKIE, old_refresh)
    old_refresh_response = auth_client.post("/api/v1/auth/refresh")
    assert old_refresh_response.status_code == 401

    # The new password must work.
    new_login_response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": NEW_PASSWORD},
    )
    assert new_login_response.status_code == 200

    old_login_response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert old_login_response.status_code == 401


def test_me_rejects_missing_access_token(auth_client: TestClient) -> None:
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401
