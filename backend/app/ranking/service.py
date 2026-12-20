"""Per-job ranking, filtering, sorting, searching and pagination.

Everything here is a *view* over scored candidates. Nobody is removed from the pool: ``hidden_by_filters``
is reported so a recruiter always knows how many candidates a filter is hiding, and unscorable resumes are
listed as "needs review" instead of being dropped or ranked last by a fake score of 0.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.llm.base import LLMClient
from app.nlp.taxonomy import get_taxonomy
from app.ranking.explain import add_narrative, build_explanation
from app.schemas.job import Job
from app.schemas.matching import Confidence, MatchResult
from app.schemas.parsed_resume import EDUCATION_RANK, ParsedResume
from app.schemas.ranking import (
    RankedCandidate,
    RankingFilters,
    RankingPage,
    RankingRequest,
    SortField,
    SortOrder,
)

NARRATIVE_LIMIT = 10  # at most this many LLM calls per page


@dataclass(frozen=True)
class CandidateEntry:
    candidate_id: str
    resume: ParsedResume
    result: MatchResult


def _mandatory_coverage(job: Job, r: MatchResult) -> float | None:
    n = len(job.mandatory_skills)
    return len(r.matched_mandatory_skills) / n if n else None


def build_pool(job: Job, entries: list[CandidateEntry]) -> list[RankedCandidate]:
    """Rank every candidate of the job. Ties share a rank (1, 2, 2, 4). Unscored candidates get rank=None."""
    for e in entries:
        if e.result.job_id != job.id or e.result.job_version != job.version:
            raise ValueError(
                f"Match result for {e.candidate_id} was computed for job {e.result.job_id} v{e.result.job_version}, "
                f"not {job.id} v{job.version}; re-score before ranking."
            )
    scores = [e.result.total_score for e in entries if e.result.total_score is not None]
    pool: list[RankedCandidate] = []
    for e in entries:
        r, res = e.result, e.resume
        rank = None if r.total_score is None else 1 + sum(1 for s in scores if s > r.total_score)
        pool.append(
            RankedCandidate(
                rank=rank,
                candidate_id=e.candidate_id,
                name=res.contact.name,
                email=res.contact.email,
                total_score=r.total_score,
                completeness=r.completeness,
                confidence=r.confidence,
                needs_review=r.total_score is None or r.confidence is Confidence.LOW,
                matched_mandatory_skills=r.matched_mandatory_skills,
                missing_mandatory_skills=r.missing_mandatory_skills,
                matched_preferred_skills=r.matched_preferred_skills,
                missing_preferred_skills=r.missing_preferred_skills,
                experience_years=res.total_experience_years,
                highest_education=res.highest_education,
                unknown_components=r.unknown_components,
                components=r.components,
                explanation=build_explanation(job, r),
            )
        )
    return pool


def _canon(skills: list[str]) -> set[str]:
    tax = get_taxonomy()
    return {tax.canonical(s) or s.strip().lower() for s in skills if s.strip()}


def _passes(c: RankedCandidate, e: CandidateEntry, f: RankingFilters) -> bool:
    res = e.resume
    unscored = c.total_score is None
    if unscored:
        if not f.include_unscored and (f.min_score is not None or f.max_score is not None or f.confidence):
            return False
    else:
        assert c.total_score is not None
        if f.min_score is not None and c.total_score < f.min_score:
            return False
        if f.max_score is not None and c.total_score > f.max_score:
            return False
    if f.confidence and c.confidence not in f.confidence and not (unscored and f.include_unscored):
        return False

    have = res.skill_names()
    if f.skills_all and not _canon(f.skills_all) <= have:
        return False
    if f.skills_any and not (_canon(f.skills_any) & have):
        return False
    if f.min_experience_years is not None:
        if c.experience_years is None:
            if not f.include_unknown_values:
                return False
        elif c.experience_years < f.min_experience_years:
            return False
    if f.min_education is not None:
        if c.highest_education is None:
            if not f.include_unknown_values:
                return False
        elif EDUCATION_RANK[c.highest_education] < EDUCATION_RANK[f.min_education]:
            return False
    if f.has_all_mandatory is not None:
        full = not c.missing_mandatory_skills
        if full != f.has_all_mandatory:
            return False
    if f.text:
        t = f.text.strip().lower()
        hay = [c.name or "", c.email or "", *have, *[j.title or "" for j in res.employment]]
        if not any(t in h.lower() for h in hay):
            return False
    return True


def _sort_key(
    field: SortField, job: Job, entries: dict[str, CandidateEntry]
) -> Callable[[RankedCandidate], float | str | None]:
    def key(c: RankedCandidate) -> float | str | None:
        if field is SortField.SCORE:
            return c.total_score
        if field is SortField.NAME:
            return (c.name or "").lower() or None
        if field is SortField.EXPERIENCE:
            return c.experience_years
        if field is SortField.COMPLETENESS:
            return c.completeness
        return _mandatory_coverage(job, entries[c.candidate_id].result)

    return key


def rank_candidates(
    job: Job,
    entries: list[CandidateEntry],
    request: RankingRequest | None = None,
    *,
    llm: LLMClient | None = None,
    narrative_limit: int = NARRATIVE_LIMIT,
) -> RankingPage:
    request = request or RankingRequest()
    pool = build_pool(job, entries)
    by_id = {e.candidate_id: e for e in entries}
    visible = [c for c in pool if _passes(c, by_id[c.candidate_id], request.filters)]

    key = _sort_key(request.sort_by, job, by_id)
    known = [c for c in visible if key(c) is not None]
    unknown = [c for c in visible if key(c) is None]  # always last, whatever the direction
    # Deterministic tie-break: stored candidate_id, then rank-relevant fields.
    known.sort(key=lambda c: c.candidate_id)
    known.sort(key=key, reverse=request.order is SortOrder.DESC)  # type: ignore[arg-type]
    unknown.sort(key=lambda c: c.candidate_id)
    ordered = known + unknown

    page_items = ordered[request.offset : request.offset + request.limit]
    page_items = [
        c.model_copy(update={"explanation": add_narrative(c.explanation, llm)}) if i < narrative_limit else c
        for i, c in enumerate(page_items)
    ]

    scored = sum(1 for c in pool if c.total_score is not None)
    notes = ["Rankings are decision support. No candidate has been rejected; a recruiter makes every decision."]
    if scored < len(pool):
        notes.append(f"{len(pool) - scored} candidate(s) could not be scored and need manual review.")
    if len(visible) < len(pool):
        notes.append(f"Filters are hiding {len(pool) - len(visible)} candidate(s); they remain in the candidate pool.")
    sample = entries[0].result if entries else None
    return RankingPage(
        job_id=job.id,
        job_version=job.version,
        total_candidates=len(pool),
        scored_candidates=scored,
        unscored_candidates=len(pool) - scored,
        matching_filters=len(visible),
        hidden_by_filters=len(pool) - len(visible),
        offset=request.offset,
        limit=request.limit,
        items=page_items,
        embedder=sample.embedder if sample else None,
        engine_version=sample.engine_version if sample else None,
        notes=notes,
    )
