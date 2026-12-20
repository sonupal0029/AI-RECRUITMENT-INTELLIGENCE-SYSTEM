"""LLM provider interface and clients (Ollama local, Groq hosted).

Providers are chosen in settings (``LLM_PROVIDER``, ``LLM_MODEL``); keys come from the environment only.
Clients are thin: one ``complete(system, user)`` call, timeouts, and uniform errors. They never see raw
resumes in this project - callers pass sanitised facts only.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from app.core.config import LLMProvider, Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


class LLMError(AppError):
    status_code = 502
    code = "llm_error"


class LLMClient(Protocol):
    name: str

    def complete(self, system: str, user: str, *, max_tokens: int = 300) -> str: ...


class OllamaClient:
    def __init__(
        self, base_url: str, model: str, *, timeout: float = 60, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.name = f"ollama:{model}"
        self._model = model
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    def complete(self, system: str, user: str, *, max_tokens: int = 300) -> str:
        payload: dict[str, Any] = {
            "model": self._model,
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            r = self._http.post("/api/chat", json=payload)
            r.raise_for_status()
            return str(r.json()["message"]["content"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMError(f"Ollama request failed: {type(exc).__name__}") from exc


class GroqClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        base_url: str = "https://api.groq.com/openai/v1",
        timeout: float = 60,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = f"groq:{model}"
        self._model = model
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=transport,
        )

    def complete(self, system: str, user: str, *, max_tokens: int = 300) -> str:
        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            r = self._http.post("/chat/completions", json=payload)
            r.raise_for_status()
            return str(r.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            # Never include the response body or headers: they may echo the key or the prompt.
            raise LLMError(f"Groq request failed: {type(exc).__name__}") from exc


def build_llm_client(settings: Settings) -> LLMClient | None:
    """None when LLM_PROVIDER=none (template explanations only)."""
    if settings.llm_provider is LLMProvider.OLLAMA:
        return OllamaClient(settings.ollama_base_url, settings.llm_model, timeout=settings.llm_timeout_seconds)
    if settings.llm_provider is LLMProvider.GROQ:
        return GroqClient(
            settings.groq_api_key.get_secret_value(), settings.llm_model, timeout=settings.llm_timeout_seconds
        )
    return None
