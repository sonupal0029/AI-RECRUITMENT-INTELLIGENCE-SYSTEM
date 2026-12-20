"""Side-by-side comparison of 2-5 candidates for one job."""

from __future__ import annotations

from app.core.errors import ValidationFailed
from app.schemas.job import Job
from app.schemas.matching import ComponentStatus
from app.schemas.ranking import ComparisonResult, ComparisonRow, RankedCandidate

MIN_CANDIDATES, MAX_CANDIDATES = 2, 5
COMPONENTS = ("skills", "semantic", "experience", "education", "certifications", "title")
_LABEL = {"unknown": "unknown", "not_applicable": "n/a"}


def _label(c: RankedCandidate) -> str:
    return c.name or c.candidate_id


def _best(values: list[float | None]) -> list[int]:
    known = [v for v in values if v is not None]
    if len(known) < 2:
        return []
    top = max(known)
    idx = [i for i, v in enumerate(values) if v == top]
    return [] if len(idx) == len(known) else idx  # all equal -> nobody is "best"


def compare_candidates(job: Job, pool: list[RankedCandidate], candidate_ids: list[str]) -> ComparisonResult:
    if not MIN_CANDIDATES <= len(candidate_ids) <= MAX_CANDIDATES:
        raise ValidationFailed(f"Select between {MIN_CANDIDATES} and {MAX_CANDIDATES} candidates to compare")
    if len(set(candidate_ids)) != len(candidate_ids):
        raise ValidationFailed("Each candidate can be compared only once")
    index = {c.candidate_id: c for c in pool}
    missing = [i for i in candidate_ids if i not in index]
    if missing:
        raise ValidationFailed("Unknown candidate id(s) for this job", details={"candidate_ids": missing})
    cands = [index[i] for i in candidate_ids]

    rows: list[ComparisonRow] = []
    scores = [c.total_score for c in cands]
    rows.append(
        ComparisonRow(
            label="Overall score (0-100)",
            values=[f"{s:.1f}" if s is not None else "not scored" for s in scores],
            best=_best(scores),
        )
    )
    rows.append(ComparisonRow(label="Rank in job", values=[str(c.rank) if c.rank else "-" for c in cands]))
    rows.append(
        ComparisonRow(
            label="Confidence",
            values=[f"{c.confidence.value} ({round(c.completeness * 100)}% of criteria)" for c in cands],
        )
    )

    for name in COMPONENTS:
        comps = [next(x for x in c.components if x.name == name) for c in cands]
        if all(x.status is ComponentStatus.NOT_APPLICABLE for x in comps):
            continue
        vals = [x.score if x.status is ComponentStatus.SCORED else None for x in comps]
        rows.append(
            ComparisonRow(
                label=f"{name.capitalize()} match",
                values=[
                    f"{round(v * 100)}%" if v is not None else _LABEL.get(x.status.value, x.status.value)
                    for v, x in zip(vals, comps, strict=True)
                ],
                best=_best(vals),
            )
        )

    years = [c.experience_years for c in cands]
    rows.append(
        ComparisonRow(
            label="Experience (years, dated)",
            values=[f"{y:g}" if y is not None else "unknown" for y in years],
            best=_best(years),
        )
    )
    rows.append(
        ComparisonRow(
            label="Highest education",
            values=[c.highest_education.value if c.highest_education else "unknown" for c in cands],
        )
    )
    if job.mandatory_skills:
        n = len(job.mandatory_skills)
        rows.append(
            ComparisonRow(
                label="Mandatory skills matched",
                values=[f"{len(c.matched_mandatory_skills)} of {n}" for c in cands],
                best=_best([float(len(c.matched_mandatory_skills)) for c in cands]),
            )
        )

    matrix: dict[str, list[str]] = {}
    for skill in [*job.mandatory_skills, *job.preferred_skills]:
        col: list[str] = []
        for c in cands:
            skills_comp = next(x for x in c.components if x.name == "skills")
            if skills_comp.status is ComponentStatus.UNKNOWN:
                col.append("unknown")
            elif skill in c.matched_mandatory_skills or skill in c.matched_preferred_skills:
                col.append("yes")
            else:
                col.append("no")
        matrix[skill] = col

    diffs: list[str] = []
    for skill, col in matrix.items():
        if len(set(col)) > 1:
            kind = "Mandatory" if skill in job.mandatory_skills else "Preferred"
            have = [_label(c) for c, v in zip(cands, col, strict=True) if v == "yes"]
            lacking = [_label(c) for c, v in zip(cands, col, strict=True) if v == "no"]
            unk = [_label(c) for c, v in zip(cands, col, strict=True) if v == "unknown"]
            parts = []
            if have:
                parts.append(f"has: {', '.join(have)}")
            if lacking:
                parts.append(f"not found: {', '.join(lacking)}")
            if unk:
                parts.append(f"unknown: {', '.join(unk)}")
            diffs.append(f"{kind} skill '{skill}' - " + "; ".join(parts))
    known_scores = [s for s in scores if s is not None]
    if len(known_scores) >= 2:
        diffs.append(
            f"Score spread: {max(known_scores) - min(known_scores):.1f} points between the highest and lowest."
        )

    return ComparisonResult(
        job_id=job.id,
        candidate_ids=candidate_ids,
        names=[c.name for c in cands],
        ranks=[c.rank for c in cands],
        rows=rows,
        skill_matrix=matrix,
        differences=diffs,
    )
