"""FastAPI application factory."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.models import Base
from app.db.session import build_session_factory
from app.repositories.job_repository import InMemoryJobRepository
from app.repositories.sql_job_repository import SQLAlchemyJobRepository
from app.services.job_service import JobService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
    )

    # Initialize job persistence.
    # Tests use isolated in-memory storage to avoid requiring PostgreSQL.
    if settings.environment.value == "test":
        app.state.job_service = JobService(InMemoryJobRepository())
        logger.info("Job repository initialized with in-memory test persistence")

    elif settings.database_url:
        engine, session_factory = build_session_factory(settings.database_url)
        Base.metadata.create_all(bind=engine)
        app.state.db_engine = engine
        app.state.db_session_factory = session_factory
        app.state.job_service = JobService(
            SQLAlchemyJobRepository(session_factory)
        )
        logger.info("Job repository initialized with SQLAlchemy persistence")

    else:
        app.state.job_service = JobService(InMemoryJobRepository())
        logger.info("Job repository initialized with in-memory persistence")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    logger.info(
        "Started %s v%s (%s)",
        settings.app_name,
        settings.app_version,
        settings.environment.value,
    )
    return app


app = create_app()
