
"""Unit tests for the candidate erasure service workflow."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock, patch

import pytest

from app.core.config import Settings
from app.repositories.sql_candidates import SqlCandidateRepository
from app.services.candidate_service import CandidateService

CANDIDATE_ID = "fake-candidate-erasure-test-id"


@pytest.fixture
def repository() -> Mock:
    return Mock(spec=SqlCandidateRepository)


@pytest.fixture
def service(settings: Settings, repository: Mock) -> CandidateService:
    return CandidateService(
        settings,
        cast(SqlCandidateRepository, repository),
    )


def test_erasure_candidate_not_found(
    service: CandidateService,
    repository: Mock,
) -> None:
    repository.get.return_value = None

    result = service.delete_candidate(CANDIDATE_ID)

    assert result is False
    repository.mark_erasure_pending.assert_not_called()
    repository.anonymise.assert_not_called()


@pytest.mark.parametrize("status", ["erasure_pending", "erased"])
def test_erasure_candidate_already_pending_or_erased(
    service: CandidateService,
    repository: Mock,
    status: str,
) -> None:
    repository.get.return_value = SimpleNamespace(status=status)

    result = service.delete_candidate(CANDIDATE_ID)

    assert result is False
    repository.mark_erasure_pending.assert_not_called()
    repository.anonymise.assert_not_called()


def test_erasure_successful_workflow(
    service: CandidateService,
    repository: Mock,
) -> None:
    repository.get.return_value = SimpleNamespace(
        status="extracted",
        sha256="fake-sha256",
        file_ext=".pdf",
    )
    repository.mark_erasure_pending.return_value = True

    with patch.object(service.storage, "delete") as storage_delete:
        result = service.delete_candidate(CANDIDATE_ID)

    assert result is True
    repository.mark_erasure_pending.assert_called_once_with(CANDIDATE_ID)
    storage_delete.assert_called_once_with("fake-sha256", ".pdf")
    repository.anonymise.assert_called_once_with(CANDIDATE_ID)

    audit_actions = [
        audit_call.kwargs["action"]
        for audit_call in repository.audit.call_args_list
    ]
    assert audit_actions == [
        "erasure_requested",
        "erasure_completed",
    ]


def test_erasure_filesystem_error_leaves_candidate_pending(
    service: CandidateService,
    repository: Mock,
) -> None:
    repository.get.return_value = SimpleNamespace(
        status="extracted",
        sha256="fake-sha256",
        file_ext=".pdf",
    )
    repository.mark_erasure_pending.return_value = True

    with patch.object(
        service.storage,
        "delete",
        side_effect=OSError("Simulated storage failure"),
    ):
        with pytest.raises(OSError, match="Simulated storage failure"):
            service.delete_candidate(CANDIDATE_ID)

    repository.mark_erasure_pending.assert_called_once_with(CANDIDATE_ID)
    repository.anonymise.assert_not_called()

    repository.audit.assert_called_once()
    assert repository.audit.call_args.kwargs["action"] == "erasure_requested"
