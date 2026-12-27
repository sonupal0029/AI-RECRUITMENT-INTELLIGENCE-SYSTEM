"""The eight agents. Each reads the shared state, does ONE job, and returns a typed output.

Deterministic code makes every decision that affects a score or a rank. The LLM (optional) is used in exactly
three places and can only add *suggestions* or *wording*: profile suggestions (verified against the resume text),
explanation narratives (guarded), and the report narrative (guarded). With no LLM configured the workflow
produces the same scores, ranks and shortlist.
"""

from __future__ import annotations

import logging
from typing import Any

from app.agents.schemas import (
    CandidateInput,
    ExplanationOutput,
    FairnessCheck,
    FairnessOutput,
    FinalReport,
    IntakeOutput,
    JobReviewOutput,
    MatchOutput,
    ProfileSuggestionsOutput,
    RankingOutput,
    ShortlistEntry,
    SkillSuggestion,
    WorkflowInput,
)
from app.agents.suggestions import SYSTEM, parse_reply, verify
from app.llm.base import LLMClient, LLMError
from app.llm.guard import check_narrative, hiring_verdict, protected_language
from app.matching.engine import HybridMatcher, sanitize_for_matching
from app.matching.jd_analysis import analyze_job_text
from app.nlp.taxonomy import get_taxonomy
from app.ranking.explain import add_narrative
from app.ranking.service import CandidateEntry, build_pool
from app.repositories.sql_candidates import profile_hash
from app.schemas.job import JobStatus
from app.schemas.matching import ComponentStatus, Confidence

logger = logging.getLogger(__name__)
State = dict[str, Any]


class AgentHalt(Exception):  # noqa: N818 - control-flow signal, not an error condition
    """Stop the workflow with a status (used by the intake agent for unusable input)."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- 1. intake
class IntakeAgent:
    name = "intake"

    def run(self, state: State) -> State:
        wi: WorkflowInput = state["input"]
        if wi.job.status is not JobStatus.ACTIVE:
            raise AgentHalt("invalid_input", f"Job is {wi.job.status.value}; only active jobs can be matched")
        if not wi.candidates:
            raise AgentHalt("invalid_input", "No candidates were provided")
        seen: set[str] = set()
        unique: list[CandidateInput] = []
        dups: list[str] = []
        for c in wi.candidates:
            if c.candidate_id in seen:
                dups.append(c.candidate_id)
                continue
            seen.add(c.candidate_id)
            unique.append(c)
        out = IntakeOutput(
            accepted_ids=[c.candidate_id for c in unique],
            duplicate_ids_dropped=dups,
            resumes_without_text=sum(1 for c in unique if not (c.text and c.text.strip())),
        )
        return {
            "candidates": unique,
            "intake": out,
            "fingerprints": {c.candidate_id: profile_hash(c.resume) for c in unique},
            "_counts": {"accepted": len(unique), "duplicates_dropped": len(dups)},
        }


# --------------------------------------------------------------------------- 2. profile suggestions (LLM, optional)
class ProfileSuggestionAgent:
    name = "profile_suggestions"

    def __init__(self, llm: LLMClient | None) -> None:
        self.llm = llm

    def run(self, state: State) -> State:
        wi: WorkflowInput = state["input"]
        if self.llm is None:
            return {
                "profile_suggestions": ProfileSuggestionsOutput(llm_used=False),
                "_skip": "no LLM configured; profiles were not examined",
            }
        out = ProfileSuggestionsOutput(llm_used=True)
        # Only candidates whose profile looks thin are worth a call (the deterministic parser found no skills).
        todo = [c for c in state["candidates"] if c.text and not c.resume.skills][: wi.enrichment_limit]
        for c in todo:
            out.candidates_examined += 1
            shown = sanitize_for_matching(
                c.text or "", name=c.resume.contact.name, phone_raw=c.resume.contact.phone_raw
            )
            try:
                raw = self.llm.complete(SYSTEM, f"Resume text:\n{shown[:6000]}", max_tokens=400)
            except LLMError:
                out.llm_errors += 1
                continue
            reply = parse_reply(raw)
            if reply is None:
                out.dropped_ungrounded += 1
                continue
            kept, dropped = verify(reply, shown_text=shown, already_known={s.name for s in c.resume.skills})
            out.dropped_ungrounded += dropped
            out.suggestions += [SkillSuggestion(candidate_id=c.candidate_id, skill=s, evidence=q) for s, q in kept]
        return {"profile_suggestions": out}


# --------------------------------------------------------------------------- 3. job review
class JobReviewAgent:
    name = "job_review"

    def run(self, state: State) -> State:
        job = state["input"].job
        sug = analyze_job_text(job.description)
        listed = set(job.mandatory_skills) | set(job.preferred_skills)
        mentioned = [*sug.mandatory_skills, *sug.preferred_skills, *sug.unclassified_skills]
        extra = sorted({s for s in mentioned if s not in listed})
        conflicts: list[str] = []
        if sug.min_experience_years is not None and job.min_experience_years is not None:
            if sug.min_experience_years != job.min_experience_years:
                conflicts.append(
                    f"Description says {sug.min_experience_years:g}+ years; "
                    f"the job requires {job.min_experience_years:g}"
                )
        if sug.min_education and job.min_education and sug.min_education != job.min_education:
            conflicts.append(
                f"Description suggests {sug.min_education.value} but the job requires {job.min_education.value}"
            )
        clash = sorted(set(sug.mandatory_skills) & set(job.preferred_skills))
        conflicts += [f"'{s}' is preferred in the job but reads as required in the description" for s in clash]
        # Advice only: the job is NOT modified, scoring uses the job exactly as the recruiter saved it.
        return {
            "job_review": JobReviewOutput(suggestions=sug, skills_in_description_not_in_job=extra, conflicts=conflicts)
        }


# --------------------------------------------------------------------------- 4. matching
class MatchingAgent:
    name = "matching"

    def __init__(self, matcher: HybridMatcher) -> None:
        self.matcher = matcher

    def run(self, state: State) -> State:
        job = state["input"].job
        cands: list[CandidateInput] = state["candidates"]
        results = self.matcher.score_many(job, [(c.candidate_id, c.resume, c.text) for c in cands])
        out = MatchOutput(
            results=results,
            scored=sum(1 for r in results if r.total_score is not None),
            unscorable_ids=[c.candidate_id for c, r in zip(cands, results, strict=True) if r.total_score is None],
            embedder=results[0].embedder if results else None,
            engine_version=results[0].engine_version if results else None,
        )
        return {"matching": out}


# --------------------------------------------------------------------------- 5. ranking
class RankingAgent:
    name = "ranking"

    def run(self, state: State) -> State:
        job = state["input"].job
        by_id = {c.candidate_id: c for c in state["candidates"]}
        entries = [
            CandidateEntry(r.candidate_id or "", by_id[r.candidate_id or ""].resume, r)
            for r in state["matching"].results
        ]
        pool = build_pool(job, entries)
        pool.sort(key=lambda c: (c.rank is None, c.rank or 0, c.candidate_id))
        return {"ranking": RankingOutput(pool=pool)}


# --------------------------------------------------------------------------- 6. explanations
class ExplanationAgent:
    name = "explanations"

    def __init__(self, llm: LLMClient | None) -> None:
        self.llm = llm

    def run(self, state: State) -> State:
        wi: WorkflowInput = state["input"]
        pool = state["ranking"].pool
        out = ExplanationOutput(llm_used=self.llm is not None)
        if self.llm is None:
            return {"explanations": out, "_skip": "no LLM configured; template explanations only"}
        for i, c in enumerate(pool):
            if i >= wi.narrative_limit or c.total_score is None:
                continue
            exp = add_narrative(c.explanation, self.llm)
            pool[i] = c.model_copy(update={"explanation": exp})
            out.narratives_used += exp.llm_status == "used"
            out.narratives_unavailable += exp.llm_status == "unavailable"
            out.narratives_rejected_by_guard += exp.llm_status == "rejected_by_guard"
        return {"explanations": out, "ranking": state["ranking"].model_copy(update={"pool": pool})}


# --------------------------------------------------------------------------- 7. fairness / validation gate
class FairnessAuditAgent:
    """Independent re-check of the run. A failed check blocks the report (fail closed)."""

    name = "fairness_audit"

    def run(self, state: State) -> State:
        pool = state["ranking"].pool
        results = state["matching"].results
        accepted = state["intake"].accepted_ids
        checks: list[FairnessCheck] = []

        def add(name: str, ok: bool, detail_ok: str, detail_bad: str) -> None:
            checks.append(FairnessCheck(name=name, passed=ok, detail=detail_ok if ok else detail_bad))

        ids = [c.candidate_id for c in pool]
        add("no_candidate_dropped", sorted(ids) == sorted(accepted),
            f"all {len(accepted)} candidates present in the ranking", "ranking and intake lists differ")  # fmt: skip

        bad_unscored = [
            c.candidate_id for c in pool if c.total_score is None and (c.rank is not None or not c.needs_review)
        ]
        bad_scored = [
            c.candidate_id
            for c in pool
            if c.total_score is not None and (c.rank is None or not 0 <= c.total_score <= 100)
        ]
        add("unscored_means_needs_review", not bad_unscored and not bad_scored,
            "unscorable candidates have no rank and are flagged for review; scored ones have a valid rank",
            f"inconsistent rank/score for {len(bad_unscored) + len(bad_scored)} candidate(s)")  # fmt: skip

        unknown_scored = [
            r.candidate_id
            for r in results
            for comp in r.components
            if comp.status is not ComponentStatus.SCORED and (comp.score is not None or comp.points)
        ]
        add(
            "unknown_not_scored_as_zero",
            not unknown_scored,
            "unknown/not-applicable components contribute no points",
            f"{len(unknown_scored)} component(s) scored without data",
        )

        scored = [c for c in pool if c.total_score is not None]
        monotonic = all(
            (a.total_score or 0) <= (b.total_score or 0) or (a.rank or 0) <= (b.rank or 0)
            for a in scored
            for b in scored
            if (a.total_score or 0) >= (b.total_score or 0)
        )
        add("rank_follows_score", monotonic, "a higher score never ranks lower", "rank order contradicts scores")

        texts = [
            t
            for c in pool
            for t in (*c.explanation.facts(), c.explanation.caution or "", c.explanation.narrative or "")
        ]
        prot = next((r for t in texts if (r := protected_language(t))), None)
        # The fixed caution line is a disclaimer ("... has not been ranked or rejected") and would trip a keyword
        # check; verdict language is checked in the generated facts and in any LLM narrative.
        verdict_texts = [t for c in pool for t in (*c.explanation.facts(), c.explanation.narrative or "")]
        verdict = next((r for t in verdict_texts if (r := hiring_verdict(t))), None)
        add(
            "no_protected_language",
            prot is None,
            "no personal-characteristic language in explanations",
            f"explanation {prot}",
        )
        add(
            "no_hiring_verdict_language",
            verdict is None,
            "explanations contain no hiring verdicts",
            f"explanation {verdict}",
        )

        changed = [
            c.candidate_id
            for c in state["candidates"]
            if profile_hash(c.resume) != state["fingerprints"][c.candidate_id]
        ]
        add("llm_suggestions_not_applied", not changed,
            "parsed profiles are identical to the intake snapshot (suggestions were not merged)",
            f"{len(changed)} profile(s) changed during the run")  # fmt: skip

        return {"fairness": FairnessOutput(checks=checks)}


# --------------------------------------------------------------------------- 8. report
class ReportAgent:
    name = "report"

    def __init__(self, llm: LLMClient | None) -> None:
        self.llm = llm

    def run(self, state: State) -> State:
        wi: WorkflowInput = state["input"]
        pool = state["ranking"].pool
        m = state["matching"]
        scored = [c for c in pool if c.total_score is not None]
        review = [c.candidate_id for c in pool if c.needs_review]
        entries = [
            ShortlistEntry(
                rank=c.rank or 0, candidate_id=c.candidate_id, name=c.name, total_score=c.total_score or 0.0,
                confidence=c.confidence.value, summary=c.explanation.summary,
            )
            for c in scored[: wi.shortlist_size]
        ]  # fmt: skip
        caveats = [
            "Scores reflect only what the resume states; missing information is shown as unknown, not as a weakness.",
            f"Scored with embedder '{m.embedder}' (engine {m.engine_version}).",
        ]
        if m.unscorable_ids:
            caveats.append(f"{len(m.unscorable_ids)} resume(s) had too little data to score and need manual review.")
        low = sum(1 for c in scored if c.confidence is Confidence.LOW)
        if low:
            caveats.append(
                f"{low} scored candidate(s) have low confidence (little data); "
                "read their details before relying on the rank."
            )
        if len(scored) > wi.shortlist_size:
            caveats.append(
                f"Only the top {wi.shortlist_size} of {len(scored)} scored candidates are listed; "
                "the full ranking is available."
            )
        jr = state.get("job_review")
        if jr and jr.conflicts:
            caveats.append(
                f"The job description and the job settings disagree in {len(jr.conflicts)} place(s); review the job."
            )
        report = FinalReport(
            status="complete", job_id=wi.job.id, job_version=wi.job.version, total_candidates=len(pool),
            scored=len(scored), unscored=len(pool) - len(scored), suggested_for_review=entries,
            needs_manual_review=review, caveats=caveats,
        )  # fmt: skip
        report.narrative = self._narrative(report)
        return {"report": report}

    def _narrative(self, r: FinalReport) -> str | None:
        if self.llm is None:
            return None
        facts = (
            f"{r.total_candidates} candidates were evaluated for the job; {r.scored} could be scored and "
            f"{r.unscored} need manual review. The highest scores range from "
            f"{r.suggested_for_review[0].total_score:g} downwards." if r.suggested_for_review else
            f"{r.total_candidates} candidates were evaluated; none could be scored."
        )  # fmt: skip
        try:
            text = self.llm.complete(
                "Rewrite the facts as two plain sentences for a recruiter. Add nothing.", facts, max_tokens=150
            ).strip()
        except LLMError:
            return None
        return text if check_narrative(text, allowed_text=facts) is None else None


class BlockedReportAgent:
    """Terminal node when the validation gate fails: no ranking is released."""

    name = "blocked"

    def run(self, state: State) -> State:
        wi: WorkflowInput = state["input"]
        failures = state["fairness"].failures()
        report = FinalReport(
            status="blocked", job_id=wi.job.id, job_version=wi.job.version, total_candidates=len(wi.candidates),
            scored=0, unscored=0,
            caveats=[f"Validation check failed: {f.name} ({f.detail}). Results were withheld." for f in failures],
        )  # fmt: skip
        return {"report": report}


_ = get_taxonomy  # taxonomy is loaded lazily by the agents that need it
