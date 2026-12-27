"""API tests for job management."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def job_payload() -> dict[str, Any]:
    return {
        "title": "Senior Data Engineer",
        "description": "Build reliable data pipelines.",
        "department": "Engineering",
        "location": "Hyderabad",
        "remote_allowed": True,
        "employment_type": "full_time",
        "mandatory_skills": ["Python", "SQL"],
        "preferred_skills": ["Airflow"],
        "min_experience_years": 3,
        "max_experience_years": 7,
        "min_education": "bachelors",
    }


def test_create_job(client: TestClient) -> None:
    response = client.post("/api/v1/jobs", json=job_payload())

    assert response.status_code == 201
    body: dict[str, Any] = response.json()

    assert body["title"] == "Senior Data Engineer"
    assert body["status"] == "active"
    assert body["version"] == 1
    assert body["id"]
    assert body["mandatory_skills"] == ["python", "sql"]


def test_list_jobs(client: TestClient) -> None:
    client.post("/api/v1/jobs", json=job_payload())
    client.post(
        "/api/v1/jobs",
        json={**job_payload(), "title": "Data Analyst"},
    )

    response = client.get("/api/v1/jobs")

    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2


def test_list_jobs_filter_by_text(client: TestClient) -> None:
    client.post("/api/v1/jobs", json=job_payload())
    client.post(
        "/api/v1/jobs",
        json={**job_payload(), "title": "Data Analyst"},
    )

    response = client.get("/api/v1/jobs", params={"text": "Analyst"})

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["title"] == "Data Analyst"


def test_get_job(client: TestClient) -> None:
    created: dict[str, Any] = client.post(
        "/api/v1/jobs",
        json=job_payload(),
    ).json()

    response = client.get(f"/api/v1/jobs/{created['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_missing_job(client: TestClient) -> None:
    response = client.get("/api/v1/jobs/missing-job")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_update_job_and_history(client: TestClient) -> None:
    created: dict[str, Any] = client.post(
        "/api/v1/jobs",
        json=job_payload(),
    ).json()

    response = client.patch(
        f"/api/v1/jobs/{created['id']}",
        json={"title": "Lead Data Engineer", "expected_version": 1},
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Lead Data Engineer"
    assert response.json()["version"] == 2

    history = client.get(f"/api/v1/jobs/{created['id']}/history")

    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["version"] == 1


def test_archive_and_unarchive_job(client: TestClient) -> None:
    created: dict[str, Any] = client.post(
        "/api/v1/jobs",
        json=job_payload(),
    ).json()
    job_id: str = created["id"]

    archived = client.post(f"/api/v1/jobs/{job_id}/archive")

    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    unarchived = client.post(f"/api/v1/jobs/{job_id}/unarchive")

    assert unarchived.status_code == 200
    assert unarchived.json()["status"] == "active"


def test_delete_job(client: TestClient) -> None:
    created: dict[str, Any] = client.post(
        "/api/v1/jobs",
        json=job_payload(),
    ).json()
    job_id: str = created["id"]

    response = client.delete(f"/api/v1/jobs/{job_id}")

    assert response.status_code == 204

    get_response = client.get(f"/api/v1/jobs/{job_id}")
    assert get_response.status_code == 404


def test_invalid_job_payload(client: TestClient) -> None:
    response = client.post(
        "/api/v1/jobs",
        json={"title": "ab"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_openapi_contains_jobs() -> None:
    settings = Settings(_env_file=None, environment="test", api_docs_enabled=True)
    client = TestClient(create_app(settings), raise_server_exceptions=False)
    response = client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    paths: dict[str, Any] = response.json()["paths"]

    assert "/api/v1/jobs" in paths
    assert "/api/v1/jobs/{job_id}" in paths
    assert "/api/v1/jobs/{job_id}/history" in paths
    assert "/api/v1/jobs/analyze" in paths

def test_analyze_job_description(client: TestClient) -> None:
    response = client.post(
        "/api/v1/jobs/analyze",
        json={
            "description": (
                "Requirements:\\n"
                "- Must have Python and SQL skills.\\n"
                "- Required: 3 years of experience."
            )
        },
    )

    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert "python" in body["mandatory_skills"]
    assert "sql" in body["mandatory_skills"]
    assert body["min_experience_years"] == 3.0
