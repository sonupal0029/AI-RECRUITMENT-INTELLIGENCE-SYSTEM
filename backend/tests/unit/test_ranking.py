from typing import Any

import pytest

from app.ranking.service import NARRATIVE_LIMIT, build_pool, rank_candidates
from app.schemas.matching import Confidence
from app.schemas.parsed_resume import EducationLevel
from app.schemas.ranking import RankingFilters, RankingRequest, SortField, SortOrder
from tests.fixtures.matching import entries_for, make_job, make_resume, sample_pool


def ids(page: Any) -> list[str]:
    return [c.candidate_id for c in page.items]


def req(**kw: Any) -> RankingRequest:
    f = kw.pop("filters", {})
    return RankingRequest(filters=RankingFilters(**f), **kw)


def test_default_order_is_score_descending_and_unscored_last() -> None:
    job, entries = sample_pool()
    page = rank_candidates(job, entries)
    scores = [c.total_score for c in page.items if c.total_score is not None]
    assert scores == sorted(scores, reverse=True)
    assert page.items[-1].candidate_id == "e" and page.items[-1].rank is None and page.items[-1].needs_review
    assert page.total_candidates == 5 and page.scored_candidates == 4 and page.unscored_candidates == 1
    assert any("manual review" in n for n in page.notes) and any(
        "No candidate has been rejected" in n for n in page.notes
    )


def test_ties_share_a_rank_competition_style() -> None:
    job = make_job()
    same = {k: make_resume(k) for k in ("x", "y", "z")}
    better = {"w": make_resume("w", skills=("python", "sql", "spark", "aws", "airflow", "docker"))}
    page = rank_candidates(job, entries_for(job, {**same, **better}))
    ranks = {c.candidate_id: c.rank for c in page.items}
    assert ranks["w"] == 1 and ranks["x"] == ranks["y"] == ranks["z"] == 2
    assert ids(page)[1:] == ["x", "y", "z"]  # deterministic tie order by candidate id


def test_filters_never_change_ranks_and_report_hidden_candidates() -> None:
    job, entries = sample_pool()
    full = {c.candidate_id: c.rank for c in rank_candidates(job, entries).items}
    page = rank_candidates(job, entries, req(filters=dict(min_score=60)))
    assert {c.candidate_id: c.rank for c in page.items if c.total_score is not None} == {
        k: v for k, v in full.items() if k in ids(page) and v is not None
    }
    assert page.matching_filters + page.hidden_by_filters == page.total_candidates == 5
    assert page.hidden_by_filters > 0 and any("hiding" in n for n in page.notes)


def test_unscored_candidates_bypass_score_filters_unless_excluded() -> None:
    job, entries = sample_pool()
    assert "e" in ids(rank_candidates(job, entries, req(filters=dict(min_score=90))))
    assert "e" not in ids(rank_candidates(job, entries, req(filters=dict(min_score=10, include_unscored=False))))


def test_skill_filters_use_canonical_names_and_all_vs_any() -> None:
    job, entries = sample_pool()
    assert set(ids(rank_candidates(job, entries, req(filters=dict(skills_all=["Python", "SQL", "Spark"]))))) == {
        "a",
        "c",
    }
    assert set(ids(rank_candidates(job, entries, req(filters=dict(skills_any=["airflow", "docker"]))))) == {"a", "d"}
    assert (
        ids(rank_candidates(job, entries, req(filters=dict(skills_all=["k8s"])))) == []
    )  # alias of kubernetes, nobody has it


def test_unknown_experience_and_education_pass_by_default_and_fail_when_asked() -> None:
    job, entries = sample_pool()
    lenient = set(
        ids(rank_candidates(job, entries, req(filters=dict(min_experience_years=5, min_education="masters"))))
    )
    assert "c" in lenient and "e" in lenient and "b" not in lenient  # c/e unknown -> kept; b known-low -> filtered
    strict = set(
        ids(rank_candidates(job, entries, req(filters=dict(min_experience_years=5, include_unknown_values=False))))
    )
    assert "c" not in strict and "e" not in strict and "a" in strict


def test_min_education_filter() -> None:
    job, entries = sample_pool()
    got = set(
        ids(
            rank_candidates(
                job, entries, req(filters=dict(min_education=EducationLevel.MASTERS, include_unknown_values=False))
            )
        )
    )
    assert got == {"d"}


def test_confidence_and_mandatory_filters() -> None:
    job, entries = sample_pool()
    page = rank_candidates(job, entries, req(filters=dict(has_all_mandatory=True)))
    assert set(ids(page)) == {"a", "c"}
    low = rank_candidates(job, entries, req(filters=dict(confidence=[Confidence.LOW], include_unscored=False)))
    assert all(c.confidence is Confidence.LOW for c in low.items)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("alice", {"a"}),
        ("EXAMPLE.TEST", {"a", "b", "c", "d", "e"}),
        ("analyst", {"d"}),
        ("airflow", {"a"}),
        ("zzz", set()),
    ],
)
def test_text_search_covers_name_email_skill_and_title(text: str, expected: set[str]) -> None:
    job, entries = sample_pool()
    assert set(ids(rank_candidates(job, entries, req(filters=dict(text=text))))) == expected


def test_sort_by_name_experience_and_unknowns_always_last() -> None:
    job, entries = sample_pool()
    assert ids(rank_candidates(job, entries, req(sort_by=SortField.NAME, order=SortOrder.ASC))) == [
        "a",
        "b",
        "c",
        "d",
        "e",
    ]
    assert ids(rank_candidates(job, entries, req(sort_by=SortField.NAME, order=SortOrder.DESC))) == [
        "e",
        "d",
        "c",
        "b",
        "a",
    ]
    for order in SortOrder:
        out = ids(rank_candidates(job, entries, req(sort_by=SortField.EXPERIENCE, order=order)))
        assert set(out[-2:]) == {"c", "e"}  # unknown experience last in both directions
    desc = ids(rank_candidates(job, entries, req(sort_by=SortField.EXPERIENCE, order=SortOrder.DESC)))
    assert desc[:3] == ["a", "d", "b"]
    cov = rank_candidates(job, entries, req(sort_by=SortField.MANDATORY_COVERAGE))
    assert cov.items[0].candidate_id in {"a", "c"}


def test_pagination_is_consistent_and_non_overlapping() -> None:
    job, entries = sample_pool()
    full = ids(rank_candidates(job, entries))
    p1 = rank_candidates(job, entries, req(limit=2, offset=0))
    p2 = rank_candidates(job, entries, req(limit=2, offset=2))
    p3 = rank_candidates(job, entries, req(limit=2, offset=4))
    assert ids(p1) + ids(p2) + ids(p3) == full and p1.matching_filters == 5
    assert rank_candidates(job, entries, req(offset=99)).items == []


def test_stale_match_results_are_refused() -> None:
    job, entries = sample_pool()
    newer = job.model_copy(update={"version": 2})
    with pytest.raises(ValueError, match="re-score"):
        build_pool(newer, entries)
    other = make_job(id="job-2")
    with pytest.raises(ValueError):
        build_pool(other, entries)


def test_nobody_is_ever_dropped_under_any_filter_combination() -> None:
    job, entries = sample_pool()
    for f in [
        dict(min_score=99),
        dict(max_score=1),
        dict(skills_all=["python"], min_experience_years=50),
        dict(text="nomatch"),
        dict(has_all_mandatory=False, confidence=[Confidence.HIGH]),
    ]:
        page = rank_candidates(job, entries, req(filters=f))
        assert page.total_candidates == 5 and page.matching_filters + page.hidden_by_filters == 5


class CountingLLM:
    name = "fake"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete(
        self, system: str, user: str, *, max_tokens: int = 300
    ) -> str:
        self.prompts.append(user)
        return "The candidate has relevant skills."


def test_llm_calls_are_bounded_per_page() -> None:
    job = make_job()
    resumes = {f"c{i:02d}": make_resume(f"Person {i}") for i in range(NARRATIVE_LIMIT + 8)}
    llm = CountingLLM()
    page = rank_candidates(job, entries_for(job, resumes), req(limit=200), llm=llm)
    assert len(llm.prompts) == NARRATIVE_LIMIT
    assert sum(1 for c in page.items if c.explanation.narrative) == NARRATIVE_LIMIT


def test_empty_pool() -> None:
    page = rank_candidates(make_job(), [])
    assert page.items == [] and page.total_candidates == 0 and page.embedder is None


def test_ranking_does_not_depend_on_candidate_identity() -> None:
    job = make_job()
    a = entries_for(job, {"1": make_resume("Alice Alpha"), "2": make_resume("Bob Beta", skills=("python",))})
    b = entries_for(job, {"1": make_resume("Zed Omega"), "2": make_resume("Yan Psi", skills=("python",))})
    assert [(c.candidate_id, c.rank) for c in rank_candidates(job, a).items] == [
        (c.candidate_id, c.rank) for c in rank_candidates(job, b).items
    ]
