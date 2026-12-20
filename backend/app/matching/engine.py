"""Hybrid, explainable candidate-job matching engine.

Components (weights come from the job and total 100):
    skills          exact match of mandatory (75%) and preferred (25%) skills, with resume evidence
    semantic        embedding similarity between the job text and the candidate's profile text
    experience      years of dated experience vs the job's minimum (no penalty for exceeding it)
    education       highest level vs the job's minimum level (institution prestige is never used)
    certifications  coverage of the job's preferred certifications (bonus only: zero matches is not scored)
    title           similarity between the job title and the candidate's past titles

Rules:
* Unknown is not negative: a component with no resume data is excluded and the remaining weights are
  re-normalised to 100. ``completeness``/``confidence`` tell the recruiter how much data the score rests on.
* Protected characteristics are never inputs. Candidate text for embeddings is built from structured fields
  (or from raw text after stripping name, contact details and demographic lines), and institution names
  are left out.
* The engine only scores. It never rejects, filters or decides.
"""

from __future__ import annotations

import logging
import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app.matching.embeddings import Embedder, Vectors, calibrate
from app.nlp.taxonomy import get_taxonomy
from app.schemas.job import Job
from app.schemas.matching import ComponentResult, ComponentStatus, Confidence, MatchResult
from app.schemas.parsed_resume import EDUCATION_RANK, ParsedResume

logger = logging.getLogger(__name__)

ENGINE_VERSION = "1.0.0"
COMPONENT_ORDER = ("skills", "semantic", "experience", "education", "certifications", "title")
MANDATORY_SHARE = 0.75  # within the skills component
MIN_TEXT_CHARS = 40
CHUNK_WORDS, MAX_CHUNKS, TOP_K_CHUNKS = 180, 6, 3

_DEMOGRAPHIC_LINE = re.compile(
    r"\b(?:date of birth|d\.?o\.?b\.?|born on|gender|sex|marital status|married|unmarried|single|nationality|"
    r"religion|caste|father'?s? name|mother'?s? name|passport|age\s*[:\-]|photo|aadhaar|ssn)\b",
    re.I,
)
_URL_OR_EMAIL = re.compile(r"\S+@\S+|(?:https?://|www\.)\S+|\b(?:linkedin|github)\.com/\S+", re.I)


def sanitize_for_matching(text: str, *, name: str | None = None, phone_raw: str | None = None) -> str:
    """Remove information that must not influence matching: the candidate's name, contact details and
    lines stating demographic attributes."""
    kept: list[str] = []
    for line in text.split("\n"):
        if _DEMOGRAPHIC_LINE.search(line):
            continue
        kept.append(line)
    out = "\n".join(kept)
    out = _URL_OR_EMAIL.sub(" ", out)
    if phone_raw:
        out = out.replace(phone_raw, " ")
    out = re.sub(r"\+?\d[\d\s().-]{8,}\d", " ", out)  # any other phone-like number
    if name:
        for part in {name, *[p for p in name.split() if len(p) > 2]}:
            out = re.sub(re.escape(part), " ", out, flags=re.I)
    return re.sub(r"[ \t]+", " ", out).strip()


def job_text(job: Job) -> str:
    parts = [job.title, job.description]
    if job.mandatory_skills:
        parts.append("Required skills: " + ", ".join(job.mandatory_skills))
    if job.preferred_skills:
        parts.append("Preferred skills: " + ", ".join(job.preferred_skills))
    return "\n".join(p for p in parts if p).strip()


def profile_text(resume: ParsedResume) -> str:
    """Candidate text built only from structured, non-identifying fields."""
    parts: list[str] = []
    if resume.summary:
        parts.append(resume.summary)
    if resume.skills:
        parts.append("Skills: " + ", ".join(s.name for s in resume.skills))
    titles = [j.title for j in resume.employment if j.title]
    if titles:
        parts.append("Roles: " + ", ".join(titles))
    for p in resume.projects:
        parts.append(f"Project {p.name}. {p.description or ''}".strip())
    if resume.certifications:
        parts.append("Certifications: " + ", ".join(c.name for c in resume.certifications))
    fields = [f"{e.degree or ''} {e.field or ''}".strip() for e in resume.education]
    if any(fields):
        parts.append("Education: " + ", ".join(f for f in fields if f))
    return "\n".join(parts).strip()


def _chunks(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    return [" ".join(words[i : i + CHUNK_WORDS]) for i in range(0, len(words), CHUNK_WORDS)][:MAX_CHUNKS]


def _norm_cert(s: str) -> set[str]:
    stop = {"certified", "certification", "certificate", "professional", "the", "of", "and", "a", "associate", "in"}
    return {t for t in re.findall(r"[a-z0-9+#]+", s.lower()) if t not in stop}


def _cert_matches(required: str, have: str) -> bool:
    r, h = _norm_cert(required), _norm_cert(have)
    if not r or not h:
        return required.lower() in have.lower() or have.lower() in required.lower()
    return r <= h or h <= r or len(r & h) / len(r | h) >= 0.6


@dataclass
class _Draft:
    name: str
    status: ComponentStatus
    explanation: str
    score: float | None = None
    evidence: list[str] | None = None


class HybridMatcher:
    def __init__(self, embedder: Embedder, *, job_cache_size: int = 256) -> None:
        self.embedder = embedder
        self._job_vecs: OrderedDict[tuple[str, int, str], Vectors] = OrderedDict()
        self._cache_size = job_cache_size

    # ------------------------------------------------------------------ public API
    def score(
        self, job: Job, resume: ParsedResume, *, candidate_id: str | None = None, resume_text: str | None = None
    ) -> MatchResult:
        return self.score_many(job, [(candidate_id, resume, resume_text)])[0]

    def score_many(
        self, job: Job, candidates: Sequence[tuple[str | None, ParsedResume, str | None]]
    ) -> list[MatchResult]:
        """Score many candidates for one job. Embeddings are computed in batches, the job once."""
        cand_texts = [self._candidate_text(r, t) for _, r, t in candidates]
        sem = self._semantic_scores(job, cand_texts)
        title_scores = self._title_scores(job, [r for _, r, _ in candidates])
        return [
            self._assemble(job, cid, resume, cand_texts[i], sem[i], title_scores[i])
            for i, (cid, resume, _) in enumerate(candidates)
        ]

    # ------------------------------------------------------------------ embedding helpers
    @staticmethod
    def _candidate_text(resume: ParsedResume, raw: str | None) -> str:
        if raw and raw.strip():
            return sanitize_for_matching(raw, name=resume.contact.name, phone_raw=resume.contact.phone_raw)
        return profile_text(resume)

    def _job_vector(self, job: Job) -> Vectors:
        key = (job.id, job.version, self.embedder.name)
        if key in self._job_vecs:
            self._job_vecs.move_to_end(key)
            return self._job_vecs[key]
        vec: Vectors = self.embedder.embed([job_text(job)])[0]
        self._job_vecs[key] = vec
        if len(self._job_vecs) > self._cache_size:
            self._job_vecs.popitem(last=False)
        return vec

    def _semantic_scores(self, job: Job, texts: list[str]) -> list[tuple[float, float] | None]:
        """(raw cosine, calibrated 0..1) per candidate, or None when there is not enough text."""
        if len(job_text(job)) < MIN_TEXT_CHARS:
            return [None] * len(texts)
        chunk_lists = [_chunks(t) if len(t) >= MIN_TEXT_CHARS else [] for t in texts]
        flat = [c for chunks in chunk_lists for c in chunks]
        if not flat:
            return [None] * len(texts)
        jv = self._job_vector(job)
        sims_flat = self.embedder.embed(flat) @ jv
        out: list[tuple[float, float] | None] = []
        pos = 0
        for chunks in chunk_lists:
            if not chunks:
                out.append(None)
                continue
            sims = sorted(sims_flat[pos : pos + len(chunks)], reverse=True)[:TOP_K_CHUNKS]
            pos += len(chunks)
            cos = float(np.mean(sims))
            out.append((cos, calibrate(cos, self.embedder.calibration)))
        return out

    def _title_scores(self, job: Job, resumes: list[ParsedResume]) -> list[tuple[str, float] | None]:
        if job.weights.title <= 0:
            return [None] * len(resumes)
        titles = [[j.title for j in r.employment if j.title] for r in resumes]
        flat = [t for ts in titles for t in ts]
        if not flat:
            return [None] * len(resumes)
        vecs = self.embedder.embed([job.title, *flat])
        jv, tv = vecs[0], vecs[1:]
        out: list[tuple[str, float] | None] = []
        pos = 0
        for ts in titles:
            if not ts:
                out.append(None)
                continue
            sims = tv[pos : pos + len(ts)] @ jv
            pos += len(ts)
            best = int(np.argmax(sims))
            out.append((ts[best], calibrate(float(sims[best]), self.embedder.calibration)))
        return out

    # ------------------------------------------------------------------ components
    def _assemble(
        self,
        job: Job,
        candidate_id: str | None,
        resume: ParsedResume,
        cand_text: str,
        sem: tuple[float, float] | None,
        title: tuple[str, float] | None,
    ) -> MatchResult:
        weights = job.weights.as_dict()
        skills_draft, matched_m, missing_m, matched_p, missing_p = self._skills(job, resume, cand_text)
        drafts: dict[str, _Draft] = {
            "skills": skills_draft,
            "semantic": self._semantic(job, sem),
            "experience": self._experience(job, resume),
            "education": self._education(job, resume),
            "certifications": self._certifications(job, resume),
            "title": self._title(job, title),
        }
        for name, d in drafts.items():
            if weights[name] <= 0 and d.status is not ComponentStatus.NOT_APPLICABLE:
                drafts[name] = _Draft(name, ComponentStatus.NOT_APPLICABLE, "Weight is 0 for this job; not used.")

        scored = {n: d for n, d in drafts.items() if d.status is ComponentStatus.SCORED}
        unknown = [n for n, d in drafts.items() if d.status is ComponentStatus.UNKNOWN]
        scored_w = sum(weights[n] for n in scored)
        unknown_w = sum(weights[n] for n in unknown)
        requested_w = scored_w + unknown_w

        components: list[ComponentResult] = []
        total: float | None = None
        for name in COMPONENT_ORDER:
            d, w = drafts[name], weights[name]
            eff = (w / scored_w * 100) if (name in scored and scored_w > 0) else None
            components.append(
                ComponentResult(
                    name=name,
                    status=d.status,
                    configured_weight=w,
                    effective_weight=round(eff, 2) if eff is not None else None,
                    score=round(d.score, 4) if d.score is not None else None,
                    points=round(eff * d.score, 2) if eff is not None and d.score is not None else None,
                    explanation=d.explanation,
                    evidence=d.evidence or [],
                )
            )
        if scored_w > 0:
            total = round(sum(c.points or 0.0 for c in components), 1)

        completeness = round(scored_w / requested_w, 3) if requested_w > 0 else 0.0
        confidence = (
            Confidence.HIGH if completeness >= 0.8 else Confidence.MEDIUM if completeness >= 0.5 else Confidence.LOW
        )
        warnings: list[str] = []
        if total is None:
            warnings.append("Not enough resume data to compute a score; review the resume manually.")
        elif completeness < 1:
            warnings.append(
                f"Score based on {round(completeness * 100)}% of the requested criteria; unknown: {', '.join(unknown)}."
            )
        if resume.warnings:
            warnings.append("Resume parsing notes: " + "; ".join(resume.warnings[:3]))

        return MatchResult(
            candidate_id=candidate_id,
            job_id=job.id,
            job_version=job.version,
            total_score=total,
            completeness=completeness,
            confidence=confidence,
            components=components,
            matched_mandatory_skills=matched_m,
            missing_mandatory_skills=missing_m,
            matched_preferred_skills=matched_p,
            missing_preferred_skills=missing_p,
            unknown_components=unknown,
            warnings=warnings,
            embedder=self.embedder.name,
            engine_version=ENGINE_VERSION,
        )

    def _skills(
        self, job: Job, resume: ParsedResume, cand_text: str
    ) -> tuple[_Draft, list[str], list[str], list[str], list[str]]:
        if not job.mandatory_skills and not job.preferred_skills:
            return _Draft("skills", ComponentStatus.NOT_APPLICABLE, "The job lists no skills."), [], [], [], []
        if not resume.skills:
            return (
                _Draft("skills", ComponentStatus.UNKNOWN, "No skills could be extracted from the resume."),
                [], list(job.mandatory_skills), [], list(job.preferred_skills),
            )  # fmt: skip
        tax = get_taxonomy()
        have = {s.name: s for s in resume.skills}
        evidence: list[str] = []

        def split(required: list[str]) -> tuple[list[str], list[str]]:
            matched: list[str] = []
            missing: list[str] = []
            for skill in required:
                if skill in have:
                    matched.append(skill)
                    evidence.append(f'{skill}: "{have[skill].evidence}"')
                elif (
                    tax.canonical(skill) is None
                    and cand_text
                    and re.search(rf"(?<![A-Za-z0-9+#]){re.escape(skill)}(?![A-Za-z0-9+#])", cand_text, re.I)
                ):
                    matched.append(skill)  # custom skill the taxonomy does not know: look in the text itself
                    evidence.append(f"{skill}: found in resume text")
                else:
                    missing.append(skill)
            return matched, missing

        mm, mx = split(job.mandatory_skills)
        pm, px = split(job.preferred_skills)
        m_cov = len(mm) / len(job.mandatory_skills) if job.mandatory_skills else None
        p_cov = len(pm) / len(job.preferred_skills) if job.preferred_skills else None
        score: float | None
        if m_cov is not None and p_cov is not None:
            score = MANDATORY_SHARE * m_cov + (1 - MANDATORY_SHARE) * p_cov
        else:
            score = m_cov if m_cov is not None else p_cov
        bits = []
        if job.mandatory_skills:
            bits.append(
                f"{len(mm)} of {len(job.mandatory_skills)} mandatory skills matched"
                + (f" (missing: {', '.join(mx)})" if mx else "")
            )
        if job.preferred_skills:
            bits.append(f"{len(pm)} of {len(job.preferred_skills)} preferred skills matched")
        return _Draft("skills", ComponentStatus.SCORED, "; ".join(bits) + ".", score, evidence), mm, mx, pm, px

    def _semantic(self, job: Job, sem: tuple[float, float] | None) -> _Draft:
        if len(job_text(job)) < MIN_TEXT_CHARS:
            return _Draft("semantic", ComponentStatus.NOT_APPLICABLE, "The job has too little text for similarity.")
        if sem is None:
            return _Draft("semantic", ComponentStatus.UNKNOWN, "The resume has too little usable text for similarity.")
        cos, cal = sem
        return _Draft(
            "semantic", ComponentStatus.SCORED,
            f"Profile/job text similarity {cos:.2f} (scaled to {cal:.2f}) using {self.embedder.name}.", cal,
        )  # fmt: skip

    def _experience(self, job: Job, resume: ParsedResume) -> _Draft:
        need = job.min_experience_years
        if need is None:
            return _Draft("experience", ComponentStatus.NOT_APPLICABLE, "The job sets no minimum experience.")
        years = resume.total_experience_years
        basis = "from dated employment"
        if years is None and resume.stated_experience_years is not None:
            years, basis = resume.stated_experience_years, "self-stated on the resume, not verified by dates"
        if years is None:
            return _Draft("experience", ComponentStatus.UNKNOWN, "No dated employment or experience statement found.")
        score = 1.0 if need == 0 or years >= need else max(0.0, years / need)
        note = ""
        if job.max_experience_years is not None and years > job.max_experience_years:
            note = f" Above the job's {job.max_experience_years:g}-year upper guide; not penalised."
        return _Draft(
            "experience", ComponentStatus.SCORED,
            f"{years:g} years ({basis}) vs {need:g} required.{note}", score,
            [e.evidence for e in resume.employment[:3]],
        )  # fmt: skip

    def _education(self, job: Job, resume: ParsedResume) -> _Draft:
        if job.min_education is None:
            return _Draft("education", ComponentStatus.NOT_APPLICABLE, "The job sets no minimum education.")
        have = resume.highest_education
        if have is None:
            return _Draft("education", ComponentStatus.UNKNOWN, "No education level could be determined.")
        need_rank, have_rank = EDUCATION_RANK[job.min_education], EDUCATION_RANK[have]
        score = 1.0 if have_rank >= need_rank else have_rank / need_rank
        ev = [e.evidence for e in resume.education if e.level is have][:1]
        return _Draft(
            "education", ComponentStatus.SCORED,
            f"Highest level {have.value} vs required {job.min_education.value}.", score, ev,
        )  # fmt: skip

    def _certifications(self, job: Job, resume: ParsedResume) -> _Draft:
        req = job.preferred_certifications
        if not req:
            return _Draft(
                "certifications", ComponentStatus.NOT_APPLICABLE, "The job lists no preferred certifications."
            )
        if not resume.certifications:
            return _Draft(
                "certifications", ComponentStatus.UNKNOWN,
                "No certifications listed on the resume (not treated as a negative).",
            )  # fmt: skip
        hit = [r for r in req if any(_cert_matches(r, c.name) for c in resume.certifications)]
        miss = [r for r in req if r not in hit]
        if not hit:
            # Preferred credentials are a bonus: holding other, unrelated certificates must not score lower
            # than listing none at all, so a zero-match is excluded rather than scored 0.
            return _Draft(
                "certifications", ComponentStatus.UNKNOWN,
                "None of the preferred certifications were found (preferred only; not penalised).",
            )  # fmt: skip
        return _Draft(
            "certifications", ComponentStatus.SCORED,
            f"{len(hit)} of {len(req)} preferred certifications held"
            + (f" (not found: {', '.join(miss)})" if miss else "")
            + ".",
            len(hit) / len(req), [c.evidence for c in resume.certifications[:3]],
        )  # fmt: skip

    def _title(self, job: Job, title: tuple[str, float] | None) -> _Draft:
        if job.weights.title <= 0:
            return _Draft("title", ComponentStatus.NOT_APPLICABLE, "Weight is 0 for this job; not used.")
        if title is None:
            return _Draft("title", ComponentStatus.UNKNOWN, "No past job titles were found on the resume.")
        best, score = title
        return _Draft("title", ComponentStatus.SCORED, f"Closest past title '{best}' vs '{job.title}'.", score, [best])
