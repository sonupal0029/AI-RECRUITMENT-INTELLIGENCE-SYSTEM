"""Application settings, loaded from environment variables (and an optional .env file).

No secret has a hard-coded default. In development/test a random throw-away
JWT secret is generated per process; in production a missing or short secret
is a startup error.
"""

from __future__ import annotations

import secrets
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LLMProvider(StrEnum):
    NONE = "none"  # deterministic, template-based explanations only
    OLLAMA = "ollama"
    GROQ = "groq"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- General -----------------------------------------------------------
    app_name: str = "AI Recruitment Intelligence System"
    app_version: str = "0.2.0"
    environment: Environment = Environment.DEVELOPMENT
    log_level: str = "INFO"
    log_json: bool = False
    api_v1_prefix: str = "/api/v1"
    api_docs_enabled: bool = False
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # --- Security ----------------------------------------------------------
    jwt_secret_key: SecretStr = SecretStr("")
    admin_email: str = "admin@recruitment.local"
    admin_password_hash: SecretStr = SecretStr("")
    dashboard_access_token: SecretStr = SecretStr("")
    candidate_erasure_admin_token: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = Field(default="ai-recruitment-intelligence-system", min_length=1)
    access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    password_min_length: int = Field(default=12, ge=8, le=128)
    login_max_failures: int = Field(default=5, ge=1, le=20)
    login_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)
    rate_limit_per_minute: int = Field(default=120, ge=1)

    # --- PostgreSQL --------------------------------------------------------
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "recruitment"
    postgres_user: str = "recruitment"
    postgres_password: SecretStr = SecretStr("")
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

    # --- MongoDB -----------------------------------------------------------
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "recruitment"

    # --- Qdrant ------------------------------------------------------------
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr = SecretStr("")

    # --- Embeddings / LLM --------------------------------------------------
    embedding_backend: Literal["sentence-transformers", "lexical"] = "sentence-transformers"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    llm_provider: LLMProvider = LLMProvider.NONE
    llm_model: str = ""
    ollama_base_url: str = "http://localhost:11434"
    groq_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: int = Field(default=60, ge=1)

    # --- Uploads -----------------------------------------------------------
    upload_dir: Path = PROJECT_DIR / "data" / "uploads"
    max_upload_mb: int = Field(default=10, ge=1, le=100)
    max_bulk_files: int = Field(default=100, ge=1, le=1000)

    # --- Parsing -----------------------------------------------------------
    default_phone_region: str = "IN"  # ISO region used to interpret numbers without a country code

    # --- Analytics ---------------------------------------------------------
    spark_row_threshold: int = Field(default=50_000, ge=1)
    spark_master: str = "local[2]"
    analytics_top_skills: int = Field(default=25, ge=1, le=500)

    # --- Data retention ----------------------------------------------------
    candidate_retention_days: int = Field(default=365, ge=1)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        """Accept a comma-separated string (CORS_ORIGINS=a,b) as well as a list."""
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _check_secrets(self) -> Settings:
        if self.environment is Environment.PRODUCTION:
            if len(self.jwt_secret_key.get_secret_value()) < 32:
                raise ValueError("JWT_SECRET_KEY must be set to at least 32 characters in production")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must not contain '*' in production")
        elif not self.jwt_secret_key.get_secret_value():
            # Ephemeral key: tokens stop working on restart, which is fine outside production.
            self.jwt_secret_key = SecretStr(secrets.token_urlsafe(48))
        if self.llm_provider is LLMProvider.GROQ and not self.groq_api_key.get_secret_value():
            raise ValueError("LLM_PROVIDER=groq requires GROQ_API_KEY")
        if self.llm_provider is not LLMProvider.NONE and not self.llm_model:
            raise ValueError("LLM_MODEL must be set when an LLM provider is enabled")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override
        from urllib.parse import quote_plus

        pwd = quote_plus(self.postgres_password.get_secret_value())
        return (
            f"postgresql+psycopg://{self.postgres_user}:{pwd}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()
