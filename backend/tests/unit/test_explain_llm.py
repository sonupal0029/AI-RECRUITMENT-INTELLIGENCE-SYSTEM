import json
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.llm.base import GroqClient, LLMError, OllamaClient, build_llm_client
from app.llm.guard import check_narrative
from app.ranking.explain import add_narrative
from app.ranking.service import build_pool
from app.schemas.matching import Confidence
from app.schemas.ranking import Explanation
from tests.fixtures.matching import sample_pool


@pytest.fixture(scope="module")
def pool() -> Any:
    job, entries = sample_pool()
    return job, {c.candidate_id: c for c in build_pool(job, entries)}


# ---------------------------------------------------------------- template explanations
def test_strong_candidate_has_strengths_and_no_gaps(pool: Any) -> None:
    job, p = pool
    e = p["a"].explanation
    assert "100/100" in e.summary and "high confidence" in e.summary
    assert any("all 4 mandatory skills" in s for s in e.strengths) and e.gaps == []


def test_partial_candidate_lists_missing_skills_and_unknowns(pool: Any) -> None:
    job, p = pool
    e = p["b"].explanation
    assert any("Mandatory skills not found on the resume: spark, aws" in g for g in e.gaps)
    assert any("Has 2 of 4 mandatory skills" in s for s in e.strengths)
    c = p["c"].explanation
    assert any(u.startswith("Experience unknown") for u in c.unknowns)
    assert "left out of the score" in c.caution


def test_unscored_candidate_is_sent_to_manual_review_not_rejected(
    pool: Any,
) -> None:
    _, p = pool
    e = p["e"].explanation
    assert (
        "No score could be computed" in e.summary
        and "manual" in e.caution
        and "not been ranked or rejected" in e.caution
    )
    assert e.unknowns


def test_low_confidence_gets_caution() -> None:
    job, entries = sample_pool()
    low = [
        c
        for c in build_pool(job, entries)
        if c.confidence is Confidence.LOW and c.total_score is not None
    ]
    for c in low:
        assert (
            c.explanation.caution is not None
            and "Low confidence" in c.explanation.caution
            )


def test_template_text_never_contains_verdicts_or_protected_language(
    pool: Any,
) -> None:
    _, p = pool
    for c in p.values():
        facts = "\n".join(c.explanation.facts())
        # Numbers are allowed (they come from the data); verdict / protected-language checks must pass.
        assert check_narrative(facts, allowed_text=facts) in (
            None,
            "too long",
            "contains markup",
        ), c.candidate_id


# ---------------------------------------------------------------- guard
@pytest.mark.parametrize(
    "text,reason",
    [
        ("The candidate scored 92 out of 100.", "introduced numbers"),
        ("The candidate should be hired.", "hiring verdict"),
        ("We recommend rejecting this application.", "hiring verdict"),
        ("Rejects all criteria.", "hiring verdict"),
        ("A strong candidate overall.", "hiring verdict"),
        ("This is a good fit.", "hiring verdict"),
        ("They are not qualified.", "hiring verdict"),
        ("The candidate is not suitable for the role.", "hiring verdict"),
        ("She has strong Python skills.", "personal-characteristic"),
        ("He is a young engineer.", "personal-characteristic"),
        ("", "empty"),
        ("x" * 800, "too long"),
        ("<script>alert(1)</script>", "markup"),
    ],
)
def test_guard_rejections(text: str, reason: str) -> None:
    out = check_narrative(
        text,
        allowed_text="Scored 86/100. Has 4 of 4 mandatory skills.",
    )
    assert out is not None and reason in out


def test_guard_accepts_faithful_rewrite() -> None:
    facts = "Scored 86/100 with high confidence. Has all 4 mandatory skills (python, sql, spark, aws)."
    assert (
        check_narrative(
            "The candidate scored 86 out of 100 and has all 4 mandatory skills.",
            allowed_text=facts,
        )
        is None
    )


@pytest.mark.parametrize(
    "text",
    [
        "The candidate matches 3 of the mandatory skills and lacks experience with Kafka.",
        "The resume shows 86 points, mostly from skills and experience.",
    ],
)
def test_guard_does_not_over_block_plain_factual_text(text: str) -> None:
    assert (
        check_narrative(
            text,
            allowed_text="Scored 86/100 with 3 mandatory skills; no Kafka experience.",
        )
        is None
    )


# ---------------------------------------------------------------- narrative orchestration
class FakeLLM:
    name: str = "fake"

    def __init__(
        self,
        reply: Any = None,
        exc: Exception | None = None,
    ) -> None:
        self.reply = reply
        self.exc = exc
        self.prompts: list[tuple[str, str]] = []

    def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 300,
    ) -> Any:
        self.prompts.append((system, user))
        if self.exc:
            raise self.exc
        return self.reply


def base_expl() -> Explanation:
    return Explanation(
        summary="Scored 86/100 with high confidence (based on 100% of the job's criteria).",
        strengths=["Has all 4 mandatory skills (python, sql, spark, aws)."],
    )


def test_no_client_leaves_explanation_untouched() -> None:
    e = base_expl()
    assert add_narrative(e, None) == e and e.llm_status == "disabled"


def test_good_narrative_is_used_and_marked() -> None:
    e = add_narrative(
        base_expl(),
        FakeLLM("The candidate scored 86 and has all 4 mandatory skills."),
    )
    assert e.llm_status == "used"
    assert (
        e.narrative_source == "llm"
        and e.narrative is not None
        and "86" in e.narrative
    )
    assert e.strengths == base_expl().strengths  # facts are never replaced


@pytest.mark.parametrize(
    "reply",
    [
        "The candidate scored 95 overall.",
        "The candidate should be hired.",
        "She is skilled.",
    ],
)
def test_bad_narratives_fall_back_to_template(reply: str) -> None:
    e = add_narrative(base_expl(), FakeLLM(reply))
    assert (
        e.llm_status == "rejected_by_guard"
        and e.narrative is None
        and e.narrative_source == "template"
    )


def test_llm_failure_never_breaks_ranking() -> None:
    e = add_narrative(base_expl(), FakeLLM(exc=LLMError("boom")))
    assert (
        e.llm_status == "unavailable"
        and e.narrative is None
        and e.summary == base_expl().summary
    )


def test_prompt_contains_only_sanitised_facts_not_identity(pool: Any) -> None:
    _, p = pool
    llm = FakeLLM("The candidate has relevant skills.")
    cand = p["a"]
    add_narrative(cand.explanation, llm)
    system, user = llm.prompts[0]
    assert cand.name not in user and cand.email not in user and "Alice" not in user
    assert "Do not recommend hiring or rejecting" in system
    assert "mandatory skills" in user


# ---------------------------------------------------------------- provider clients (mock transport)
def test_ollama_client_request_and_parse() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["body"] = str(req.url), json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "ok text"}})

    c = OllamaClient(
        "http://localhost:11434/",
        "llama3.1:8b",
        transport=httpx.MockTransport(handler),
    )
    assert c.complete("sys", "usr", max_tokens=50) == "ok text"
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["model"] == "llama3.1:8b"
    assert seen["body"]["stream"] is False
    assert seen["body"]["options"]["num_predict"] == 50
    assert [m["role"] for m in seen["body"]["messages"]] == ["system", "user"]


@pytest.mark.parametrize(
    "resp",
    [
        httpx.Response(500, text="err"),
        httpx.Response(200, json={"nope": 1}),
        httpx.Response(200, text="not json"),
    ],
)
def test_ollama_errors_become_llm_error(resp: httpx.Response) -> None:
    c = OllamaClient(
        "http://x",
        "m",
        transport=httpx.MockTransport(lambda r: resp),
    )
    with pytest.raises(LLMError):
        c.complete("s", "u")


def test_groq_client_sends_bearer_key_and_parses_choices() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"], seen["url"], seen["body"] = (
            req.headers["authorization"],
            str(req.url),
            json.loads(req.content),
        )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "groq text"}}]},
        )

    c = GroqClient(
        "gsk_test",
        "llama-3.1-8b-instant",
        transport=httpx.MockTransport(handler),
    )
    assert c.complete("s", "u") == "groq text"
    assert seen["auth"] == "Bearer gsk_test"
    assert seen["url"].endswith("/openai/v1/chat/completions")
    assert seen["body"]["model"] == "llama-3.1-8b-instant"
    assert seen["body"]["temperature"] == 0.1


def test_groq_errors_do_not_leak_key_or_body() -> None:
    c = GroqClient(
        "gsk_SECRET",
        "m",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                401,
                text="bad key gsk_SECRET prompt text",
            )
        ),
    )
    with pytest.raises(LLMError) as e:
        c.complete("s", "u")
    assert "gsk_SECRET" not in str(e.value)
    assert "prompt text" not in e.value.message


def test_build_llm_client_from_settings() -> None:
    assert build_llm_client(Settings(_env_file=None)) is None

    o = build_llm_client(
        Settings(
            _env_file=None,
            llm_provider="ollama",
            llm_model="llama3.1:8b",
        )
    )
    g = build_llm_client(
        Settings(
            _env_file=None,
            llm_provider="groq",
            llm_model="m",
            groq_api_key="k",
        )
    )

    assert o is not None
    assert g is not None
    assert o.name == "ollama:llama3.1:8b"
    assert g.name == "groq:m"
