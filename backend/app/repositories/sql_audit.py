"""SQL repository for authentication and administrative audit records."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.auth_models import AuthAuditRecord

ScopeFactory = Callable[[], AbstractContextManager[Session]]


class SqlAuditRepository:
    """Store audit identifiers and metadata, never secrets or resume text."""

    def __init__(self, scope: ScopeFactory) -> None:
        self._scope = scope

    def record(
        self,
        action: str,
        entity_type: str,
        entity_id: str | None,
        *,
        actor_id: str | None = None,
        ip: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._scope() as session:
            session.add(
                AuthAuditRecord(
                    actor_id=actor_id,
                    action=action,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    ip_address=ip,
                    details=details or {},
                )
            )

    def list(
        self,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._scope() as session:
            query = select(AuthAuditRecord)

            if entity_type:
                query = query.where(AuthAuditRecord.entity_type == entity_type)

            if entity_id:
                query = query.where(AuthAuditRecord.entity_id == entity_id)

            rows = session.scalars(
                query.order_by(
                    AuthAuditRecord.created_at.desc(),
                    AuthAuditRecord.id,
                ).limit(limit)
            )

            return [
                {
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "actor_id": row.actor_id,
                    "details": row.details,
                    "created_at": row.created_at,
                }
                for row in rows
            ]
