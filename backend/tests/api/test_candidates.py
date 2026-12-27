
"""API tests for candidate erasure administrator authentication."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

ADMIN_TOKEN = "test-erasure-admin-token"
FAKE_CANDIDATE_ID = "nonexistent-candidate-for-api-test"


def get_app(client: TestClient) -> FastAPI:
    return cast(FastAPI, client.app)


def test_erasure_missing_admin_token(client: TestClient) -> None:
    app = get_app(client)
    app.state.settings.candidate_erasure_admin_token = SecretStr(ADMIN_TOKEN)

    response = client.delete(
        f"/api/v1/candidates/{FAKE_CANDIDATE_ID}",
    )

    assert response.status_code == 403


def test_erasure_invalid_admin_token(client: TestClient) -> None:
    app = get_app(client)
    app.state.settings.candidate_erasure_admin_token = SecretStr(ADMIN_TOKEN)

    response = client.delete(
        f"/api/v1/candidates/{FAKE_CANDIDATE_ID}",
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert response.status_code == 403


def test_erasure_unconfigured_admin_token(client: TestClient) -> None:
    app = get_app(client)
    app.state.settings.candidate_erasure_admin_token = SecretStr("")

    response = client.delete(
        f"/api/v1/candidates/{FAKE_CANDIDATE_ID}",
        headers={"Authorization": "Bearer any-token"},
    )

    assert response.status_code == 503


def test_erasure_correct_admin_token_with_mocked_service(
    client: TestClient,
) -> None:
    app = get_app(client)
    app.state.settings.candidate_erasure_admin_token = SecretStr(ADMIN_TOKEN)

    service = Mock()
    service.delete_candidate.return_value = True
    app.state.candidate_service = service

    response = client.delete(
        f"/api/v1/candidates/{FAKE_CANDIDATE_ID}",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
    )

    assert response.status_code == 200

    body: dict[str, Any] = response.json()
    assert body["candidate_id"] == FAKE_CANDIDATE_ID
    assert body["status"] == "erased"
    assert body["actor"] == "erasure_admin"

    service.delete_candidate.assert_called_once_with(FAKE_CANDIDATE_ID)
