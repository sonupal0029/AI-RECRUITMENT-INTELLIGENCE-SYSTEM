"""API tests for report generation and history."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, CandidateRecord, JobRecord, MatchRecord
from app.main import create_app


def _client_and_factory(
    tmp_path: Path,
) -> tuple[TestClient, sessionmaker]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    app = create_app()
    app.state.db_session_factory = factory
    app.state.settings.upload_dir = tmp_path / "uploads"

    return TestClient(app), factory


def test_candidate_overview_report_generation_and_history(
    tmp_path: Path,
) -> None:
    client, factory = _client_and_factory(tmp_path)

    now = datetime.now(UTC)
    with factory() as session:
        session.add(
            CandidateRecord(
                id="candidate-1",
                sha256="a" * 64,
                file_ext=".pdf",
                filename="resume.pdf",
                status="extracted",
                profile_json={
                    "skills": ["Python", "SQL"],
                    "experience_months": 24,
                    "education_level": "BCA",
                },
                expires_at=now + timedelta(days=30),
                created_at=now,
            )
        )
        session.commit()

    response = client.post(
        "/api/v1/reports",
        json={"report_type": "candidate_overview"},
    )
    assert response.status_code == 201
    report = response.json()
    assert report["report_type"] == "candidate_overview"
    assert report["include_contact"] is False
    assert "file_path" not in report

    history = client.get("/api/v1/reports")
    assert history.status_code == 200
    assert history.json()["total"] == 1

    download = client.get(
        f"/api/v1/reports/{report['id']}/download"
    )
    assert download.status_code == 200
    assert "candidate_id" in download.text
    assert "candidate-1" in download.text
    assert "Python; SQL" in download.text

    client.close()
    factory.kw["bind"].dispose()


def test_job_matching_report_uses_current_job_version(
    tmp_path: Path,
) -> None:
    client, factory = _client_and_factory(tmp_path)

    now = datetime.now(UTC)
    with factory() as session:
        session.add(
            JobRecord(
                id="job-1",
                version=2,
                status="active",
                created_at=now,
                updated_at=now,
                payload={"title": "Data Engineer"},
            )
        )
        session.add(
            CandidateRecord(
                id="candidate-1",
                sha256="b" * 64,
                file_ext=".pdf",
                filename="resume.pdf",
                status="extracted",
                profile_json={"skills": ["Python"]},
                expires_at=now + timedelta(days=30),
                created_at=now,
            )
        )
        session.add_all(
            [
                MatchRecord(
                    candidate_id="candidate-1",
                    job_id="job-1",
                    job_version=1,
                    score=75.0,
                    confidence=0.8,
                    profile_hash="c" * 64,
                    scored_at=now,
                ),
                MatchRecord(
                    candidate_id="candidate-1",
                    job_id="job-1",
                    job_version=2,
                    score=88.0,
                    confidence=0.9,
                    profile_hash="d" * 64,
                    scored_at=now,
                ),
            ]
        )
        session.commit()

    response = client.post(
        "/api/v1/reports",
        json={
            "report_type": "job_matching",
            "job_id": "job-1",
        },
    )
    assert response.status_code == 201
    report = response.json()

    download = client.get(
        f"/api/v1/reports/{report['id']}/download"
    )
    assert download.status_code == 200
    assert "88.0" in download.text
    assert "75.0" not in download.text

    client.close()
    factory.kw["bind"].dispose()


def test_job_matching_report_requires_job_id(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/reports",
        json={"report_type": "job_matching"},
    )
    assert response.status_code == 400


def test_unsupported_report_type_is_rejected(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/reports",
        json={"report_type": "unknown"},
    )
    assert response.status_code == 422
