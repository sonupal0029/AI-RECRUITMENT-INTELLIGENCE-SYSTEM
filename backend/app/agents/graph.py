"""LangGraph orchestration.

intake -> profile_suggestions -> job_review -> matching -> ranking -> explanations -> fairness_audit
                                                                                        |-- pass --> report -> END
                                                                                        '-- fail --> blocked -> END
Any agent that raises ends the run with ``status="failed"`` (generic message; details go to the log); the intake
agent can end it with ``invalid_input``. Exceptions never escape ``run``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.agents import (
    AgentHalt,
    BlockedReportAgent,
    ExplanationAgent,
    FairnessAuditAgent,
    IntakeAgent,
    JobReviewAgent,
    MatchingAgent,
    ProfileSuggestionAgent,
    RankingAgent,
    ReportAgent,
)
from app.agents.schemas import AgentEvent, WorkflowInput, WorkflowResult
from app.core.config import Settings
from app.llm.base import LLMClient, build_llm_client
from app.matching.engine import HybridMatcher

logger = logging.getLogger(__name__)


class _Agent(Protocol):
    name: str

    def run(self, state: dict[str, Any]) -> dict[str, Any]: ...


class GraphState(TypedDict, total=False):
    input: WorkflowInput
    candidates: Any
    fingerprints: dict[str, str]
    intake: Any
    profile_suggestions: Any
    job_review: Any
    matching: Any
    ranking: Any
    explanations: Any
    fairness: Any
    report: Any
    trace: list[AgentEvent]
    halt: str | None
    error: str | None


def _counts(update: dict[str, Any]) -> dict[str, int]:
    return {k: v for k, v in update.pop("_counts", {}).items()}


def _node(agent: _Agent) -> Callable[[GraphState], dict[str, Any]]:
    def run(state: GraphState) -> dict[str, Any]:
        start = time.perf_counter()
        trace = list(state.get("trace", []))
        try:
            update = agent.run(dict(state))
        except AgentHalt as halt:
            trace.append(AgentEvent(agent=agent.name, status="failed", notes=[halt.message]))
            return {"trace": trace, "halt": halt.status, "error": halt.message}
        except Exception:  # an agent bug or a dependency failure must not crash the caller
            logger.exception("agent_failed", extra={"agent": agent.name})
            trace.append(
                AgentEvent(agent=agent.name, status="failed", notes=["unexpected error; see server log"],
                           duration_ms=int((time.perf_counter() - start) * 1000))
            )  # fmt: skip
            return {"trace": trace, "halt": "failed", "error": f"Step '{agent.name}' failed"}
        skip = update.pop("_skip", None)
        counts = _counts(update)
        trace.append(
            AgentEvent(
                agent=agent.name,
                status="skipped" if skip else "ok",
                counts=counts,
                notes=[skip] if skip else [],
                duration_ms=int((time.perf_counter() - start) * 1000),
            )  # fmt: skip
        )
        return {**update, "trace": trace}

    return run


def _next(target: str) -> Callable[[GraphState], str]:
    return lambda s: END if s.get("halt") else target


class RecruitmentWorkflow:
    def __init__(self, matcher: HybridMatcher, llm: LLMClient | None = None) -> None:
        self.llm = llm
        agents: list[_Agent] = [
            IntakeAgent(), ProfileSuggestionAgent(llm), JobReviewAgent(), MatchingAgent(matcher),
            RankingAgent(), ExplanationAgent(llm), FairnessAuditAgent(), ReportAgent(llm), BlockedReportAgent(),
        ]  # fmt: skip
        g: StateGraph[GraphState] = StateGraph(GraphState)
        for a in agents:
            g.add_node(a.name, _node(a))  # type: ignore[call-overload]
        g.add_edge(START, "intake")
        chain = ["intake", "profile_suggestions", "job_review", "matching", "ranking", "explanations", "fairness_audit"]
        for here, there in zip(chain, chain[1:], strict=False):
            g.add_conditional_edges(here, _next(there), [there, END])
        g.add_conditional_edges(
            "fairness_audit",
            lambda s: END if s.get("halt") else ("report" if s["fairness"].passed else "blocked"),
            ["report", "blocked", END],
        )
        g.add_edge("report", END)
        g.add_edge("blocked", END)
        self.graph = g.compile()

    def run(self, wi: WorkflowInput) -> WorkflowResult:
        final: dict[str, Any] = self.graph.invoke({"input": wi, "trace": [], "halt": None, "error": None})
        halt = final.get("halt")
        fairness = final.get("fairness")
        if halt:
            status = "invalid_input" if halt == "invalid_input" else "failed"
        elif fairness is not None and not fairness.passed:
            status = "blocked_by_validation"
        else:
            status = "completed"
        return WorkflowResult(
            status=status,
            error=final.get("error"),
            trace=final.get("trace", []),
            intake=final.get("intake"),
            profile_suggestions=final.get("profile_suggestions"),
            job_review=final.get("job_review"),
            matching=final.get("matching"),
            ranking=final.get("ranking"),
            explanations=final.get("explanations"),
            fairness=fairness,
            report=final.get("report"),
        )


def build_workflow(settings: Settings, matcher: HybridMatcher) -> RecruitmentWorkflow:
    """Workflow with the LLM chosen by configuration (``LLM_PROVIDER=none`` gives a fully deterministic run)."""
    return RecruitmentWorkflow(matcher, build_llm_client(settings))
