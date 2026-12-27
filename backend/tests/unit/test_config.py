from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Environment, LLMProvider, Settings


def make(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)


def test_dev_generates_ephemeral_secret() -> None:
    s = make(environment="development")
    assert len(s.jwt_secret_key.get_secret_value()) >= 32


def test_two_instances_get_different_ephemeral_secrets() -> None:
    a, b = make(), make()
    assert a.jwt_secret_key.get_secret_value() != b.jwt_secret_key.get_secret_value()


def test_production_requires_strong_secret() -> None:
    with pytest.raises(ValidationError):
        make(environment="production")
    with pytest.raises(ValidationError):
        make(environment="production", jwt_secret_key="short")
    s = make(environment="production", jwt_secret_key="x" * 40)
    assert s.is_production and s.environment is Environment.PRODUCTION


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        make(environment="production", jwt_secret_key="x" * 40, cors_origins=["*"])


def test_groq_needs_key_and_model() -> None:
    with pytest.raises(ValidationError):
        make(llm_provider="groq", llm_model="m")
    with pytest.raises(ValidationError):
        make(llm_provider="groq", groq_api_key="k")
    s = make(llm_provider="groq", llm_model="m", groq_api_key="k")
    assert s.llm_provider is LLMProvider.GROQ


def test_ollama_needs_model() -> None:
    with pytest.raises(ValidationError):
        make(llm_provider="ollama")


def test_database_url_quotes_password() -> None:
    s = make(postgres_password="p@ss:w/rd")
    assert "p%40ss%3Aw%2Frd" in s.database_url
    assert s.database_url.startswith("postgresql+psycopg://")


def test_database_url_override() -> None:
    s = make(DATABASE_URL="sqlite:///x.db")
    assert s.database_url == "sqlite:///x.db"


def test_cors_origins_from_comma_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    assert make().cors_origins == ["http://a.test", "http://b.test"]


def test_secrets_not_in_repr() -> None:
    s = make(
        postgres_password="topsecret",
        groq_api_key="gsk_abc",
        llm_provider="groq",
        llm_model="m",
    )
    assert "topsecret" not in repr(s) and "gsk_abc" not in repr(s)


def test_upload_limit_bytes() -> None:
    assert make(max_upload_mb=2).max_upload_bytes == 2 * 1024 * 1024
