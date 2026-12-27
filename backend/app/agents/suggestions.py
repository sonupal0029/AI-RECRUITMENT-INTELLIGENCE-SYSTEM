"""Turning untrusted LLM output into verified suggestions.

The model is asked for JSON ``{"skills":[{"skill": "...", "quote": "..."}]}``. A proposal survives only if
  * it parses and matches the schema;
  * the skill maps to a canonical taxonomy skill (no free-form invention);
  * the quote occurs verbatim (whitespace/case-insensitive) in the text the model was shown;
  * the quote actually mentions the skill (or one of its aliases);
  * the parser had not already found that skill.
Everything else is counted as ``dropped`` and discarded.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from app.nlp.taxonomy import get_taxonomy

SYSTEM = (
    "You read resume text and list technical skills that are EXPLICITLY written in it. "
    'Reply with JSON only, shaped as {"skills":[{"skill":"<name>","quote":"<exact words copied from the resume>"}]}. '
    "Never infer skills, never add skills that are not written, never mention people or personal traits."
)
_WS = re.compile(r"\s+")


class _Item(BaseModel):
    skill: str
    quote: str


class _Reply(BaseModel):
    skills: list[_Item]


def _norm(s: str) -> str:
    return _WS.sub(" ", s.strip().lower())


def parse_reply(raw: str) -> _Reply | None:
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return _Reply.model_validate(json.loads(raw[start : end + 1]))
    except (ValueError, ValidationError):
        return None


def verify(reply: _Reply, *, shown_text: str, already_known: set[str]) -> tuple[list[tuple[str, str]], int]:
    """Return ([(canonical_skill, quote)], dropped_count)."""
    tax = get_taxonomy()
    haystack = _norm(shown_text)
    kept: dict[str, str] = {}
    dropped = 0
    for item in reply.skills[:50]:
        canon = tax.canonical(item.skill)
        quote = _norm(item.quote)
        if (
            canon is None
            or canon in already_known
            or not quote
            or len(quote) > 300
            or quote not in haystack
            or _norm(item.skill) not in quote
        ):
            dropped += 1
            continue
        kept.setdefault(canon, item.quote.strip())
    return sorted(kept.items()), dropped
