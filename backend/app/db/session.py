from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


def build_session_factory(
    database_url: str,
) -> tuple[Engine, sessionmaker[Session]]:
    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        future=True,
    )
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    return engine, factory


@lru_cache(maxsize=4)
def _cached_session_factory(
    database_url: str,
) -> sessionmaker[Session]:
    _, factory = build_session_factory(database_url)
    return factory


def get_session_factory(settings: Settings) -> sessionmaker[Session]:
    return _cached_session_factory(settings.database_url)


@contextmanager
def session_scope(
    factory: sessionmaker[Session],
) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
