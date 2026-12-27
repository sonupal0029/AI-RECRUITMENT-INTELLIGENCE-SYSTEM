"""Output guard for LLM-written narratives and recruitment explanations.

Narratives may only rephrase facts already computed. Output is rejected if it:
* contains numbers not present in the source facts;
* gives a hiring verdict;
* uses gendered pronouns or personal-characteristic language;
* is empty, too long, or looks like markup/instructions.

Returns None when acceptable, otherwise a short reason.
"""

from __future__ import annotations

import re

MAX_CHARS = 700

_NUM = re.compile(r"\d+(?:\.\d+)?")

_VERDICT = re.compile(
    r"\b(?:reject\w*|hir(?:e|es|ed|ing)|not suitable|unsuitable|disqualif\w*|shortlist\w*|"
    r"(?:best|ideal|top|strong|weak|poor|perfect) candidate|(?:good|bad|poor|great|perfect|not a) fit|"
    r"not (?:qualified|recommended)|(?:should|must) (?:not )?(?:be )?(?:interview\w*|progress\w*|advance\w*))\b",
    re.I,
)

_PROTECTED = re.compile(
    r"\b(?:he|she|him|her|his|hers|himself|herself|man|woman|male|female|young|old|elderly|mother|father|"
    r"married|single|religio\w*|ethnic\w*|race|racial|nationality|disabled|disability|pregnan\w*)\b",
    re.I,
)

_MARKUP = re.compile(r"[<>{}]|```|^\s*#", re.M)


def hiring_verdict(text: str) -> str | None:
    """Return a reason if text contains hiring-verdict language."""
    if not text:
        return None
    if _VERDICT.search(text):
        return "contains a hiring verdict"
    return None


def protected_language(text: str) -> str | None:
    """Return a reason if text contains personal-characteristic language."""
    if not text:
        return None
    if _PROTECTED.search(text):
        return "contains personal-characteristic language"
    return None


def check_narrative(text: str, *, allowed_text: str) -> str | None:
    """Validate generated narrative against the source facts."""
    if not text or not text.strip():
        return "empty output"

    if len(text) > MAX_CHARS:
        return "too long"

    if _MARKUP.search(text):
        return "contains markup"

    allowed_numbers = set(_NUM.findall(allowed_text))
    extra = set(_NUM.findall(text)) - allowed_numbers

    if extra:
        return f"introduced numbers not in the facts: {sorted(extra)}"

    verdict = hiring_verdict(text)
    if verdict is not None:
        return verdict

    protected = protected_language(text)
    if protected is not None:
        return protected

    return None
