"""DB -> analytics rows on SQLite and real PostgreSQL."""

from typing import cast

from sqlalchemy.orm import Session, sessionmaker

from app.analytics.loaders import candidate_rows, job_rows
from app.analytics.service import AnalyticsService
from app.core.config import Settings
from app.matching.embeddings import LexicalEmbedder
from app.matching.engine import HybridMatcher
from app.repositories.sql_candidates import (
    SqlCandidateRepository,
    SqlMatchRepository,
    profile_hash,
)
from app.repositories.sql_job_repository import SqlJobRepository
from tests.fixtures.matching import make_job, make_resume


def test_loaders_exclude_erased_failed_and_unscored_for_this_job(
    scope: object,
) -> None:
    session_factory = cast(sessionmaker[Session], scope)
    cands = SqlCandidateRepository(session_factory)
    matches = SqlMatchRepository(session_factory)
    jobs = SqlJobRepository(session_factory)

    job = make_job()
    jobs.add(job)
    matcher = HybridMatcher(LexicalEmbedder())

    ids: dict[str, str] = {}

    for key, resume in {
        "full": make_resume(),
        "thin": make_resume(skills=(), months=None, edu=None, certs=(), titles=()),
        "erased": make_resume(),
        "failed": make_resume(),
        "unscored": make_resume(),
    }.items():
        c, _ = cands.add_if_new(
            sha256=f"{len(ids):08d}" * 8,
            file_ext="pdf",
            filename=None,
            retention_days=30,
        )
        ids[key] = c.id

        cands.set_profile(
            c.id,
            resume,
            status="failed" if key == "failed" else "extracted",
            mongo_profile_id=None,
        )

        if key not in ("failed", "unscored"):
            res = matcher.score(job, resume, candidate_id=c.id)
            matches.save(c.id, res, profile_hash_=profile_hash(resume))

    matches.erase_candidate(ids["erased"])
    cands.anonymise(ids["erased"])

    pop = candidate_rows(cands)
    assert {r.candidate_id for r in pop} == {
        ids["full"],
        ids["thin"],
        ids["unscored"],
    }

    pool = job_rows(job, cands, matches)
    assert {r.candidate_id for r in pool} == {ids["full"], ids["thin"]}

    by = {r.candidate_id: r for r in pool}
    assert by[ids["full"]].score is not None
    assert by[ids["thin"]].score is None  # unscorable stays None

    report = AnalyticsService(
        Settings(_env_file=None, environment="test")
    ).job(job, pool, mode="pandas")

    assert (report.pool_size, report.scored, report.unscored) == (2, 1, 1)


def test_other_job_version_is_not_mixed_in(scope: object) -> None:
    session_factory = cast(sessionmaker[Session], scope)
    cands = SqlCandidateRepository(session_factory)
    matches = SqlMatchRepository(session_factory)
    jobs = SqlJobRepository(session_factory)

    job = make_job()
    jobs.add(job)

    c, _ = cands.add_if_new(
        sha256="a" * 64,
        file_ext="pdf",
        filename=None,
        retention_days=30,
    )

    resume = make_resume()
    cands.set_profile(
        c.id,
        resume,
        status="extracted",
        mongo_profile_id=None,
    )

    matches.save(
        c.id,
        HybridMatcher(LexicalEmbedder()).score(job, resume, candidate_id=c.id),
        profile_hash_="h",
    )

    newer = job.model_copy(update={"version": 2})

    assert len(job_rows(job, cands, matches)) == 1
    assert job_rows(newer, cands, matches) == []
