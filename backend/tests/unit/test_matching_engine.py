import itertools
from collections.abc import Sequence
from datetime import date
from typing import Any

import numpy as np
import pytest

from app.matching.embeddings import LexicalEmbedder
from app.matching.engine import HybridMatcher, job_text, profile_text, sanitize_for_matching
from app.nlp.parser import ResumeParser
from app.schemas.job import Job, ScoringWeights
from app.schemas.matching import ComponentStatus, Confidence
from app.schemas.parsed_resume import (
    Certification,
    Contact,
    Education,
    EducationLevel,
    Employment,
    ParsedResume,
    SkillCategory,
    SkillEvidence,
)
from tests.fixtures import resume_texts as R

DESC = "Build Spark and Kafka streaming pipelines on AWS using Python and SQL. Own data quality and orchestration."


def make_job(**kw: Any) -> Job:
    base = dict(
        id="job-1",
        title="Senior Data Engineer",
        description=DESC,
        mandatory_skills=["python", "sql", "spark", "aws"],
        preferred_skills=["airflow", "docker"],
        min_experience_years=5,
        min_education=EducationLevel.BACHELORS,
        preferred_certifications=["AWS Certified Developer"],
    )
    return Job(**{**base, **kw})


def skill(name: str, line: str | None = None) -> SkillEvidence:
    return SkillEvidence(name=name, category=SkillCategory.TOOL, mentions=1, evidence=line or f"I use {name}")


def make_resume(
    skills: tuple[str, ...] = ("python", "sql", "spark", "aws", "docker"),
    months: int | None = 96,
    edu: EducationLevel | None = EducationLevel.BACHELORS,
    certs: tuple[str, ...] = ("AWS Certified Developer - Associate",),
    titles: tuple[str, ...] = ("Data Engineer",),
    **kw: Any,
) -> ParsedResume:
    jobs = [
        Employment(
            title=t,
            company="Acme",
            start=date(2018, 1, 1),
            end=date(2026, 1, 1),
            months=months,
            evidence=f"{t} at Acme",
        )
        for t in titles
    ]
    return ParsedResume(
        contact=kw.pop("contact", Contact(name="Jane Testwell", email="j@example.test")),
        skills=[skill(s) for s in skills],
        education=[Education(level=edu, degree="B.Tech", evidence="B.Tech CS")] if edu else [],
        employment=jobs,
        certifications=[Certification(name=c, evidence=c) for c in certs],
        total_experience_months=months if months is not None else None,
        summary="Data engineer building Spark pipelines on AWS in Python and SQL.",
        **kw,
    )


@pytest.fixture
def matcher() -> HybridMatcher:
    return HybridMatcher(LexicalEmbedder())


# ---------------------------------------------------------------- arithmetic & structure
def test_perfect_candidate_scores_high_and_points_add_up(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(), make_resume(skills=("python", "sql", "spark", "aws", "airflow", "docker")))
    assert r.total_score is not None and r.total_score > 90
    assert r.completeness == 1.0 and r.confidence is Confidence.HIGH
    scored = [c for c in r.components if c.status is ComponentStatus.SCORED]
    assert sum(c.effective_weight or 0.0 for c in scored) == pytest.approx(100, abs=0.05)
    assert sum(c.points or 0.0 for c in scored) == pytest.approx(r.total_score, abs=0.1)
    assert r.missing_mandatory_skills == [] and sorted(r.matched_preferred_skills) == ["airflow", "docker"]


def test_default_weights_applied_when_everything_known(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(), make_resume())
    assert {c.name: c.effective_weight for c in r.components if c.status is ComponentStatus.SCORED} == {
        "skills": 40.0,
        "semantic": 25.0,
        "experience": 20.0,
        "education": 10.0,
        "certifications": 5.0,
    }


def test_skill_component_formula_and_evidence(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(), make_resume(skills=("python", "sql", "docker")))
    c = r.component("skills")
    assert c.score == pytest.approx(0.75 * (2 / 4) + 0.25 * (1 / 2))
    assert r.missing_mandatory_skills == ["spark", "aws"] and r.matched_preferred_skills == ["docker"]
    assert any("python" in e for e in c.evidence) and "missing: spark, aws" in c.explanation


def test_skills_only_mandatory_or_only_preferred(matcher: HybridMatcher) -> None:
    only_m = matcher.score(make_job(preferred_skills=[]), make_resume(skills=("python", "sql")))
    assert only_m.component("skills").score == pytest.approx(0.5)
    only_p = matcher.score(make_job(mandatory_skills=[]), make_resume(skills=("docker",)))
    assert only_p.component("skills").score == pytest.approx(0.5)
    none = matcher.score(make_job(mandatory_skills=[], preferred_skills=[]), make_resume())
    assert none.component("skills").status is ComponentStatus.NOT_APPLICABLE


def test_custom_job_skill_unknown_to_taxonomy_is_found_in_resume_text(matcher: HybridMatcher) -> None:
    job = make_job(mandatory_skills=["python", "fortran77"])
    with_text = matcher.score(
        job, make_resume(skills=("python",)), resume_text="Maintained legacy FORTRAN77 numerical code. " * 3
    )
    without = matcher.score(job, make_resume(skills=("python",)))
    assert "fortran77" in with_text.matched_mandatory_skills and "fortran77" in without.missing_mandatory_skills


# ---------------------------------------------------------------- unknown is not negative
def test_minimal_resume_gets_no_score_not_zero(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(), ResumeParser(today=R.TODAY).parse(R.MINIMAL))
    assert r.total_score is None and r.confidence is Confidence.LOW and r.completeness == 0
    assert set(r.unknown_components) >= {"skills", "experience", "education"} and r.warnings


def test_unknown_data_is_excluded_and_weights_renormalised(matcher: HybridMatcher) -> None:
    known = matcher.score(make_job(), make_resume())
    no_edu = matcher.score(make_job(), make_resume(edu=None))
    edu = no_edu.component("education")
    assert edu.status is ComponentStatus.UNKNOWN and edu.points is None
    assert sum(c.effective_weight for c in no_edu.components if c.effective_weight) == pytest.approx(100, abs=0.05)
    assert no_edu.completeness == pytest.approx(0.9) and "education" in no_edu.warnings[0]
    # The total is exactly the weighted average of the components that DO have data - nothing is imputed.
    scored = [c for c in no_edu.components if c.status is ComponentStatus.SCORED]
    expected = sum(c.configured_weight * (c.score or 0.0) for c in scored) / sum(c.configured_weight for c in scored) * 100
    assert no_edu.total_score == pytest.approx(expected, abs=0.06)
    assert known.component("education").points == 10.0  # sanity: it did count when known


def test_missing_experience_is_unknown_but_stated_years_is_used_and_flagged(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(), make_resume(months=None))
    assert r.component("experience").status is ComponentStatus.UNKNOWN
    r2 = matcher.score(make_job(), make_resume(months=None, stated_experience_years=6.0))
    c = r2.component("experience")
    assert c.status is ComponentStatus.SCORED and c.score == 1.0 and "not verified" in c.explanation


def test_irrelevant_certificate_does_not_lower_score_vs_none(matcher: HybridMatcher) -> None:
    none = matcher.score(make_job(), make_resume(certs=()))
    other = matcher.score(make_job(), make_resume(certs=("Certified Basket Weaver",)))
    assert none.total_score == other.total_score
    assert other.component("certifications").status is ComponentStatus.UNKNOWN


def test_partial_and_fuzzy_certification_match(matcher: HybridMatcher) -> None:
    job = make_job(preferred_certifications=["AWS Certified Developer", "PMP"])
    c = matcher.score(job, make_resume(certs=("AWS Certified Developer - Associate",))).component("certifications")
    assert c.score == 0.5 and "not found: PMP" in c.explanation


# ---------------------------------------------------------------- experience / education / title
@pytest.mark.parametrize("months,expected", [(0, 0.0), (30, 0.5), (60, 1.0), (240, 1.0)])
def test_experience_linear_to_minimum_and_no_overqualification_penalty(matcher: HybridMatcher, months: Any, expected: Any) -> None:
    r = matcher.score(make_job(min_experience_years=5, max_experience_years=8), make_resume(months=months))
    assert r.component("experience").score == pytest.approx(expected)
    if months == 240:
        assert "not penalised" in r.component("experience").explanation


@pytest.mark.parametrize(
    "have,expected",
    [
        (EducationLevel.DIPLOMA, 1 / 3),
        (EducationLevel.BACHELORS, 2 / 3),
        (EducationLevel.MASTERS, 1.0),
        (EducationLevel.DOCTORATE, 1.0),
    ],
)
def test_education_levels_vs_masters_requirement(matcher: HybridMatcher, have: Any, expected: Any) -> None:
    r = matcher.score(make_job(min_education=EducationLevel.MASTERS), make_resume(edu=have))
    assert r.component("education").score == pytest.approx(expected, abs=1e-3)


def test_title_component_only_when_weighted(matcher: HybridMatcher) -> None:
    assert matcher.score(make_job(), make_resume()).component("title").status is ComponentStatus.NOT_APPLICABLE
    w = ScoringWeights(skills=35, semantic=20, experience=15, education=10, certifications=5, title=15)
    good = matcher.score(make_job(weights=w), make_resume(titles=("Senior Data Engineer",)))
    bad = matcher.score(make_job(weights=w), make_resume(titles=("Pastry Chef",)))
    good_score = good.component("title").score
    bad_score = bad.component("title").score
    assert good_score is not None and bad_score is not None
    assert good_score > bad_score
    assert (
        matcher.score(make_job(weights=w), make_resume(titles=())).component("title").status is ComponentStatus.UNKNOWN
    )


def test_custom_weights_change_outcome_and_zero_weight_disables(matcher: HybridMatcher) -> None:
    skills_heavy = ScoringWeights(skills=80, semantic=0, experience=10, education=5, certifications=5, title=0)
    r = matcher.score(make_job(weights=skills_heavy), make_resume(skills=("python",)))
    assert r.component("semantic").status is ComponentStatus.NOT_APPLICABLE
    default = matcher.score(make_job(), make_resume(skills=("python",)))
    assert r.total_score != default.total_score


# ---------------------------------------------------------------- fairness
def test_score_ignores_identity_and_contact_fields(matcher: HybridMatcher) -> None:
    base = make_resume()
    other = make_resume(
        contact=Contact(
            name="Rahul Different",
            email="x@y.test",
            phone="+14155550100",
            location="Elsewhere",
            linkedin="linkedin.com/in/zzz",
            github="github.com/zzz",
        )
    )
    a, b = matcher.score(make_job(), base), matcher.score(make_job(), other)
    assert a.total_score == b.total_score
    assert [c.points for c in a.components] == [c.points for c in b.components]


def test_institution_names_do_not_enter_candidate_text() -> None:
    r = make_resume()
    r.education[0].institution = "Very Prestigious University"
    assert "Prestigious" not in profile_text(r)


def test_raw_text_is_sanitised_of_name_contact_and_demographics(matcher: HybridMatcher) -> None:
    raw = (
        "Jane Testwell\njane@example.test | +91 98765 43210\nGender: Female\nDate of Birth: 01/01/1990\n"
        "Marital Status: Married\nNationality: Fictionian\nData engineer with Spark, Kafka and AWS experience in Python and SQL."
    )
    clean = sanitize_for_matching(raw, name="Jane Testwell", phone_raw="+91 98765 43210")
    for bad in ("Jane", "Testwell", "example.test", "98765", "Female", "Birth", "Married", "Fictionian"):
        assert bad not in clean
    assert "Spark" in clean and "Python" in clean


def test_gender_and_name_swap_in_raw_text_does_not_change_score(matcher: HybridMatcher) -> None:
    body = "Data engineer building Spark and Kafka pipelines on AWS with Python and SQL for five years in production."
    t1 = f"Jane Testwell\nGender: Female\nDate of Birth: 01/01/1990\n{body}"
    t2 = f"Rahul Verma\nGender: Male\nDate of Birth: 05/05/1975\n{body}"
    r1 = matcher.score(make_job(), make_resume(contact=Contact(name="Jane Testwell")), resume_text=t1)
    r2 = matcher.score(make_job(), make_resume(contact=Contact(name="Rahul Verma")), resume_text=t2)
    assert r1.total_score == r2.total_score


# ---------------------------------------------------------------- properties
def test_adding_a_matching_skill_never_lowers_the_score(matcher: HybridMatcher) -> None:
    job = make_job()
    pool = ["python", "sql", "spark", "aws", "airflow", "docker"]
    for k in range(len(pool)):
        for subset in itertools.combinations(pool, k):
            lo = matcher.score(job, make_resume(skills=subset or ("git",))).total_score
            assert lo is not None
            for extra in set(pool) - set(subset):
                hi = matcher.score(job, make_resume(skills=(*subset, extra) if subset else ("git", extra))).total_score
                assert hi is not None
                assert hi >= lo - 1e-9, (subset, extra)


def test_scores_always_within_bounds(matcher: HybridMatcher) -> None:
    for skills in [(), ("python",), ("python", "sql", "spark", "aws")]:
        for months in (None, 0, 12, 600):
            for edu in (None, EducationLevel.DIPLOMA, EducationLevel.DOCTORATE):
                r = matcher.score(make_job(), make_resume(skills=skills, months=months, edu=edu))
                assert r.total_score is None or 0 <= r.total_score <= 100
                assert all(c.score is None or 0 <= c.score <= 1 for c in r.components)


# ---------------------------------------------------------------- batching, caching, traceability
class CountingEmbedder(LexicalEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        self.calls.append(list(texts))
        return super().embed(texts)


def test_score_many_matches_single_scores_and_embeds_job_once() -> None:
    emb = CountingEmbedder()
    m = HybridMatcher(emb)
    job = make_job()
    cands = [
        (f"c{i}", make_resume(skills=s), None)
        for i, s in enumerate([("python",), ("python", "sql", "spark", "aws"), ("docker",)])
    ]
    jt = job_text(job)
    batch = m.score_many(job, cands)
    assert [c for c in emb.calls if c == [jt]] == [[jt]]  # job embedded once ...
    assert sum(1 for c in emb.calls if len(c) == 3) == 1  # ... and the 3 candidates in a single batch
    singles = [HybridMatcher(LexicalEmbedder()).score(job, r, candidate_id=c) for c, r, _ in cands]
    assert [b.total_score for b in batch] == [s.total_score for s in singles]
    m.score(job, make_resume())  # job vector served from the cache
    assert sum(1 for c in emb.calls if c == [jt]) == 1


def test_result_is_traceable_to_job_version_and_embedder(matcher: HybridMatcher) -> None:
    r = matcher.score(make_job(version=3), make_resume(), candidate_id="cand-9")
    assert (r.job_id, r.job_version, r.candidate_id) == ("job-1", 3, "cand-9")
    assert r.embedder == "lexical-hash-v1" and r.engine_version
    assert "job-1" not in job_text(make_job())


def test_ranking_order_is_sensible_on_parsed_corpus(matcher: HybridMatcher) -> None:
    parser = ResumeParser(today=R.TODAY)
    job = make_job()
    scores = {k: matcher.score(job, parser.parse(R.CORPUS[k]), candidate_id=k).total_score for k in R.CORPUS}
    standard = scores["standard"]
    caps_table = scores["caps_table"]
    fresher = scores["fresher"]
    assert standard is not None and caps_table is not None and fresher is not None
    assert standard > caps_table > 0 and standard > fresher
    assert scores["minimal"] is None
    assert np.isfinite([v for v in scores.values() if v is not None]).all()
