"""Candidate explanations.

``build_explanation`` is deterministic: every sentence comes from the MatchResult, so the text can be traced
to the numbers shown next to it. ``add_narrative`` optionally asks an LLM to rewrite those facts more
fluently; the rewrite is accepted only if it passes ``llm.guard`` (no new numbers, no hiring verdicts, no
gendered pronouns). Otherwise the template text stays and ``llm_status`` says why.
"""

from __future__ import annotations

import logging

from app.llm.base import LLMClient, LLMError
from app.llm.guard import check_narrative
from app.schemas.job import Job
from app.schemas.matching import ComponentStatus, Confidence, MatchResult
from app.schemas.ranking import Explanation

logger = logging.getLogger(__name__)

HIGH_SEMANTIC = 0.7
LOW_SEMANTIC = 0.3

_SYSTEM = (
    "You write short, neutral summaries for recruiters. Use ONLY the facts provided. Do not add any number, "
    "skill or claim that is not in the facts. Do not recommend hiring or rejecting. Do not infer personal "
    "characteristics. Refer to 'the candidate'. Write 2-3 plain sentences."
)


def _join(items: list[str]) -> str:
    return ", ".join(items)


def build_explanation(job: Job, result: MatchResult) -> Explanation:
    if result.total_score is None:
        return Explanation(
            summary="No score could be computed because the resume lacks usable information.",
            unknowns=[f"{c.name}: {c.explanation}" for c in result.components if c.status is ComponentStatus.UNKNOWN],
            caution="Please review this resume manually; the candidate has not been ranked or rejected.",
        )

    pct = round(result.completeness * 100)
    summary = (
        f"Scored {result.total_score:.0f}/100 with {result.confidence.value} confidence "
        f"(based on {pct}% of the job's criteria)."
    )

    strengths: list[str] = []
    gaps: list[str] = []
    unknowns: list[str] = []

    n_m = len(job.mandatory_skills)
    if n_m:
        got = len(result.matched_mandatory_skills)
        if got == n_m:
            strengths.append(f"Has all {n_m} mandatory skills ({_join(result.matched_mandatory_skills)}).")
        else:
            if got:
                strengths.append(f"Has {got} of {n_m} mandatory skills ({_join(result.matched_mandatory_skills)}).")
            gaps.append(f"Mandatory skills not found on the resume: {_join(result.missing_mandatory_skills)}.")
    if result.matched_preferred_skills:
        strengths.append(f"Also has preferred skills: {_join(result.matched_preferred_skills)}.")

    for name in ("experience", "education", "certifications"):
        c = result.component(name)
        if c.status is ComponentStatus.SCORED and c.score is not None:
            (strengths if c.score >= 1.0 else gaps).append(c.explanation)
        elif c.status is ComponentStatus.UNKNOWN:
            unknowns.append(f"{name.capitalize()} unknown: {c.explanation}")

    sem = result.component("semantic")
    if sem.status is ComponentStatus.SCORED and sem.score is not None:
        if sem.score >= HIGH_SEMANTIC:
            strengths.append("The resume's content is closely related to the job description.")
        elif sem.score <= LOW_SEMANTIC:
            gaps.append("The resume's content overlaps little with the job description.")
    elif sem.status is ComponentStatus.UNKNOWN:
        unknowns.append(f"Content similarity unknown: {sem.explanation}")

    title = result.component("title")
    if title.status is ComponentStatus.SCORED:
        (strengths if (title.score or 0) >= HIGH_SEMANTIC else gaps).append(title.explanation)
    skills = result.component("skills")
    if skills.status is ComponentStatus.UNKNOWN:
        unknowns.append(f"Skills unknown: {skills.explanation}")

    caution = None
    if result.confidence is Confidence.LOW:
        caution = "Low confidence: much of the requested information is missing, so a human should read this resume."
    elif unknowns:
        caution = (
            "Some criteria could not be assessed; they were left out of the score "
            "rather than counted against the candidate."
        )
    return Explanation(summary=summary, strengths=strengths, gaps=gaps, unknowns=unknowns, caution=caution)


def add_narrative(explanation: Explanation, client: LLMClient | None) -> Explanation:
    """Return a copy with an optional guarded LLM narrative. Never raises."""
    if client is None:
        return explanation
    facts = "\n".join(f"- {f}" for f in explanation.facts())
    try:
        text = client.complete(_SYSTEM, f"Facts:\n{facts}\n\nSummary:", max_tokens=220).strip()
    except LLMError as exc:
        logger.warning("LLM explanation unavailable: %s", exc.message)
        return explanation.model_copy(update={"llm_status": "unavailable"})
    problem = check_narrative(text, allowed_text="\n".join(explanation.facts()))
    if problem:
        logger.warning("LLM narrative rejected by guard: %s", problem)
        return explanation.model_copy(update={"llm_status": "rejected_by_guard"})
    return explanation.model_copy(update={"narrative": text, "narrative_source": "llm", "llm_status": "used"})
