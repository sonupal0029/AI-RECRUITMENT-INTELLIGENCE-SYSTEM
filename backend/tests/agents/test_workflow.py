"""LangGraph recruitment workflow: orchestration, LLM boundaries, validation gate, failure handling."""

import json
from collections.abc import Callable
from typing import Any

import pytest

import app.agents.graph as graph_mod
from app.agents.agents import ExplanationAgent, ProfileSuggestionAgent, RankingAgent
from app.agents.schemas import CandidateInput, WorkflowInput, WorkflowResult
from app.llm.base import LLMClient, LLMError
from app.matching.embeddings import EmbeddingUnavailableError, LexicalEmbedder
from app.matching.engine import HybridMatcher
from app.schemas.job import JobStatus
from app.schemas.job import Job
from app.schemas.parsed_resume import EducationLevel, ParsedResume
from tests.fixtures.matching import make_job, make_resume

JOB = make_job()
THIN_TEXT = "Worked on cloud infrastructure. I have hands-on experience with Kubernetes and Terraform in production."


def resumes() -> dict[str, ParsedResume]:
    return {
        "a": make_resume("Alice Alpha", skills=("python", "sql", "spark", "aws", "airflow", "docker"), months=120),
        "b": make_resume("Bob Beta", skills=("python", "sql"), months=36, edu=EducationLevel.DIPLOMA, certs=()),
        "c": make_resume(
            "Cara Gamma", skills=("python", "sql", "spark", "aws"), months=None, edu=None, certs=(), titles=()
        ),
        "d": make_resume(
            "Dev Delta", skills=("docker",), months=72, edu=EducationLevel.MASTERS, titles=("Data Analyst",)
        ),
        "e": make_resume("Erin Epsilon", skills=(), months=None, edu=None, certs=(), titles=()),
    }


def inputs(
    rs: dict[str, ParsedResume] | None = None,
    job: Job = JOB,
    e_text: str | None = None,
    **kw: Any,
) -> WorkflowInput:
    rs = rs or resumes()
    cands = [CandidateInput(cid, r, e_text if cid == "e" else f"{r.summary}") for cid, r in rs.items()]
    return WorkflowInput(job=job, candidates=cands, **kw)


class FakeLLM:
    name = "fake"

    def __init__(self, handler: Callable[[str, str], str | Exception]) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, *, max_tokens: int = 300) -> str:
        self.calls.append((system, user))
        out = self.handler(system, user)
        if isinstance(out, Exception):
            raise out
        return out


def wf(llm: LLMClient | None = None) -> graph_mod.RecruitmentWorkflow:
    return graph_mod.RecruitmentWorkflow(HybridMatcher(LexicalEmbedder()), llm)


def table(res: WorkflowResult) -> list[tuple[str, int | None, float | None]]:
    assert res.ranking is not None
    return [(c.candidate_id, c.rank, c.total_score) for c in res.ranking.pool]


# --------------------------------------------------------------------------- happy path
def test_full_run_without_llm() -> None:
    res = wf().run(inputs())
    assert res.status == "completed" and res.error is None
    assert res.fairness is not None
    assert res.report is not None
    assert res.ranking is not None
    assert [e.agent for e in res.trace] == [
        "intake", "profile_suggestions", "job_review", "matching", "ranking", "explanations", "fairness_audit", "report",
    ]  # fmt: skip
    assert {e.agent: e.status for e in res.trace}["profile_suggestions"] == "skipped"  # honest: no LLM, nothing faked
    assert res.fairness.passed and len(res.fairness.checks) == 7
    r = res.report
    assert r.status == "complete" and r.human_review_required is True and "human recruiter" in r.notice
    assert r.total_candidates == 5 and r.scored == 4 and r.unscored == 1
    assert "e" in r.needs_manual_review  # unscorable -> review, not rejected, not in the shortlist
    assert [s.candidate_id for s in r.suggested_for_review][0] == "a"
    assert all(s.candidate_id != "e" for s in r.suggested_for_review)
    assert len(res.ranking.pool) == 5  # nobody dropped
    by = {c.candidate_id: c for c in res.ranking.pool}
    assert by["e"].rank is None and by["e"].total_score is None and by["e"].needs_review


def test_report_wording_has_no_verdicts_or_decisions() -> None:
    from app.llm.guard import hiring_verdict

    r = wf().run(inputs()).report
    assert r is not None
    text = " ".join([*r.caveats, *(s.summary for s in r.suggested_for_review)])
    assert hiring_verdict(text) is None  # (the fixed notice says "hiring decision" only to disclaim it)
    assert not hasattr(r, "rejected") and not hasattr(r, "hired")


def test_run_is_deterministic_and_matches_the_direct_pipeline() -> None:
    wi = inputs()
    a, b = wf().run(wi), wf().run(inputs())
    assert a.ranking is not None and b.ranking is not None
    assert table(a) == table(b)
    direct = HybridMatcher(LexicalEmbedder()).score_many(
        JOB, [(c.candidate_id, c.resume, c.text) for c in wi.candidates]
    )
    assert {r.candidate_id: r.total_score for r in direct} == {c.candidate_id: c.total_score for c in a.ranking.pool}


def test_scores_ignore_names_and_contact_details() -> None:
    base = wf().run(inputs())
    assert base.ranking is not None
    rs = resumes()
    rs["a"] = make_resume(
        "Zed Zulu", email="zed@other.test", skills=("python", "sql", "spark", "aws", "airflow", "docker"), months=120
    )
    other = wf().run(inputs(rs))
    assert other.ranking is not None
    assert [(c.candidate_id, c.rank, c.total_score) for c in base.ranking.pool] == [
        (c.candidate_id, c.rank, c.total_score) for c in other.ranking.pool
    ]


def test_graph_has_all_agents_and_the_blocked_branch() -> None:
    nodes = set(wf().graph.get_graph().nodes)
    assert {
        "intake",
        "profile_suggestions",
        "job_review",
        "matching",
        "ranking",
        "explanations",
        "fairness_audit",
        "report",
        "blocked",
    } <= nodes


# --------------------------------------------------------------------------- input validation
@pytest.mark.parametrize("status", [JobStatus.ARCHIVED, JobStatus.DELETED])
def test_inactive_job_is_invalid_input(status: JobStatus) -> None:
    res = wf().run(inputs(job=JOB.model_copy(update={"status": status})))
    assert res.status == "invalid_input" and res.report is None and res.matching is None
    assert res.trace[-1].agent == "intake" and res.trace[-1].status == "failed"


def test_no_candidates_is_invalid_input() -> None:
    res = wf().run(WorkflowInput(job=JOB, candidates=[]))
    assert res.status == "invalid_input" and res.error is not None
    assert "No candidates" in res.error


def test_duplicate_candidate_ids_are_dropped_and_reported() -> None:
    wi = inputs()
    wi.candidates.append(wi.candidates[0])
    res = wf().run(wi)
    assert res.status == "completed"
    assert res.intake is not None and res.report is not None
    assert res.intake.duplicate_ids_dropped == ["a"] and res.report.total_candidates == 5


# --------------------------------------------------------------------------- LLM boundary: suggestions
def suggestion_llm(reply: str) -> FakeLLM:
    return FakeLLM(lambda system, user: reply if "JSON" in system else "A short factual summary of the skills listed.")


def test_only_grounded_suggestions_survive_and_nothing_is_applied() -> None:
    reply = json.dumps({"skills": [
        {"skill": "Kubernetes", "quote": "hands-on experience with Kubernetes"},   # grounded
        {"skill": "Terraform", "quote": "expert in Terraform for ten years"},       # quote not in resume -> dropped
        {"skill": "Telepathy", "quote": "hands-on experience with Kubernetes"},     # not a taxonomy skill -> dropped
        {"skill": "Terraform", "quote": "cloud infrastructure"},                    # quote does not mention it -> dropped
    ]})  # fmt: skip
    llm = suggestion_llm(reply)
    plain = wf().run(inputs(e_text=THIN_TEXT))
    res = wf(llm).run(inputs(e_text=THIN_TEXT))
    ps = res.profile_suggestions
    assert ps is not None and res.fairness is not None
    assert ps.llm_used and ps.candidates_examined == 1  # only the candidate with no parsed skills
    assert [(s.candidate_id, s.skill, s.status) for s in ps.suggestions] == [("e", "kubernetes", "suggested")]
    assert ps.dropped_ungrounded == 3
    assert table(res) == table(plain)  # suggestions cannot change any score or rank
    assert res.fairness.passed


def test_llm_prompt_contains_no_name_or_contact() -> None:
    rs = resumes()
    rs["e"] = make_resume(
        "Erin Epsilon", email="erin@example.test", skills=(), months=None, edu=None, certs=(), titles=()
    )
    wi = inputs(rs)
    wi.candidates[-1] = CandidateInput("e", rs["e"], "Erin Epsilon\nerin@example.test\n" + THIN_TEXT)
    llm = suggestion_llm('{"skills": []}')
    wf(llm).run(wi)
    sent = " ".join(u for s, u in llm.calls if "JSON" in s)
    assert "Erin" not in sent and "erin@example.test" not in sent and "Kubernetes" in sent


@pytest.mark.parametrize("reply", ["not json at all", '{"skills": "wrong shape"}', "{}", ""])
def test_malformed_llm_reply_is_dropped_not_trusted(reply: str) -> None:
    res = wf(suggestion_llm(reply)).run(inputs(e_text=THIN_TEXT))
    assert res.profile_suggestions is not None
    assert res.status == "completed" and res.profile_suggestions.suggestions == []
    assert res.profile_suggestions.dropped_ungrounded == 1


def test_llm_outage_does_not_break_the_run() -> None:
    llm = FakeLLM(lambda s, u: LLMError("down"))
    res = wf(llm).run(inputs(e_text=THIN_TEXT))
    assert res.profile_suggestions is not None
    assert res.explanations is not None and res.report is not None
    assert res.status == "completed" and res.profile_suggestions.llm_errors == 1
    assert res.explanations.narratives_unavailable > 0 and res.explanations.narratives_used == 0
    assert res.report.scored == 5 and res.report.narrative is None  # e has text now, so it is scorable


def test_guard_rejects_verdict_narratives_and_scores_stay_put() -> None:
    plain = wf().run(inputs())
    llm = FakeLLM(lambda s, u: "I would hire her immediately." if "JSON" not in s else '{"skills": []}')
    res = wf(llm).run(inputs())
    assert res.explanations is not None and res.report is not None
    assert res.explanations.narratives_used == 0
    assert res.explanations.narratives_rejected_by_guard > 0
    assert table(res) == table(plain) and res.report.narrative is None


def test_valid_narratives_are_attached_but_numbers_unchanged() -> None:
    plain = wf().run(inputs())
    res = wf(suggestion_llm('{"skills": []}')).run(inputs())
    assert res.explanations is not None and res.ranking is not None
    assert res.explanations.narratives_used == 4  # scored candidates only
    assert all(c.explanation.narrative_source == "llm" for c in res.ranking.pool if c.total_score is not None)
    assert all(c.explanation.narrative_source == "template" for c in res.ranking.pool if c.total_score is None)
    assert table(res) == table(plain)


# --------------------------------------------------------------------------- validation gate (fail closed)
def blocked_by(monkeypatch: pytest.MonkeyPatch, agent_cls: Any, patch_name: str, evil_run: Any) -> WorkflowResult:
    original = agent_cls.run

    def run(self: Any, state: dict[str, Any]) -> Any:
        return evil_run(self, state, original)

    monkeypatch.setattr(agent_cls, "run", run)
    res = wf().run(inputs())
    assert res.status == "blocked_by_validation"
    assert res.report is not None and res.fairness is not None
    assert res.report.status == "blocked" and res.report.suggested_for_review == []
    failed = [c.name for c in res.fairness.failures()]
    assert patch_name in failed and patch_name in " ".join(res.report.caveats)
    return res


def test_gate_blocks_a_dropped_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    def evil(self: Any, state: dict[str, Any], orig: Any) -> Any:
        out = orig(self, state)
        out["ranking"] = out["ranking"].model_copy(update={"pool": out["ranking"].pool[:-1]})
        return out

    blocked_by(monkeypatch, RankingAgent, "no_candidate_dropped", evil)


def test_gate_blocks_an_unscored_candidate_given_a_rank(monkeypatch: pytest.MonkeyPatch) -> None:
    def evil(self: Any, state: dict[str, Any], orig: Any) -> Any:
        out = orig(self, state)
        out["ranking"].pool[-1] = out["ranking"].pool[-1].model_copy(update={"rank": 1})
        return out

    blocked_by(monkeypatch, RankingAgent, "unscored_means_needs_review", evil)


def test_gate_blocks_protected_language(monkeypatch: pytest.MonkeyPatch) -> None:
    def evil(self: Any, state: dict[str, Any], orig: Any) -> Any:
        out = orig(self, state)
        ranking = state["ranking"]
        pool = ranking.pool
        out["ranking"] = ranking
        exp = pool[0].explanation.model_copy(update={"strengths": ["She is a strong communicator"]})
        pool[0] = pool[0].model_copy(update={"explanation": exp})
        return out

    blocked_by(monkeypatch, ExplanationAgent, "no_protected_language", evil)


def test_gate_blocks_a_suggestion_merged_into_a_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.schemas.parsed_resume import SkillEvidence

    def evil(self: Any, state: dict[str, Any], orig: Any) -> Any:
        out = orig(self, state)
        c = next(x for x in state["candidates"] if x.candidate_id == "e")
        c.resume.skills.append(SkillEvidence(name="kubernetes", category="tool", mentions=1, evidence="x"))
        return out

    blocked_by(monkeypatch, ProfileSuggestionAgent, "llm_suggestions_not_applied", evil)


def test_gate_blocks_rank_contradicting_scores(monkeypatch: pytest.MonkeyPatch) -> None:
    def evil(self: Any, state: dict[str, Any], orig: Any) -> Any:
        out = orig(self, state)
        pool = out["ranking"].pool
        pool[0] = pool[0].model_copy(update={"rank": 4})  # best score, worst rank
        return out

    blocked_by(monkeypatch, RankingAgent, "rank_follows_score", evil)


# --------------------------------------------------------------------------- failure handling
def test_agent_exception_ends_run_cleanly_without_leaking_details() -> None:
    class Boom:
        name = "fake"

        def embed(self, texts: Any) -> Any:
            raise EmbeddingUnavailableError("model files at C:\\secret\\path missing")

    res = graph_mod.RecruitmentWorkflow(HybridMatcher(Boom())).run(inputs())  # type: ignore[arg-type]
    assert res.status == "failed" and res.report is None and res.ranking is None
    assert res.error == "Step 'matching' failed" and "secret" not in res.model_dump_json()
    assert [e.agent for e in res.trace][-1] == "matching" and res.trace[-1].status == "failed"


def test_trace_and_outputs_other_than_ranking_hold_no_personal_data() -> None:
    res = wf(suggestion_llm('{"skills": []}')).run(inputs())
    assert res.intake is not None and res.fairness is not None
    blob = (
        json.dumps([e.model_dump() for e in res.trace]) + res.intake.model_dump_json() + res.fairness.model_dump_json()
    )
    for pii in ("Alice", "Bob", "Cara", "Erin", "@example.test"):
        assert pii not in blob


def test_build_workflow_without_llm_provider_is_deterministic() -> None:
    from app.core.config import Settings

    s = Settings(_env_file=None, environment="test", LLM_PROVIDER="none")
    w = graph_mod.build_workflow(s, HybridMatcher(LexicalEmbedder()))
    assert w.llm is None and w.run(inputs()).status == "completed"
