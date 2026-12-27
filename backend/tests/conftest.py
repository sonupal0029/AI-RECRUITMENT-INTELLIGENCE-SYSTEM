import os
from collections.abc import Generator

# Must be set before app modules import settings.
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("LLM_PROVIDER", "none")

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from sqlalchemy.orm import Session, sessionmaker
from app.main import create_app


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Generator[None, None, None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, environment="test")


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), raise_server_exceptions=False)


@pytest.fixture
def scope() -> Generator[sessionmaker[Session], None, None]:
    """Session factory restricted to the isolated recruitment_test database."""
    import os

    import pytest
    from sqlalchemy import delete
    from sqlalchemy.engine import make_url

    from app.db.models import (
        Base,
        CandidateRecord,
        JobRecord,
        JobVersionRecord,
        MatchRecord,
    )
    from app.db.session import build_session_factory

    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run SQL analytics contract tests")

    parsed_url = make_url(database_url)
    if parsed_url.database != "recruitment_test":
        pytest.fail(
            "Safety check failed: TEST_DATABASE_URL must target "
            "'recruitment_test', not another database."
        )

    engine, session_factory = build_session_factory(database_url)
    Base.metadata.create_all(bind=engine)

    def cleanup_test_data() -> None:
        with session_factory() as session:
            session.execute(delete(MatchRecord))
            session.execute(delete(CandidateRecord))
            session.execute(
                delete(JobVersionRecord).where(JobVersionRecord.job_id == "job-1")
            )
            session.execute(delete(JobRecord).where(JobRecord.id == "job-1"))
            session.commit()

    cleanup_test_data()
    yield session_factory
    cleanup_test_data()
    engine.dispose()
